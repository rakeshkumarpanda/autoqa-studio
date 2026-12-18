/**
 * Date helpers for test data and for checking dates shown in the app.
 * Patterns use these tokens: yyyy, yy, MM, M, dd, d, HH, mm, ss, MMM (Jan), MMMM (January), EEE (Mon).
 */
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const pad = (n: number, size = 2): string => String(n).padStart(size, '0');

export function today(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

export function formatDate(date: Date, pattern = 'dd/MM/yyyy'): string {
  const tokens: Record<string, string> = {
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
export function parseDate(text: string, pattern = 'dd/MM/yyyy'): Date {
  const order = pattern.match(/yyyy|MM|dd|HH|mm|ss/g) || [];
  const numbers = text.match(/\d+/g) || [];
  const parts: Record<string, number> = { yyyy: 1970, MM: 1, dd: 1, HH: 0, mm: 0, ss: 0 };
  order.forEach((token, i) => { if (numbers[i] !== undefined) parts[token] = Number(numbers[i]); });
  const date = new Date(parts.yyyy, parts.MM - 1, parts.dd, parts.HH, parts.mm, parts.ss);
  if (date.getMonth() !== parts.MM - 1 || date.getDate() !== parts.dd) {
    throw new Error(`"${text}" is not a valid date for pattern ${pattern}`);
  }
  return date;
}

export function addDays(date: Date, days: number): Date {
  const out = new Date(date);
  out.setDate(out.getDate() + days);
  return out;
}

export function addMonths(date: Date, months: number): Date {
  const out = new Date(date);
  const day = out.getDate();
  out.setDate(1);
  out.setMonth(out.getMonth() + months);
  out.setDate(Math.min(day, daysInMonth(out)));
  return out;
}

export function addYears(date: Date, years: number): Date {
  return addMonths(date, years * 12);
}

export function daysBetween(from: Date, to: Date): number {
  const start = Date.UTC(from.getFullYear(), from.getMonth(), from.getDate());
  const end = Date.UTC(to.getFullYear(), to.getMonth(), to.getDate());
  return Math.round((end - start) / 86_400_000);
}

export function daysInMonth(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
}

export function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

export function endOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), daysInMonth(date));
}

export function isWeekend(date: Date): boolean {
  return date.getDay() === 0 || date.getDay() === 6;
}

export function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

/** Adds working days, skipping Saturday and Sunday. */
export function addBusinessDays(date: Date, days: number): Date {
  let out = new Date(date);
  let left = Math.abs(days);
  const step = days < 0 ? -1 : 1;
  while (left > 0) {
    out = addDays(out, step);
    if (!isWeekend(out)) left -= 1;
  }
  return out;
}

export function ageOn(birthDate: Date, onDate: Date = today()): number {
  let age = onDate.getFullYear() - birthDate.getFullYear();
  const beforeBirthday = onDate.getMonth() < birthDate.getMonth() || (onDate.getMonth() === birthDate.getMonth() && onDate.getDate() < birthDate.getDate());
  if (beforeBirthday) age -= 1;
  return age;
}

/** A date of birth for someone who is the given age today. */
export function birthDateForAge(age: number): Date {
  return addYears(today(), -age);
}

export function timestamp(): string {
  return formatDate(new Date(), 'yyyyMMdd_HHmmss');
}
