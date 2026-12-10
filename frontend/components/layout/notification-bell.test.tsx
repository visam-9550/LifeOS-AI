import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationBell } from "@/components/layout/notification-bell";
import { listNotifications, markAllNotificationsRead, markNotificationRead } from "@/services/notifications";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }) }));
vi.mock("@/services/notifications", () => ({ listNotifications: vi.fn(), markNotificationRead: vi.fn(), markAllNotificationsRead: vi.fn() }));

const n = (id: string, read = false) => ({ id, kind: "reminder", title: `Reminder: item ${id}`, body: null, link: "/calendar?view=agenda", created_at: new Date().toISOString(), read });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(markNotificationRead).mockResolvedValue();
  vi.mocked(markAllNotificationsRead).mockResolvedValue({ marked: 1 });
});

describe("NotificationBell", () => {
  it("shows the unread count, opens a notification and marks it read", async () => {
    vi.mocked(listNotifications).mockResolvedValue({ items: [n("1"), n("2", true)], unread: 1 });
    const user = userEvent.setup();
    render(<NotificationBell />);
    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    await user.click(bell);
    await user.click(await screen.findByRole("button", { name: /Reminder: item 1/ }));
    expect(markNotificationRead).toHaveBeenCalledWith("1");
    expect(push).toHaveBeenCalledWith("/calendar?view=agenda");
  });

  it("marks everything read", async () => {
    vi.mocked(listNotifications).mockResolvedValue({ items: [n("1")], unread: 1 });
    const user = userEvent.setup();
    render(<NotificationBell />);
    await user.click(await screen.findByRole("button", { name: /1 unread/ }));
    await user.click(screen.getByRole("button", { name: /Mark all read/ }));
    expect(markAllNotificationsRead).toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("button", { name: /Mark all read/ })).not.toBeInTheDocument()); // nothing unread any more
  });

  it("pops up a desktop alert only for alerts that arrive after the page opened", async () => {
    const shown: string[] = [];
    class FakeNotification { static permission = "granted"; constructor(title: string) { shown.push(title); } static requestPermission = vi.fn(); }
    vi.stubGlobal("Notification", FakeNotification);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.mocked(listNotifications).mockResolvedValueOnce({ items: [n("old")], unread: 1 }).mockResolvedValue({ items: [n("new"), n("old")], unread: 2 });
    render(<NotificationBell />);
    await screen.findByRole("button", { name: /1 unread/ });
    await act(async () => { await vi.advanceTimersByTimeAsync(31_000); });
    await screen.findByRole("button", { name: /2 unread/ });
    expect(shown).toEqual(["Reminder: item new"]);
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});
