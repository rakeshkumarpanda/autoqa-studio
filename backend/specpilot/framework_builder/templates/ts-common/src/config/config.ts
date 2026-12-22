import * as fs from 'node:fs';
import * as path from 'node:path';

/**
 * One typed, read-only configuration for the whole framework.
 *
 * Values are read in this order. The first one found wins.
 *   1. Environment variables, including ones set on the command line (ENV=qa BROWSER=firefox npm test)
 *   2. .env in the project root (your local secrets, never committed)
 *   3. environments/<ENV>.env (shared settings per environment)
 *   4. The defaults below
 */
export interface FrameworkConfig {
  env: string;
  baseUrl: string;
  browser: string;
  headless: boolean;
  gridUrl: string;
  timeoutMs: number;
  retries: number;
  workers: number;
  username: string;
  password: string;
  reportDir: string;
  reportSingleFile: boolean;
}

function parseEnvFile(file: string): Record<string, string> {
  const values: Record<string, string> = {};
  if (!fs.existsSync(file)) return values;
  for (const raw of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || !line.includes('=')) continue;
    const at = line.indexOf('=');
    const key = line.slice(0, at).trim();
    const value = line.slice(at + 1).trim().replace(/^['"]|['"]$/g, '');
    values[key] = value;
  }
  return values;
}

const envName = process.env.ENV || process.env.TEST_ENV || 'qa';
const merged: Record<string, string | undefined> = {
  ...parseEnvFile(path.join(process.cwd(), 'environments', `${envName}.env`)),
  ...parseEnvFile(path.join(process.cwd(), '.env')),
  ...process.env,
};

function load(): FrameworkConfig {
  const text = (key: string, fallback = ''): string => (merged[key] ?? fallback).toString();
  const num = (key: string, fallback: number): number => {
    const value = Number(merged[key]);
    return Number.isFinite(value) && merged[key] !== '' && merged[key] !== undefined ? value : fallback;
  };
  const flag = (key: string, fallback: boolean): boolean => {
    const value = merged[key];
    return value === undefined || value === '' ? fallback : /^(1|true|yes|on)$/i.test(value);
  };
  const inCi = flag('CI', false);
  return Object.freeze({
    env: envName,
    baseUrl: text('BASE_URL'),
    browser: text('BROWSER', 'chromium').toLowerCase(),
    headless: flag('HEADLESS', true),
    gridUrl: text('GRID_URL'),
    timeoutMs: num('TIMEOUT_MS', 30_000),
    retries: num('RETRIES', inCi ? 1 : 0),
    workers: num('WORKERS', inCi ? 2 : 4),
    username: text('TEST_USERNAME'),
    password: text('TEST_PASSWORD'),
    reportDir: text('REPORT_DIR', 'reports'),
    reportSingleFile: flag('REPORT_SINGLE_FILE', false),
  });
}

export const config: FrameworkConfig = load();

/** Hides secrets before a value is logged or written to the report. */
export function masked(): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(config)) {
    out[key] = /pass|token|secret|key/i.test(key) && value ? '********' : value;
  }
  return out;
}

/** Reads any other setting by name, for keys of your own such as SAMPLE_APP_URL. Same order as above. */
export function setting(key: string, fallback = ''): string {
  const value = merged[key];
  return value === undefined || value === '' ? fallback : value;
}

/** Every setting whose name starts with the prefix, for example PM_ for values of a Postman collection. */
export function settingsStartingWith(prefix: string): Record<string, string> {
  return Object.fromEntries(Object.entries(merged).filter(([key]) => key.startsWith(prefix)).map(([key, value]) => [key, value ?? '']));
}

/** Stops the run early with a clear message when a required setting is missing. */
export function requireSetting(key: keyof FrameworkConfig): string {
  const value = config[key];
  if (value === '' || value === undefined) {
    throw new Error(`Missing setting ${String(key)}. Add it to environments/${config.env}.env, to .env, or as an environment variable.`);
  }
  return String(value);
}
