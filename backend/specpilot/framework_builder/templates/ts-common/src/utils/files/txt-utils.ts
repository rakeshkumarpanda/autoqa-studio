import * as fs from 'node:fs';
import * as path from 'node:path';

/** Read and write plain text files. */
export function readText(file: string): string {
  return fs.readFileSync(file, 'utf8');
}

export function readLines(file: string): string[] {
  return readText(file).split(/\r?\n/).filter((line) => line !== '');
}

export function writeText(file: string, text: string): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, 'utf8');
}

export function appendText(file: string, text: string): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, text, 'utf8');
}

export function textContains(file: string, expected: string): boolean {
  return readText(file).includes(expected);
}
