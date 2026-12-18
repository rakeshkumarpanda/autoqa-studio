const fs = require('node:fs');
const path = require('node:path');
const ExcelJS = require('exceljs');

/** Read and write Excel (.xlsx) files. The first row is the header. */
function cellText(value) {
  if (value === null || value === undefined) return '';
  if (value instanceof Date) return value.toISOString();
  if (typeof value === 'object') {
    const v = value;
    if ('result' in v) return String(v.result ?? '');
    if ('text' in v) return String(v.text ?? '');
    if ('richText' in v) return (v.richText).map((t) => t.text).join('');
  }
  return String(value);
}

async function readExcel(file, sheetName) {
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(file);
  const sheet = sheetName ? book.getWorksheet(sheetName) : book.worksheets[0];
  if (!sheet) throw new Error(`Sheet ${sheetName} not found in ${file}`);
  const header = [];
  sheet.getRow(1).eachCell({ includeEmpty: true }, (cell, col) => { header[col - 1] = cellText(cell.value).trim(); });
  const rows = [];
  sheet.eachRow((row, index) => {
    if (index === 1) return;
    const item = {};
    header.forEach((key, i) => { item[key] = cellText(row.getCell(i + 1).value); });
    if (Object.values(item).some((v) => v !== '')) rows.push(item);
  });
  return rows;
}

async function sheetNames(file) {
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(file);
  return book.worksheets.map((s) => s.name);
}

async function writeExcel(file, rows, sheetName = 'Sheet1') {
  const book = new ExcelJS.Workbook();
  const sheet = book.addWorksheet(sheetName);
  const header = rows.length ? Object.keys(rows[0]) : [];
  sheet.addRow(header);
  sheet.getRow(1).font = { bold: true };
  rows.forEach((r) => sheet.addRow(header.map((k) => r[k])));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  await book.xlsx.writeFile(file);
}

module.exports = { readExcel, sheetNames, writeExcel };
