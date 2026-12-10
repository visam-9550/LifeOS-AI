import type { BrowserContext, Page, Route } from "@playwright/test";

/** In-browser fake of the FastAPI backend. All /api/v1 traffic is intercepted; no server is needed. */

const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:3100";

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
  researchRuns?: number;
  planned?: boolean;
}

const TASK_BASE = { description: null, status: "open", plan: null, subtasks: [], scheduled: null, scheduled_start: null, scheduled_end: null, completed_at: null, created_at: null };
export const TASKS = [
  { ...TASK_BASE, id: "t1", title: "Send the invoice to Acme", priority: "medium", due: "Sun 29 Nov 2026", due_at: "2026-11-29T18:29:00Z", due_date_only: true, overdue: true, estimate_minutes: null, list_name: "Work" },
  { ...TASK_BASE, id: "t2", title: "Write the quarterly report", priority: "high", due: "Wed 02 Dec 2026", due_at: "2099-12-02T18:29:00Z", due_date_only: true, overdue: false, estimate_minutes: 90, list_name: "Work",
    subtasks: [{ id: "s1", title: "Gather numbers", done: true }, { id: "s2", title: "Draft summary", done: false }], scheduled: "Wed 02 Dec, 12:05-13:35" },
  { ...TASK_BASE, id: "t3", title: "Book dentist appointment", priority: "low", due: null, due_at: null, due_date_only: false, overdue: false, estimate_minutes: null, list_name: "Home" },
];
const OVERVIEW = { date: "2026-12-01", day_label: "Tuesday 01 December", overdue: 1, due_today: 0, done_today: 2, done_this_week: 6, open_total: 3, focus: [TASKS[0], TASKS[1]], next_reminders: [] };
const DAY_PLAN = {
  date: "2026-12-01", day_label: "Tuesday 01 December 2026", window: "09:00-18:00", deferred: 0, planned_minutes: 150, free_minutes: 305, calendar_checked: true, created_at: null,
  notes: [], unscheduled: [],
  blocks: [
    { kind: "fixed", start: "", end: "", time: "09:00-09:30", title: "Call the bank", task_id: "t9", reason: null },
    { kind: "task", start: "", end: "", time: "09:35-10:05", title: "Send the invoice to Acme", task_id: "t1", reason: "overdue" },
    { kind: "event", start: "", end: "", time: "11:00-12:00", title: "Design review", task_id: null, reason: null },
    { kind: "task", start: "", end: "", time: "12:05-13:35", title: "Write the quarterly report", task_id: "t2", reason: "high priority" },
    { kind: "task", start: "", end: "", time: "13:40-14:10", title: "Book dentist appointment", task_id: "t3", reason: "low priority" },
  ],
};

export const REPORT = {
  id: "6b0c2fea21455813b2e56226", kind: "research", question: "What are the latest developments in solid-state batteries?",
  title: "Solid-state batteries in 2026",
  summary: "Prototype cells now keep about 80% of their capacity after 1,000 charge cycles [2]. Researchers traced a main cause of failure to tiny electrical imbalances in the electrolyte [1].",
  key_points: ["Fast charging from 10% to 80% in about five minutes has been shown in prototypes [2]", "Compressing cells can stop short-circuits [3]", "Mass production is still a few years away [2][3]"],
  sections: [{ heading: "What changed this year", body: "- **Durability:** 1,000 cycles with 80% capacity [2]\n- **Safety:** mechanical compression deflects dendrites [3]\n\nManufacturers are moving from pilot lines to pre-production [2]." }],
  comparison: null, caveats: ["Most figures come from lab and pilot tests, not cars on the road."], follow_ups: ["Which carmakers plan to use solid-state batteries first?", "How do they compare with LFP batteries on cost?"],
  sources: [
    { n: 1, url: "https://news.mit.edu/2026/solid-state-batteries-fail", title: "Discovery helps explain why solid-state batteries often fail", domain: "news.mit.edu", snippet: "Electrical imbalances between crystals lead to dendrites.", published: "2026-07-06", cited: true },
    { n: 2, url: "https://www.example-news.com/solid-state-1000-cycles", title: "Solid-state battery keeps 80% capacity after 1,000 cycles", domain: "example-news.com", snippet: "", published: "2026-11-10", cited: true },
    { n: 3, url: "https://news.stanford.edu/2026/08/compression", title: "Squeezing solid-state batteries prevents short-circuits", domain: "news.stanford.edu", snippet: "", published: null, cited: true },
    { n: 4, url: "https://blog.example.org/batteries", title: "A beginner's guide to battery chemistry", domain: "blog.example.org", snippet: "", published: null, cited: false },
  ],
  queries: ["solid state battery 2026"], depth: "standard", provider: "openai", searches_failed: 0, created_at: "2026-11-29T10:00:00Z",
};

export function newState(overrides: Partial<MockState> = {}): MockState {
  return { loggedIn: false, user: { ...USER }, conversations: [], messages: {}, chatCalls: [], failNextChats: 0, existingEmails: ["taken@example.com"], ...overrides };
}

const json = (route: Route, status: number, body: unknown) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const apiError = (route: Route, status: number, code: string, message: string, details: unknown = null) =>
  json(route, status, { error: { code, message, request_id: "req-1", details } });

export async function setSessionCookies(context: BrowserContext) {
  await context.addCookies([
    { name: "logged_in", value: "1", url: BASE_URL },
    { name: "csrf_token", value: "csrf-test-token", url: BASE_URL },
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
      const final = { conversation_id: convId, message_id: `a-${state.chatCalls.length}`, user_message_id: `u-${state.chatCalls.length}`, response: reply, ...LEARNING_INTENT, execution_status: "handoff_prepared", created_at: now,
                      follow_up: { lead: null, questions: [{ question: "What time tomorrow suits you?", field: null, required: true, options: ["Morning", "Evening"] }], suggestions: ["Make it a weekly plan"], links: [] } };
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
    if (path === "/task-lists") return json(route, 200, { items: ["Home", "Work"] });
    if (path === "/tasks" && method === "GET") return json(route, 200, { items: TASKS, total: TASKS.length });
    if (path === "/reminders" && method === "GET") return json(route, 200, { items: [], total: 0 });
    if (path === "/planner/overview") return json(route, 200, { ...OVERVIEW, plan: state.planned ? DAY_PLAN : null });
    if (path === "/planner/day-plan" && method === "GET") {
      return state.planned ? json(route, 200, DAY_PLAN) : apiError(route, 404, "day_plan_not_found", "There's no plan for that day yet.");
    }
    if (path === "/planner/day-plan" && method === "POST") {
      state.planned = true;
      return json(route, 200, DAY_PLAN);
    }
    if (path === "/research/status") return json(route, 200, { available: true, provider: "openai", note: "Searches the web live with OpenAI web search." });
    if (path === "/research/reports" && method === "GET") {
      const items = state.researchRuns ? [{ id: REPORT.id, kind: "research", title: REPORT.title, question: REPORT.question, summary: REPORT.summary, sources: 3, created_at: REPORT.created_at }] : [];
      return json(route, 200, { items, total: items.length });
    }
    if (path === `/research/reports/${REPORT.id}`) return json(route, 200, REPORT);
    if (path === "/research" && method === "POST") {
      state.researchRuns = (state.researchRuns ?? 0) + 1;
      return json(route, 201, { ...REPORT, question: body.question, depth: body.depth });
    }
    return apiError(route, 404, "not_found", `Unmocked ${method} ${path}`);
  });
}
