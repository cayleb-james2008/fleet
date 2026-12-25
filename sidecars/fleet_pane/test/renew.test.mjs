import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { renewWhenOld } from '../renew.mjs';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const long = new Date(Date.now() - 3_600_000);

function code(t) {
  const folder = mkdtempSync(join(tmpdir(), 'renew-'));
  mkdirSync(join(folder, 'dist'));
  for (const name of ['a.mjs', 'dist/index.html']) {
    writeFileSync(join(folder, name), '');
    utimesSync(join(folder, name), long, long);
  }
  t.after(() => rmSync(folder, { recursive: true, force: true }));
  return folder;
}

test('starts again once after an update, and only while nobody looks', async (t) => {
  const folder = code(t);
  let count = 0;
  let looking = true;
  const timer = renewWhenOld({ folder, every: 20, watched: () => looking, again: () => (count += 1) });
  t.after(() => clearInterval(timer));
  timer.ref();
  await sleep(80);
  assert.equal(count, 0, 'nothing changed');
  writeFileSync(join(folder, 'a.mjs'), '// new');
  await sleep(120);
  assert.equal(count, 0, 'somebody looks');
  looking = false;
  await sleep(120);
  assert.equal(count, 1);
});

test('the same process runs the new code', { skip: !process.execve }, async (t) => {
  const folder = code(t);
  const main = join(folder, 'main.mjs');
  const body = (word) => `import { renewWhenOld } from ${JSON.stringify(new URL('../renew.mjs', import.meta.url).href)};
renewWhenOld({ folder: ${JSON.stringify(folder)}, every: 50, watched: () => false }).ref();
console.log('${word}', process.pid, process.argv[2]);`;
  writeFileSync(main, body('old'));
  const child = spawn(process.execPath, [main, '--standalone']);
  t.after(() => child.kill());
  let out = '';
  child.stdout.on('data', (chunk) => (out += chunk));
  while (!out.includes('\n')) await sleep(20);
  writeFileSync(main, body('new'));
  for (let i = 0; i < 200 && !out.includes('new'); i += 1) await sleep(20);
  assert.equal(out, `old ${child.pid} --standalone\nnew ${child.pid} --standalone\n`);
});