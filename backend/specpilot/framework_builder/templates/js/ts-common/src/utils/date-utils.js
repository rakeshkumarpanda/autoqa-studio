/**
 * Date helpers for test data and for checking dates shown in the app.
 * Patterns use these tokens: yyyy, yy, MM, M, dd, d, HH, mm, ss, MMM (Jan), MMMM (January), EEE (Mon).
 */
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const pad = (n, size = 2) => String(n).padStart(size, '0');

function today() {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

function formatDate(date, pattern = 'dd/MM/yyyy') {
  const tokens = {
    yyyy: String(date.getFullYear()),
    yy: String(date.getFullYear()).slice(-2),
    MMMM: MONTHS[date.getMonth()],
    MMM: MONTHS[date.getMonth()].slice(0, 3),
    MM: pad(date.getMonth() + 1),
    M: String(date.getMonth() + 1),
    dd: pad(date.getDate()),
    d: String(date.getDate()),
    HH: pad(date.getHours()),
    mm: pad(date.getMinutes()),
    ss: pad(date.getSeconds()),
    EEE: DAYS[date.getDay()].slice(0, 3),
  };
  return pattern.replace(/yyyy|yy|MMMM|MMM|MM|M|dd|d|HH|mm|ss|EEE/g, (token) => tokens[token]);
}

/** Reads a date written as dd/MM/yyyy, MM/dd/yyyy, yyyy-MM-dd and similar. */
function parseDate(text, pattern = 'dd/MM/yyyy') {
  const order = pattern.match(/yyyy|MM|dd|HH|mm|ss/g) || [];
  const numbers = text.match(/\d+/g) || [];
  const parts = { yyyy: 1970, MM: 1, dd: 1, HH: 0, mm: 0, ss: 0 };
  order.forEach((token, i) => { if (numbers[i] !== undefined) parts[token] = Number(numbers[i]); });
  const date = new Date(parts.yyyy, parts.MM - 1, parts.dd, parts.HH, parts.mm, parts.ss);
  if (date.getMonth() !== parts.MM - 1 || date.getDate() !== parts.dd) {
    throw new Error(`"${text}" is not a valid date for pattern ${pattern}`);
  }
  return date;
}

function addDays(date, days) {
  const out = new Date(date);
  out.setDate(out.getDate() + days);
  return out;
}

function addMonths(date, months) {
  const out = new Date(date);
  const day = out.getDate();
  out.setDate(1);
  out.setMonth(out.getMonth() + months);
  out.setDate(Math.min(day, daysInMonth(out)));
  return out;
}

function addYears(date, years) {
  return addMonths(date, years * 12);
}

function daysBetween(from, to) {
  const start = Date.UTC(from.getFullYear(), from.getMonth(), from.getDate());
  const end = Date.UTC(to.getFullYear(), to.getMonth(), to.getDate());
  return Math.round((end - start) / 86_400_000);
}

function daysInMonth(date) {
  return new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
}

function startOfMonth(date) {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function endOfMonth(date) {
  return new Date(date.getFullYear(), date.getMonth(), daysInMonth(date));
}

function isWeekend(date) {
  return date.getDay() === 0 || date.getDay() === 6;
}

function isLeapYear(year) {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

/** Adds working days, skipping Saturday and Sunday. */
function addBusinessDays(date, days) {
  let out = new Date(date);
  let left = Math.abs(days);
  const step = days < 0 ? -1 : 1;
  while (left > 0) {
    out = addDays(out, step);
    if (!isWeekend(out)) left -= 1;
  }
  return out;
}

function ageOn(birthDate, onDate = today()) {
  let age = onDate.getFullYear() - birthDate.getFullYear();
  const beforeBirthday = onDate.getMonth() < birthDate.getMonth() || (onDate.getMonth() === birthDate.getMonth() && onDate.getDate() < birthDate.getDate());
  if (beforeBirthday) age -= 1;
  return age;
}

/** A date of birth for someone who is the given age today. */
function birthDateForAge(age) {
  return addYears(today(), -age);
}

function timestamp() {
  return formatDate(new Date(), 'yyyyMMdd_HHmmss');
}

module.exports = { today, formatDate, parseDate, addDays, addMonths, addYears, daysBetween, daysInMonth, startOfMonth, endOfMonth, isWeekend, isLeapYear, addBusinessDays, ageOn, birthDateForAge, timestamp };
