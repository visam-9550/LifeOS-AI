import { apiJson } from "@/services/api-client";

export interface AppNotification {
  id: string;
  kind: "reminder" | "task_due" | "info" | string;
  title: string;
  body: string | null;
  link: string | null;
  created_at: string;
  read: boolean;
}
export interface NotificationList { items: AppNotification[]; unread: number }

const N = "/notifications";
export function listNotifications(signal?: AbortSignal): Promise<NotificationList> {
  return apiJson<NotificationList>(N, { query: { limit: 30 }, signal });
}
export function markNotificationRead(id: string): Promise<void> {
  return apiJson<void>(`${N}/${encodeURIComponent(id)}/read`, { method: "POST" });
}
export function markAllNotificationsRead(): Promise<{ marked: number }> {
  return apiJson(`${N}/read-all`, { method: "POST" });
}
