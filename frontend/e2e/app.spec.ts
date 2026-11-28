import { expect, test } from "@playwright/test";
import { LEARNING_INTENT, mockApi, newState, setSessionCookies } from "./mock-api";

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
  test("sends a message and shows the response with AI Analysis and 'Why this intent?'", async ({ page }) => {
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

    await page.getByRole("button", { name: /AI Analysis/ }).click();
    await expect(page.getByRole("list", { name: "Detected intents" })).toContainText("LEARNING");
    await expect(page.getByRole("list", { name: "Detected intents" })).toContainText("PLANNER");
    await expect(page.getByRole("list", { name: "Selected agents" })).toContainText("Learning Agent");
    await expect(page.getByText("Agent handoff prepared")).toBeVisible();
    await page.getByRole("button", { name: /Why this intent\?/ }).click();
    await expect(page.getByText(LEARNING_INTENT.intent_reason)).toBeVisible();
    await expect(page.getByText("Model estimate")).toHaveCount(0); // confidence hidden by default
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
    await page.getByRole("button", { name: /AI Analysis/ }).click();
    await expect(page.getByRole("list", { name: "Selected agents" })).toContainText("Finance Agent");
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
