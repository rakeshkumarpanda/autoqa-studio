/** Random values for unique test data. Use uniqueSuffix() so parallel tests never clash. */
const LETTERS = 'abcdefghijklmnopqrstuvwxyz';
const DIGITS = '0123456789';

function randomInt(min, max) {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function randomDecimal(min, max, decimals = 2) {
  return Number((Math.random() * (max - min) + min).toFixed(decimals));
}

function randomBoolean() {
  return Math.random() < 0.5;
}

function randomItem(items) {
  if (!items.length) throw new Error('randomItem needs at least one item');
  return items[randomInt(0, items.length - 1)];
}

function shuffle(items) {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = randomInt(0, i);
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function randomString(length = 8, alphabet = LETTERS) {
  let out = '';
  for (let i = 0; i < length; i += 1) out += alphabet[randomInt(0, alphabet.length - 1)];
  return out;
}

function randomDigits(length = 6) {
  return randomString(length, DIGITS);
}

function randomAlphanumeric(length = 10) {
  return randomString(length, LETTERS + LETTERS.toUpperCase() + DIGITS);
}

/** Uses the built in Web Crypto API, so it also works inside the browser (Cypress). */
function uuid() {
  return globalThis.crypto.randomUUID();
}

/** Short value that is unique per run, for example 1734512345-4821. */
function uniqueSuffix() {
  return `${Date.now().toString(36)}${randomDigits(4)}`;
}

module.exports = { randomInt, randomDecimal, randomBoolean, randomItem, shuffle, randomString, randomDigits, randomAlphanumeric, uuid, uniqueSuffix };
