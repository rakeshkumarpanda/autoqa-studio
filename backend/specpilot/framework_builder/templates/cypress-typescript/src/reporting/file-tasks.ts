import { readCsv, writeCsv } from '../utils/files/csv-utils';
import { readExcel, writeExcel } from '../utils/files/excel-utils';
import { readJson, writeJson } from '../utils/files/json-utils';
import { readPdfText } from '../utils/files/pdf-utils';
import { readProperties } from '../utils/files/properties-utils';
import { readText, writeText } from '../utils/files/txt-utils';
import { readYaml } from '../utils/files/yaml-utils';
import { fileExists, newestFile, waitForFile } from '../utils/files/folder-utils';

/**
 * File utilities run in Node, outside the browser. Tests call them with cy.task, for example:
 *   cy.task('readExcel', { file: 'test-data/users.xlsx' }).then((rows) => { ... })
 *   cy.task('readPdfText', { file: 'downloads/invoice.pdf' }).should('contain', 'Total')
 * A task must return a value, so writers return null.
 */
export const fileTasks = {
  readCsv: ({ file }: { file: string }) => readCsv(file),
  writeCsv: ({ file, rows }: { file: string; rows: Record<string, unknown>[] }) => { writeCsv(file, rows); return null; },
  readExcel: ({ file, sheet }: { file: string; sheet?: string }) => readExcel(file, sheet),
  writeExcel: async ({ file, rows }: { file: string; rows: Record<string, unknown>[] }) => { await writeExcel(file, rows); return null; },
  readJson: ({ file }: { file: string }) => readJson(file),
  writeJson: ({ file, data }: { file: string; data: unknown }) => { writeJson(file, data); return null; },
  readPdfText: ({ file }: { file: string }) => readPdfText(file),
  readProperties: ({ file }: { file: string }) => readProperties(file),
  readText: ({ file }: { file: string }) => readText(file),
  writeText: ({ file, text }: { file: string; text: string }) => { writeText(file, text); return null; },
  readYaml: ({ file }: { file: string }) => readYaml(file),
  fileExists: ({ file }: { file: string }) => fileExists(file),
  newestFile: ({ folder }: { folder: string }) => newestFile(folder) ?? null,
  waitForFile: ({ file, timeoutMs }: { file: string; timeoutMs?: number }) => waitForFile(file, timeoutMs),
};
