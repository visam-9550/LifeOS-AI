import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActionItemsTab } from "@/components/email/action-items-tab";
import { ApiError } from "@/services/api-client";
import { actionItemToEvent, actionItemToReminder, actionItemToTask, dismissActionItem, listActionItems } from "@/services/email";
import type { ActionItem } from "@/types/email";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email", () => ({
  listActionItems: vi.fn(), dismissActionItem: vi.fn(), actionItemToTask: vi.fn(), actionItemToReminder: vi.fn(), actionItemToEvent: vi.fn(),
}));

const item = (over: Partial<ActionItem> = {}): ActionItem => ({
  id: "i1", text: "Send the invoice", kind: "request", direction: "mine", quote: "Please send the invoice by Friday.", thread_id: "t1", message_id: "m1", account: "a",
  deadline_text: "by Friday", deadline_date: null, suggested_date_text: null, responsible: null, status: "open", converted_to: null, created_at: "2026-03-01T10:00:00Z", ...over,
});
const list = (items: ActionItem[]) => ({ items, thread_id: null, new: 0, dropped_unsupported: 0, note: "Nothing becomes a task, reminder or event unless you ask for it." });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listActionItems).mockResolvedValue(list([item()]));
});

describe("ActionItemsTab", () => {
  it("keeps commitments, requests and suggestions visually distinct and shows only given fields", async () => {
    vi.mocked(listActionItems).mockResolvedValue(list([
      item({ id: "a", kind: "commitment", text: "Ship it", direction: "theirs", responsible: "Dana" }),
      item({ id: "b", kind: "request", text: "Review it" }),
      item({ id: "c", kind: "suggestion", text: "Try X", suggested_date_text: "next week", deadline_text: null }),
    ]));
    render(<ActionItemsTab />);
    expect(await screen.findByText("Commitment")).toBeInTheDocument();
    expect(screen.getByText("Request")).toBeInTheDocument();
    expect(screen.getByText("Suggestion")).toBeInTheDocument();
    expect(screen.getByText("Who: Them")).toBeInTheDocument();
    expect(screen.getAllByText(/Responsible:/)).toHaveLength(1);
    expect(screen.getByText("Dana")).toBeInTheDocument();
    expect(screen.getByText(/Suggested time:/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Open the conversation" })[0]).toHaveAttribute("href", "/email?tab=mail&thread=t1");
  });

  it("shows the deadline text with a note when no exact date exists", async () => {
    render(<ActionItemsTab />);
    expect(await screen.findByText(/by Friday \(no exact date\)/)).toBeInTheDocument();
    expect(screen.getByText(/nothing becomes a task or a reminder unless you click it/i)).toBeInTheDocument();
  });

  it("shows the server message for the calendar event button", async () => {
    vi.mocked(actionItemToEvent).mockRejectedValue(new ApiError(409, "calendar_not_connected", "No calendar is connected, so no event was created."));
    const user = userEvent.setup();
    render(<ActionItemsTab />);
    await user.click(await screen.findByRole("button", { name: /Calendar event/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No calendar is connected, so no event was created.");
  });

  it("converts to a task with an optional due date and priority", async () => {
    vi.mocked(actionItemToTask).mockResolvedValue({ item: item({ status: "converted" }), created: {}, note: "" });
    const user = userEvent.setup();
    render(<ActionItemsTab />);
    await user.click(await screen.findByRole("button", { name: /Make a task/ }));
    expect(actionItemToTask).not.toHaveBeenCalled();
    await user.selectOptions(screen.getByLabelText("Priority"), "high");
    await user.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(actionItemToTask).toHaveBeenCalledWith("i1", { priority: "high" }));
    await waitFor(() => expect(listActionItems).toHaveBeenCalledTimes(2));
  });

  it("requires a date-time for a reminder", async () => {
    vi.mocked(actionItemToReminder).mockResolvedValue({ item: item({ status: "converted" }), created: {}, note: "" });
    const user = userEvent.setup();
    render(<ActionItemsTab />);
    await user.click(await screen.findByRole("button", { name: /Set a reminder/ }));
    expect(screen.getByRole("button", { name: "Create reminder" })).toBeDisabled();
    await user.type(screen.getByLabelText("Remind me at"), "2026-04-01T09:30");
    await user.click(screen.getByRole("button", { name: "Create reminder" }));
    await waitFor(() => expect(actionItemToReminder).toHaveBeenCalledTimes(1));
    expect(vi.mocked(actionItemToReminder).mock.calls[0][0]).toBe("i1");
  });

  it("dismisses an item, and shows what converted items became", async () => {
    vi.mocked(dismissActionItem).mockResolvedValue(item({ status: "dismissed" }));
    const user = userEvent.setup();
    render(<ActionItemsTab />);
    await user.click(await screen.findByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(dismissActionItem).toHaveBeenCalledWith("i1"));

    vi.mocked(listActionItems).mockResolvedValue(list([item({ status: "converted", converted_to: { kind: "reminder", id: "r1" } })]));
    await user.click(screen.getByRole("button", { name: "Converted" }));
    expect(await screen.findByText("Became a reminder in your Planner.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Make a task/ })).not.toBeInTheDocument();
  });

  it("shows an empty state and an error with retry", async () => {
    vi.mocked(listActionItems).mockResolvedValueOnce(list([]));
    const { unmount } = render(<ActionItemsTab />);
    expect(await screen.findByText("No open action items")).toBeInTheDocument();
    unmount();
    vi.mocked(listActionItems).mockRejectedValueOnce(new Error("Server down"));
    render(<ActionItemsTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Server down");
    expect(screen.getByRole("button", { name: /Try again/ })).toBeInTheDocument();
  });
});
