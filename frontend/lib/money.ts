/**
 * Display helpers for money. Amounts arrive from the backend as decimal strings ("1234.50") and are only FORMATTED here:
 * nothing in the UI adds, subtracts or averages money. (Number() is used for display and chart geometry only.)
 */
export function formatMoney(value: string | number, currency: string): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return `${currency} ${value}`;
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount);
  } catch {
    return `${currency} ${amount.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
}

/** Compact axis label: 0, 500, 2.5K, 1.2M. */
export function compactNumber(value: number): string {
  if (!Number.isFinite(value)) return "";
  return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

export function signedPercent(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  return `${value > 0 ? "+" : ""}${value}%`;
}

/** A "nice" upper bound for an axis (1, 2, 2.5, 5 x 10^n) so ticks are round numbers. */
export function niceMax(value: number): number {
  if (value <= 0) return 1;
  const exponent = Math.floor(Math.log10(value));
  const base = 10 ** exponent;
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (value <= step * base) return step * base;
  }
  return 10 * base;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-11" -> "Nov 2026" (no time-zone arithmetic: the backend already speaks in the user's local months). */
export function monthLabel(month: string, withYear = false): string {
  const [year, m] = month.split("-");
  const name = MONTHS[Number(m) - 1] ?? month;
  return withYear ? `${name} ${year}` : name;
}

/** "2026-11-05" -> "5 Nov 2026". */
export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${Number(d)} ${MONTHS[Number(m) - 1] ?? m} ${y}`;
}
