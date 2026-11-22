import type { SearchFilters } from "@/types/email";

export const PAGE_SIZE = 25;

export const EMPTY_FILTERS: SearchFilters = {
  q: "", sender: "", recipient: "", subject: "", after: "", before: "", unread: false, starred: false, has_attachment: false, folder: "inbox", account_id: "",
};

/** Search parameters for ONE page. Empty fields and false flags are left out; a `pageToken` asks for the next page. */
export function buildSearchQuery(f: SearchFilters, pageToken?: string | null): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = { page_size: PAGE_SIZE, folder: f.folder };
  for (const key of ["q", "sender", "recipient", "subject", "after", "before", "account_id"] as const) {
    const value = f[key].trim();
    if (value) out[key] = value;
  }
  if (f.unread) out.unread = true;
  if (f.starred) out.starred = true;
  if (f.has_attachment) out.has_attachment = true;
  if (pageToken) out.page_token = pageToken;
  return out;
}

/** How many filters beyond the folder and account are set (shown on the filter toggle). */
export function activeFilterCount(f: SearchFilters): number {
  const text = (["q", "sender", "recipient", "subject", "after", "before"] as const).filter((k) => f[k].trim()).length;
  return text + [f.unread, f.starred, f.has_attachment].filter(Boolean).length + (f.folder !== "inbox" ? 1 : 0);
}
