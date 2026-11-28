import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { formatCount, MailActivityProvider } from "@/components/email/mail-activity";
import { EmailWorkspace } from "@/components/email/email-workspace";
import { MailNav } from "@/components/email/mail-nav";
import { getMailCounts, listActionItems, scanActionItems } from "@/services/email";
import type { ActionScan, MailCounts } from "@/types/email";

let search = "tab=actions";
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), useSearchParams: () => new URLSearchParams(search) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email", () => ({ getMailCounts: vi.fn(), scanActionItems: vi.fn(), listActionItems: vi.fn(), dismissActionItem: vi.fn(), actionItemToEvent: vi.fn() }));

const COUNTS: MailCounts = {
  account: "me@example.com", mailbox: { all_mail: 12840, inbox: 1532, inbox_unread: 23, starred: 4, sent: 310, drafts: 2 },
  action_items: 5, drafts: 3, important: 2, follow_ups: 7,
};
const scan = (over: Partial<ActionScan> = {}): ActionScan => ({ account: "me@example.com", conversations: 20, checked: 0, skipped: 0, failed: 0, new: 0, remaining: 0, running: false, note: "", ...over });

beforeEach(() => {
  vi.clearAllMocks();
  search = "tab=actions";
  vi.mocked(getMailCounts).mockResolvedValue(COUNTS);
  vi.mocked(listActionItems).mockResolvedValue({ items: [], thread_id: null, new: 0, dropped_unsupported: 0, note: "" });
});

describe("folder counts", () => {
  it("shows Gmail's totals beside the folders and the important count", async () => {
    vi.mocked(scanActionItems).mockResolvedValue(scan());
    render(<MailActivityProvider><MailNav active="inbox" onPick={vi.fn()} /></MailActivityProvider>);
    const nav = screen.getByRole("navigation", { name: "Mail folders" });
    expect(await within(nav).findByText("12.8k")).toBeInTheDocument(); // All mail
    expect(within(nav).getByRole("button", { name: /^Inbox/ })).toHaveTextContent("1,532");
    expect(within(nav).getByRole("button", { name: /^Unread/ })).toHaveTextContent("23");
    expect(within(nav).getByRole("button", { name: /^Sent/ })).toHaveTextContent("310");
    expect(within(nav).getByRole("button", { name: /^Important \(AI\)/ })).toHaveTextContent("2");
    expect(within(nav).getByRole("button", { name: /^Attachments/ })).not.toHaveTextContent(/\d/); // no total exists for this one
  });

  it("formats large numbers compactly", () => {
    expect(formatCount(7)).toBe("7");
    expect(formatCount(1532)).toBe((1532).toLocaleString());
    expect(formatCount(12840)).toBe("12.8k");
    expect(formatCount(250000)).toBe("250k");
    expect(formatCount(null)).toBe("");
  });
});

describe("tabs and the automatic action-item check", () => {
  it("shows counts on the tabs and checks emails automatically, a few conversations per round, until none remain", async () => {
    vi.mocked(scanActionItems).mockResolvedValueOnce(scan({ checked: 10, new: 2, remaining: 6 })).mockResolvedValueOnce(scan({ checked: 6, new: 1, remaining: 0 }));
    render(<EmailWorkspace />);
    const tabs = screen.getByRole("tablist", { name: "Email sections" });
    expect(await within(tabs).findByRole("tab", { name: /Action items 5 open action items/ })).toBeInTheDocument();
    expect(within(tabs).getByRole("tab", { name: /Drafts 3 drafts not sent yet/ })).toBeInTheDocument();
    expect(within(tabs).getByRole("tab", { name: /Follow-ups 7 conversations waiting/ })).toBeInTheDocument();
    expect(within(tabs).getByRole("tab", { name: /Mail 23 unread/ })).toBeInTheDocument();
    expect(await screen.findByText(/Last check: 16 conversations checked, 3 new action items found\./)).toBeInTheDocument();
    expect(scanActionItems).toHaveBeenCalledTimes(2);
    expect(vi.mocked(listActionItems).mock.calls.length).toBeGreaterThan(1); // the list reloaded when new items were found
  });

  it("stops quietly when another check is already running or the mailbox cannot be reached", async () => {
    vi.mocked(scanActionItems).mockResolvedValueOnce(scan({ running: true }));
    const first = render(<EmailWorkspace />);
    await vi.waitFor(() => expect(scanActionItems).toHaveBeenCalledTimes(1));
    first.unmount();
    vi.mocked(scanActionItems).mockRejectedValueOnce(new Error("not connected"));
    render(<EmailWorkspace />);
    await vi.waitFor(() => expect(scanActionItems).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Your recent emails are checked automatically.")).toBeInTheDocument();
  });
});
