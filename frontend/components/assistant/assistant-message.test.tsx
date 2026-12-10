import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AssistantMessage } from "@/components/assistant/assistant-message";
import { UserMessage } from "@/components/assistant/user-message";
import { confirmExecution, getExecution } from "@/services/executions";
import type { Execution, UiMessage } from "@/types";

vi.mock("@/services/executions", () => ({ getExecution: vi.fn(), confirmExecution: vi.fn(), cancelExecution: vi.fn() }));

const reply: UiMessage = {
  id: "m2",
  role: "assistant",
  content: "I can help you organise a two-hour Python session.\nWhat time works?",
  createdAt: "2026-01-01T10:00:00Z",
  status: "done",
  executionStatus: "completed",
};

const execution = (over: Partial<Execution> = {}): Execution => ({
  id: "x1", conversation_id: "c1", user_message_id: "u1", intent: "CALENDAR", status: "AWAITING_CONFIRMATION", requires_confirmation: true,
  plan_hash: "a".repeat(64), confirmation_expires_at: "2026-01-01T10:15:00Z", error_code: null, error_message: null, created_at: "2026-01-01T10:00:00Z",
  started_at: null, completed_at: null,
  steps: [{ step_id: "s1", agent: "CALENDAR", action: "CANCEL_EVENT", description: "Cancel 'Quarterly planning' (Tue 1 Dec, 11:00–12:00)", status: "PENDING",
            requires_confirmation: true, depends_on: [], input: {}, summary: null, error_code: null, error_message: null }],
  ...over,
});

describe("AssistantMessage", () => {
  it("shows the reply itself, with no AI analysis panel", () => {
    render(<AssistantMessage message={reply} />);
    expect(screen.getByText(/two-hour Python session/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /AI Analysis/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Detected intents|Selected agents|Primary intent/)).not.toBeInTheDocument();
  });

  it("labels the outcome of an action", () => {
    const { rerender } = render(<AssistantMessage message={{ ...reply, content: "Added “Gym” to your calendar.", executionStatus: "executed" }} />);
    expect(screen.getByText("Done")).toBeInTheDocument();
    rerender(<AssistantMessage message={{ ...reply, executionStatus: "execution_failed" }} />);
    expect(screen.getByText("Couldn't complete")).toBeInTheDocument();
  });

  it("asks for missing details as a form with ready-made answers and sends them as one message", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    const message: UiMessage = {
      ...reply, executionStatus: "clarification_needed", content: "To create event, I need 2 more details:\n1. When does it start?\n2. What should it be called?",
      followUp: { lead: "To create event, I need 2 more details:", suggestions: [], links: [], questions: [
        { question: "When does it start? (date and time, e.g. tomorrow at 3 pm)", field: "start", required: true, options: ["Today", "Tomorrow morning"] },
        { question: "What should it be called?", field: "title", required: true, options: [] },
      ] },
    };
    render(<AssistantMessage message={message} latest onSend={onSend} />);
    expect(screen.getByText("Needs details")).toBeInTheDocument();
    expect(screen.getByText("To create event, I need 2 more details:")).toBeInTheDocument();
    const send = screen.getByRole("button", { name: "Send answers" });
    expect(send).toBeDisabled(); // both are required
    await user.click(screen.getByRole("button", { name: "Tomorrow morning" }));
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText(/What should it be called/), "Gym");
    await user.click(send);
    expect(onSend).toHaveBeenCalledWith("When does it start? → Tomorrow morning\nWhat should it be called? → Gym");
  });

  it("offers one-click next steps and links on the newest reply only", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    const message: UiMessage = { ...reply, followUp: { lead: null, questions: [], suggestions: ["Show me an example"], links: [{ label: "Connect Google Calendar", href: "/calendar" }] } };
    const { rerender } = render(<AssistantMessage message={message} latest onSend={onSend} />);
    await user.click(screen.getByRole("button", { name: /Show me an example/ }));
    expect(onSend).toHaveBeenCalledWith("Show me an example");
    expect(screen.getByRole("link", { name: /Connect Google Calendar/ })).toHaveAttribute("href", "/calendar");
    rerender(<AssistantMessage message={message} latest={false} onSend={onSend} />);
    expect(screen.queryByRole("button", { name: /Show me an example/ })).not.toBeInTheDocument();
  });

  it("asks for confirmation with Confirm / Cancel and then shows the real outcome", async () => {
    vi.mocked(getExecution).mockResolvedValue(execution());
    vi.mocked(confirmExecution).mockResolvedValue(execution({ status: "COMPLETED", steps: [{ ...execution().steps[0], status: "SUCCEEDED", summary: "Cancelled “Quarterly planning”." }] }));
    const onExecutionChange = vi.fn();
    const user = userEvent.setup();
    const message: UiMessage = { ...reply, executionStatus: "awaiting_confirmation", execution: execution(), content: "Here is what I'm about to do…" };
    const { rerender } = render(<AssistantMessage message={message} latest onExecutionChange={onExecutionChange} />);
    expect(screen.getByText("Needs your confirmation")).toBeInTheDocument();
    expect(screen.getByText(/Cancel 'Quarterly planning'/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(confirmExecution).toHaveBeenCalledWith("x1", "a".repeat(64));
    const done = onExecutionChange.mock.calls.at(-1)![1] as Execution;
    rerender(<AssistantMessage message={{ ...message, execution: done }} latest onExecutionChange={onExecutionChange} />);
    expect(screen.getByText("Cancelled “Quarterly planning”.")).toBeInTheDocument();
    expect(screen.getAllByText("Done")).toHaveLength(2); // the badge follows the real outcome, the card confirms it
    expect(screen.queryByText(/This needs your confirmation/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
  });

  it("shows a typing indicator while waiting for the first token", () => {
    render(<AssistantMessage message={{ ...reply, content: "", status: "streaming" }} />);
    expect(screen.getByRole("status", { name: /thinking/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Copy/ })).not.toBeInTheDocument();
  });

  it("never renders model output as HTML", () => {
    render(<AssistantMessage message={{ ...reply, content: "<img src=x onerror=alert(1)>" }} />);
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });

  it("copies the full response", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<AssistantMessage message={reply} />);
    await user.click(screen.getByRole("button", { name: "Copy response" }));
    expect(writeText).toHaveBeenCalledWith(reply.content);
    expect(await screen.findByText("Copied")).toBeInTheDocument();
  });
});

describe("UserMessage failure + retry", () => {
  const failed: UiMessage = { id: "u1", role: "user", content: "hello", createdAt: "2026-01-01T10:00:00Z", status: "failed", error: "The AI provider failed. Please retry." };

  it("shows the error and a Retry button that calls onRetry with the message id", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    render(<UserMessage message={failed} onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The AI provider failed");
    await user.click(screen.getByRole("button", { name: /Retry/ }));
    expect(onRetry).toHaveBeenCalledWith("u1");
  });

  it("disables Retry while another request is in flight and omits it for healthy messages", () => {
    const { rerender } = render(<UserMessage message={failed} onRetry={vi.fn()} retryDisabled />);
    expect(screen.getByRole("button", { name: /Retry/ })).toBeDisabled();
    rerender(<UserMessage message={{ ...failed, status: "done", error: undefined }} onRetry={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  });
});
