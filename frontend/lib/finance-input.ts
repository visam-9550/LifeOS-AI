/** Input checks that mirror the backend's rules, so mistakes are caught before a round trip. The backend remains the authority. */

/** A positive amount with at most two decimal places, e.g. "450" or "450.50". */
export function isValidAmount(value: string): boolean {
  const v = value.trim();
  return /^\d{1,12}(\.\d{1,2})?$/.test(v) && Number(v) > 0;
}

/** A non-negative amount (0 allowed): for "already saved" style fields. */
export function isValidAmountOrZero(value: string): boolean {
  return /^\d{1,12}(\.\d{1,2})?$/.test(value.trim());
}

export function isCurrencyCode(value: string): boolean {
  return /^[A-Za-z]{3}$/.test(value.trim());
}

/** "80, 100" -> [80, 100]; sorted, unique, 1-5 values between 1 and 200. Returns null when the text isn't usable. */
export function parseThresholds(text: string): number[] | null {
  const found = text.match(/\d+/g);
  if (!found) return null;
  const values = [...new Set(found.map(Number))].sort((a, b) => a - b);
  if (values.length < 1 || values.length > 5 || values.some((v) => v < 1 || v > 200)) return null;
  return values;
}

/** Empty strings become undefined so optional fields are omitted from requests instead of sent blank. */
export function blankToUndefined(value: string | undefined | null): string | undefined {
  const v = value?.trim();
  return v ? v : undefined;
}
