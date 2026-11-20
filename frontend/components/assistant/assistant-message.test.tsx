import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AssistantMessage } from "@/components/assistant/assistant-message";
import { UserMessage } from "@/components/assistant/user-message";
import type { UiMessage } from "@/types";

const reply: UiMessage = {
  id: "m2",
  role: "assistant",
  content: "I can help you organise a two-hour Python session.\nWhat time works?",
  createdAt: "2026-01-01T10:00:00Z",
  status: "done",
  analysis: {
    primary_intent: "LEARNING",
    intents: ["LEARNING", "PLANNER"],
    target_agents: ["learning_agent", "planner_agent"],
    intent_reason: "The user wants to study Python and allocate two hours for learning.",
    confidence: 0.95,
    execution_status: "handoff_prepared",
    extracted_entities: [{ name: "duration", value: "two hours" }],
  },
};

describe("AssistantMessage", () => {
  it("renders the response text and keeps the analysis collapsed by default", () => {
    render(<AssistantMessage message={reply} />);
    expect(screen.getByText(/two-hour Python session/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /AI Analysis/ })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Selected agents")).not.toBeInTheDocument();
  });

  it("expands to show intents, agents, status and the 'Why this intent?' explanation", async () => {
    const user = userEvent.setup();
    render(<AssistantMessage message={reply} />);
    await user.click(screen.getByRole("button", { name: /AI Analysis/ }));
    expect(screen.getByText("Primary intent")).toBeInTheDocument();
    const intents = screen.getByRole("list", { name: "Detected intents" });
    expect(intents).toHaveTextContent("LEARNING");
    expect(intents).toHaveTextContent("PLANNER");
    const agents = screen.getByRole("list", { name: "Selected agents" });
    expect(agents).toHaveTextContent("Learning Agent");
    expect(agents).toHaveTextContent("Planner Agent");
    expect(screen.getByText("Agent handoff prepared")).toBeInTheDocument();
    expect(screen.getByText("two hours")).toBeInTheDocument();

    expect(screen.queryByText(/allocate two hours for learning/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Why this intent\?/ }));
    expect(screen.getByText(/allocate two hours for learning/)).toBeInTheDocument();
  });

  it("opens expanded when the user preference says so", () => {
    render(<AssistantMessage message={reply} defaultExpanded />);
    expect(screen.getByText(/allocate two hours for learning/)).toBeInTheDocument();
  });

  it("hides confidence by default and labels it as a model estimate when enabled", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<AssistantMessage message={reply} defaultExpanded />);
    expect(screen.queryByText("95%")).not.toBeInTheDocument();
    expect(screen.queryByText("Model estimate")).not.toBeInTheDocument();
    rerender(<AssistantMessage message={reply} defaultExpanded showConfidence />);
    expect(screen.getByText("Model estimate")).toBeInTheDocument();
    expect(screen.getByText("95%")).toBeInTheDocument();
    expect(screen.getByLabelText(/not a calibrated probability/i)).toBeInTheDocument();
    void user;
  });

  it("shows a typing indicator while waiting for the first token and no analysis yet", () => {
    render(<AssistantMessage message={{ ...reply, content: "", status: "streaming", analysis: undefined }} />);
    expect(screen.getByRole("status", { name: /thinking/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Copy/ })).not.toBeInTheDocument();
  });

  it("never renders model output as HTML", () => {
    render(<AssistantMessage message={{ ...reply, content: "<img src=x onerror=alert(1)>", analysis: undefined }} />);
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });

  it("copies the response", async () => {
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
