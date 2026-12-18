/**
 * Number and money helpers for checking totals, taxes and discounts.
 * Money is rounded half up to 2 decimals, the way most shops show it.
 */
export function round(value: number, decimals = 2): number {
  const factor = 10 ** decimals;
  return Math.round((value + Number.EPSILON) * factor) / factor;
}

export function sum(values: number[]): number {
  return round(values.reduce((total, value) => total + value, 0), 10);
}

export function average(values: number[]): number {
  return values.length ? sum(values) / values.length : 0;
}

export function percentageOf(part: number, whole: number, decimals = 2): number {
  return whole === 0 ? 0 : round((part / whole) * 100, decimals);
}

export function applyDiscount(price: number, percent: number): number {
  return round(price * (1 - percent / 100));
}

export function addTax(amount: number, ratePercent: number): number {
  return round(amount * (1 + ratePercent / 100));
}

export function taxOn(amount: number, ratePercent: number): number {
  return round((amount * ratePercent) / 100);
}

export function lineTotal(unitPrice: number, quantity: number): number {
  return round(unitPrice * quantity);
}

/** Simple interest, for loan and savings screens. */
export function simpleInterest(principal: number, ratePercent: number, years: number): number {
  return round((principal * ratePercent * years) / 100);
}

/** Monthly payment for a loan (EMI), with the yearly rate in percent. */
export function monthlyInstalment(principal: number, yearlyRatePercent: number, months: number): number {
  const r = yearlyRatePercent / 12 / 100;
  if (r === 0) return round(principal / months);
  return round((principal * r * (1 + r) ** months) / ((1 + r) ** months - 1));
}

/** True when two amounts are equal within a tolerance, default half a cent. */
export function amountsMatch(actual: number, expected: number, tolerance = 0.005): boolean {
  return Math.abs(actual - expected) <= tolerance;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
