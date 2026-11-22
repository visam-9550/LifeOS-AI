import { describe, expect, it } from "vitest";
import { activeFilterCount, buildSearchQuery, EMPTY_FILTERS, PAGE_SIZE } from "@/lib/email-query";

describe("buildSearchQuery", () => {
  it("sends only the folder and a bounded page size by default", () => {
    expect(buildSearchQuery(EMPTY_FILTERS)).toEqual({ page_size: PAGE_SIZE, folder: "inbox" });
    expect(PAGE_SIZE).toBeLessThanOrEqual(50);
  });
  it("includes trimmed text filters, true flags and the page token", () => {
    const q = buildSearchQuery({ ...EMPTY_FILTERS, q: "  invoice ", sender: "bob@x.com", after: "2026-01-01", unread: true, account_id: "a1" }, "tok");
    expect(q).toMatchObject({ q: "invoice", sender: "bob@x.com", after: "2026-01-01", unread: true, account_id: "a1", page_token: "tok" });
    expect(q).not.toHaveProperty("starred");
    expect(q).not.toHaveProperty("recipient");
  });
});

describe("activeFilterCount", () => {
  it("counts set filters and a non-default folder", () => {
    expect(activeFilterCount(EMPTY_FILTERS)).toBe(0);
    expect(activeFilterCount({ ...EMPTY_FILTERS, sender: "a", starred: true, folder: "sent" })).toBe(3);
  });
});
