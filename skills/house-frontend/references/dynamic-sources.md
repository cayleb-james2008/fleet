# Dynamic Component & Asset Sourcing (Product UI)

Product interfaces use the 8 named house libraries and Square UI tokens first (`references/stack.md`, `references/components.md`, `starter/src/bench/`). Never hand-write a tab strip, dialog, drawer, toast, chart, command palette, or data grid when a maintained library part exists.

## 1. Core House Stack (Installed in `starter`)

- **Primitives & Controls:** `COSS UI` (`@base-ui/react`), `cmdk` (command menu), `lucide-react` (1.5px stroke only).
- **Motion & Live State:** `Motion` (`motion/react` `glide` springs + `layoutId` + `AnimatePresence`), `Motion Primitives` (`TextShimmer` / `BorderTrail` for live work only, `SlidingNumber`, `Spotlight`, `TransitionPanel`), `@number-flow/react` for rolling figures.
- **Data, Flow & Feedback:** `Tremor` / `recharts` (plus `liveline` for streaming telemetry), `Kibo UI` (pills, kanban, gantt, avatar stacks), `Cult UI` (expandable/morphing cards), `Vaul` (gesture drawers), `Sonner` (theme-synced toasts), `react-virtuoso` (>200-row lists), `@dnd-kit/*` (drag-and-drop).

## 2. Dynamic Registry & OSS Sourcing (When Filling a Genuine Product Gap)

Check these sources in order before writing custom UI primitives; record every added dependency in `STACK.lock.md` and `ROLE-COVERAGE.md`:

1. **Free MIT Registry Sourcing CLI (`~/.local/bin/ui-registry` -> `Arc UI` + `Bencho` MIT + Free `@illos`):**
   - Run `ui-registry search "<role>"` / `ui-registry inspect <id>` / `ui-registry vendor <id...> --dest <src/components/arc> --bridge-tokens house` (on-demand skill guides: `<packs>/packs/frontend-tools/arc-ui/SKILL.md` & `<packs>/packs/frontend-tools/illos-library/SKILL.md`).
   - **Arc UI (`uiarc.dev`, 147 free MIT items):** React 19 + TypeScript + `motion/react` + CSS Modules using semantic variables (`arc-bridge.css` maps them non-destructively onto `--canvas`/`--surface`/`--board`/`--ink`/`--hairline`/`--blue`).
   - **Illos (`illos.dev` / `navedux/illos-skills` MIT skill, 83 free spot SVGs across `Shader`/`HUD`/`Isometric`/`Interface`):** Run `ui-registry search "<concept>" --source illos` / `ui-registry vendor @illos/<theme>/<slug> --dest <src/components/illos> --bridge-tokens <preset>` (rewrites React mount to `DOMParser` + `illos-bridge.css` token coupling). **One-theme-per-site rule:** keep a single Illos theme across the whole site for empty states and technical scenes.
   - **Clean-Room Countable Telemetry Cards (`<packs>/packs/frontend-tools/illos-library/TELEMETRY-CARDS.md`):** Pair key numeric figures with proportional unit matrices, gate-station tracks, or task cadence strips driven strictly by live data (`aria-hidden="true"` on visual cell grids, exact counts in accessible DOM text, zero fake charts).
   - **Interaction State-Machine Audit:** Replace static copy buttons with width-preserving `CopyButton` (`idle -> copied -> settle`); replace unguarded destructive/reset buttons with inline `ConfirmMorph` (`idle -> confirming -> pending -> done/error`) or `HoldToConfirm`; use `ExpandingButtonGroup`, `ActionSwap`, or `ElasticSlider` where compact toolbars or continuous sliders fit.
2. **Direct registries of the 8 libraries:** `coss.com/ui`, `motion-primitives.com`, `cult-ui.com`, `kibo-ui.com`, `tremor.so`.
3. **Free MIT React/Tailwind & Micro-SFX ecosystems (selective product use only):** `bencho.dev` (**MIT free blocks only**: `dock`, `action-node`, `ascii-wake`, `aspect`, `asset-swap`, `card-swap`, `carousel`, `checklist`), `21st.dev`, `reactbits.dev`, and `magicui.design` (strictly restrained micro-feedback; never import marketing hero gimmicks into product UI). When interactive product actions benefit from subtle tactile sound (`CopyButton`, `ConfirmMorph`, switches), emit gesture-gated Web Audio via `~/.local/bin/sfx-kit web-module --dest src/lib/uiSfx.ts` (silent under `prefers-reduced-motion: reduce`, with explicit mute support; never autoplay).
4. **Top-starred OSS (`find-skills` / GitHub):** Search before building custom table virtualizers, rich-text editors, code viewers, or tree grids. Pair product motion with `apple-design` and `mobile-native`.
5. **Explicit Paid / Non-Commercial Exclusions (DO NOT USE):** `HorizonX` (`$39.99/mo`), `Grainient` (`$149/yr`+ asset pack), `uberdesigner.ai` (**non-commercial personal-only free license**), `Jiro` (paid/login-gated prompt store), `Arc Pro` (`$249`), `Bencho Pro` (`€99/yr`), `Illos Pro` (`$69`) / `Cybernetics` (`0 free`).

## 3. Consolidated Craft References & Deterministic Gates

The four design-craft reference packs live on demand at `<packs>/packs/frontend-tools/`:

- `<packs>/packs/frontend-tools/unslop-anything` — deterministic detector: `node <packs>/packs/frontend-tools/unslop-anything/scripts/detect.js <source-dirs> --platform web --json` (`0 findings` / exit `0` required).
- `<packs>/packs/frontend-tools/hallmark` — deterministic DOM/CSS/render linter: `node <packs>/packs/frontend-tools/hallmark/scripts/sloplint.mjs <files-or-dir> --scope app --render --url <url>` (`0 FAIL` required).
- `<packs>/packs/frontend-tools/impeccable` — craft floor (`Operate` / `Read` mode restraint, browser surfaces, contrast).
- `<packs>/packs/frontend-tools/design-taste-frontend` — typography, color calibration, state coverage, and anti-slop checks.
- Cross-app browser probe & worst-case replay: `node <skills>/ultra-design/kit/probe.mjs <url>` and `node <skills>/ultra-design/kit/replay.mjs <url> cases.mjs`.
