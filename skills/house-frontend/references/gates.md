# Gates

Two moments: the closing gates and the polish pass (sections 1 to 6, 9 and 10), and before it ships (section 7). The order is one: when he is present, first renders, his look, then the polish pass (section 10); when nobody is present, the polish pass runs before the hand-over and the pictures are listed as awaiting his look. His eye is the last judge on looks (section 8). A model can fail a screen on a check; it cannot pass one on looks.

Write the result of every section in the hand-over, with a "Not checked" list. An unchecked case that is named is honest; an unchecked case that is silent is a false pass.

## 1. The starter's render check & product mode (`1b`)

Moved to [`references/render-check-gates.md`](render-check-gates.md) to keep each reference under the file-size cap: covers the starter bench checks, `1b` product mode (`role-coverage`, `first fold`, `nothing inert`, `S1–S7` spacing rules, `A1` every control answers, `M1` one motion source), `.shots/` screenshot opening, and explicit non-checks.

## 2. The interface floor

From `build-and-verify/references/interfaces.md`, kept as numbers so a check can use them. If a project's own design system sets stricter ones, those win.

Run on the rendered page at **320, 390 and 1440** CSS pixels wide, once with default motion and once with `prefers-reduced-motion: reduce`, with worst-case data: long names, empty lists, no avatar, 99+ counts, a very long id.

| Check | Bar |
|---|---|
| Console | no errors |
| Width | never wider than the viewport; no text cut off by a box that hides overflow |
| Contrast | text under 24 px (under 18.66 bold): 4.5 to 1, placeholders included. Larger text, focus rings, and any edge or icon that is the only way to see a control: 3 to 1 |
| Targets | at least 24 by 24 CSS px (links inside a sentence exempt); at least 44 by 44 at 320 and 390 wide |
| Keyboard | every control reachable and usable by keyboard, visible focus ring, logical order, inputs labelled, Escape closes dialogs and drawers |
| States | each control and each data view has default, hover, focus, pressed, disabled, loading, empty and error as they apply |
| Transitions | computed transitions never on `all` or on width, height, margin, padding, top, left; no `ease-in` alone; nothing scales from zero (`scale(0)`); no scale on hover; hover gated inside `@media (hover: hover) and (pointer: fine)`; zero first-load reveal lag on app UI; no endless animation except a named loading indicator or live status |
| Reduced motion | in the reduced run nothing travels (`prefers-reduced-motion: reduce` keeps gentle opacity/color, drops movement) |
| Browser surfaces | `::selection`, `caret-color`, custom 6px subtle scrollbars, `focus-visible` 2px offset rings, and `font-variant-numeric: tabular-nums` are all themed from `tokens.css` |
| Anti-slop & v2.0 rules | monochrome ink primary actions (`#111318` / `#F3F4F6`, never loud `#2563EB` blue slabs everywhere; accent reserved for focus/selection/links/live); distinct material world (`claude` / `codex` / `studio` / `terminal`); zero 2x2 starter grids with pastel badges, zero card-in-card nesting, zero duplicate CTAs, zero fake numbered steppers, zero tracked ALL-CAPS eyebrows, zero middle-dot meta strings, zero `->` glued to buttons, zero forced right sidebars cluttering empty start states, zero unthemed white Sonner toasts on dark mode; `#67` Settings-only theme switch; `#155` zero `"Rune"` jargon |
| User text | never rendered as markup |

How to check: a small Playwright script run against the built `dist/` (the render check's server code can be reused), reading computed styles. Contrast and target size can be computed from the DOM; do the keyboard pass with real key presses (Tab, Shift-Tab, Enter, Escape) and look at where focus lands.

## 3. Known gaps in the copied libraries and tokens

Found when the starter was built and read. They are real; do not ship over them silently. Fix them in your project, or write the override and its reason in the hand-over. Items marked "owner" are looks-versus-floor choices (`references/reconcile.md`).

- `transition-all` is left only in `components/kibo-ui/avatar-stack/index.tsx`, inside `animate`, which is off and unused. The starter already fixed Kanban and Tremor Progress Circle; if you re-copy either from the registry, change it again.
- Text contrast of the tokens as they are now (computed from `tokens.css`; `python3 -I skill/scripts/check-contrast.py` recomputes it and fails if this section or `references/reconcile.md` item 13 states other figures). Light theme: the Operations tag 5.43, the mint tag 4.84, count-chip text (`--ink-2` on `--track`) 4.69 and the Active pill 4.54 all pass 4.5 to 1; the first three were darkened from the kit's measured values (Operations, Social media and avatar-sky text to `#1a56d6`, mint text to `#087565`, `--ink-2` to `#616a81`). `--ink-3`, used for placeholders and the uppercase section labels, was the fourth and is now darkened too: the kit's measured `#858c9d` was 3.37 on white and 3.14 on the board tint; `#6c717f` is 4.88 on white and 4.54 on the board tint (a change from the kit's measured grey, marked for the owner in `reconcile.md` item 13). Dark theme: `--ink-3` is 4.85 on the surface and passes (the script also fails if it drops under 4.5 on the board); the dark search field sits on a lighter fill than the surface (`#1d2027`), where `--ink-3` is 4.59, and `starter/scripts/render-check.mjs` measures the placeholder there in the browser; `--disabled` is 2.13, which is allowed for disabled controls only. A new tag, pill or avatar colour must be computed against its fill; if you must keep a lower value, override it in the project and log the number and reason in the hand-over. Owner to confirm the `--ink-3` change.
- `--success-foreground`, the text of the COSS success badge, was the Active pill text `#087d58` and measured 4.49 to 1 on the badge's fill (success at 8 percent over white); the render check's contrast sweep caught it on the bench and it is now `#067a54` (4.68). The COSS avatar group's "+2" count used `text-muted-foreground` (4.35 on its fill) and now uses `text-ink`. Both are recorded in `starter/STACK.lock.md` and `tokens.css`.
- `--icon` (3.46 on white) is fine for icons next to a label (3 to 1) but not for an icon that is the only signal.
- The starter uses `Badge` sizes that rely on `sm:` breakpoints for height; check the target size at 390 for any chip that is clickable.
- Kibo's keyboard drag was changed to the D key. The render check drives it with real key presses in headless Chromium and sees the card change column; a person using a screen reader has not tried it. Test it before shipping a board for such users.

## 4. Text sizes

His rule: text at 8 to 13 px was "TOO SMALL".

- Body, rows, tabs: 14 px or more (`text-sm`). Card titles and row labels 15 (`text-ui`). Page title 20. Stat number 28.
- Nothing a person reads is under 12 px (`text-xs`): tags, descriptions, kbd chips, count chips, uppercase labels. SPEC's 11 px and 9 px values are raised to 12 in `tokens.css`.
- Weights 400 and 500 only in app UI.
- Check: the render check fails body under 14 and any visible text under 12. Also grep copied parts for `text-[` with a value under 12 and for `.625rem`. The COSS badge had one (fixed).
- Ids, model names, times, counts and figures are Geist Mono with tabular numbers; prose is never mono.

## 5. Pictures for him

He reads a picture as his live system (rule 7 in `SKILL.md`).

- A picture shows his real configuration and data, or says "example data" inside the image. The bench holds no data at all, only neutral words and numbers. Any screen built on invented data carries the label in its first row, in the page flow, so a full-page capture cannot cover content with it.
- Invented models, prices, names and statuses belong in checks, never in pictures he sees. If a harness has a scene that mirrors the live setup, render from that one.
- Open every picture you cite. Check theme, width, state and data. A screenshot of the wrong theme or the wrong state is a confident false pass.
- Capture after the page settles (the starter waits 1.2 s for numbers to roll). Capture the whole page.
- If he reacts to something in a picture, check the live system first and answer from the live facts.
- Send as files, light and dark, at 1440 and 390, with the data source named.

## 6. The unslop review

Runs after the screen renders and the sections above pass, as the first half of the polish pass (section 10). It is `<author-machine>/UNSLOP-REVIEW-GATE.md`, condensed in `build-and-verify/references/interfaces.md`.

1. A **fresh pair of eyes** (an agent or session that did not build the screen) looks at the rendered screens and lists every machine-made sign with its location. The builder's own "looks good" never closes it. If you cannot start another agent, do not review your own screen in its place: write `unslop review not done` in the hand-over.
2. No signs: say so and change nothing. A few isolated signs: fix only those, keep palette, type and layout. Many: nine ordered passes across the whole screen, one commit each: spacing, colour, icons, copy, type, layout, details, visuals, motion.
3. Add the judge question: "would this screen still fit another product's name?" A bare grey page fails it as surely as a gaudy one. Add one for this skill: "is any card text-only?"
4. Where the review flags something the house look uses on purpose, it is a Reflex item, overridable with a logged reason. The ones that come up:
   - uppercase, tracked 12 px section labels (SPEC)
   - pill badges (tags, count chips)
   - a sparkline inside a stat tile
   - the Texture Button gradient
   - monospace for ids, times, counts and model names
   - small `+N` and `New` chips
   Write each override and its reason in the hand-over. Floor items (invented vanity numbers, animation on keyboard or hundred-a-day actions, off-token colours, missing states, "reads as 2023 slop AI design") have no override.
5. Redesign of an existing screen: record its links, fields, handlers and headings before you start and check that none went missing afterwards.

## 7. Before it ships

- Performance, measured on the rendered build, never judged from code: lab run on the measuring tool's default mobile profile, median of three, labelled lab: largest paint within 2.5 s, layout shift within 0.1, total blocking time within 200 ms. For apps the fleet builds, the 2 Nov owner ruling also applies (`FRONTEND-LIBRARY.md` section 6, gate 4): cold and warm load against the surface's threshold, primary flows profiled, realistic data volume. The starter's JS bundle is about 1.4 MB before gzip (415 kB gzipped), because the bench holds every part; a real app holds only the parts it uses, and should still split it for a public app.
- Fleet builds also run the fleet's Frontend Reference Gate and the Polish + UX standard (plan before code, REHEARSAL.md with a "Not checked" list, the four UX checks, Nox grades first). This skill supplies the parts and the method; those supply the records. See `references/reconcile.md`.
- Licences: every library's notice is kept (Tremor Apache-2.0 text in `THIRD-PARTY-LICENSES/`, Geist OFL texts in `public/fonts/`, MIT notices for the rest). `STACK.lock.md` is current.
- No literal colours outside `tokens.css` (grep for `#` hex and `rgb(` in `src/` outside the token file and the copied libraries), no gradients other than the four recorded exceptions (`references/reconcile.md` items 9 and 17): the Texture Button, Spotlight under the pointer on something that opens, and Text Shimmer and Border Trail on live work only, no `transition-all` in your own code, no motion value outside `src/motion.ts` and the tokens (M1).
- Pinned versions in the lockfile; `npm ci --ignore-scripts` works from clean.

## 8. His grade

He opens the rendered page live and judges looks: does it match the Square UI feel, are the animations no longer underwhelming, is anything boring or basic. His words in the hand-over, quoted. A model passes a `judge` condition only with an example pair beside it; it cannot pass "looks right to the owner".

Order of looks he has already settled (do not reopen): light default, calm; not a restrained dark redesign; not text-only cards; not midnight blue; Geist and Geist Mono; Square UI main.

## 9. The arrangement is yours: the comparison gate

His words of 10 Nov (`SKILL.md` rules 11 and 12): the arrangement is never a reference's and never a copy of anything in the starter. This gate is the check for `SKILL.md` step 4 and the one BAR condition 14 names.

1. Write the region map of your screen in one line (`references/composing.md` section 1), before the first render.
2. Write the region map of every reference you looked at in one line each, and of the bench and the optional house pieces you used.
3. Compare, region by region, in order and in proportion. If yours matches any, change it until it matches none, then write "matches none of: ..." in the hand-over with the names.
4. A fresh reviewer is shown the reference pictures and your pictures and compares them the same way. If you cannot start another agent, write `uniqueness review not done` in the hand-over.
5. An arrangement that is the Square UI preview's (an icon rail, a project sidebar with a user card at its foot, a tab row, a board of columns) fails whatever else is true. So do the other two that fail on sight: an alert banner over a big list with a right rail of cards, and a sidebar with tabs and a board; and so does the starter's own bench as a layout. A first screen whose main region is rows of identical cards has no hero (`references/composing.md` section 1, question 3); a fresh reviewer fails it. No script decides this one, only the first-fold and role-coverage scripts catch what it leaves behind. So does one that is a house piece's example moved over unchanged. The check cannot be passed by changing the words.

## 10. Spacing rules and the polish pass

His words of 10 Nov, 10:33 EST (`SKILL.md` rule 14): spacing is measured, and when the first renders are done a fresh pair of eyes polishes. Rule 15 (10:34 EST) adds the two rules next to them, A1 and M1; rule 16 (12:21 EST) adds S7.

**What the script decides** (`scripts/product-rules.mjs` and `scripts/motion-source.mjs`, section 1b; the render check runs them in product mode): S1 clipped beside empty, S2 hollow box, S3 one rhythm for one kind, S4 edges line up, S5 text has room, A1 every control answers, M1 one source for motion values; and, added after the first polish pass (the record at the end of this section), S6 a fixed dock or bar does not cover content at laptop heights and S7 a label sits in the middle of its control. Each is a pass or a fail with the numbers on the line. The thresholds are starting values. If a rule fires on something that is right, write why it is right and narrow the rule in general terms in the script and in section 1b; never loosen it to pass and never name the example.

**What a reviewer still looks at**, because no script decides it: the dark theme, 320 wide and laptop heights; controls below the fold, in sheets and on the phone (A1 covers only the first screenful at 1440 by 900, light, with normal motion); the one height that controls in one row share; optical alignment (an icon that measures centred and looks low, two edges within 1 px that still read as off); the rhythm of text (line length, leading, where a paragraph breaks, one size step between neighbours); density (a screenful that feels packed or empty although no box is hollow); proportions; and whether a hover or a motion suits its cause (A1 only asks that there is an answer). The spacing rules run in the light theme at 1440 by 900 and 390 by 844 only; the list above is what a person looks at instead.

**The polish pass** (`SKILL.md` step 8). When he is present it comes after the first renders and his look at them (step 5); when nobody is present it runs before the hand-over and the pictures are listed as awaiting his look:

1. A fresh agent runs the unslop review of section 6 over the rendered screen.
2. A second fresh agent runs `impeccable` and `design-taste-frontend` (the anti-AI-design skills installed on this machine) over the same pictures and the live page: hierarchy, type, colour, spacing, motion, copy, and their lists of machine-made signs.
3. Neither is given the builder's notes. Each lists every finding with its place.
4. The builder reproduces each finding before fixing it: a number from a rule line, a measurement, a picture or a failing check. A finding that does not reproduce is dropped, and the hand-over says so.
5. Fix, run section 1 again, and write each finding and its fix in the hand-over. A finding that would change the look he settled (section 8) is listed for him and not changed.
6. If a second agent cannot be started, write `unslop review not done` or `polish review not done`; do not review your own screen in its place.

**What the first polish pass caught (10 Nov 2026, the fleet screen).** Three fresh reviewers, and a fourth who reproduced each finding, read the screen that had passed the scripts and found the following; the screen was then fixed. It is what such a pass is for.

- a fixed dock covered the health band and the belt at 1366 by 768, 1280 by 720 and 1536 by 864 (the scripts checked 1440 by 900 only; rule S6 now covers it);
- a provider's raw error reply shown as content, with an account name and a link in it;
- five markers pulsing in step, for ever, over a capture that was hours old (now one ripple when a ticket moves, and no loop);
- sentences at 12 px;
- a hover light too faint to see;
- red used four times in one card for one fact;
- clock times with no day across midnight;
- a count that did not say what it counted;
- a focus ring that never showed;
- a label 8 px off the centre of its pill (`SKILL.md` rule 16, rule S7).
