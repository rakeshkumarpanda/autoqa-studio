/**
 * Number and money helpers for checking totals, taxes and discounts.
 * Money is rounded half up to 2 decimals, the way most shops show it.
 */
function round(value, decimals = 2) {
  const factor = 10 ** decimals;
  return Math.round((value + Number.EPSILON) * factor) / factor;
}

function sum(values) {
  return round(values.reduce((total, value) => total + value, 0), 10);
}

function average(values) {
  return values.length ? sum(values) / values.length : 0;
}

function percentageOf(part, whole, decimals = 2) {
  return whole === 0 ? 0 : round((part / whole) * 100, decimals);
}

function applyDiscount(price, percent) {
  return round(price * (1 - percent / 100));
}

function addTax(amount, ratePercent) {
  return round(amount * (1 + ratePercent / 100));
}

function taxOn(amount, ratePercent) {
  return round((amount * ratePercent) / 100);
}

function lineTotal(unitPrice, quantity) {
  return round(unitPrice * quantity);
}

/** Simple interest, for loan and savings screens. */
function simpleInterest(principal, ratePercent, years) {
  return round((principal * ratePercent * years) / 100);
}

/** Monthly payment for a loan (EMI), with the yearly rate in percent. */
function monthlyInstalment(principal, yearlyRatePercent, months) {
  const r = yearlyRatePercent / 12 / 100;
  if (r === 0) return round(principal / months);
  return round((principal * r * (1 + r) ** months) / ((1 + r) ** months - 1));
}

/** True when two amounts are equal within a tolerance, default half a cent. */
function amountsMatch(actual, expected, tolerance = 0.005) {
  return Math.abs(actual - expected) <= tolerance;
}

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max);
}

module.exports = { round, sum, average, percentageOf, applyDiscount, addTax, taxOn, lineTotal, simpleInterest, monthlyInstalment, amountsMatch, clamp };
