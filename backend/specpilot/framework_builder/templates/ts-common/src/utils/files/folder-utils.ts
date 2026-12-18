import * as fs from 'node:fs';
import * as path from 'node:path';

/** Folder and file system helpers: create, clean, list, wait for a download. */
export function ensureFolder(folder: string): string {
  fs.mkdirSync(folder, { recursive: true });
  return folder;
}

export function cleanFolder(folder: string): void {
  fs.rmSync(folder, { recursive: true, force: true });
  fs.mkdirSync(folder, { recursive: true });
}

export function fileExists(file: string): boolean {
  return fs.existsSync(file) && fs.statSync(file).isFile();
}

export function deleteFile(file: string): void {
  fs.rmSync(file, { force: true });
}

export function listFiles(folder: string, extension?: string): string[] {
  if (!fs.existsSync(folder)) return [];
  return fs.readdirSync(folder)
    .filter((name) => !extension || name.toLowerCase().endsWith(extension.toLowerCase()))
    .map((name) => path.join(folder, name));
}

export function fileSizeBytes(file: string): number {
  return fs.statSync(file).size;
}

export function newestFile(folder: string): string | undefined {
  return listFiles(folder).sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs)[0];
}

/** Waits until a file appears and stops growing, for example a browser download. */
export async function waitForFile(file: string, timeoutMs = 30_000): Promise<string> {
  const end = Date.now() + timeoutMs;
  let lastSize = -1;
  while (Date.now() < end) {
    if (fileExists(file)) {
      const size = fileSizeBytes(file);
      if (size > 0 && size === lastSize) return file;
      lastSize = size;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`File ${file} did not appear within ${timeoutMs} ms`);
}
