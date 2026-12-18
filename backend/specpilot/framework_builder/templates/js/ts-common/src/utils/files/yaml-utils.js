const fs = require('node:fs');
const path = require('node:path');
const YAML = require('yaml');

/** Read and write YAML files. */
function readYaml(file) {
  return YAML.parse(fs.readFileSync(file, 'utf8'));
}

function writeYaml(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, YAML.stringify(data), 'utf8');
}

module.exports = { readYaml, writeYaml };
