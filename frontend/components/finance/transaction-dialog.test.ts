import { describe, expect, it } from "vitest";
import { changedFields, transactionSchema } from "@/components/finance/transaction-dialog";
import type { Transaction } from "@/types/finance";

const tx: Transaction = {
  id: "1", type: "expense", amount: "450.00", currency: "INR", category: "groceries", subcategory: null, category_source: "rule",
  category_confidence: 0.9, category_recognized: true, description: "Big Bazaar", notes: null, date: "2026-11-01", status: "posted", display: "",
};
const values = { kind: "expense" as const, amount: "450.00", currency: "INR", date: "2026-11-01", category: "groceries", description: "Big Bazaar", notes: "", pending: false };

describe("transaction form", () => {
  it("sends nothing when nothing changed (keeps how it was categorised)", () => expect(changedFields(tx, values)).toEqual({}));
  it("sends only the changed fields", () => {
    expect(changedFields(tx, { ...values, amount: "500.00", pending: true })).toEqual({ amount: "500.00", status: "pending" });
  });
  it("validates amounts and requires a category or description", () => {
    expect(transactionSchema.safeParse({ ...values, amount: "0" }).success).toBe(false);
    expect(transactionSchema.safeParse({ ...values, amount: "1.234" }).success).toBe(false);
    expect(transactionSchema.safeParse({ ...values, category: "", description: "" }).success).toBe(false);
    expect(transactionSchema.safeParse({ ...values, category: "", description: "Uber" }).success).toBe(true);
  });
});
