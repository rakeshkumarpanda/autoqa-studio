/** Text helpers for comparing what the app shows with what a test expects. */

/** Trims and turns runs of spaces, tabs and new lines into one space. */
function normalizeSpace(text) {
  return (text ?? '').replace(/\s+/g, ' ').trim();
}

function equalsIgnoreCase(a, b) {
  return normalizeSpace(a).toLowerCase() === normalizeSpace(b).toLowerCase();
}

/** Reads a price such as "$1,299.50", "Rs. 1,299" or "1.299,50 EUR" as a number. */
function parseAmount(text) {
  const cleaned = text.replace(/[^\d.,-]/g, '');
  if (!cleaned) throw new Error(`No amount found in "${text}"`);
  const lastComma = cleaned.lastIndexOf(',');
  const lastDot = cleaned.lastIndexOf('.');
  const decimalIsComma = lastComma > lastDot && cleaned.length - lastComma <= 3;
  const normal = decimalIsComma ? cleaned.replace(/\./g, '').replace(',', '.') : cleaned.replace(/,/g, '');
  return Number(normal);
}

/** All numbers in a text, for example "Showing 1 to 10 of 52" gives [1, 10, 52]. */
function extractNumbers(text) {
  return (text.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
}

function toCamelCase(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+(.)/g, (_, c) => c.toUpperCase()).replace(/[^a-zA-Z0-9]/g, '');
}

function toKebabCase(text) {
  return text.replace(/([a-z])([A-Z])/g, '$1-$2').replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase();
}

function toTitleCase(text) {
  return text.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

function truncate(text, max) {
  return text.length <= max ? text : `${text.slice(0, max - 3)}...`;
}

/** Shows only the last characters, for logging values such as card or account numbers. */
function maskValue(text, visible = 4) {
  return text.length <= visible ? '*'.repeat(text.length) : `${'*'.repeat(text.length - visible)}${text.slice(-visible)}`;
}

/** Replaces {name} placeholders, for example fillTemplate('Hi {user}', { user: 'Asha' }). */
function fillTemplate(template, values) {
  return template.replace(/\{(\w+)\}/g, (match, key) => (key in values ? String(values[key]) : match));
}

module.exports = { normalizeSpace, equalsIgnoreCase, parseAmount, extractNumbers, toCamelCase, toKebabCase, toTitleCase, truncate, maskValue, fillTemplate };
