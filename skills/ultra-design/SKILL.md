---
name: ultra-design
description: "Consolidated Marketing, Portfolio, Landing & Brand Redesign ('version 2') workflow skill. Runs modern-web-guidance first, fixed 9-step single-shot execution, dynamic performative sourcing, folded anti-slop floor, and mandatory deterministic gates (detect.js, sloplint.mjs, probe/replay)."
---

> Paths: `<skills>/` is the folder that holds this skill's folder. `<packs>/` is the optional external tool library (`$HARNESS_PACKS`, default `~/.skill-library`). If a gate tool is absent, report that gate as not run. `<author-machine>/` marks evidence that exists only on the author's computer.

# Ultra Design: Consolidated Site & Brand Redesign Workflow

The ONE consolidated workflow for **marketing pages, launches, portfolios, creative experiences, and brand site redesigns ("version 2")**. (For logged-in product UIs, dashboards, workbenches, tables, and settings, use `house-frontend`.)

Run every step in order in a **single-shot pass** — iterate internally against the deterministic gates and deliver ONE finished result without asking the owner for intermediate rounds.

**A "version 2" brand redesign** means a new art-directed site built strictly from the brand's real material (their real copy facts, products, photos, logo, and brand palette), better than their incumbent site — never a layout clone, never an invented brand, and kept local/private until the owner chooses to deploy.

## Pre-Flight (Mandatory Before Step 1)

1. **`modern-web-guidance` FIRST:** Before writing any HTML, CSS, or client-JS, run `npx -y modern-web-guidance@latest search "<topic>"` -> `retrieve` -> verify -> disclose. Do not rely on stale web API patterns.
2. **Mode & Context Read:** Classify the surface (`Persuade` landing/marketing, `Experience` portfolio/showcase, `Read` editorial, or `Redesign — Preserve vs. Overhaul`), check `DESIGN.md` / `PRODUCT.md` / existing tokens if present, and read [`references/anti-slop-floor.md`](references/anti-slop-floor.md) before any UI edit.

## The Fixed 9-Step Single-Shot Workflow

Each step produces its concrete artifact before moving to the next:

1. **Real Material** -> `work/inventory.md`, `work/raw/`, `assets/img/`, `work/contact-*.png`
   - Fetch real pages, product/project photos, and SVGs from the target brand or capture running app screens (`playwright` / `chrome-devtools`). Never upscale low-res thumbnails.
   - Generate missing custom hero/editorial visuals via `chatgpt-image-gen` (never Higgsfield Soul Cinema).
   - Extract real brand colors/type from logo/CSS, build labelled contact sheets of every image and **look at every one**.
   - Record 8–12 concrete facts unique to this brand/product with source URLs. Unknowns go into `Needs <client> input`; never invent metrics, testimonials, or logos.

2. **The Idea & Dynamic Sourcing** -> `work/brief.md`
   - One claim per section with proof, plus one idea sentence: *"On this page, [something only they have] becomes [the device]."* Run the competitor swap test — if a competitor's name still fits, dig deeper.
   - Name the ONE live interactive signature built from their real content, and write the one-line layout concept.
   - Consult [`references/dynamic-sources.md`](references/dynamic-sources.md) to source performative components (Magic UI, Aceternity UI, React Bits, 21st.dev), scroll/3D/WebGL engines (Motion, GSAP/Lenis, Three.js/R3F, Spline, Unicorn Studio, GLSL shaders), and live visual benchmarks (Awwwards, Godly, Lapa Ninja).

3. **Direction, Dealt Once** -> `work/direction.md`
   - Deal a direction once (no re-deals):
     `node <packs>/packs/frontend-tools/hallmark/scripts/theme.mjs deal --genre <editorial|modern-minimal|atmospheric|playful> --prompt "<plain nouns>"`
     and draw layout posture (`theme.mjs draw --material <photo|product|words> --job <job> --theme <slug>`) OR derive custom direction from the brand brief + dials (`DESIGN_VARIANCE`, `MOTION_INTENSITY`, `VISUAL_DENSITY` from `design-taste-frontend`).
   - State the one-line **Design Read** (page kind, audience, aesthetic family, chosen system) and verify against [`references/anti-slop-floor.md`](references/anti-slop-floor.md).

4. **Copy Deck** -> `work/copy.md`
   - Write every visible string as plain text before markup: headline <= 32 chars (<= 7 words, max 2 lines), subtext <= 20 words, first screen answers what / for whom / primary action.
   - Buttons name actions cleanly (1–3 words, zero wrapping, zero duplicate CTA intent across the page).
   - Enforce the copy floor in [`references/anti-slop-floor.md`](references/anti-slop-floor.md): zero em-dashes (`—` / `–`), zero AI fluff words, zero eyebrows/step-numbers/middle-dots.

5. **Tokens & Surfaces** -> `tokens.css` (or `theme.css`)
   - Line 1 comment: the Hallmark stamp + layout concept sentence.
   - Palette: real brand palette (sites) or [`references/palette-owner.css`](references/palette-owner.css) (owner products: ivory `#faf9f5`/`#f5f4ee`, near-black `#141413`, one clay accent `#d97757`, state colors as state only). Lock one theme and one accent sitewide; never pure `#000`/`#fff`.
   - Self-host fonts (`woff2`, max 2 families, body >= 16px on sites / >= 14px in apps, `clamp()` 5-step fluid scale, margins `clamp(16px,1.6vw,28px)`, section gaps `clamp(120px,11vw,200px)` on sites / 24–48px in apps).
   - Theme browser surfaces (`::selection`, `caret-color`, scrollbars, `:focus-visible`, `tabular-nums`) and lock exact Emil Kowalski motion tokens:
     `--ease-out: cubic-bezier(.23,1,.32,1); --ease-in-out: cubic-bezier(.77,0,.175,1); --ease-soft: cubic-bezier(.33,1,.68,1); --t-press: 150ms; --t-hover: 180ms; --t-ui: 240ms;`

6. **Build From Data & Real Parts** -> page/app build
   - Render repeated structures from `data/*.json`, never hand-copied markup.
   - Use real libraries (`motion`, `gsap` + `ScrollTrigger`, `lenis`, `three`/`@react-three/fiber`, `@number-flow/react`, `torph`, `cmdk`, `sonner`, `vaul`, `react-virtuoso`, `recharts`, `liveline`, `@dnd-kit`, and Magic UI / Aceternity / React Bits / 21st.dev parts as sourced). Record every dependency in `STACK.lock.md`.
   - For single-file HTML builds, copy [`kit/vite-single-file.ts`](kit/vite-single-file.ts) into `frontend/` and ensure `.gitignore` excludes `node_modules` before Tailwind builds.

7. **Motion Pass (Emil Kowalski, Fixed Values)**
   - Press `scale(.97)` 150ms on `:active`; hover 180ms strictly inside `@media (hover:hover) and (pointer:fine)`; UI transitions < 300ms; site reveals 600–900ms staggered 30–80ms via `transform` only (content visible at rest, never trapped at `opacity: 0`); never `transition: all`, never `width`/`height`/`top`/`left`, never `ease-in` on UI, never `scale(0)`.
   - Never mix GSAP/Three.js with Motion in the same component tree. Isolate scroll/WebGL engines in leaf `'use client'` components with cleanup and full `prefers-reduced-motion: reduce` support.

8. **Gate, Look, Fix (Max 3 Rounds)** -> `work/rounds.md`
   Run ALL mandatory deterministic gates every round and inspect every rendered screenshot at 320 / 390 / 768 / 1280 / 1440 / 1920 (light & dark as applicable, plus `prefers-reduced-motion`):
   - **Unslop detector (`0 findings`, exit `0` required):**
     `node <packs>/packs/frontend-tools/unslop-anything/scripts/detect.js <source-dirs> --platform web --json`
   - **Hallmark render lint (`0 FAIL` required):**
     `node <packs>/packs/frontend-tools/hallmark/scripts/sloplint.mjs <target> --genre <genre> --render` (use `--scope app --url <fixture>` for app surfaces; set `CHROME_PATH` to Playwright's Chromium and `HALLMARK_PUPPETEER` to a folder with `puppeteer-core`; run from a work dir so `.hallmark/` stays out of the repo).
   - **Impeccable craft check:**
     `<packs>/packs/frontend-tools/impeccable/scripts/impeccable detect --json <page>` (plus `shot` for batched visual capture).
   - **Interactive probe & worst-case replay (for apps / stateful widgets):**
     `node <skills>/ultra-design/kit/probe.mjs <url> [--click <tab>] [--svg <sel> --fallback <list>]`
     `node <skills>/ultra-design/kit/replay.mjs <url> cases.mjs`
   - **Browser invariants:** Zero console/page errors, zero horizontal overflow at `320/390/768/1440`, contrast >= 4.5:1 (3:1 large/edges), touch targets >= 44px on mobile, and clean `prefers-reduced-motion` pass.
   - Manage fixture servers strictly via `app.pid` on unused loopback ports (`18xxx`–`19xxx`); never `pkill -f` or `killall`.
   - Critique block per round: `Seen in one second / Idea / Live thing / Section words / Scores: design · usability · creativity · content -> overall (0.4/0.3/0.2/0.1) / Caps / Top problems with fix`. Stop at overall >= 8.0 with `0 findings` and `0 FAIL`, or after round 3.

9. **Independent Cold Review & Single Handoff** -> `work/report.md` + pictures
   - Fresh-context reviewer checks screenshots only for machine-made tells + neighbor-test distinctiveness; fresh-context fact pass verifies every claim against `work/inventory.md` sources; interactive apps run worst-case data via [`kit/replay.mjs`](kit/replay.mjs). Reproduce every finding before fixing, then re-run `detect.js` (`0 findings`) and `sloplint.mjs` (`0 FAIL`).
   - Hand over ONCE: 1440 and 390 pictures, one-line idea, final score & gate output (`detect.js`, `sloplint.mjs`, `probe`/`replay`), `Needs <client> input` list, anything not checked, and how to open locally.

## When the Owner Asks for N Versions

Run Steps 1–2 once, then Steps 3–8 per version on distinct named axes (layout, density, interaction model, motion story, scope) using the same real material behind [`PICKER.md`](PICKER.md) (isolated from production). Hand over all N together once with a comparison table and screenshots.

## References & Kit

- Design Quad & Library Stack Default (Hallmark 2.0 + Impeccable 4.13 + Taste 2.5 + Emil Kowalski 22-pack + Unslop): [`../house-frontend/references/design-quad.md`](../house-frontend/references/design-quad.md)
- Anti-slop floor: [`references/anti-slop-floor.md`](references/anti-slop-floor.md)
- Dynamic performative sourcing: [`references/dynamic-sources.md`](references/dynamic-sources.md)
- Owner palette & background method: [`references/palette-owner.css`](references/palette-owner.css), [`references/method.md`](references/method.md)
- Consolidated craft pack (on demand): `<packs>/packs/frontend-tools/{unslop-anything,hallmark,design-taste-frontend,impeccable}`
- On-demand design extras: `<packs>/packs/frontend-extra/{antialgorithm,diagram-design,thumbnail-design,apple-design,mobile-native,emil-skills,emil-design-eng,taste}`
- Verification kit: [`kit/vite-single-file.ts`](kit/vite-single-file.ts), [`kit/probe.mjs`](kit/probe.mjs), [`kit/replay.mjs`](kit/replay.mjs), [`kit/replay-cases.example.mjs`](kit/replay-cases.example.mjs)
