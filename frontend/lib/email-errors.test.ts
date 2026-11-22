import { describe, expect, it } from "vitest";
import { mailErrorKind, oauthErrorMessage } from "@/lib/email-errors";
import { ApiError } from "@/services/api-client";

describe("oauthErrorMessage", () => {
  it("gives a specific message per known code", () => {
    expect(oauthErrorMessage("access_denied")).toMatch(/not granted/);
    expect(oauthErrorMessage("session_expired")).toMatch(/expired/);
    expect(oauthErrorMessage("email_scope_missing")).toMatch(/permissions/);
  });
  it("falls back to a generic message and never echoes the code", () => {
    const text = oauthErrorMessage("totally_new_code");
    expect(text).toMatch(/did not work/);
    expect(text).not.toContain("totally_new_code");
  });
});

describe("mailErrorKind", () => {
  it("recognises reconnect and not-connected failures", () => {
    expect(mailErrorKind(new ApiError(409, "email_reauth_required", "x"))).toBe("reauth");
    expect(mailErrorKind(new ApiError(409, "provider_not_connected", "x"))).toBe("not_connected");
  });
  it("treats everything else as other", () => {
    expect(mailErrorKind(new ApiError(502, "email_provider_unavailable", "x"))).toBe("other");
    expect(mailErrorKind(new Error("boom"))).toBe("other");
  });
});
