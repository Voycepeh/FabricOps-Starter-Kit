import fs from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import assert from 'node:assert/strict';

const url = new URL('../src/trusted/film.js', import.meta.url);
const require = createRequire(url);
const source = fs.readFileSync(url, 'utf8');
const {outputText} = ts.transpileModule(source, {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true},
});
const module = {exports: {}};
// Evaluate our local, version-controlled frame generator and its JSON imports.
new Function('require', 'module', 'exports', outputText)(require, module, module.exports);
const {frame} = module.exports;
const chapters = require('./chapters.json');
const end = chapters.at(-1);
const count = Math.ceil(end * 24);
assert.equal(chapters.length, 9);
assert.equal(count, 7774);
for (let i = 0; i < count; i++) {
  const t = Math.min(i / 24, end - .001);
  const svg = frame(t); // also throws if five focal elements are exceeded
  assert.ok(svg.startsWith('<svg') && svg.endsWith('</svg>'), 'bad SVG at frame ' + i);
  assert.ok(!svg.includes('NaN'), 'NaN at frame ' + i);
}
const catalog = JSON.parse(fs.readFileSync(new URL('../vendor/opus/catalog.json', import.meta.url)));
assert.equal(catalog.length, 617);
for (const id of ['flow-diagram', 'logo-reveal-lines']) assert.ok(catalog.some(m => m.id === id));
console.log(`Trusted Data: ${count} SVG frames and ${catalog.length} catalogue entries verified.`);
