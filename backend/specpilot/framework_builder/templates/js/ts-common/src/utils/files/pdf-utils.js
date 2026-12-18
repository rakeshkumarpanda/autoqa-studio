const fs = require('node:fs');
// The library entry point is loaded directly to skip its debug self test.
// eslint-disable-next-line @typescript-eslint/no-require-imports
const pdfParse = require('pdf-parse/lib/pdf-parse.js');

/** Read text from PDF files, for example a downloaded invoice. */
async function readPdfText(file) {
  const result = await pdfParse(fs.readFileSync(file));
  return result.text;
}

async function pdfPageCount(file) {
  const result = await pdfParse(fs.readFileSync(file));
  return result.numpages;
}

async function pdfContains(file, expected) {
  const text = (await readPdfText(file)).replace(/\s+/g, ' ');
  return text.includes(expected.replace(/\s+/g, ' '));
}

module.exports = { readPdfText, pdfPageCount, pdfContains };
