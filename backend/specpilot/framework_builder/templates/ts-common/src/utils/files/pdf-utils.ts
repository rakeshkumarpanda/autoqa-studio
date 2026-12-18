import * as fs from 'node:fs';
// The library entry point is loaded directly to skip its debug self test.
// eslint-disable-next-line @typescript-eslint/no-require-imports
const pdfParse = require('pdf-parse/lib/pdf-parse.js') as (data: Buffer) => Promise<{ text: string; numpages: number; info: Record<string, unknown> }>;

/** Read text from PDF files, for example a downloaded invoice. */
export async function readPdfText(file: string): Promise<string> {
  const result = await pdfParse(fs.readFileSync(file));
  return result.text;
}

export async function pdfPageCount(file: string): Promise<number> {
  const result = await pdfParse(fs.readFileSync(file));
  return result.numpages;
}

export async function pdfContains(file: string, expected: string): Promise<boolean> {
  const text = (await readPdfText(file)).replace(/\s+/g, ' ');
  return text.includes(expected.replace(/\s+/g, ' '));
}
