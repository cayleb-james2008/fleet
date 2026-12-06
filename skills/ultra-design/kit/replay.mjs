// replay.mjs (ultra-design kit, step 9): feed worst-case API data to a running app through browser mocks only (Playwright
// page.route; the app, its server and its data are untouched) and check that it survives, at 1440 and 390.
//
//   CHROME_PATH=<playwright chromium> node replay.mjs <base-url> [cases.mjs] [out-dir]
//
// Two parts run every time:
//   1. The sweep: every same-origin JSON GET the page makes on first load is replayed twice, as a malformed 200 body and as
//      an unreachable server (connection refused). Nothing per app is needed for it.
//   2. The app's cases (optional cases.mjs): the null fields and long unbroken tokens a reviewer reproduced, plus the words
//      each failure state must say. Copy kit/replay-cases.example.mjs next to the app and edit it.
// Every load must pass the generic checks: no uncaught page error, the page is not blank, no visible "undefined", "NaN" or
// "[object Object]", nothing past the right edge of the viewport, no box clipping or scrolling sideways unless its own CSS
// asks for sideways scrolling, every mock it set actually fired. A case's own check returns true, or a string that says
// what is wrong. Exit 1 on any FAIL, and when nothing ran.
// The base URL keeps its query (e.g. ?dataset=fixture) for every case without its own path. Playwright comes from
// $PLAYWRIGHT (path to its index.mjs) or playwright / playwright-core in node_modules under the current folder; Chrome from
// $CHROME_PATH (never /usr/bin/chromium). Before writing a shape guard for a malformed body, read what the app's fetch
// wrapper returns for one (a wrapper that turns a parse error into {} makes "data missing" look like "data empty").
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'

const [base, casesFile, out = 'replay-shots'] = process.argv.slice(2)
if (!base || !/^https?:\/\//.test(base)) { console.error('usage: node replay.mjs <base-url> [cases.mjs] [out-dir]'); process.exit(2) }
const req = createRequire(path.resolve('x')), found = ['playwright', 'playwright-core'].map(m => { try { return req.resolve(m) } catch { return '' } }).find(Boolean)
if (!process.env.PLAYWRIGHT && !found) { console.error('Playwright not found: set PLAYWRIGHT=<.../node_modules/playwright/index.mjs> or run from a folder whose node_modules has playwright or playwright-core'); process.exit(2) }
const pw = await import(pathToFileURL(process.env.PLAYWRIGHT || found).href)
const browser = await (pw.chromium || pw.default.chromium).launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined })
const WAIT = 2000

const LONG = 'x'.repeat(260)
const h = {
  LONG,
  json: (r, body, status = 200) => r.fulfill({ status, contentType: 'application/json', body: typeof body === 'string' ? body : JSON.stringify(body) }),
  // patch(fn): fetch the real reply and change it. It sends the real request, so use it on GETs; answer writes with json().
  patch: fn => async r => { const res = await r.fetch(); r.fulfill({ response: res, body: JSON.stringify(fn(await res.json())) }) },
  malformed: r => r.fulfill({ status: 200, contentType: 'application/json', body: '{"items": [tr' }),
  down: r => r.abort('connectionrefused'),
  // overflowing(p, sel): how many matches are wider than their own box. Throws when nothing matches, so a stale selector fails.
  overflowing: async (p, sel) => {
    const n = await p.evaluate(s => { const els = [...document.querySelectorAll(s)]; return els.length ? els.filter(e => e.scrollWidth > e.clientWidth + 1).length : -1 }, sel)
    if (n < 0) throw new Error(`selector matched nothing: ${sel}`)
    return n
  },
  has: async (p, text) => (await p.getByText(text).count()) > 0,
}

const generic = p => p.evaluate(() => {
  const body = document.body.innerText
  const clipped = [...document.querySelectorAll('body *')].filter(e => {
    const r = e.getBoundingClientRect(); if (!r.width || r.right <= innerWidth + 1) return false
    for (let q = e.parentElement; q; q = q.parentElement) if (getComputedStyle(q).overflowX !== 'visible') return false
    return true
  }).length
  // A box that clips or scrolls sideways when nobody asked it to. A pane with only `overflow-y: auto` computes overflow-x as
  // auto too, so the check above is blind inside it: set overflow-y back to visible for a moment, and if overflow-x falls back
  // to visible, the sideways overflow was not meant (a tab strip with overflow-x: auto keeps it and is skipped). Hidden or
  // clipped content always counts. Ellipsis and line-clamp truncation, and 1px screen-reader boxes, do not.
  const sideways = [...document.querySelectorAll('body *')].filter(e => {
    const s = getComputedStyle(e)
    if (s.overflowX === 'visible' || e.clientWidth <= 1 || e.scrollWidth <= e.clientWidth + 1 || s.textOverflow === 'ellipsis' || s.webkitLineClamp !== 'none') return false
    if (/auto|scroll/.test(s.overflowX)) { const was = e.style.overflowY; e.style.overflowY = 'visible'; const meant = getComputedStyle(e).overflowX !== 'visible'; e.style.overflowY = was; if (meant) return false }
    return true
  }).map(e => `${e.tagName.toLowerCase()}${e.id ? '#' + e.id : ''}.${[...e.classList].slice(0, 2).join('.')} ${e.scrollWidth}>${e.clientWidth}`)
  return { blank: body.trim().length < 20, bad: (body.match(/\bundefined\b|\bNaN\b|\[object Object\]/) || [])[0], clipped, sideways }
})

const results = []
async function run(c, w) {
  const ctx = await browser.newContext({ viewport: { width: w, height: w < 768 ? 844 : 900 } })
  const p = await ctx.newPage(), errs = [], why = []
  p.on('pageerror', e => errs.push(e.message.split('\n')[0]))
  const hits = c.routes.map(() => 0)
  for (const [i, [pat, fn]] of c.routes.entries()) await p.route(pat, r => { hits[i]++; return fn(r) })
  await p.goto(c.path ? new URL(c.path, base).href : base); await p.waitForTimeout(WAIT)
  if (c.act) await c.act(p, h).catch(e => why.push('act threw: ' + e.message.split('\n')[0]))
  const g = await generic(p)
  if (errs.length) why.push('page error: ' + errs.join(' | '))
  hits.forEach((n, i) => n || why.push(`mock never fired: ${c.routes[i][0]}`))
  if (g.blank) why.push('page is blank')
  if (g.bad) why.push(`shows "${g.bad}"`)
  if (g.clipped) why.push(`${g.clipped} element(s) past the viewport`)
  if (g.sideways.length) why.push(`overflows sideways: ${g.sideways.slice(0, 3).join(', ')}`)
  if (c.check) { try { const r = await c.check(p, h); if (r !== true) why.push(r || 'check failed') } catch (e) { why.push('check threw: ' + e.message.split('\n')[0]) } }
  if (c.shot) { fs.mkdirSync(out, { recursive: true }); await p.screenshot({ path: path.join(out, `${c.name.replace(/\W+/g, '-').slice(0, 60)}-${w}.png`), fullPage: true }) }
  await ctx.close()
  results.push(!why.length)
  console.log(`${why.length ? 'FAIL' : 'PASS'} ${w} ${c.name}${why.length ? '  ' + why.join('; ') : ''}`)
}

// First load: which JSON GETs does the page make?
const reads = new Set()
{
  const p = await browser.newPage()
  p.on('response', r => { const u = new URL(r.url()); if (r.request().method() === 'GET' && u.origin === new URL(base).origin && /json/.test(r.headers()['content-type'] || '')) reads.add(u.pathname) })
  await p.goto(base); await p.waitForTimeout(WAIT); await p.close()
}
console.log(`reads on first load: ${[...reads].join(' ') || 'none'}`)
const sweep = [...reads].flatMap(r => [
  { name: `sweep ${r} malformed 200`, routes: [[u => u.pathname === r, h.malformed]] },
  { name: `sweep ${r} unreachable`, routes: [[u => u.pathname === r, h.down]] },
])
const cases = casesFile ? (await import(pathToFileURL(path.resolve(casesFile)).href)).default(h) : []
for (const w of [1440, 390]) for (const c of [...sweep, ...cases]) await run(c, w)
await browser.close()
if (!results.length) { console.log('FAIL nothing ran: the first load made no same-origin JSON GET and no cases file was given'); process.exit(1) }
const failed = results.filter(r => !r).length
console.log(`\n${results.length - failed}/${results.length} pass`)
process.exit(failed ? 1 : 0)
