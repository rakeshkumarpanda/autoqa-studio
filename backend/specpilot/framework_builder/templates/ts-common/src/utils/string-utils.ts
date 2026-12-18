/** Text helpers for comparing what the app shows with what a test expects. */

/** Trims and turns runs of spaces, tabs and new lines into one space. */
export function normalizeSpace(text: string | null | undefined): string {
  return (text ?? '').replace(/\s+/g, ' ').trim();
}

export function equalsIgnoreCase(a: string, b: string): boolean {
  return normalizeSpace(a).toLowerCase() === normalizeSpace(b).toLowerCase();
}

/** Reads a price such as "$1,299.50", "Rs. 1,299" or "1.299,50 EUR" as a number. */
export function parseAmount(text: string): number {
  const cleaned = text.replace(/[^\d.,-]/g, '');
  if (!cleaned) throw new Error(`No amount found in "${text}"`);
  const lastComma = cleaned.lastIndexOf(',');
  const lastDot = cleaned.lastIndexOf('.');
  const decimalIsComma = lastComma > lastDot && cleaned.length - lastComma <= 3;
  const normal = decimalIsComma ? cleaned.replace(/\./g, '').replace(',', '.') : cleaned.replace(/,/g, '');
  return Number(normal);
}

/** All numbers in a text, for example "Showing 1 to 10 of 52" gives [1, 10, 52]. */
export function extractNumbers(text: string): number[] {
  return (text.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
}

export function toCamelCase(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+(.)/g, (_, c: string) => c.toUpperCase()).replace(/[^a-zA-Z0-9]/g, '');
}

export function toKebabCase(text: string): string {
  return text.replace(/([a-z])([A-Z])/g, '$1-$2').replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase();
}

export function toTitleCase(text: string): string {
  return text.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

export function truncate(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 3)}...`;
}

/** Shows only the last characters, for logging values such as card or account numbers. */
export function maskValue(text: string, visible = 4): string {
  return text.length <= visible ? '*'.repeat(text.length) : `${'*'.repeat(text.length - visible)}${text.slice(-visible)}`;
}

/** Replaces {name} placeholders, for example fillTemplate('Hi {user}', { user: 'Asha' }). */
export function fillTemplate(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) => (key in values ? String(values[key]) : match));
}
