import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MailTab } from "@/components/email/mail-tab";
import { extractActions, getThread, listAccounts, searchMail, summarizeThread } from "@/services/email";
import type { Message, MessageSummary, SearchOut, ThreadSummary } from "@/types/email";

let search = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), useSearchParams: () => new URLSearchParams(search) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email", () => ({
  listAccounts: vi.fn(), searchMail: vi.fn(), getThread: vi.fn(), summarizeThread: vi.fn(), extractActions: vi.fn(), classifyMessages: vi.fn(),
  importantMail: vi.fn(), listAttachments: vi.fn(), readAttachmentText: vi.fn(), summarizeAttachment: vi.fn(), generateReplyDraft: vi.fn(),
}));

const summary = (id: string, subject = "Quarterly report"): MessageSummary => ({
  id, thread_id: `t-${id}`, subject, sender: { email: "bob@example.com", name: "Bob" }, to: [], date: "2026-03-01T09:00:00Z", snippet: "snippet " + id,
  unread: true, starred: false, has_attachments: false, labels: [],
});
const page = (ids: string[], next: string | null): SearchOut => ({ account: "me@example.com", items: ids.map((i) => summary(i)), next_page_token: next, estimated_total: 40, query: {}, note: "" });
const msg = (id: string, body: string, extra: Partial<Message> = {}): Message => ({
  ...summary(id), cc: [], body_text: body, body_truncated: false, attachments: [], signals: [], untrusted_content: true, note: "", ...extra,
});
const aiSummary: ThreadSummary = {
  thread_id: "t-m1", account: "me@example.com", topic: "Report timing", summary: "Bob will send the report.", participants: [{ email: "bob@example.com", name: "Bob", messages_sent: 1, is_you: false }],
  message_count: 2, first_date: null, last_date: null, important_messages: [], decisions: [], questions: [],
  commitments: [{ text: "Send the report", quote: "I will send the report by Friday", message_id: "m2", who: "Bob", deadline_text: "Friday" }],
  deadlines: [], pending_responses: [], next_actions: ["Confirm the budget"], relevant_dates: [], source: {}, dropped_unsupported: 2, truncated: false, cached: true,
  generated_at: "2026-03-01T10:00:00Z", origin: "generated", note: "Summarised from the actual messages.",
};

beforeEach(() => {
  search = "";
  vi.clearAllMocks();
  vi.mocked(listAccounts).mockResolvedValue({ items: [], configured: true, providers: [], max_accounts: 3 });
});

describe("MailTab", () => {
  it("loads another page with the page token instead of fetching everything", async () => {
    vi.mocked(searchMail).mockResolvedValueOnce(page(["m1", "m2"], "tok-2")).mockResolvedValueOnce(page(["m3"], null));
    const user = userEvent.setup();
    render(<MailTab />);
    expect(await screen.findByText("snippet m1")).toBeInTheDocument();
    expect(vi.mocked(searchMail).mock.calls[0][0]).not.toHaveProperty("page_token");
    await user.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("snippet m3")).toBeInTheDocument();
    expect(vi.mocked(searchMail).mock.calls[1][0]).toMatchObject({ page_token: "tok-2" });
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing matches", async () => {
    vi.mocked(searchMail).mockResolvedValue(page([], null));
    render(<MailTab />);
    expect(await screen.findByText("No messages found")).toBeInTheDocument();
  });

  it("renders the thread as plain text with signals, and never as HTML", async () => {
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({
      id: "t-m1", account: "me@example.com", truncated: false, note: "",
      messages: [msg("m1", "Line one\n<b>bold</b> http://evil.example/x", { signals: [{ code: "reply_to_mismatch", label: "Reply address differs from sender" }],
        attachments: [{ id: "att1", message_id: "m1", filename: "notes.txt", content_type: "text/plain", size: 120, warning: null, readable: true }] })],
    });
    const user = userEvent.setup();
    render(<MailTab />);
    await user.click(await screen.findByRole("button", { name: /Quarterly report/ }));
    const body = await screen.findByText(/Line one/);
    expect(body.textContent).toContain("<b>bold</b>");
    expect(body.querySelector("b")).toBeNull();
    expect(body.className).toContain("whitespace-pre-wrap");
    expect(screen.queryByRole("link", { name: /evil\.example/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Warning: Reply address differs from sender/)).toBeInTheDocument();
    expect(screen.getByText("notes.txt")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Summarise$/ })).toBeInTheDocument();
  });

  it("summary quotes link to their source message; unsupported points are disclosed", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1", "Can you send it?"), msg("m2", "I will send the report by Friday.")] });
    vi.mocked(summarizeThread).mockResolvedValue(aiSummary);
    const scroll = vi.spyOn(Element.prototype, "scrollIntoView");
    const user = userEvent.setup();
    render(<MailTab />);
    await user.click(await screen.findByRole("button", { name: "Summarise this conversation" }));
    expect(await screen.findByText("Report timing")).toBeInTheDocument();
    expect(screen.getByText("Saved summary")).toBeInTheDocument();
    expect(screen.getByText(/2 points were left out/)).toBeInTheDocument();
    expect(screen.getByText(/I will send the report by Friday/, { selector: "blockquote span" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show in message" }));
    expect(scroll).toHaveBeenCalled();
    const card = document.getElementById("mail-msg-m2")!;
    expect(card).toHaveAttribute("aria-current", "true");
    expect(within(card).getByText(/I will send the report by Friday\./)).toBeInTheDocument();
  });

  it("extracts action items and says nothing is created automatically", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1", "Please send the invoice.")] });
    vi.mocked(extractActions).mockResolvedValue({
      thread_id: "t-m1", new: 1, dropped_unsupported: 0, note: "Nothing becomes a task, reminder or event unless you ask for it.",
      items: [{ id: "ai1", text: "Send the invoice", kind: "request", direction: "mine", quote: "Please send the invoice.", thread_id: "t-m1", message_id: "m1", account: "a",
        deadline_text: null, deadline_date: null, suggested_date_text: null, responsible: null, status: "open", converted_to: null, created_at: "2026-03-01T10:00:00Z" }],
    });
    const user = userEvent.setup();
    render(<MailTab />);
    await user.click(await screen.findByRole("button", { name: /Find action items/ }));
    expect(await screen.findByText("Send the invoice")).toBeInTheDocument();
    expect(extractActions).toHaveBeenCalledWith("t-m1", undefined);
    expect(screen.getByText(/Nothing becomes a task, reminder or event/)).toBeInTheDocument();
  });

  it("points to Reconnect when access has expired", async () => {
    const { ApiError } = await import("@/services/api-client");
    vi.mocked(searchMail).mockRejectedValue(new ApiError(409, "email_reauth_required", "Google access expired."));
    render(<MailTab />);
    expect(await screen.findByText("Google access expired.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Reconnect the account" })).toHaveAttribute("href", "/email");
  });
});
