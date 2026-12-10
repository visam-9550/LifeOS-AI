import { expect, test } from "@playwright/test";
import { LEARNING_INTENT, REPORT, mockApi, newState, setSessionCookies } from "./mock-api";

const STRONG = "Str0ng!Passw0rd";

test.describe("authentication", () => {
  test("redirects unauthenticated visitors to the login page", async ({ page }) => {
    await mockApi(page, newState());
    await page.goto("/assistant");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  });

  test("register validates the form, surfaces duplicate emails, then signs in", async ({ page }) => {
    await mockApi(page, newState());
    await page.goto("/register");

    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Full name must be at least 2 characters")).toBeVisible();

    await page.getByLabel("Full name").fill("Ada Lovelace");
    await page.getByLabel("Email").fill("taken@example.com");
    await page.getByLabel("Password", { exact: true }).fill("weak");
    await page.getByLabel("Confirm password").fill("weak2");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Password must be at least 10 characters long")).toBeVisible();
    await expect(page.getByText("Passwords do not match")).toBeVisible();

    await page.getByLabel("Password", { exact: true }).fill(STRONG);
    await page.getByLabel("Confirm password").fill(STRONG);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("An account with this email already exists.")).toBeVisible();

    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByRole("heading", { name: "Welcome, Ada" })).toBeVisible();
  });

  test("login shows an error for bad credentials, toggles password visibility, then signs in", async ({ page }) => {
    await mockApi(page, newState());
    await page.goto("/login");

    const password = page.getByLabel("Password", { exact: true });
    await expect(password).toHaveAttribute("type", "password");
    await page.getByRole("button", { name: "Show password" }).click();
    await expect(password).toHaveAttribute("type", "text");

    await page.getByLabel("Email").fill("ada@example.com");
    await password.fill("wrong-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Email or password is incorrect." })).toBeVisible();

    await password.fill(STRONG);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
  });

  test("forgot-password page is honest that reset is unavailable", async ({ page }) => {
    await mockApi(page, newState());
    await page.goto("/forgot-password");
    await expect(page.getByText(/isn’t available yet/)).toBeVisible();
    await expect(page.getByText(/No email will be sent/)).toBeVisible();
  });
});

test.describe("assistant", () => {
  test("sends a message and shows the reply with the questions still needed and next steps (no AI analysis)", async ({ page }) => {
    const state = newState({ loggedIn: true });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/assistant");

    await expect(page.getByRole("heading", { name: /Ada, what can I help with/ })).toBeVisible();
    const box = page.getByRole("textbox", { name: "Message" });
    await box.fill("I want to learn Python for two hours tomorrow.");
    await box.press("Enter");

    await expect(page.getByRole("article", { name: "Your message" })).toContainText("learn Python for two hours");
    await expect(page.getByRole("article", { name: "Assistant message" })).toContainText("two-hour Python learning session");
    await expect(page).toHaveURL(/\/assistant\?c=conv-new$/);
    expect(state.chatCalls[0]).toMatchObject({ content: "I want to learn Python for two hours tomorrow." });
    expect(String(state.chatCalls[0].client_request_id)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);

    await expect(page.getByRole("button", { name: /AI Analysis/ })).toHaveCount(0);
    await expect(page.getByText(LEARNING_INTENT.intent_reason)).toHaveCount(0); // internal reasoning is not shown
    const form = page.getByRole("form", { name: "Details needed" });
    await expect(form).toContainText("What time tomorrow suits you?");
    await form.getByRole("button", { name: "Evening" }).click();
    await form.getByRole("button", { name: "Send answer" }).click();
    await expect.poll(() => state.chatCalls.length).toBe(2);
    expect(state.chatCalls[1]).toMatchObject({ content: "Evening" });
    await expect(page.getByRole("button", { name: /Make it a weekly plan/ })).toBeVisible();
  });

  test("retries a failed request with the same client_request_id", async ({ page }) => {
    const state = newState({ loggedIn: true, failNextChats: 1 });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/assistant");

    await page.getByRole("textbox", { name: "Message" }).fill("Hello");
    await page.getByRole("textbox", { name: "Message" }).press("Enter");
    await expect(page.getByRole("alert").filter({ hasText: "The AI provider failed" })).toBeVisible();

    await page.getByRole("button", { name: /Retry/ }).click();
    await expect(page.getByRole("article", { name: "Assistant message" })).toContainText("two-hour Python learning session");
    expect(state.chatCalls).toHaveLength(2);
    expect(state.chatCalls[1].client_request_id).toBe(state.chatCalls[0].client_request_id);
  });

  test("New chat clears the conversation back to the welcome screen", async ({ page }) => {
    const state = newState({ loggedIn: true });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/assistant");

    await page.getByRole("textbox", { name: "Message" }).fill("I want to learn Python for two hours tomorrow.");
    await page.getByRole("textbox", { name: "Message" }).press("Enter");
    await expect(page.getByRole("article", { name: "Assistant message" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Conversations" })).toContainText("I want to learn Python");

    await page.getByRole("button", { name: "New chat" }).click();
    await expect(page).toHaveURL(/\/assistant$/);
    await expect(page.getByRole("heading", { name: /what can I help with/ })).toBeVisible();
    await expect(page.getByRole("article", { name: "Assistant message" })).toHaveCount(0);
  });

  test("opens a previous conversation from the sidebar", async ({ page }) => {
    const now = new Date().toISOString();
    const state = newState({
      loggedIn: true,
      conversations: [{ id: "c-old", title: "Monthly food spending", status: "active", created_at: now, updated_at: now, last_message_at: now, last_message_preview: "You spent ₹4,200 on food." }],
      messages: {
        "c-old": [
          { id: "m1", conversation_id: "c-old", role: "user", content: "How much did I spend on food this month?", intent: null, intent_reason: null, target_agents: [], status: "completed", metadata: {}, created_at: now },
          { id: "m2", conversation_id: "c-old", role: "assistant", content: "I’ve prepared this for the Finance Agent.", intent: "FINANCE", intent_reason: "The user asks for an analysis of food expenses.", target_agents: ["finance_agent"], status: null, metadata: { intents: ["FINANCE"], execution_status: "handoff_prepared" }, created_at: now },
        ],
      },
    });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/assistant");

    await page.getByRole("link", { name: /Monthly food spending/ }).click();
    await expect(page).toHaveURL(/\/assistant\?c=c-old$/);
    await expect(page.getByText("How much did I spend on food this month?")).toBeVisible();
    await expect(page.getByText("I’ve prepared this for the Finance Agent.")).toBeVisible();
    await expect(page.getByRole("button", { name: /AI Analysis/ })).toHaveCount(0);
  });

  test("logout returns to the login page", async ({ page }) => {
    const state = newState({ loggedIn: true });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/dashboard");
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    expect(state.loggedIn).toBe(false);
  });
});

test.describe("research", () => {
  test("runs a question and shows a report whose citations jump to their sources", async ({ page }) => {
    const state = newState({ loggedIn: true });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/research");

    await expect(page.getByRole("link", { name: "Research" })).toBeVisible();
    await page.getByLabel("Question").fill("What are the latest developments in solid-state batteries?");
    await page.getByRole("button", { name: "Research", exact: true }).click();

    await expect(page).toHaveURL(new RegExp(`/research/${REPORT.id}$`));
    await expect(page.getByRole("heading", { name: REPORT.title })).toBeVisible();
    await page.screenshot({ path: process.env.SHOT_DIR ? `${process.env.SHOT_DIR}/research-light.png` : "test-results/research-light.png", fullPage: true });
    await page.getByRole("link", { name: /^Source 3:/ }).first().click();
    await expect(page).toHaveURL(/#source-3$/);
    if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/research-sources.png` });
    const sources = page.getByRole("region", { name: /Sources/ });
    await expect(sources.getByRole("link", { name: /Squeezing solid-state batteries/ })).toHaveAttribute("target", "_blank");
    await expect(page.getByRole("complementary", { name: "Saved research" })).toContainText(REPORT.title);
  });
});

test.describe("planner", () => {
  test("plans the day around meetings and shows tasks grouped by when they're due", async ({ page }) => {
    const state = newState({ loggedIn: true });
    await setSessionCookies(page.context());
    await mockApi(page, state);
    await page.goto("/planner");

    await expect(page.getByRole("link", { name: "Planner" })).toBeVisible();
    await page.getByRole("button", { name: "Plan my day" }).click();
    const timeline = page.getByRole("list", { name: /Plan for/ });
    await expect(timeline).toContainText("Design review");
    await expect(timeline).toContainText("Send the invoice to Acme");
    if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/planner-today.png` });

    await page.getByRole("tab", { name: "Tasks" }).click();
    await expect(page.getByRole("heading", { name: /Overdue/ })).toBeVisible();
    await expect(page.getByText("Planned 12:05-13:35")).toBeVisible();
    if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/planner-tasks.png` });
  });
});
