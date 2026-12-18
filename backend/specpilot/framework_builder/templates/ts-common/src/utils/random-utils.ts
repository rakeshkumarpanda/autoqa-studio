/** Random values for unique test data. Use uniqueSuffix() so parallel tests never clash. */
const LETTERS = 'abcdefghijklmnopqrstuvwxyz';
const DIGITS = '0123456789';

export function randomInt(min: number, max: number): number {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

export function randomDecimal(min: number, max: number, decimals = 2): number {
  return Number((Math.random() * (max - min) + min).toFixed(decimals));
}

export function randomBoolean(): boolean {
  return Math.random() < 0.5;
}

export function randomItem<T>(items: T[]): T {
  if (!items.length) throw new Error('randomItem needs at least one item');
  return items[randomInt(0, items.length - 1)];
}

export function shuffle<T>(items: T[]): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = randomInt(0, i);
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

export function randomString(length = 8, alphabet = LETTERS): string {
  let out = '';
  for (let i = 0; i < length; i += 1) out += alphabet[randomInt(0, alphabet.length - 1)];
  return out;
}

export function randomDigits(length = 6): string {
  return randomString(length, DIGITS);
}

export function randomAlphanumeric(length = 10): string {
  return randomString(length, LETTERS + LETTERS.toUpperCase() + DIGITS);
}

/** Uses the built in Web Crypto API, so it also works inside the browser (Cypress). */
export function uuid(): string {
  return globalThis.crypto.randomUUID();
}

/** Short value that is unique per run, for example 1734512345-4821. */
export function uniqueSuffix(): string {
  return `${Date.now().toString(36)}${randomDigits(4)}`;
}
