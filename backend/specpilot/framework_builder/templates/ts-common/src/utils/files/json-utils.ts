import * as fs from 'node:fs';
import * as path from 'node:path';

/** Read and write JSON test data. */
export function readJson<T = unknown>(file: string): T {
  return JSON.parse(fs.readFileSync(file, 'utf8')) as T;
}

export function writeJson(file: string, data: unknown): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`, 'utf8');
}

/** Reads one value by a dotted path, for example valueAt(data, 'users.0.email'). */
export function valueAt<T = unknown>(data: unknown, dottedPath: string): T {
  return dottedPath.split('.').reduce<unknown>((node, key) => {
    if (node === null || node === undefined) return undefined;
    return (node as Record<string, unknown>)[key];
  }, data) as T;
}

/** Reads test-data/<name>.json. */
export function testData<T = unknown>(name: string): T {
  return readJson<T>(path.join(process.cwd(), 'test-data', name.endsWith('.json') ? name : `${name}.json`));
}
