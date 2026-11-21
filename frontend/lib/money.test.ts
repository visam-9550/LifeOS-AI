import { describe, expect, it } from "vitest";
import { dateLabel, formatMoney, monthLabel, niceMax, signedPercent } from "@/lib/money";

describe("money display helpers", () => {
  it("formats without altering the value", () => {
    expect(formatMoney("1234.5", "INR")).toMatch(/1,234\.50/);
    expect(formatMoney("abc", "INR")).toBe("INR abc");
  });
  it("falls back for unknown currency codes", () => {
    expect(formatMoney("5", "ZZZ")).toContain("5.00");
  });
  it("signs percentages and keeps null as null", () => {
    expect(signedPercent(12)).toBe("+12%");
    expect(signedPercent(-3)).toBe("-3%");
    expect(signedPercent(null)).toBeNull();
  });
  it("picks round axis maxima", () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(430)).toBe(500);
    expect(niceMax(1200)).toBe(2000);
  });
  it("labels months and dates without time zones", () => {
    expect(monthLabel("2026-11")).toBe("Nov");
    expect(monthLabel("2026-11", true)).toBe("Nov 2026");
    expect(dateLabel("2026-11-05")).toBe("5 Nov 2026");
    expect(dateLabel(null)).toBe("—");
  });
});
