const fs = require('node:fs');
const path = require('node:path');

/** Read and write JSON test data. */
function readJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function writeJson(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`, 'utf8');
}

/** Reads one value by a dotted path, for example valueAt(data, 'users.0.email'). */
function valueAt(data, dottedPath) {
  return dottedPath.split('.').reduce ((node, key) => {
    if (node === null || node === undefined) return undefined;
    return (node)[key];
  }, data);
}

/** Reads test-data/<name>.json. */
function testData(name) {
  return readJson (path.join(process.cwd(), 'test-data', name.endsWith('.json') ? name : `${name}.json`));
}

module.exports = { readJson, writeJson, valueAt, testData };
