import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MailTab } from "@/components/email/mail-tab";
import { extractActions, generateReplyDraft, getThread, listAccounts, searchMail, summarizeThread } from "@/services/email";
import { createDraft, deleteDraft, patchDraft, saveToProvider } from "@/services/email-drafts";
import type { Message, MessageSummary, SearchOut, ThreadSummary } from "@/types/email";

let search = "";
const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push }), useSearchParams: () => new URLSearchParams(search) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email-drafts", () => ({ createDraft: vi.fn(), patchDraft: vi.fn(), deleteDraft: vi.fn(), saveToProvider: vi.fn() }));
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
  vi.mocked(extractActions).mockResolvedValue({ items: [], thread_id: null, new: 0, dropped_unsupported: 0, already_checked: true, note: "" });
});

describe("MailTab", () => {
  it("loads another page with the page token instead of fetching everything", async () => {
    vi.mocked(searchMail).mockResolvedValueOnce(page(["m1", "m2"], "tok-2")).mockResolvedValueOnce(page(["m3"], null));
    const user = userEvent.setup();
    render(<MailTab />);
    expect(await screen.findByText(/snippet m1/)).toBeInTheDocument();
    expect(vi.mocked(searchMail).mock.calls[0][0]).not.toHaveProperty("page_token");
    await user.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText(/snippet m3/)).toBeInTheDocument();
    expect(vi.mocked(searchMail).mock.calls[1][0]).toMatchObject({ page_token: "tok-2" });
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing matches", async () => {
    vi.mocked(searchMail).mockResolvedValue(page([], null));
    render(<MailTab />);
    expect(await screen.findByText("No messages found")).toBeInTheDocument();
  });

  it("renders the thread as plain text with signals, never as HTML, and links only to http(s) addresses", async () => {
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({
      id: "t-m1", account: "me@example.com", truncated: false, note: "",
      messages: [msg("m1", "Line one\n<b>bold</b> see https://example.com/x?y=1 or javascript:alert(1)", { signals: [{ code: "reply_to_mismatch", label: "Reply address differs from sender" }],
        attachments: [{ id: "att1", message_id: "m1", filename: "notes.txt", content_type: "text/plain", size: 120, warning: null, readable: true }] })],
    });
    const user = userEvent.setup();
    render(<MailTab />);
    await user.click(await screen.findByRole("button", { name: /Quarterly report/ }));
    const body = await screen.findByText(/Line one/);
    expect(body.textContent).toContain("<b>bold</b>");
    expect(body.querySelector("b")).toBeNull();
    expect(body.closest("p")?.className).toContain("whitespace-pre-wrap");
    const link = screen.getByRole("link", { name: "example.com/x?y=1" });
    expect(link).toHaveAttribute("href", "https://example.com/x?y=1");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.queryByRole("link", { name: /javascript/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Warning: Reply address differs from sender/)).toBeInTheDocument();
    expect(screen.getByText("notes.txt")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Summarise$/ })).toBeInTheDocument();
  });

  it("shows HTML that slipped into a body as readable text, not as tags", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1",
      "<html><body><div>Dear customer,</div><p>Your <b>order</b> has shipped.</p><style>p{color:red}</style></body></html>")] });
    render(<MailTab />);
    expect(await screen.findByText(/Your order has shipped\./)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/<div>|<\/p>|color:red/);
  });

  it("folds the quoted history behind a button, like Gmail", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1",
      "Thanks, that works.\n\nOn Mon, Nov 24, 2026 at 9:00 AM Sam <sam@example.com> wrote:\n> Can we meet on Friday?")] });
    const user = userEvent.setup();
    render(<MailTab />);
    expect(await screen.findByText("Thanks, that works.")).toBeInTheDocument();
    expect(screen.queryByText(/Can we meet on Friday/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show quoted text" }));
    expect(screen.getByText(/Can we meet on Friday/)).toBeInTheDocument();
  });

  it("opens the latest message and shows older read ones as one line until clicked", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "me@example.com", truncated: false, note: "", messages: [
      msg("m1", "First message body text.", { unread: false }), msg("m2", "Second message body text.", { unread: false }), msg("m3", "Latest message body text.", { unread: false })] });
    const user = userEvent.setup();
    render(<MailTab />);
    expect(await screen.findByText("Latest message body text.")).toBeInTheDocument();
    const first = document.getElementById("mail-msg-m1")!;
    expect(within(first).getAllByText(/First message body text\./)).toHaveLength(1); // the one-line preview only
    expect(within(first).queryByRole("button", { name: /Hide message/ })).not.toBeInTheDocument();
    await user.click(within(first).getByRole("button", { name: /Show message from Bob/ }));
    expect(within(first).getByRole("button", { name: /Hide message from Bob/ })).toBeInTheDocument();
  });

  const STRUCTURE = { greeting: "Hi Bob,", body: ["Thanks for asking.", "I will send the report soon."], closing: "Let me know if you need anything else.", signature: "Best regards,\nVenkat" };
  const REPLY = {
    id: "d1", subject: "Re: Quarterly report", body: "Hi Bob,\n\nThanks for asking.\n\nI will send the report soon.\n\nLet me know if you need anything else.\n\nBest regards,\nVenkat",
    to: [{ email: "bob@example.com", name: "Bob" }], cc: [], bcc: [], open_questions: ["Which day should I promise?"], warnings: [], structure: STRUCTURE, reply_mode: "generate",
  };
  const openReply = async (user: ReturnType<typeof userEvent.setup>) => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "me@example.com", truncated: false, note: "", messages: [msg("m1", "Can you send the report?")] });
    render(<MailTab />);
    await user.click((await screen.findAllByRole("button", { name: /Reply with AI/ }))[0]);
  };

  it("writes a reply with AI without any instruction, shows it as a formatted email, lets you edit it, and sends nothing", async () => {
    vi.mocked(generateReplyDraft).mockResolvedValue(REPLY as never);
    vi.mocked(patchDraft).mockResolvedValue({ ...REPLY, structure: null } as never);
    const user = userEvent.setup();
    await openReply(user);
    await user.click(screen.getByRole("button", { name: "Friendly" }));
    await user.click(screen.getByRole("button", { name: "Short" }));
    await user.click(screen.getByRole("button", { name: "Write reply for me" }));
    expect(await screen.findByText("Thanks for asking.")).toBeInTheDocument(); // the preview shows the structured email
    expect(generateReplyDraft).toHaveBeenCalledWith(expect.objectContaining({ thread_id: "t-m1", tone: "friendly", length: "short", instruction: "", mode: "generate", reply_all: false }));
    expect(screen.getByText("Hi Bob,")).toBeInTheDocument();
    expect(screen.getByText("Let me know if you need anything else.")).toBeInTheDocument();
    expect(screen.getByText(/Best regards,/)).toBeInTheDocument();
    expect(screen.getByDisplayValue("Re: Quarterly report")).toBeInTheDocument();
    expect(screen.getByText("Which day should I promise?")).toBeInTheDocument();
    expect(screen.getByText(/Nothing has been sent/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Edit" }));
    await user.type(screen.getByLabelText("Reply text"), " Thanks!");
    await user.click(screen.getByRole("button", { name: "Save & review to send" }));
    expect(patchDraft).toHaveBeenCalledWith("d1", { body: expect.stringContaining("Thanks!"), subject: "Re: Quarterly report" });
    expect(push).toHaveBeenCalledWith("/email?tab=drafts&draft=d1");
    expect(createDraft).not.toHaveBeenCalled();
    expect(deleteDraft).not.toHaveBeenCalled();
  });

  it("improves the user's own reply: it needs text first and sends the user's content in improve mode", async () => {
    vi.mocked(generateReplyDraft).mockResolvedValue({ ...REPLY, reply_mode: "improve" } as never);
    const user = userEvent.setup();
    await openReply(user);
    await user.click(screen.getByRole("tab", { name: "Improve my reply" }));
    expect(screen.getByRole("button", { name: "Improve my reply" })).toBeDisabled();
    await user.type(screen.getByLabelText(/Write your reply/), "The project is almost completed. I will share it tomorrow.");
    await user.type(screen.getByLabelText("Extra instructions (optional)"), "make it suitable for a client");
    await user.click(screen.getByRole("button", { name: "Casual" }));
    await user.click(screen.getByRole("button", { name: "Improve my reply" }));
    expect(await screen.findByText("Thanks for asking.")).toBeInTheDocument();
    expect(generateReplyDraft).toHaveBeenCalledWith(expect.objectContaining({
      mode: "improve", user_content: "The project is almost completed. I will share it tomorrow.", instruction: "make it suitable for a client", tone: "casual", thread_id: "t-m1",
    }));
  });

  it("sends a custom tone, regenerates in another length and replaces the earlier unsent draft", async () => {
    vi.mocked(generateReplyDraft).mockResolvedValueOnce(REPLY as never).mockResolvedValueOnce({ ...REPLY, id: "d2" } as never);
    vi.mocked(deleteDraft).mockResolvedValue(undefined as never);
    const user = userEvent.setup();
    await openReply(user);
    await user.click(screen.getByRole("button", { name: "Custom…" }));
    await user.type(screen.getByLabelText("Describe the tone"), "warm but brief");
    await user.click(screen.getByRole("button", { name: "Write reply for me" }));
    await screen.findByText("Thanks for asking.");
    expect(generateReplyDraft).toHaveBeenLastCalledWith(expect.objectContaining({ custom_tone: "warm but brief" }));
    await user.click(screen.getByRole("button", { name: "Detailed" }));
    await user.click(screen.getByRole("button", { name: "Regenerate" }));
    await vi.waitFor(() => expect(generateReplyDraft).toHaveBeenCalledTimes(2));
    expect(generateReplyDraft).toHaveBeenLastCalledWith(expect.objectContaining({ length: "detailed" }));
    expect(deleteDraft).toHaveBeenCalledWith("d1");
  });

  it("saves the reply as a Gmail draft and copies it, without sending", async () => {
    vi.mocked(generateReplyDraft).mockResolvedValue(REPLY as never);
    vi.mocked(saveToProvider).mockResolvedValue({} as never);
    const user = userEvent.setup();
    await openReply(user);
    await user.click(screen.getByRole("button", { name: "Write reply for me" }));
    await screen.findByText("Thanks for asking.");
    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(await navigator.clipboard.readText()).toContain("Subject: Re: Quarterly report");
    await user.click(screen.getByRole("button", { name: "Save as Gmail draft" }));
    expect(saveToProvider).toHaveBeenCalledWith("d1");
    expect(patchDraft).not.toHaveBeenCalled(); // nothing was edited
    expect(await screen.findByRole("button", { name: "Saved to Gmail drafts" })).toBeInTheDocument();
  });

  it("folders on the left change what is searched", async () => {
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    const user = userEvent.setup();
    render(<MailTab />);
    await screen.findByText(/snippet m1/);
    await user.click(screen.getByRole("button", { name: "Starred" }));
    await vi.waitFor(() => expect(vi.mocked(searchMail).mock.calls.at(-1)?.[0]).toMatchObject({ starred: true, folder: "anywhere" }));
    await user.click(screen.getByRole("button", { name: "Sent" }));
    await vi.waitFor(() => expect(vi.mocked(searchMail).mock.calls.at(-1)?.[0]).toMatchObject({ folder: "sent" }));
    expect(screen.getByRole("button", { name: "Sent" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Compose" })).toHaveAttribute("href", "/email?tab=drafts");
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

  it("finds action items automatically when a conversation opens, and Check again asks once more", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1", "Please send the invoice.")] });
    const found = {
      thread_id: "t-m1", new: 1, dropped_unsupported: 0, note: "",
      items: [{ id: "ai1", text: "Send the invoice", kind: "request", direction: "mine", quote: "Please send the invoice.", thread_id: "t-m1", message_id: "m1", account: "a",
        deadline_text: null, deadline_date: null, suggested_date_text: null, responsible: null, status: "open", converted_to: null, created_at: "2026-03-01T10:00:00Z" }],
    };
    vi.mocked(extractActions).mockResolvedValue(found);
    const user = userEvent.setup();
    render(<MailTab />);
    expect(await screen.findByText("Send the invoice")).toBeInTheDocument(); // no button to press
    expect(extractActions).toHaveBeenCalledWith("t-m1", undefined, true);
    expect(screen.queryByRole("button", { name: /Find action items/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Nothing becomes a task or reminder unless you ask/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Check again/ }));
    expect(extractActions).toHaveBeenLastCalledWith("t-m1", undefined);
  });

  it("stays quiet when a conversation has no action items", async () => {
    search = "thread=t-m1";
    vi.mocked(searchMail).mockResolvedValue(page(["m1"], null));
    vi.mocked(getThread).mockResolvedValue({ id: "t-m1", account: "a", truncated: false, note: "", messages: [msg("m1", "Hello!")] });
    render(<MailTab />);
    expect(await screen.findByText("No action items in this conversation.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Action items found" })).not.toBeInTheDocument();
  });

  it("points to Reconnect when access has expired", async () => {
    const { ApiError } = await import("@/services/api-client");
    vi.mocked(searchMail).mockRejectedValue(new ApiError(409, "email_reauth_required", "Google access expired."));
    render(<MailTab />);
    expect(await screen.findByText("Google access expired.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Reconnect the account" })).toHaveAttribute("href", "/email");
  });
});
