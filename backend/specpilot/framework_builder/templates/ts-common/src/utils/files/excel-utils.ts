import * as fs from 'node:fs';
import * as path from 'node:path';
import ExcelJS from 'exceljs';

/** Read and write Excel (.xlsx) files. The first row is the header. */
function cellText(value: ExcelJS.CellValue): string {
  if (value === null || value === undefined) return '';
  if (value instanceof Date) return value.toISOString();
  if (typeof value === 'object') {
    const v = value as unknown as Record<string, unknown>;
    if ('result' in v) return String(v.result ?? '');
    if ('text' in v) return String(v.text ?? '');
    if ('richText' in v) return (v.richText as { text: string }[]).map((t) => t.text).join('');
  }
  return String(value);
}

export async function readExcel(file: string, sheetName?: string): Promise<Record<string, string>[]> {
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(file);
  const sheet = sheetName ? book.getWorksheet(sheetName) : book.worksheets[0];
  if (!sheet) throw new Error(`Sheet ${sheetName} not found in ${file}`);
  const header: string[] = [];
  sheet.getRow(1).eachCell({ includeEmpty: true }, (cell, col) => { header[col - 1] = cellText(cell.value).trim(); });
  const rows: Record<string, string>[] = [];
  sheet.eachRow((row, index) => {
    if (index === 1) return;
    const item: Record<string, string> = {};
    header.forEach((key, i) => { item[key] = cellText(row.getCell(i + 1).value); });
    if (Object.values(item).some((v) => v !== '')) rows.push(item);
  });
  return rows;
}

export async function sheetNames(file: string): Promise<string[]> {
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(file);
  return book.worksheets.map((s) => s.name);
}

export async function writeExcel(file: string, rows: Record<string, unknown>[], sheetName = 'Sheet1'): Promise<void> {
  const book = new ExcelJS.Workbook();
  const sheet = book.addWorksheet(sheetName);
  const header = rows.length ? Object.keys(rows[0]) : [];
  sheet.addRow(header);
  sheet.getRow(1).font = { bold: true };
  rows.forEach((r) => sheet.addRow(header.map((k) => r[k] as ExcelJS.CellValue)));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  await book.xlsx.writeFile(file);
}
