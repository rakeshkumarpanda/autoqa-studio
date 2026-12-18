const { readCsv, writeCsv } = require('../utils/files/csv-utils');
const { readExcel, writeExcel } = require('../utils/files/excel-utils');
const { readJson, writeJson } = require('../utils/files/json-utils');
const { readPdfText } = require('../utils/files/pdf-utils');
const { readProperties } = require('../utils/files/properties-utils');
const { readText, writeText } = require('../utils/files/txt-utils');
const { readYaml } = require('../utils/files/yaml-utils');
const { fileExists, newestFile, waitForFile } = require('../utils/files/folder-utils');

/**
 * File utilities run in Node, outside the browser. Tests call them with cy.task, for example:
 *   cy.task('readExcel', { file: 'test-data/users.xlsx' }).then((rows) => { ... })
 *   cy.task('readPdfText', { file: 'downloads/invoice.pdf' }).should('contain', 'Total')
 * A task must return a value, so writers return null.
 */
const fileTasks = {
  readCsv: ({ file }) => readCsv(file),
  writeCsv: ({ file, rows }) => { writeCsv(file, rows); return null; },
  readExcel: ({ file, sheet }) => readExcel(file, sheet),
  writeExcel: async ({ file, rows }) => { await writeExcel(file, rows); return null; },
  readJson: ({ file }) => readJson(file),
  writeJson: ({ file, data }) => { writeJson(file, data); return null; },
  readPdfText: ({ file }) => readPdfText(file),
  readProperties: ({ file }) => readProperties(file),
  readText: ({ file }) => readText(file),
  writeText: ({ file, text }) => { writeText(file, text); return null; },
  readYaml: ({ file }) => readYaml(file),
  fileExists: ({ file }) => fileExists(file),
  newestFile: ({ folder }) => newestFile(folder) ?? null,
  waitForFile: ({ file, timeoutMs }) => waitForFile(file, timeoutMs),
};

module.exports = { fileTasks };
