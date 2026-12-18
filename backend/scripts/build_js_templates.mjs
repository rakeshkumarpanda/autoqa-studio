// Makes the JavaScript framework templates from the TypeScript ones, so both stay the same.
// Run after changing a TypeScript template:  node backend/scripts/build_js_templates.mjs
// Needs Node 22.13 or later (module.stripTypeScriptTypes).
import fs from 'node:fs';
import path from 'node:path';
import { stripTypeScriptTypes } from 'node:module';
import { fileURLToPath } from 'node:url';

process.removeAllListeners('warning');
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'specpilot', 'framework_builder', 'templates');
const SOURCES = ['ts-common', 'playwright-typescript', 'selenium-typescript', 'cypress-typescript'];
const KEYWORDS = new Set(['if', 'for', 'while', 'switch', 'catch', 'function', 'return', 'await', 'typeof', 'new', 'async', 'of', 'in', 'and', 'or']);

function tidy(code, original) {
  const source = original.split('\n');
  const lines = code.split('\n').map((line, i) => {
    let out = line.replace(/\s+$/, '');
    const trimmed = out.trimStart();
    if (trimmed.startsWith('*') || trimmed.startsWith('//') || trimmed.startsWith('/*')) return out;
    const indent = (source[i] || '').match(/^\s*/)[0];
    let body = out.trimStart();
    body = body.replace(/(\S) {2,}(?=\S)/g, '$1 ');
    body = body.replace(/ +([,;)\]])/g, '$1').replace(/\( +/g, '(').replace(/ +$/g, '');
    body = body.replace(/^(async )?(\w+) \(/, (m, a, name) => (KEYWORDS.has(name) ? m : `${a || ''}${name}(`));
    body = body.replace(/function (\w+) \(/g, 'function $1(');
    body = body.replace(/(\w) = \(\{\}\)/g, '$1 = ({})');
    return indent + body;
  });
  return lines.join('\n').replace(/\n{3,}/g, '\n\n').replace(/^\n+/, '');
}

function toCommonJs(code) {
  const exported = [];
  let defaultExport = null;
  code = code.replace(/^import \* as (\w+) from ('[^']+');$/gm, 'const $1 = require($2);');
  code = code.replace(/^import (\w+) from ('[^']+');$/gm, 'const $1 = require($2);');
  code = code.replace(/^import \{([^}]*)\} from ('[^']+');$/gm, (m, names, mod) => {
    const list = names.split(',').map((n) => n.trim()).filter(Boolean).map((n) => n.replace(/\s+as\s+/, ': '));
    return list.length ? `const { ${list.join(', ')} } = require(${mod});` : '';
  });
  code = code.replace(/^import ('[^']+');$/gm, 'require($1);');
  code = code.replace(/^export default class (\w+)/gm, (m, name) => { defaultExport = name; return `class ${name}`; });
  code = code.replace(/^export default /gm, 'module.exports = ');
  code = code.replace(/^export (async function|function|class|const|let) (\w+)/gm, (m, kind, name) => { exported.push(name); return `${kind} ${name}`; });
  code = code.replace(/^export \{([^}]*)\};?$/gm, (m, names) => { names.split(',').map((n) => n.trim()).filter(Boolean).forEach((n) => exported.push(n)); return ''; });
  code = code.replace(/(['"`][^'"`\n]*?)\.ts(['"`])/g, (m, a, b) => (/\.d$/.test(a) ? m : `${a}.js${b}`));
  code = code.trimEnd() + '\n';
  if (defaultExport) code += `\nmodule.exports = ${defaultExport};\n`;
  if (exported.length) code += `\nmodule.exports = { ${[...new Set(exported)].join(', ')} };\n`;
  return code;
}

function convertDir(name) {
  const src = path.join(root, name);
  if (!fs.existsSync(src)) return;
  const dest = path.join(root, 'js', name);
  fs.rmSync(dest, { recursive: true, force: true });
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const from = path.join(dir, entry.name);
      if (entry.isDirectory()) { walk(from); continue; }
      const rel = path.relative(src, from);
      let target = path.join(dest, rel);
      let text = fs.readFileSync(from, 'utf8');
      if (entry.name.endsWith('.ts') && !entry.name.endsWith('.d.ts')) {
        target = target.replace(/\.ts$/, '.js');
        text = toCommonJs(tidy(stripTypeScriptTypes(text, { mode: 'strip' }), text));
      } else if (entry.name.endsWith('.d.ts')) {
        continue;
      } else {
        text = text.replace(/\.ts\b/g, '.js');
      }
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.writeFileSync(target, text);
    }
  };
  walk(src);
  console.log(`js/${name}`);
}

SOURCES.forEach(convertDir);
