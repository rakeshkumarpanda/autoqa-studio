const fs = require('node:fs');
const path = require('node:path');

/** Read and write CSV files. Handles quoted values, commas and new lines inside quotes. */
function parseCsv(text, delimiter = ',') {
  const rows = [];
  let row = [];
  let value = '';
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { value += '"'; i += 1; }
      else if (c === '"') quoted = false;
      else value += c;
    } else if (c === '"') quoted = true;
    else if (c === delimiter) { row.push(value); value = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i += 1;
      row.push(value); rows.push(row); row = []; value = '';
    } else value += c;
  }
  if (value !== '' || row.length) { row.push(value); rows.push(row); }
  return rows.filter((r) => r.some((cell) => cell !== ''));
}

/** Each row becomes an object keyed by the header row. */
function readCsv(file, delimiter = ',') {
  const [header = [], ...rows] = parseCsv(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''), delimiter);
  return rows.map((cells) => Object.fromEntries(header.map((key, i) => [key.trim(), cells[i] ?? ''])));
}

function writeCsv(file, rows, delimiter = ',') {
  const header = rows.length ? Object.keys(rows[0]) : [];
  const cell = (v) => {
    const text = v === null || v === undefined ? '' : String(v);
    return /[",\n\r]/.test(text) || text.includes(delimiter) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [header.map(cell).join(delimiter), ...rows.map((r) => header.map((k) => cell(r[k])).join(delimiter))];
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${lines.join('\n')}\n`, 'utf8');
}

module.exports = { parseCsv, readCsv, writeCsv };
