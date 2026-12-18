import * as fs from 'node:fs';
import * as path from 'node:path';
import YAML from 'yaml';

/** Read and write YAML files. */
export function readYaml<T = unknown>(file: string): T {
  return YAML.parse(fs.readFileSync(file, 'utf8')) as T;
}

export function writeYaml(file: string, data: unknown): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, YAML.stringify(data), 'utf8');
}
