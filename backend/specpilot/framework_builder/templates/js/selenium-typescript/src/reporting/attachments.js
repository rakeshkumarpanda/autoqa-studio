const fs = require('node:fs');
const path = require('node:path');
const { config } = require('../config/config');
const { testId } = require('./results-writer');

/** Files saved during a test (screenshots, logs), kept per test and attempt for the report. */

const saved = new Map ();

function attachmentKey(fullTitle, attempt) {
  return `${fullTitle}#${attempt}`;
}

/** Saves a file into reports/attachments/<test>/ and links it to the test attempt. */
function attach(fullTitle, attempt, name, body, type = 'image/png') {
  try {
    const id = testId(fullTitle);
    const folder = path.join(path.resolve(config.reportDir), 'attachments', id);
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, `${attempt}-${name}`);
    fs.writeFileSync(file, body);
    const key = attachmentKey(fullTitle, attempt);
    saved.set(key, [...(saved.get(key) || []), { name, type, path: `attachments/${id}/${attempt}-${name}` }]);
  } catch {
    // A missing attachment must never fail a test.
  }
}

function attachmentsFor(fullTitle, attempt) {
  return saved.get(attachmentKey(fullTitle, attempt)) || [];
}

module.exports = { attachmentKey, attach, attachmentsFor };
