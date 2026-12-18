import { randomDigits, randomInt, randomItem, randomString, uniqueSuffix } from './random-utils';
import { birthDateForAge, formatDate } from './date-utils';

/**
 * Builds realistic test data with no extra library.
 * Every value is unique per call, so tests can run in parallel.
 */
const FIRST_NAMES = ['Aarav', 'Maya', 'Liam', 'Olivia', 'Noah', 'Emma', 'Arjun', 'Sofia', 'Ethan', 'Zara', 'Lucas', 'Isha', 'Mateo', 'Chloe', 'Ravi', 'Hana'];
const LAST_NAMES = ['Sharma', 'Smith', 'Garcia', 'Patel', 'Brown', 'Khan', 'Nguyen', 'Silva', 'Martin', 'Kim', 'Rossi', 'Iyer', 'Lopez', 'Wilson'];
const CITIES = ['Bengaluru', 'London', 'Austin', 'Sydney', 'Toronto', 'Berlin', 'Singapore', 'Pune', 'Dublin', 'Chennai'];
const STREETS = ['Park Street', 'High Street', 'Lake View Road', 'Main Road', 'Station Road', 'Hill Avenue', 'Church Lane'];
const COMPANIES = ['Northwind', 'Contoso', 'Globex', 'Initech', 'Umbrella Labs', 'Acme Corp'];

export interface Person {
  firstName: string;
  lastName: string;
  fullName: string;
  email: string;
  phone: string;
  password: string;
  dateOfBirth: string;
  company: string;
  address: { street: string; city: string; postcode: string; country: string };
}

export function firstName(): string { return randomItem(FIRST_NAMES); }
export function lastName(): string { return randomItem(LAST_NAMES); }

/** Uses the example.com domain, which is reserved for testing and never delivers mail. */
export function email(prefix = 'qa'): string {
  return `${prefix}.${uniqueSuffix()}@example.com`.toLowerCase();
}

/** A 10 digit mobile number that starts with 9, 8 or 7. */
export function mobileNumber(): string {
  return `${randomItem(['9', '8', '7'])}${randomDigits(9)}`;
}

/** A password with upper case, lower case, a digit and a symbol. */
export function strongPassword(length = 12): string {
  const body = randomString(Math.max(length - 4, 4));
  return `${body[0].toUpperCase()}${body.slice(1)}${randomInt(10, 99)}!a`;
}

export function postcode(): string { return randomDigits(6); }

export function person(overrides: Partial<Person> = {}): Person {
  const first = firstName();
  const last = lastName();
  return {
    firstName: first,
    lastName: last,
    fullName: `${first} ${last}`,
    email: email(`${first}.${last}`),
    phone: mobileNumber(),
    password: strongPassword(),
    dateOfBirth: formatDate(birthDateForAge(randomInt(21, 60)), 'dd/MM/yyyy'),
    company: randomItem(COMPANIES),
    address: { street: `${randomInt(1, 250)} ${randomItem(STREETS)}`, city: randomItem(CITIES), postcode: postcode(), country: 'India' },
    ...overrides,
  };
}

/** Text of an exact length, for field length checks. */
export function textOfLength(length: number, char = 'a'): string {
  return char.repeat(length);
}
