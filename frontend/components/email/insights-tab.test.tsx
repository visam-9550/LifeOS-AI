import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InsightsTab } from "@/components/email/insights-tab";
import * as api from "@/services/email-drafts";

vi.mock("@/services/email-drafts", () => ({ getInsights: vi.fn(), getHistory: vi.fn() }));
const m = vi.mocked(api);

const insights = {
  account: "me@example.com", days: 30, scanned: 120, more_exist: true, unread: 14, with_attachments_estimate: 9,
  top_senders: [{ email: "news@example.com", name: "The News", messages: 30 }, { email: "bob@example.com", name: null, messages: 12 }],
  by_weekday: { Monday: 20, Tuesday: 10, Wednesday: 0, Thursday: 5, Friday: 8, Saturday: 1, Sunday: 0 },
  by_day: [{ date: "2026-11-01", count: 4 }, { date: "2026-11-02", count: 7 }],
  classified: 3, by_category: { newsletter: 2, work: 1 }, by_priority: { low: 2, high: 1 }, drafts: { GENERATED: 2 }, action_items: { open: 5 }, note: "Counted from a bounded scan.",
};
const history = {
  note: "Operations only: what was done and how it ended. Message content is never stored here.",
  items: [
    { id: "h1", action: "send_email", status: "failed", error_category: "provider_rate_limited", latency_ms: 812, created_at: "2026-11-02T10:00:00Z", draft_id: "d9" },
    { id: "h2", action: "search", status: "ok", latency_ms: 120, created_at: "2026-11-02T09:00:00Z" },
  ],
};

beforeEach(() => { vi.clearAllMocks(); m.getInsights.mockResolvedValue(insights); m.getHistory.mockResolvedValue(history); });

describe("InsightsTab", () => {
  it("shows the bounded-scan note, labels the attachment figure as an estimate and counts classified messages", async () => {
    render(<InsightsTab />);
    expect(await screen.findByText(/Counted from 120 messages/)).toHaveTextContent(/bounded scan/);
    expect(screen.getByText(/provider's estimate/)).toBeInTheDocument();
    expect(screen.getByText("14")).toBeInTheDocument();
    expect(screen.getByText(/Only the 3 messages already classified/)).toBeInTheDocument();
    expect(screen.getByText("The News")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Monday: 20 messages" })).toBeInTheDocument();
  });

  it("offers a table view of the weekday columns", async () => {
    const user = userEvent.setup();
    render(<InsightsTab />);
    await screen.findByText(/Counted from 120/);
    await user.click(screen.getAllByRole("button", { name: /view as table/i })[0]);
    const table = screen.getByRole("table", { name: "Messages by weekday" });
    expect(within(table).getByRole("rowheader", { name: "Monday" })).toBeInTheDocument();
  });

  it("requests the chosen range", async () => {
    render(<InsightsTab />);
    await screen.findByText(/Counted from 120/);
    await userEvent.selectOptions(screen.getByLabelText("Time range"), "7");
    expect(m.getInsights).toHaveBeenLastCalledWith(7, expect.anything());
  });

  it("shows an error with retry", async () => {
    m.getInsights.mockRejectedValueOnce(new Error("Provider is busy"));
    render(<InsightsTab />);
    expect(await screen.findByText("Provider is busy")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /try again/i }).length).toBeGreaterThan(0);
  });

  it("shows failed history rows with text and an error category, and filters by action", async () => {
    const user = userEvent.setup();
    render(<InsightsTab />);
    const failed = (await screen.findByText(/Failed: Provider rate limited/)).closest("tr") as HTMLElement;
    expect(within(failed).getByText("Send email")).toBeInTheDocument();
    expect(within(failed).getByText("812 ms")).toBeInTheDocument();
    expect(within(failed).getByText(/draft d9/)).toBeInTheDocument();
    expect(screen.getByText(/Message content is never stored here/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Filter by action"), "search");
    expect(screen.queryByText(/Failed: Provider rate limited/)).not.toBeInTheDocument();
    expect(screen.getByText("OK")).toBeInTheDocument();
  });

  it("shows an empty history", async () => {
    m.getHistory.mockResolvedValue({ items: [], note: "" });
    render(<InsightsTab />);
    expect(await screen.findByText("No operations recorded")).toBeInTheDocument();
  });
});
