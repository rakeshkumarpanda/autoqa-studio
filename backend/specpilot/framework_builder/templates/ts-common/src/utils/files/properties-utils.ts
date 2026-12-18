import * as fs from 'node:fs';
import * as path from 'node:path';

/** Read and write Java style .properties files (key=value or key: value). */
export function readProperties(file: string): Record<string, string> {
  const out: Record<string, string> = {};
  const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    let line = lines[i].trim();
    if (!line || line.startsWith('#') || line.startsWith('!')) continue;
    while (line.endsWith('\\') && i + 1 < lines.length) { line = line.slice(0, -1) + lines[i + 1].trim(); i += 1; }
    const match = line.match(/^([^=:\s]+)\s*[=:\s]\s*(.*)$/);
    if (match) out[match[1]] = match[2];
  }
  return out;
}

export function writeProperties(file: string, values: Record<string, string | number | boolean>): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, Object.entries(values).map(([k, v]) => `${k}=${v}`).join('\n') + '\n', 'utf8');
}
