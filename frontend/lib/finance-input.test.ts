import { describe, expect, it } from "vitest";
import { blankToUndefined, isCurrencyCode, isValidAmount, isValidAmountOrZero, parseThresholds } from "@/lib/finance-input";

describe("finance input checks", () => {
  it("accepts positive amounts with at most two decimals", () => {
    for (const ok of ["450", "450.5", "450.50", " 12 "]) expect(isValidAmount(ok)).toBe(true);
    for (const bad of ["", "0", "0.00", "-5", "1.234", "1,000", "abc", "1e3", "1."]) expect(isValidAmount(bad)).toBe(false);
  });
  it("allows zero only where asked", () => {
    expect(isValidAmountOrZero("0")).toBe(true);
    expect(isValidAmountOrZero("-1")).toBe(false);
  });
  it("checks currency codes", () => {
    expect(isCurrencyCode("inr")).toBe(true);
    expect(isCurrencyCode("RS")).toBe(false);
    expect(isCurrencyCode("INRX")).toBe(false);
  });
  it("parses thresholds sorted and unique, rejecting unusable input", () => {
    expect(parseThresholds("100, 80 80")).toEqual([80, 100]);
    expect(parseThresholds("")).toBeNull();
    expect(parseThresholds("0")).toBeNull();
    expect(parseThresholds("201")).toBeNull();
    expect(parseThresholds("1 2 3 4 5 6")).toBeNull();
  });
  it("turns blanks into undefined", () => {
    expect(blankToUndefined("  ")).toBeUndefined();
    expect(blankToUndefined(" x ")).toBe("x");
  });
});
