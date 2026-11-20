import type { BrowserContext, Page, Route } from "@playwright/test";

/** In-browser fake of the FastAPI backend. All /api/v1 traffic is intercepted; no server is needed. */

export const USER = {
  id: "u1",
  full_name: "Ada Lovelace",
  email: "ada@example.com",
  is_active: true,
  is_verified: false,
  preferences: { theme: "light", show_confidence: false, expand_analysis: false, timezone: "UTC" },
};

export interface MockState {
  loggedIn: boolean;
  user: typeof USER;
  conversations: Record<string, unknown>[];
  messages: Record<string, Record<string, unknown>[]>;
  chatCalls: Record<string, unknown>[];
  /** Number of upcoming /assistant/chat/stream calls that should fail with a 502. */
  failNextChats: number;
  existingEmails: string[];
}

export function newState(overrides: Partial<MockState> = {}): MockState {
  return { loggedIn: false, user: { ...USER }, conversations: [], messages: {}, chatCalls: [], failNextChats: 0, existingEmails: ["taken@example.com"], ...overrides };
}

const json = (route: Route, status: number, body: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const apiError = (route: Route, status: number, code: string, message: string, details: unknown = null) =>
  json(route, status, { error: { code, message, request_id: "req-1", details } });

export async function setSessionCookies(context: BrowserContext) {
  await context.addCookies([
    { name: "logged_in", value: "1", url: "http://localhost:3100" },
    { name: "csrf_token", value: "csrf-test-token", url: "http://localhost:3100" },
  ]);
}

export const LEARNING_INTENT = {
  primary_intent: "LEARNING",
  intents: ["LEARNING", "PLANNER"],
  target_agents: ["learning_agent", "planner_agent"],
  intent_reason: "The user wants to study Python and allocate two hours for learning.",
  confidence: 0.95,
  requires_action: true,
  requires_clarification: false,
  clarification_question: null,
  extracted_entities: [{ name: "duration", value: "two hours" }],
};

function sse(events: [string, unknown][]) {
  return events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
}

export async function mockApi(page: Page, state: MockState) {
  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.replace("/api/v1", "");
    const method = req.method();
    const body = req.postData() ? JSON.parse(req.postData()!) : {};

    if (path === "/auth/login" && method === "POST") {
      if (body.email !== USER.email || body.password !== "Str0ng!Passw0rd") return apiError(route, 401, "invalid_credentials", "Email or password is incorrect.");
      state.loggedIn = true;
      await setSessionCookies(page.context());
      return json(route, 200, { user: state.user });
    }
    if (path === "/auth/register" && method === "POST") {
      if (state.existingEmails.includes(body.email)) return apiError(route, 409, "email_exists", "An account with this email already exists.");
      state.loggedIn = true;
      state.user = { ...USER, full_name: body.full_name, email: body.email };
      await setSessionCookies(page.context());
      return json(route, 201, { user: state.user });
    }
    if (path === "/auth/logout") {
      state.loggedIn = false;
      await page.context().clearCookies();
      return route.fulfill({ status: 204 });
    }
    if (path === "/auth/refresh") return state.loggedIn ? json(route, 200, { user: state.user }) : apiError(route, 401, "unauthorized", "Authentication required.");
    if (!state.loggedIn) return apiError(route, 401, "unauthorized", "Authentication required.");

    if ((path === "/auth/me" || path === "/users/me") && method === "GET") return json(route, 200, state.user);
    if (path === "/users/me" && method === "PATCH") {
      state.user = { ...state.user, ...body, preferences: { ...state.user.preferences, ...(body.preferences ?? {}) } };
      return json(route, 200, state.user);
    }
    if (path === "/assistant/health") return json(route, 200, { status: "ok", llm_configured: true, llm_provider: "openai" });

    if (path === "/conversations" && method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const status = url.searchParams.get("status") ?? "active";
      const items = state.conversations.filter((c) => c.status === status && String(c.title).toLowerCase().includes(q));
      return json(route, 200, { items, total: items.length, page: 1, page_size: 30, has_more: false });
    }
    const messagesMatch = path.match(/^\/conversations\/([^/]+)\/messages$/);
    if (messagesMatch) return json(route, 200, { items: state.messages[messagesMatch[1]] ?? [], has_more: false, next_cursor: null });

    if (path === "/assistant/chat/stream" && method === "POST") {
      state.chatCalls.push(body);
      if (state.failNextChats > 0) {
        state.failNextChats--;
        return apiError(route, 502, "llm_provider_error", "The AI provider failed. Please retry.");
      }
      const convId = body.conversation_id ?? "conv-new";
      const now = new Date().toISOString();
      const reply = "I can help you organize a two-hour Python learning session for tomorrow.";
      const final = { conversation_id: convId, message_id: `a-${state.chatCalls.length}`, user_message_id: `u-${state.chatCalls.length}`, response: reply, ...LEARNING_INTENT, execution_status: "handoff_prepared", created_at: now };
      if (!state.conversations.some((c) => c.id === convId)) {
        state.conversations.unshift({ id: convId, title: String(body.content).slice(0, 40), status: "active", created_at: now, updated_at: now, last_message_at: now, last_message_preview: reply });
      }
      return route.fulfill({
        status: 200,
        headers: { "content-type": "text/event-stream", "cache-control": "no-cache" },
        body: sse([
          ["conversation", { conversation_id: convId, user_message_id: final.user_message_id }],
          ["intent", LEARNING_INTENT],
          ["token", { text: reply.slice(0, 30) }],
          ["token", { text: reply.slice(30) }],
          ["done", final],
        ]),
      });
    }
    return apiError(route, 404, "not_found", `Unmocked ${method} ${path}`);
  });
}
