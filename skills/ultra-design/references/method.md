# ultra-design: background method (supporting SKILL.md)

The site-craft method behind `ultra-design` pairs real brand material, a named layout concept, disciplined typography, and Emil Kowalski motion with deterministic automated checks (`detect.js`, `sloplint.mjs`, `impeccable`, `probe.mjs`, `replay.mjs`).

## Core Principles

1. **A named layout concept above `:root`.** Every visual and structural choice follows one concrete architectural sentence (for example, a contact-sheet grid where photography is the light source and one contrasting band carries the action).
2. **Real material only.** Every claim traces to real brand pages, real product screenshots, or real specs (`work/inventory.md`). Unknowns stay in `Needs <client> input`; nothing is invented.
3. **One ground, one ink ramp, one accent.** Lock one theme and one brand accent across the entire page. Use [`references/palette-owner.css`](palette-owner.css) for owner-built surfaces when no client brand palette exists; never pure `#000000` or `#ffffff`.
4. **Expressive variable typography.** Self-host `woff2` faces (max 2 families), 5-step fluid `clamp()` scale on sites, `text-wrap: balance` on headings, `pretty` on paragraphs, and `tabular-nums` for figures.
5. **Tight margins, generous vertical pacing.** Margins `clamp(16px, 1.6vw, 28px)` with safe-area insets; section gaps `clamp(120px, 11vw, 200px)` on marketing sites (24–48px region rhythm on app views).
6. **Emil Kowalski motion discipline.** `--ease-out: cubic-bezier(.23,1,.32,1)`, `--ease-in-out: cubic-bezier(.77,0,.175,1)`, `--ease-soft: cubic-bezier(.33,1,.68,1)`; press `scale(.97)` 150ms, hover 180ms strictly under `(hover:hover) and (pointer:fine)`, UI < 300ms; content visible at rest (never stranded at `opacity: 0`); reduced motion equals the finished page.
7. **One live interactive signature.** Build one memorable interaction from the brand's real content (filterable archive, interactive loupe, live component preview), with keyboard and reduced-motion fallbacks.
8. **Data-driven templates.** Generate repeated sections from `data/*.json` rather than hand-copying markup.
9. **Bounded gate-look-fix loop + cold review.** Maximum 3 rounds against `detect.js` (`0 findings`), `sloplint.mjs` (`0 FAIL`), `impeccable detect`, and full responsive Playwright checks (`320 / 390 / 768 / 1280 / 1440 / 1920`), followed by fresh-context visual and factual review.

## Scope Split (2-Skill Frontend Standard)

- **`ultra-design` (this skill):** Marketing pages, product launches, portfolios, creative experiences, and brand site redesigns ("version 2"). Sources performative components, 3D/WebGL/shaders, benchmarks, and `chatgpt-image-gen` visuals via [`references/dynamic-sources.md`](dynamic-sources.md) and enforces [`references/anti-slop-floor.md`](anti-slop-floor.md).
- **`house-frontend`:** Logged-in product UIs, dashboards, workbenches, tables, and settings using the 8 named libraries and Square UI tokens (`<skills>/house-frontend/starter`).

## Multi-Version Exploration Protocol

When the owner asks for N versions (default 4):
1. Complete Steps 1–2 once from real material.
2. Name N directions on distinct axes (layout, density, interaction model, motion story, scope) in `VERSIONS.md`, each passing the competitor swap test.
3. Build working variants on the same real data behind [`../PICKER.md`](../PICKER.md) isolated from production.
4. Verify all variants across `1440` and `390`, capture screenshots, and present one comparison table so the owner picks once.

## Critique & Scoring Rubric

```
ROUND n
Seen in one second: ...
Idea (one sentence): ...
Live thing: ...
Section words: ...
Scores: design _ · usability _ · creativity _ · content _ -> overall _._
Caps applied: ...
Top problems (most visible first), with location and fix:
```

Overall = `0.4 design + 0.3 usability + 0.2 creativity + 0.1 content` (`0.35 / 0.4 / 0.15 / 0.1` for app surfaces). Any gate FAIL caps overall at `6.0`; fewer than 4 real photos on a site caps design at `6.5`; an idea that fits a competitor caps creativity at `7.0`; no live signature caps at `7.5`; dead controls or missing states cap usability at `6.0`/`7.0`. Fix in order: idea -> hierarchy -> composition -> type -> imagery -> color -> detail -> motion.

## Consolidated Tool Locations

- Craft references & deterministic scripts: `<packs>/packs/frontend-tools/{unslop-anything,hallmark,design-taste-frontend,impeccable}`
- House product parts store: `<skills>/house-frontend/starter`
- Verification kit: `kit/vite-single-file.ts`, `kit/probe.mjs`, `kit/replay.mjs`, `kit/replay-cases.example.mjs`
