import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FollowUpsTab } from "@/components/email/follow-ups-tab";
import * as api from "@/services/email-drafts";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), useSearchParams: () => new URLSearchParams() }));
vi.mock("@/services/email-drafts", () => ({ getFollowUps: vi.fn(), remindFollowUp: vi.fn(), generateDraft: vi.fn() }));
const m = vi.mocked(api);

const item = (over: object) => ({ thread_id: "t1", subject: "Invoice", other_party: "Alice", direction: "you_owe", last_message_id: "m1", last_message_date: "2026-11-01T09:00:00Z", days_waiting: 9, snippet: "Can you send it?", has_reminder: false, ...over });
const data = {
  account: "me@example.com", days: 7, scanned_threads: 15, more_exist: true, note: "Worked out from a bounded scan.",
  awaiting_your_reply: [item({})],
  awaiting_their_reply: [item({ thread_id: "t2", subject: "Contract", direction: "they_owe", other_party: "Bob", has_reminder: true })],
  your_open_commitments: [{ id: "c1", text: "Send the report", thread_id: "t3", deadline_text: "by Friday", deadline_date: "2026-11-05", overdue: true }, { id: "c2", text: "Call Dana", thread_id: "t4", overdue: false }],
};

beforeEach(() => { vi.clearAllMocks(); m.getFollowUps.mockResolvedValue(data); });

describe("FollowUpsTab", () => {
  it("shows both lists, commitments, overdue marking and the bounded scan note", async () => {
    render(<FollowUpsTab />);
    expect(await screen.findByText("Invoice")).toBeInTheDocument();
    expect(screen.getByText("Contract")).toBeInTheDocument();
    expect(screen.getAllByText("9 days waiting")).toHaveLength(2);
    expect(screen.getByText("Reminder set")).toBeInTheDocument();
    expect(screen.getByText(/Checked 15 recent conversations/)).toHaveTextContent(/more conversations exist/);
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getAllByText("Overdue")).toHaveLength(1);
    expect(screen.getByText("Send the report")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /open conversation/i })[0]).toHaveAttribute("href", "/email?tab=mail&thread=t1");
  });

  it("requests the chosen number of days", async () => {
    render(<FollowUpsTab />);
    await screen.findByText("Invoice");
    await userEvent.selectOptions(screen.getByLabelText("Show conversations waiting"), "30");
    expect(m.getFollowUps).toHaveBeenLastCalledWith(30, expect.anything());
  });

  it("shows empty lists and an error with retry", async () => {
    m.getFollowUps.mockRejectedValueOnce(new Error("Provider unavailable"));
    render(<FollowUpsTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Provider unavailable");
    m.getFollowUps.mockResolvedValueOnce({ ...data, awaiting_your_reply: [], awaiting_their_reply: [], your_open_commitments: [], more_exist: false });
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("No open commitments")).toBeInTheDocument();
    expect(screen.getByText(/Nobody is waiting for a reply from you/)).toBeInTheDocument();
  });

  it("says clearly when a reminder already existed", async () => {
    m.remindFollowUp.mockResolvedValue({ item_id: "i1", reminder_id: "r1", already_existed: true, note: "Only one reminder per conversation." });
    const user = userEvent.setup();
    render(<FollowUpsTab />);
    const row = (await screen.findByText("Invoice")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: /remind me/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /set reminder/i }));
    expect(m.remindFollowUp).toHaveBeenCalledWith(expect.objectContaining({ thread_id: "t1" }));
    expect(await within(dialog).findByText(/already exists for this conversation/)).toBeInTheDocument();
  });

  it("drafts a follow-up and requires an instruction", async () => {
    m.generateDraft.mockResolvedValue({ id: "new1" } as never);
    const user = userEvent.setup();
    render(<FollowUpsTab />);
    const row = (await screen.findByText("Contract")).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: /draft a follow-up/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /write draft/i }));
    expect(m.generateDraft).not.toHaveBeenCalled();
    await user.type(within(dialog).getByLabelText("What should it say?"), "Ask for an update");
    await user.click(within(dialog).getByRole("button", { name: /write draft/i }));
    expect(m.generateDraft).toHaveBeenCalledWith(expect.objectContaining({ kind: "followup", thread_id: "t2", instruction: "Ask for an update" }));
  });
});
