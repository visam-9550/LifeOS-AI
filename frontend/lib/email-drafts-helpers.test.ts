import { describe, expect, it } from "vitest";
import { ApiError } from "@/services/api-client";
import {
  canDelete, checkAttachment, draftBadges, errorKind, formatCountdown, joinRecipients, localToIso, MAX_TOTAL_BYTES, outcomeInfo, splitRecipients,
} from "@/lib/email-drafts-helpers";
import { dayPoints, niceCeiling, weekdayPoints } from "@/lib/email-drafts-insights";

const base = { status: "GENERATED", origin: "user_written", provider_saved: false, provider_stale: false };

describe("splitRecipients", () => {
  it("splits on commas, semicolons and newlines and drops blanks", () => {
    expect(splitRecipients(" a@x.com, b@y.com;\n c@z.com ,, ")).toEqual(["a@x.com", "b@y.com", "c@z.com"]);
    expect(splitRecipients("   ")).toEqual([]);
  });
  it("joins emails back", () => expect(joinRecipients([{ email: "a@x.com" }, { email: "b@y.com" }])).toBe("a@x.com, b@y.com"));
});

describe("checkAttachment", () => {
  it("accepts an allowed type", () => expect(checkAttachment({ name: "Report.PDF", size: 1000 }, [])).toBeNull());
  it("rejects types outside the allowlist", () => {
    expect(checkAttachment({ name: "run.exe", size: 10 }, [])).toMatch(/not allowed/);
    expect(checkAttachment({ name: "noextension", size: 10 }, [])).toMatch(/not allowed/);
  });
  it("rejects a sixth file and a total over 10 MB", () => {
    expect(checkAttachment({ name: "a.txt", size: 1 }, Array.from({ length: 5 }, () => ({ size: 1 })))).toMatch(/at most 5/);
    expect(checkAttachment({ name: "a.txt", size: 2 }, [{ size: MAX_TOTAL_BYTES - 1 }])).toMatch(/10 MB/);
  });
  it("rejects an empty file", () => expect(checkAttachment({ name: "a.txt", size: 0 }, [])).toMatch(/empty/));
});

describe("draftBadges", () => {
  const labels = (d: object) => draftBadges({ ...base, ...d } as never).map((b) => b.label);
  it("tells AI-generated from written-by-you", () => {
    expect(labels({ origin: "ai_generated" })).toContain("AI-generated");
    expect(labels({ origin: "ai_rewritten" })).toContain("AI-generated");
    expect(labels({})).toContain("Written by you");
  });
  it("marks provider copies and their staleness", () => {
    expect(labels({ provider_saved: true })).toContain("Saved in your mailbox");
    expect(labels({ provider_saved: true, provider_stale: true })).toContain("Saved in your mailbox (out of date)");
  });
  it("maps every send state to its own text, and only SENT says Sent", () => {
    expect(labels({ status: "PENDING_REVIEW" })).toContain("Waiting for confirmation");
    expect(labels({ status: "SENDING" })).toContain("Sending");
    expect(labels({ status: "FAILED" })).toContain("Failed");
    expect(labels({ status: "UNKNOWN" })).toContain("Unknown outcome");
    expect(labels({ status: "CANCELLED" })).toContain("Cancelled");
    expect(labels({ status: "SENT" })).toContain("Sent");
    for (const s of ["GENERATED", "PENDING_REVIEW", "SENDING", "FAILED", "UNKNOWN", "CANCELLED"]) expect(labels({ status: s })).not.toContain("Sent");
  });
  it("always pairs a badge with an icon", () => expect(draftBadges({ ...base, status: "FAILED" } as never).every((b) => b.icon)).toBe(true));
});

describe("outcomeInfo", () => {
  it("claims success only for sent", () => {
    expect(outcomeInfo("sent", "ok").title).toBe("Sent");
    for (const o of ["failed", "unknown", "not_sent"]) expect(outcomeInfo(o, "m").title).not.toBe("Sent");
  });
  it("explains that unknown may have been sent and was not retried", () => {
    const i = outcomeInfo("unknown", "No reply.");
    expect(i.title).toMatch(/MAY have been sent/);
    expect(i.detail).toMatch(/NOT retried/);
  });
  it("keeps the server message for failed and not_sent", () => {
    expect(outcomeInfo("failed", "Provider said no.").detail).toMatch(/Provider said no\./);
    expect(outcomeInfo("not_sent", "The draft changed.").detail).toBe("The draft changed.");
  });
});

describe("misc helpers", () => {
  it("canDelete blocks in-flight and sent states", () => {
    for (const s of ["SENDING", "SENT", "UNKNOWN"]) expect(canDelete(s)).toBe(false);
    expect(canDelete("FAILED")).toBe(true);
  });
  it("errorKind recognises the actionable errors", () => {
    expect(errorKind(new ApiError(409, "email_reauth_required", "x"))).toBe("reauth");
    expect(errorKind(new ApiError(409, "provider_not_connected", "x"))).toBe("not_connected");
    expect(errorKind(new ApiError(409, "email_draft_state", "x"))).toBe("draft_state");
    expect(errorKind(new Error("x"))).toBeNull();
  });
  it("formats countdowns", () => {
    expect(formatCountdown(65_000)).toBe("1:05");
    expect(formatCountdown(0)).toBe("expired");
  });
  it("converts a local date-time to ISO", () => {
    expect(localToIso("2030-01-02T10:00")).toMatch(/^2030-01-02T|^2030-01-01T/);
    expect(localToIso("garbage")).toBe("");
  });
});

describe("insights helpers", () => {
  it("orders weekdays Monday first", () => {
    expect(weekdayPoints({ Sunday: 1, Monday: 2, Wednesday: 3 }).map((p) => p.key)).toEqual(["Monday", "Wednesday", "Sunday"]);
  });
  it("reads by_day rows", () => expect(dayPoints([{ date: "2026-11-02", count: 4 }])).toEqual([{ key: "2026-11-02", label: "11-02", value: 4 }]));
  it("rounds the axis ceiling up", () => {
    expect(niceCeiling(0)).toBe(1);
    expect(niceCeiling(23)).toBe(50);
    expect(niceCeiling(100)).toBe(100);
  });
});
