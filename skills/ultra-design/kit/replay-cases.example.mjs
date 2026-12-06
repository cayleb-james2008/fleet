// replay-cases.example.mjs: the cases file for kit/replay.mjs. Worked example = the Ergon cases from the 2026-11-20 step 9
// review (Ergon's "Today's paper"). Copy it next to your app, keep the shapes, replace the routes, selectors and words.
// Each case: { name, path?, routes: [[glob or (url) => bool, handler]], act?: async (p, h) => {}, check?: async (p, h) =>
// true | 'what is wrong', shot?: true }. h = { LONG, json, patch, malformed, down, overflowing, has } (see replay.mjs).
// One case per worst case a reviewer reproduced, plus the words each failure state must say; the generic checks
// (no page error, not blank, no "undefined"/"NaN", nothing past the viewport, every mock fired) run on every case anyway.
export default ({ LONG, patch, malformed, down, overflowing, has }) => [
  // Null and wrong-type fields in a list the page maps over.
  { name: 'null and numeric person names do not blank the page',
    routes: [['**/api/people', patch(j => ({ ...j, people: [...j.people, { id: 'n1', name: null, role: null }, { id: 'n2', name: 42, role: '' }] }))]],
    check: async p => (await p.locator('main h1').count()) === 1 || 'no headline' },
  // Long unbroken tokens (a file name, a task title) in the lead band and the list.
  { name: 'long unbroken decision and task titles stay in their boxes', shot: true,
    routes: [
      ['**/api/decisions', patch(j => ({ decisions: j.decisions.map(d => ({ ...d, summary: 'Delete ' + LONG + '.txt' })) }))],
      ['**/api/brief', patch(j => ({ ...j, finished: j.finished.map(f => ({ ...f, task: 'Task ' + LONG })) }))]],
    check: async p => (await overflowing(p, '#lead-h, main ol p')) === 0 || 'text wider than its box' },
  // The failure state must say so, for a body that does not parse and for a server that does not answer.
  { name: 'malformed brief says the paper could not be loaded', routes: [['**/api/brief', malformed]],
    check: async p => (await has(p, "Today's paper could not be loaded")) || 'no error words' },
  { name: 'unreachable brief says the paper could not be loaded', routes: [['**/api/brief', down]],
    check: async p => (await has(p, "Today's paper could not be loaded")) || 'no error words' },
  // A different kind of record must get its own words and buttons.
  { name: 'a question decision says the answer is recorded and offers Decline',
    routes: [['**/api/decisions', patch(j => ({ decisions: j.decisions.map(d => ({ ...d, kind: 'question', summary: 'Use the new supplier list?' })) }))]],
    check: async p => {
      const band = await p.locator('section[aria-labelledby=lead-h]').innerText()
      if (!/recorded/.test(band) || /went ahead/.test(band)) return 'band words: ' + band.slice(0, 80)
      return (await p.getByRole('button', { name: 'Decline', exact: true }).count()) === 1 || 'no Decline button'
    } },
]
