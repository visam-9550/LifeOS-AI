import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DraftsTab } from "@/components/email/drafts-tab";
import * as api from "@/services/email-drafts";
import type { Draft } from "@/types/email-drafts";

let selected: string | null = null;
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(selected ? `tab=drafts&draft=${selected}` : "tab=drafts"),
}));
vi.mock("@/services/email-drafts", () => ({
  listDrafts: vi.fn(), getDraft: vi.fn(), createDraft: vi.fn(), generateDraft: vi.fn(), patchDraft: vi.fn(), deleteDraft: vi.fn(), rewriteDraft: vi.fn(),
  suggestSubjects: vi.fn(), saveToProvider: vi.fn(), getPreview: vi.fn(), requestSend: vi.fn(), confirmSend: vi.fn(), cancelSend: vi.fn(), reconcileDraft: vi.fn(),
  markUnsent: vi.fn(), uploadDraftAttachment: vi.fn(), removeDraftAttachment: vi.fn(), listMailAccounts: vi.fn(),
}));
const m = vi.mocked(api);

const draft = (over: Partial<Draft> = {}): Draft => ({
  id: "d1", status: "GENERATED", origin: "user_written", kind: "new", account: "me@example.com", account_id: "a1",
  to: [{ email: "bob@example.com" }], cc: [], bcc: [], subject: "Hello Bob", body: "Hi Bob,\nSee you Friday.", attachments: [], warnings: [], open_questions: [], issues: [],
  ready_to_send: true, editable: true, can_restore_previous: false, version: 1, content_hash: "h", provider_saved: false, provider_stale: false,
  created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z", ...over,
});

const execution = { id: "ex1", status: "AWAITING_CONFIRMATION", requires_confirmation: true, plan_hash: "hash1", confirmation_expires_at: new Date(Date.now() + 600_000).toISOString(), steps: [], created_at: "2026-11-01T10:00:00Z" };
const preview = (d: Draft) => ({
  draft: d, from_address: "me@example.com", ready_to_send: true, issues: [], note: "n",
  rendered: { from: "me@example.com", to: ["bob@example.com"], cc: [], bcc: [], subject: d.subject, body: d.body, attachments: [{ filename: "plan.pdf", size: 2048 }] },
});

beforeEach(() => {
  vi.clearAllMocks();
  selected = null;
  m.listDrafts.mockResolvedValue({ items: [], note: "Drafts are suggestions." });
  m.listMailAccounts.mockResolvedValue({ items: [] });
});

function open(d: Draft) {
  selected = d.id;
  m.getDraft.mockResolvedValue(d);
  m.listDrafts.mockResolvedValue({ items: [d], note: "" });
}

describe("DraftsTab list", () => {
  it("shows an empty state", async () => {
    render(<DraftsTab />);
    expect((await screen.findAllByText("No drafts yet")).length).toBeGreaterThan(0);
  });

  it("distinguishes AI-generated, provider-saved, pending, sent, failed and unknown drafts with text", async () => {
    m.listDrafts.mockResolvedValue({
      items: [
        draft({ id: "1", subject: "AI one", origin: "ai_generated", provider_saved: true }),
        draft({ id: "2", subject: "Pending one", status: "PENDING_REVIEW" }),
        draft({ id: "3", subject: "Sent one", status: "SENT" }),
        draft({ id: "4", subject: "Failed one", status: "FAILED", send_error: "Refused" }),
        draft({ id: "5", subject: "Unknown one", status: "UNKNOWN" }),
      ], note: "",
    });
    render(<DraftsTab />);
    const row = async (name: string) => within((await screen.findByText(name)).closest("button") as HTMLElement);
    const ai = await row("AI one");
    expect(ai.getByText("AI-generated")).toBeInTheDocument();
    expect(ai.getByText("Saved in your mailbox")).toBeInTheDocument();
    expect((await row("Pending one")).getByText("Written by you")).toBeInTheDocument();
    expect((await row("Pending one")).getByText("Waiting for confirmation")).toBeInTheDocument();
    expect((await row("Sent one")).getByText("Sent")).toBeInTheDocument();
    expect((await row("Failed one")).getByText("Failed")).toBeInTheDocument();
    expect((await row("Unknown one")).getByText("Unknown outcome")).toBeInTheDocument();
    expect((await row("Unknown one")).queryByText("Sent")).not.toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    m.listDrafts.mockRejectedValueOnce(new Error("Mail is down"));
    render(<DraftsTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Mail is down");
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect((await screen.findAllByText("No drafts yet")).length).toBeGreaterThan(0);
  });
});

describe("DraftsTab editor", () => {
  it("explains blocking issues and disables Review and send", async () => {
    open(draft({ ready_to_send: false, issues: [{ code: "placeholder", message: "The body still contains [date].", blocking: true }] }));
    render(<DraftsTab />);
    expect(await screen.findByText("The body still contains [date].")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /review and send/i })).toBeDisabled();
  });

  it("disables editing when the draft is not editable", async () => {
    open(draft({ editable: false, status: "SENT", sent_at: "2026-11-01T11:00:00Z", provider_message_id: "gm-123" }));
    render(<DraftsTab />);
    expect(await screen.findByLabelText("Subject")).toBeDisabled();
    expect(screen.getByLabelText("Message")).toBeDisabled();
    expect(screen.getByRole("button", { name: /save changes/i })).toBeDisabled();
    expect(screen.getByText("gm-123")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /delete/i })).toBeDisabled();
  });

  it("shows the exact content in the send dialog and confirms with the execution id and plan hash", async () => {
    const d = draft({ origin: "ai_generated" });
    open(d);
    m.requestSend.mockResolvedValue({ draft: d, execution, plan_hash: "hash1", summary: "Send one email to bob@example.com", note: "" });
    m.getPreview.mockResolvedValue(preview(d));
    m.confirmSend.mockResolvedValue({ draft: draft({ status: "SENT", sent_at: "2026-11-01T11:00:00Z", provider_message_id: "gm-999" }), execution, outcome: "sent", message: "Sent." });
    const user = userEvent.setup();
    render(<DraftsTab />);
    await user.click(await screen.findByRole("button", { name: /review and send/i }));
    const dialog = await screen.findByRole("dialog", { name: /review and send/i });
    expect(m.confirmSend).not.toHaveBeenCalled();
    expect(await within(dialog).findByText("Send one email to bob@example.com")).toBeInTheDocument();
    expect(within(dialog).getByTestId("rendered-body")).toHaveTextContent("See you Friday.");
    expect(within(dialog).getByText("bob@example.com")).toBeInTheDocument();
    expect(within(dialog).getByText(/plan\.pdf/)).toBeInTheDocument();
    expect(within(dialog).getByText(/expires in/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /confirm and send/i }));
    expect(m.confirmSend).toHaveBeenCalledWith("d1", "ex1", "hash1");
    expect(await screen.findByText("gm-999")).toBeInTheDocument();
  });

  it("on an unknown outcome offers reconcile and mark-not-sent and never claims it was sent", async () => {
    const d = draft();
    open(d);
    m.requestSend.mockResolvedValue({ draft: d, execution, plan_hash: "hash1", summary: "s", note: "" });
    m.getPreview.mockResolvedValue(preview(d));
    m.confirmSend.mockResolvedValue({ draft: draft({ status: "UNKNOWN" }), execution, outcome: "unknown", message: "The provider did not answer." });
    m.markUnsent.mockResolvedValue(draft({ status: "FAILED" }));
    const user = userEvent.setup();
    render(<DraftsTab />);
    await user.click(await screen.findByRole("button", { name: /review and send/i }));
    await user.click(await screen.findByRole("button", { name: /confirm and send/i }));
    const dialog = await screen.findByRole("dialog", { name: /send result/i });
    expect(within(dialog).getByText(/MAY have been sent/)).toBeInTheDocument();
    expect(within(dialog).getByText(/NOT retried/)).toBeInTheDocument();
    expect(within(dialog).queryByText(/^Sent$/)).not.toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /check my sent mail/i })).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /it was not sent/i }));
    expect(await screen.findByText(/duplicate/i)).toBeInTheDocument();
    expect(m.markUnsent).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /yes, it was not sent/i }));
    expect(m.markUnsent).toHaveBeenCalledWith("d1");
  });

  it("reconciles against the Sent mail", async () => {
    const d = draft();
    open(d);
    m.requestSend.mockResolvedValue({ draft: d, execution, plan_hash: "hash1", summary: "s", note: "" });
    m.getPreview.mockResolvedValue(preview(d));
    m.confirmSend.mockResolvedValue({ draft: draft({ status: "UNKNOWN" }), execution, outcome: "unknown", message: "No answer." });
    m.reconcileDraft.mockResolvedValue({ draft: draft({ status: "SENT", provider_message_id: "found-1" }), found: true, message: "Found it in your Sent mail.", details: {} });
    const user = userEvent.setup();
    render(<DraftsTab />);
    await user.click(await screen.findByRole("button", { name: /review and send/i }));
    await user.click(await screen.findByRole("button", { name: /confirm and send/i }));
    await user.click(await screen.findByRole("button", { name: /check my sent mail/i }));
    expect(m.reconcileDraft).toHaveBeenCalledWith("d1");
    expect(await screen.findByText("Found it in your Sent mail.")).toBeInTheDocument();
    expect(screen.getByText("found-1")).toBeInTheDocument();
  });

  it("shows the reason when the server did not send (not_sent)", async () => {
    const d = draft();
    open(d);
    m.requestSend.mockResolvedValue({ draft: d, execution, plan_hash: "hash1", summary: "s", note: "" });
    m.getPreview.mockResolvedValue(preview(d));
    m.confirmSend.mockResolvedValue({ draft: d, execution, outcome: "not_sent", message: "The draft changed after you reviewed it." });
    const user = userEvent.setup();
    render(<DraftsTab />);
    await user.click(await screen.findByRole("button", { name: /review and send/i }));
    await user.click(await screen.findByRole("button", { name: /confirm and send/i }));
    const dialog = await screen.findByRole("dialog", { name: /send result/i });
    expect(within(dialog).getByText("The draft changed after you reviewed it.")).toBeInTheDocument();
    expect(within(dialog).queryByText(/^Sent$/)).not.toBeInTheDocument();
  });
});
