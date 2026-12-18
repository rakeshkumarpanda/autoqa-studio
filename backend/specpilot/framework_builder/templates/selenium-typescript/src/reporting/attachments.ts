import * as fs from 'node:fs';
import * as path from 'node:path';
import { config } from '../config/config';
import { testId } from './results-writer';

/** Files saved during a test (screenshots, logs), kept per test and attempt for the report. */
export interface SavedFile { name: string; type: string; path: string }

const saved = new Map<string, SavedFile[]>();

export function attachmentKey(fullTitle: string, attempt: number): string {
  return `${fullTitle}#${attempt}`;
}

/** Saves a file into reports/attachments/<test>/ and links it to the test attempt. */
export function attach(fullTitle: string, attempt: number, name: string, body: Buffer | string, type = 'image/png'): void {
  try {
    const id = testId(fullTitle);
    const folder = path.join(path.resolve(config.reportDir), 'attachments', id);
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, `${attempt}-${name}`);
    fs.writeFileSync(file, body);
    const key = attachmentKey(fullTitle, attempt);
    saved.set(key, [...(saved.get(key) || []), { name, type, path: `attachments/${id}/${attempt}-${name}` }]);
  } catch {
    // A missing attachment must never fail a test.
  }
}

export function attachmentsFor(fullTitle: string, attempt: number): SavedFile[] {
  return saved.get(attachmentKey(fullTitle, attempt)) || [];
}
