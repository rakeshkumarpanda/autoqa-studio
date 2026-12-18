const fs = require('node:fs');
const path = require('node:path');

/** Read and write plain text files. */
function readText(file) {
  return fs.readFileSync(file, 'utf8');
}

function readLines(file) {
  return readText(file).split(/\r?\n/).filter((line) => line !== '');
}

function writeText(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, 'utf8');
}

function appendText(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.appendFileSync(file, text, 'utf8');
}

function textContains(file, expected) {
  return readText(file).includes(expected);
}

module.exports = { readText, readLines, writeText, appendText, textContains };
