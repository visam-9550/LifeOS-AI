import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Meter } from "@/components/finance/charts/meter";
import { TrendColumns } from "@/components/finance/charts/trend-columns";
import type { TrendPoint } from "@/types/finance";

const point = (month: string, income: string, expense: string, transactions: number): TrendPoint => ({
  month, start: `${month}-01`, end: `${month}-28`, income, expense, net: "0.00", transactions, in_progress: false, expense_change_percent: null,
});

describe("Meter", () => {
  it("exposes progress semantics and pairs status colour with text", () => {
    render(<Meter label="groceries" percent={120} level="over" figure="INR 6,000.00 of INR 5,000.00" />);
    const bar = screen.getByRole("progressbar");
    expect(bar).toBeInTheDocument();
    expect(screen.getByText("Over budget")).toBeInTheDocument();
    expect(screen.getByText("120%")).toBeInTheDocument();
  });
  it("shows no status text when all is well", () => {
    render(<Meter label="rent" percent={10} figure="x" />);
    expect(screen.queryByText("Over budget")).not.toBeInTheDocument();
    expect(screen.queryByText("Nearing limit")).not.toBeInTheDocument();
  });
});

describe("TrendColumns", () => {
  const points = [point("2026-09", "1000.00", "400.00", 5), point("2026-10", "0.00", "0.00", 0)];
  it("offers the same data as a table, and says 'no records' rather than a bare zero", async () => {
    render(<TrendColumns points={points} currency="INR" />);
    await userEvent.click(screen.getByRole("button", { name: /view as table/i }));
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText(/no transactions recorded/i)).toBeInTheDocument();
  });
});
