import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AccountsTab } from "@/components/email/accounts-tab";
import { disconnectAccount, listAccounts } from "@/services/email";
import type { Account, AccountList } from "@/types/email";

let search = "";
const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }), useSearchParams: () => new URLSearchParams(search) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/email", () => ({ listAccounts: vi.fn(), authorizeGmail: vi.fn(), disconnectAccount: vi.fn() }));

const account = (over: Partial<Account> = {}): Account => ({
  id: "a1", provider: "gmail", email: "me@example.com", name: null, status: "active", access: "read", capabilities: [], needs_reauth: false,
  connected_at: "2026-01-01T10:00:00Z", last_used_at: null, last_error: null, ...over,
});
const list = (over: Partial<AccountList> = {}): AccountList => ({ items: [account()], configured: true, providers: ["gmail"], max_accounts: 3, ...over });

beforeEach(() => {
  search = "";
  replace.mockClear();
  vi.mocked(listAccounts).mockClear();
  vi.mocked(disconnectAccount).mockClear();
  vi.mocked(listAccounts).mockResolvedValue(list());
});

describe("AccountsTab", () => {
  it("shows a setup note and disables Connect when the server has no Google client", async () => {
    vi.mocked(listAccounts).mockResolvedValue(list({ items: [], configured: false }));
    render(<AccountsTab />);
    expect(await screen.findByText(/no Google client is configured/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Connect Gmail/ })).toBeDisabled();
    expect(screen.getByText("No account connected")).toBeInTheDocument();
  });

  it("lists the account with status and access, and offers Reconnect for needs_reauth", async () => {
    vi.mocked(listAccounts).mockResolvedValue(list({ items: [account(), account({ id: "a2", email: "old@example.com", status: "needs_reauth", needs_reauth: true, access: "read_write" })] }));
    render(<AccountsTab />);
    expect(await screen.findByText("me@example.com")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("Needs reconnecting")).toBeInTheDocument();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.getByText("Can draft and send")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Reconnect" })).toHaveLength(1);
    expect(screen.getByText(/2 of 3 accounts/)).toBeInTheDocument();
  });

  it("handles ?connected=1 by reloading and clearing the parameter", async () => {
    search = "connected=1";
    render(<AccountsTab />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/email", { scroll: false }));
    await waitFor(() => expect(listAccounts).toHaveBeenCalledTimes(2));
  });

  it("shows a friendly message for ?error codes, generic for unknown ones", async () => {
    search = "error=access_denied";
    const { unmount } = render(<AccountsTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/not granted/);
    expect(replace).toHaveBeenCalledWith("/email", { scroll: false });
    unmount();
    search = "error=weird";
    render(<AccountsTab />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/did not work/);
  });

  it("asks for confirmation before disconnecting", async () => {
    vi.mocked(disconnectAccount).mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<AccountsTab />);
    await user.click(await screen.findByRole("button", { name: "Disconnect me@example.com" }));
    expect(disconnectAccount).not.toHaveBeenCalled();
    expect(await screen.findByText(/revoke its access at Google and delete the stored sign-in/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(disconnectAccount).toHaveBeenCalledWith("a1"));
  });
});
