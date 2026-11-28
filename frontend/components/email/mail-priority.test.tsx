import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MailPriority } from "@/components/email/mail-priority";
import { analyzePriority, forgetLearned, getPreferences, priorityResults, savePreferences, sendFeedback } from "@/services/email-priority";
import type { PreferencesOut, PriorityList, PriorityResult } from "@/types/email-priority";

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email-priority", () => ({ analyzePriority: vi.fn(), forgetLearned: vi.fn(), getPreferences: vi.fn(), priorityResults: vi.fn(), savePreferences: vi.fn(), sendFeedback: vi.fn() }));

const item = (id: string, over: Partial<PriorityResult> = {}): PriorityResult => ({
  email_id: id, thread_id: `t-${id}`, subject: `Subject ${id}`, sender_name: "Rahul Sharma", sender_email: "rahul@client.com", received_at: "2026-11-24T09:00:00Z", has_attachments: false,
  is_important: true, priority: "high", category: "work_related", sender_importance: "high", requires_action: true, action_type: "reply", deadline: null,
  summary: `Summary ${id}.`, importance_reason: `Reason ${id}.`, recommended_action: `Do ${id}.`, confidence: 0.9, mail_type: "personal", matches_preferences: true, signals: ["From a sender you listed"], suspicious: false,
  user_corrected: false, dismissed: false, analyzed_at: null, ...over,
});
const list = (items: PriorityResult[], over: Partial<PriorityList> = {}): PriorityList => ({
  account: "me@example.com", items, scanned: items.length, more_exist: false, configured: true, note: "Nothing in your mailbox was changed.",
  counts: { critical: items.filter((i) => i.priority === "critical").length, high: items.filter((i) => i.priority === "high").length, medium: items.filter((i) => i.priority === "medium").length,
            low: items.filter((i) => i.priority === "low").length, needs_reply: items.filter((i) => i.action_type === "reply" && i.requires_action).length,
            needs_action: items.filter((i) => i.requires_action).length, has_deadline: items.filter((i) => i.deadline).length, vip_senders: items.filter((i) => i.sender_importance === "vip").length },
  ...over,
});
const prefs = (over: Partial<PreferencesOut> = {}): PreferencesOut => ({
  account: "me@example.com", configured: true, version: 3, categories: ["work_related"], custom_categories: [], senders: [], keywords: ["invoice"], priority_notes: {}, action_types: [],
  exclusions: [], custom_exclusions: [], reply_name: null, reply_signature: null, learning_enabled: true, learned: [], updated_at: null, note: "",
  options: { categories: [{ key: "work_related", label: "Work-related emails" }, { key: "financial_banking", label: "Financial and banking notifications" }],
             actions: [{ key: "reply", label: "Emails requiring a reply" }], exclusions: [{ key: "promotional", label: "Promotional emails" }],
             default_priority_notes: { critical: "Needs immediate attention", high: "Important", medium: "Relevant", low: "Informational" } }, ...over,
});

const onOpen = vi.fn();
const ITEMS = [
  item("a", { priority: "critical", sender_importance: "vip", deadline: "by 5pm today", summary: "The CEO needs numbers." }),
  item("b", { priority: "high" }),
  item("c", { priority: "medium", requires_action: false, action_type: "none", is_important: false, category: "meetings_calendar" }),
  item("d", { priority: "low", requires_action: false, action_type: "none", is_important: false, category: "promotional", summary: "A sale." }),
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(priorityResults).mockResolvedValue(list(ITEMS));
  vi.mocked(getPreferences).mockResolvedValue(prefs());
});

describe("MailPriority dashboard", () => {
  it("groups by priority, counts, and shows who, why, the next step and the deadline for each email", async () => {
    render(<MailPriority accountId="" onOpen={onOpen} />);
    expect(await screen.findByText("Subject a")).toBeInTheDocument();
    const tiles = screen.getByRole("group", { name: "Priority levels" });
    expect(within(tiles).getByRole("button", { name: /Critical/ })).toHaveTextContent("1");
    expect(within(tiles).getByRole("button", { name: /High/ })).toHaveTextContent("1");
    const card = screen.getByRole("listitem", { name: /Critical priority: Subject a/ });
    expect(within(card).getByText("Critical priority")).toBeInTheDocument();
    expect(within(card).getByText("VIP sender")).toBeInTheDocument();
    expect(within(card).getByText(/Deadline: by 5pm today/)).toBeInTheDocument();
    expect(within(card).getByText("The CEO needs numbers.")).toBeInTheDocument();
    expect(within(card).getByText("Reason a.")).toBeInTheDocument();
    expect(within(card).getByText("Do a.")).toBeInTheDocument();
    expect(within(card).getByText("Needs a reply")).toBeInTheDocument();
    expect(within(card).getByText(/From a sender you listed/)).toBeInTheDocument();
    expect(within(card).getByText(/rahul@client\.com/)).toBeInTheDocument();
    expect(screen.queryByText("Subject d")).not.toBeInTheDocument(); // low priority is folded until asked for
    await userEvent.setup().click(screen.getByRole("button", { name: /Show/ }));
    expect(screen.getByText("Subject d")).toBeInTheDocument();
  });

  it("filters by what needs a reply, action, a deadline or a VIP sender", async () => {
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    await screen.findByText("Subject a");
    await user.click(screen.getByRole("button", { name: /Have a deadline \(1\)/ }));
    expect(screen.getByText("Subject a")).toBeInTheDocument();
    expect(screen.queryByText("Subject b")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Need a reply \(2\)/ }));
    expect(screen.getByText("Subject b")).toBeInTheDocument();
    expect(screen.queryByText("Subject c")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /From VIP senders \(1\)/ }));
    expect(screen.queryByText("Subject b")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^All/ }));
    expect(screen.getByText("Subject b")).toBeInTheDocument();
  });

  it("opens the original email", async () => {
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    const card = await screen.findByRole("listitem", { name: /Subject b/ });
    await user.click(within(card).getByRole("button", { name: "Open email" }));
    expect(onOpen).toHaveBeenCalledWith("t-b");
  });

  it("analyses recent mail on request and shows the fresh ratings", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list([]));
    vi.mocked(analyzePriority).mockResolvedValue(list([item("n1", { subject: "Fresh mail" })]));
    const user = userEvent.setup();
    render(<MailPriority accountId="acc1" onOpen={onOpen} />);
    expect(await screen.findByText("Nothing rated yet")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Analyse recent mail" })[0]);
    expect(await screen.findByText("Fresh mail")).toBeInTheDocument();
    expect(analyzePriority).toHaveBeenCalledWith({ days: 7, accountId: "acc1", refresh: false });
  });

  it("lets the user mark importance, change the priority and the category, and dismiss, each sent as feedback", async () => {
    vi.mocked(sendFeedback).mockImplementation(async (input) => {
      const base = ITEMS.find((i) => i.email_id === input.message_id)!;
      const result = input.action === "mark_not_important" ? { ...base, is_important: false, priority: "low" as const, user_corrected: true }
        : input.action === "change_priority" ? { ...base, priority: input.priority!, user_corrected: true }
        : input.action === "dismiss" ? { ...base, dismissed: true } : base;
      return { result, learned: [], note: "" };
    });
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    const card = await screen.findByRole("listitem", { name: /Subject b/ });
    await user.click(within(card).getByRole("button", { name: "Not important" }));
    expect(sendFeedback).toHaveBeenCalledWith({ action: "mark_not_important", message_id: "b", account_id: undefined });
    await vi.waitFor(() => expect(screen.queryByText("Subject b")).not.toBeInTheDocument()); // now Low priority: folded away
    await user.click(screen.getByRole("button", { name: /Show/ }));
    expect(await screen.findByText("You corrected this")).toBeInTheDocument();
    const cardA = () => screen.getByRole("listitem", { name: /Subject a/ }); // the card moves to another priority group, so look it up again each time
    await user.selectOptions(within(cardA()).getByLabelText(/Priority for Subject a/), "medium");
    expect(sendFeedback).toHaveBeenCalledWith(expect.objectContaining({ action: "change_priority", priority: "medium", message_id: "a" }));
    await user.selectOptions(within(cardA()).getByLabelText(/Category for Subject a/), "financial_banking");
    expect(sendFeedback).toHaveBeenCalledWith(expect.objectContaining({ action: "correct_category", category: "financial_banking", message_id: "a" }));
    await user.click(within(cardA()).getByRole("button", { name: "Dismiss" }));
    expect(sendFeedback).toHaveBeenCalledWith(expect.objectContaining({ action: "dismiss", message_id: "a" }));
    await vi.waitFor(() => expect(screen.queryByText("Subject a")).not.toBeInTheDocument());
  });

  it("tells a user without preferences to set them up, and saves what they choose and re-rates the mail", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list(ITEMS.map((i) => ({ ...i, matches_preferences: false })), { configured: false }));
    vi.mocked(getPreferences).mockResolvedValue(prefs({ configured: false, categories: [], keywords: [], version: 0 }));
    vi.mocked(savePreferences).mockResolvedValue(prefs({ version: 1 }));
    vi.mocked(analyzePriority).mockResolvedValue(list(ITEMS));
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    await user.click(await screen.findByRole("button", { name: "Set up my preferences" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Financial and banking notifications" }));
    await user.type(within(dialog).getByLabelText("Keywords and topics"), "Offer letter{Enter}");
    await user.click(within(dialog).getByRole("button", { name: "+ Invoice" }));
    await user.type(within(dialog).getByLabelText("Email address, domain or name"), "boss@corp.com");
    await user.click(within(dialog).getByLabelText("VIP"));
    await user.click(within(dialog).getByRole("button", { name: "Add sender" }));
    await user.click(within(dialog).getByRole("button", { name: "Save preferences" }));
    const saved = vi.mocked(savePreferences).mock.calls[0][0];
    expect(saved.categories).toEqual(["financial_banking"]);
    expect(saved.keywords).toEqual(["Offer letter", "Invoice"]);
    expect(saved.senders).toEqual([{ kind: "email", value: "boss@corp.com", role: "other", vip: true }]);
    await vi.waitFor(() => expect(analyzePriority).toHaveBeenCalledWith(expect.objectContaining({ refresh: true }))); // new settings: everything is re-rated
  });

  it("shows what was learned and lets the user stop using an item or forget it all", async () => {
    const learned = [{ kind: "sender" as const, key: "digest@news.example", direction: "up" as const, up: 2, down: 0, applied: true, note: "You marked 2 similar emails important." }];
    vi.mocked(getPreferences).mockResolvedValue(prefs({ learned }));
    vi.mocked(forgetLearned).mockResolvedValue(prefs({ learned: [] }));
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    await screen.findByText("Subject a");
    await user.click(screen.getByRole("button", { name: "Preferences" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Sender: digest@news.example/)).toBeInTheDocument();
    expect(within(dialog).getByText("You marked 2 similar emails important.")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Stop using" }));
    expect(forgetLearned).toHaveBeenCalledWith({ kind: "sender", key: "digest@news.example", accountId: undefined });
    expect(await within(dialog).findByText(/Nothing learned yet/)).toBeInTheDocument();
  });
});


describe("MailPriority: preferences decide what is important", () => {
  it("without preferences it suggests nothing as important and asks the user to set them", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list(ITEMS.map((i) => ({ ...i, matches_preferences: false })), { configured: false }));
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    expect(await screen.findByText("Set your preferences to see your important emails")).toBeInTheDocument();
    expect(screen.queryByText("Subject a")).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Priority levels" })).not.toBeInTheDocument();
    // the general AI view is available, but it says plainly that it is not based on the user's preferences
    await user.click(screen.getByRole("button", { name: "Show general AI suggestions instead" }));
    expect(await screen.findByText("Subject a")).toBeInTheDocument();
    expect(screen.getByText(/not based on your preferences/)).toBeInTheDocument();
  });

  it("with preferences it lists only the mail that matches them and folds the rest away", async () => {
    const mixed = [
      item("m1", { priority: "high", matches_preferences: true }),
      item("m2", { priority: "high", matches_preferences: true, requires_action: false, action_type: "none", subject: "Subject m2" }),
      item("x1", { priority: "low", matches_preferences: false, is_important: false, requires_action: false, action_type: "none", signals: ["Does not match your preferences"] }),
      item("x2", { priority: "low", matches_preferences: false, is_important: false, requires_action: false, action_type: "none" }),
    ];
    vi.mocked(priorityResults).mockResolvedValue(list(mixed));
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    expect(await screen.findByText("Subject m1")).toBeInTheDocument();
    expect(screen.getByText("Subject m2")).toBeInTheDocument();
    expect(screen.queryByText("Subject x1")).not.toBeInTheDocument();
    const tiles = screen.getByRole("group", { name: "Priority levels" });
    expect(within(tiles).getByRole("button", { name: /High/ })).toHaveTextContent("2");
    expect(within(tiles).getByRole("button", { name: /Low/ })).toHaveTextContent("0"); // the unmatched mail is not counted
    expect(screen.getByRole("button", { name: /All \(2\)/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /does not match your preferences \(2\)/ }));
    expect(screen.getByText("Subject x1")).toBeInTheDocument();
    expect(screen.getByText("Subject x2")).toBeInTheDocument();
  });

  it("says so when nothing recent matches, instead of listing unrelated mail", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list([item("x1", { priority: "low", matches_preferences: false, is_important: false })]));
    render(<MailPriority accountId="" onOpen={onOpen} />);
    expect(await screen.findByText("No recent mail matches your preferences")).toBeInTheDocument();
    expect(screen.queryByText("Subject x1")).not.toBeInTheDocument();
  });
});


describe("MailPriority: honest about old ratings and kinds of mail", () => {
  it("does not mix in ratings made with earlier preferences and offers to re-analyse", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list([item("a")], { stale: 7 }));
    vi.mocked(analyzePriority).mockResolvedValue(list([item("a"), item("b")]));
    const user = userEvent.setup();
    render(<MailPriority accountId="" onOpen={onOpen} />);
    expect(await screen.findByText(/7 emails were rated with your earlier preferences/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Analyse now" }));
    expect(analyzePriority).toHaveBeenCalledWith(expect.objectContaining({ refresh: false }));
    expect(await screen.findByText("Subject b")).toBeInTheDocument();
  });

  it("labels marketing, newsletters and social mail so they are not mistaken for personal email", async () => {
    vi.mocked(priorityResults).mockResolvedValue(list([item("j", { mail_type: "newsletter", subject: "Oracle is hiring!", priority: "medium" }), item("p", { mail_type: "personal" })]));
    render(<MailPriority accountId="" onOpen={onOpen} />);
    const job = await screen.findByRole("listitem", { name: /Oracle is hiring/ });
    expect(within(job).getByText("Newsletter")).toBeInTheDocument();
    const personal = screen.getByRole("listitem", { name: /Subject p/ });
    expect(within(personal).queryByText(/Newsletter|Marketing|Social/)).not.toBeInTheDocument();
  });
});
