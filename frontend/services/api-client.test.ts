import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiJson, setSessionExpiredHandler } from "@/services/api-client";

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const err = (status: number, code: string, message = "msg") => json(status, { error: { code, message, request_id: "r1", details: null } });

describe("api client", () => {
  const fetchMock = vi.fn();
  const expired = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    expired.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    setSessionExpiredHandler(expired);
    document.cookie = "csrf_token=tok123; path=/";
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    document.cookie = "csrf_token=; Max-Age=0; path=/";
  });

  it("refreshes once on token_expired and retries the original request", async () => {
    fetchMock
      .mockResolvedValueOnce(err(401, "token_expired"))
      .mockResolvedValueOnce(json(200, { user: {} })) // /auth/refresh
      .mockResolvedValueOnce(json(200, { hello: "world" }));
    await expect(apiJson("/conversations")).resolves.toEqual({ hello: "world" });
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(["/api/v1/conversations", "/api/v1/auth/refresh", "/api/v1/conversations"]);
    expect(expired).not.toHaveBeenCalled();
  });

  it("shares a single refresh between concurrent 401s", async () => {
    let refreshes = 0;
    const seen = new Set<string>();
    fetchMock.mockImplementation(async (url: string) => {
      if (url.endsWith("/auth/refresh")) {
        refreshes++;
        await new Promise((r) => setTimeout(r, 10)); // keep the refresh in flight while the 2nd 401 arrives
        return json(200, {});
      }
      // each path's first attempt is a 401; the retry after the refresh succeeds
      if (!seen.has(url)) {
        seen.add(url);
        return err(401, "token_expired");
      }
      return json(200, { url });
    });
    await Promise.all([apiJson("/a"), apiJson("/b")]);
    expect(refreshes).toBe(1);
  });

  it("redirects to login when refresh fails", async () => {
    fetchMock.mockResolvedValueOnce(err(401, "token_expired")).mockResolvedValueOnce(err(401, "unauthorized"));
    await expect(apiJson("/conversations")).rejects.toBeInstanceOf(ApiError);
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it("does not try to refresh failed logins", async () => {
    fetchMock.mockResolvedValueOnce(err(401, "invalid_credentials", "Email or password is incorrect."));
    await expect(apiJson("/auth/login", { method: "POST", body: {} })).rejects.toMatchObject({ code: "invalid_credentials", status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(expired).not.toHaveBeenCalled();
  });

  it("sends the CSRF header on unsafe methods (except login/register) and not on GET", async () => {
    fetchMock.mockImplementation(async () => json(200, {}));
    await apiJson("/conversations", { method: "POST", body: {} });
    await apiJson("/auth/login", { method: "POST", body: {} });
    await apiJson("/conversations");
    const headers = fetchMock.mock.calls.map((c) => (c[1] as RequestInit).headers as Record<string, string>);
    expect(headers[0]["X-CSRF-Token"]).toBe("tok123");
    expect(headers[1]["X-CSRF-Token"]).toBeUndefined();
    expect(headers[2]["X-CSRF-Token"]).toBeUndefined();
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe("same-origin");
  });

  it("maps the error body onto ApiError (including field details)", async () => {
    fetchMock.mockResolvedValueOnce(json(422, { error: { code: "validation_error", message: "bad", request_id: "r9", details: [{ field: "email", message: "invalid" }] } }));
    const e = await apiJson("/auth/register", { method: "POST", body: {} }).catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e).toMatchObject({ status: 422, code: "validation_error", requestId: "r9", details: [{ field: "email", message: "invalid" }] });
  });

  it("returns undefined for 204", async () => {
    fetchMock.mockResolvedValueOnce(json(204, null));
    await expect(apiJson("/conversations/1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});

describe("api client FormData", () => {
  it("sends FormData as-is without forcing a JSON content type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const body = new FormData();
    body.set("file", new File(["a,b"], "s.csv", { type: "text/csv" }));
    await apiJson("/finance/statements", { method: "POST", body });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.body).toBe(body);
    expect(new Headers(init.headers).get("Content-Type")).toBeNull();
    vi.unstubAllGlobals();
  });
});
