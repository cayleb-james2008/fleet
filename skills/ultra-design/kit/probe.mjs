// probe.mjs (ultra-design kit, step 8): two checks a screenshot cannot make.
//   1. Theme: the app's OWN Light/Dark switch is clicked, then <html data-theme> must equal what was clicked and the page
//      background must be darker in dark than in light. Each page opens with the browser scheme set to the OPPOSITE theme,
//      so an app that follows prefers-color-scheme and ignores its own switch fails instead of passing on the wrong picture.
//   2. SVG labels (fixed viewBox scaled to its box): every <text> inside its <svg>'s drawn box, no two labels overlapping,
//      and the rendered size (computed font-size x the screen scale of its coordinate system) at least --min-px. Client
//      rects are used, so labels under transformed groups are measured where they are drawn.
// Also fails when a rendered element has class "transition": kit/vite-single-file.ts strips that utility's rule.
//
//   CHROME_PATH=<playwright chromium> node probe.mjs <url> [--click <selector>]... [--svg <selector>] [--fallback <selector>]
//     [--min-px 12] [--widths 1440,1100,900,768] [--light Light] [--dark Dark] [--out probe-shots]
// --click: clicked in order after the theme switch (open the view that holds the svg). --svg: when given, a matching svg must
// be drawn at every width, or --fallback must match a visible element instead (a list shown on narrow screens). Without
// --svg every visible svg with <text> is measured. Default widths stop at 768: on phones the switch usually sits in a drawer,
// and the probe then fails with 'no visible "Dark" switch'. Playwright from $PLAYWRIGHT or playwright(-core) in node_modules here.
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'

const argv = process.argv.slice(2), url = argv.find(a => /^https?:\/\//.test(a)), clicks = []
const opt = { svg: '', fallback: '', 'min-px': '12', widths: '1440,1100,900,768', light: 'Light', dark: 'Dark', out: 'probe-shots' }
for (let i = 0; i < argv.length; i++) {
  const k = argv[i].replace(/^--/, '')
  if (k === 'click') clicks.push(argv[++i]); else if (k in opt) opt[k] = argv[++i]; else if (argv[i] !== url) { console.error(`unknown argument ${argv[i]}`); process.exit(2) }
}
if (!url) { console.error('usage: node probe.mjs <url> [--click <sel>]... [--svg <sel>] [--fallback <sel>] [--min-px 12] [--widths 1440,768]'); process.exit(2) }
const req = createRequire(path.resolve('x')), found = ['playwright', 'playwright-core'].map(m => { try { return req.resolve(m) } catch { return '' } }).find(Boolean)
if (!process.env.PLAYWRIGHT && !found) { console.error('Playwright not found: set PLAYWRIGHT=<.../node_modules/playwright/index.mjs> or run from a folder whose node_modules has playwright or playwright-core'); process.exit(2) }
const pw = await import(pathToFileURL(process.env.PLAYWRIGHT || found).href)
const browser = await (pw.chromium || pw.default.chromium).launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined })
fs.mkdirSync(opt.out, { recursive: true })

const lum = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b
let fails = 0
for (const w of opt.widths.split(',').map(Number)) {
  const bg = {}
  for (const theme of ['light', 'dark']) {
    const p = await browser.newPage({ viewport: { width: w, height: 900 }, colorScheme: theme === 'dark' ? 'light' : 'dark' })
    const why = []
    await p.goto(url); await p.waitForTimeout(800)
    const name = theme === 'dark' ? opt.dark : opt.light
    const sw = p.getByRole('button', { name, exact: true }).or(p.getByRole('radio', { name, exact: true })).filter({ visible: true }).first()
    await sw.click({ timeout: 3000 }).catch(() => why.push(`no visible "${name}" switch`))
    for (const c of clicks) await p.locator(c).first().click({ timeout: 3000 }).catch(() => why.push(`could not click ${c}`))
    await p.waitForTimeout(900)
    const r = await p.evaluate(({ svgSel, fallback, minPx }) => {
      // The page colour as sRGB through a 1px canvas, so oklch(), color() and hex all compare; body first, then <html>.
      const de = document.documentElement, cx = document.createElement('canvas').getContext('2d')
      const srgb = c => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = c; cx.fillRect(0, 0, 1, 1); return [...cx.getImageData(0, 0, 1, 1).data] }
      const painted = [document.body, de].map(e => getComputedStyle(e).backgroundColor), bgc = painted.find(c => srgb(c)[3] > 0) || painted[0]
      const visible = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden' }
      const svgs = [...document.querySelectorAll(svgSel || 'svg')].filter(s => visible(s) && (svgSel || s.querySelector('text')))
      const out = [], overlap = [], small = []
      let labels = 0, minSeen = Infinity
      for (const s of svgs) {
        const box = s.getBoundingClientRect()
        const ts = [...s.querySelectorAll('text')].filter(t => t.textContent.trim() && visible(t))
        const rects = ts.map(t => t.getBoundingClientRect())
        ts.forEach((t, i) => {
          labels++
          const m = t.getScreenCTM(), px = parseFloat(getComputedStyle(t).fontSize) * (m ? Math.hypot(m.a, m.b) : 1)
          minSeen = Math.min(minSeen, px)
          if (px < minPx) small.push(`"${t.textContent.slice(0, 24)}" ${px.toFixed(1)}px`)
          const q = rects[i]
          if (q.left < box.left - 1 || q.right > box.right + 1 || q.top < box.top - 1 || q.bottom > box.bottom + 1) out.push(`"${t.textContent.slice(0, 24)}" right=${(q.right - box.left).toFixed(0)}/${box.width.toFixed(0)}`)
          for (let j = i + 1; j < ts.length; j++) {
            const o = rects[j], x = Math.min(q.right, o.right) - Math.max(q.left, o.left), y = Math.min(q.bottom, o.bottom) - Math.max(q.top, o.top)
            if (x > 1 && y > 1) overlap.push(`"${t.textContent.slice(0, 16)}" x "${ts[j].textContent.slice(0, 16)}"`)
          }
        })
      }
      return {
        theme: de.dataset.theme || '', bg: bgc, rgb: srgb(bgc), transition: document.querySelectorAll('.transition').length,
        svgs: svgs.length, labels, minPx: labels ? +minSeen.toFixed(1) : null, out, overlap, small,
        fallback: fallback ? [...document.querySelectorAll(fallback)].filter(visible).length : 0,
      }
    }, { svgSel: opt.svg, fallback: opt.fallback, minPx: +opt['min-px'] })
    bg[theme] = lum(r.rgb)
    if (r.theme !== theme) why.push(`clicked ${theme} but <html data-theme="${r.theme}">`)
    if (r.transition) why.push(`${r.transition} element(s) with class "transition" (the single-file plugin strips that rule)`)
    if (opt.svg && !r.svgs && !r.fallback) why.push(`no ${opt.svg} drawn and ${opt.fallback ? `no visible ${opt.fallback}` : 'no --fallback given'}`)
    if (opt.svg && r.svgs && !r.labels) why.push(`${opt.svg} is drawn but has no <text> labels to measure`)
    if (r.out.length) why.push(`labels outside their svg: ${r.out.join(', ')}`)
    if (r.overlap.length) why.push(`labels overlap: ${r.overlap.slice(0, 5).join(', ')}${r.overlap.length > 5 ? ` (+${r.overlap.length - 5})` : ''}`)
    if (r.small.length) why.push(`labels under ${opt['min-px']}px: ${r.small.slice(0, 5).join(', ')}`)
    await p.screenshot({ path: path.join(opt.out, `probe-${w}-${theme}.png`), fullPage: true })
    await p.close()
    if (why.length) fails++
    console.log(`${why.length ? 'FAIL' : 'ok  '} ${w} ${theme} [data-theme=${r.theme}] bg ${r.bg}; svg ${r.svgs ? `${r.svgs} drawn, ${r.labels} labels, smallest ${r.minPx}px` : `not drawn${opt.fallback ? `, fallback ${r.fallback}` : ''}`}${why.length ? '  ' + why.join('; ') : ''}`)
  }
  if (!(bg.dark < bg.light)) { fails++; console.log(`FAIL ${w} the dark background is not darker than the light one (${bg.dark.toFixed(0)} vs ${bg.light.toFixed(0)})`) }
}
await browser.close()
console.log(fails ? `FAIL ${fails}` : 'PASS'); process.exit(fails ? 1 : 0)
