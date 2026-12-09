# Stack: what to take, how to install it, what bit us

Every command, version and licence below comes from `starter/STACK.lock.md` (commands actually run on 2026-11-10 in the starter) or from the library studies in `references/studies/lib-*.json` (notes from each library's own site, with their URLs; copied from the fleet's stack study on 2026-11-10) (marked "study"; the study read the repo's licence file, the starter did not re-read it). Nothing is from memory. If you install again later, run the command, then update `STACK.lock.md` in your project with the new version.

## Install rules for every library

- Use `npm install --ignore-scripts` for packages. For the shadcn and Kibo CLIs, export `npm_config_ignore_scripts=true` first, because the npm they spawn would otherwise run install scripts.
- Run heavy commands (install, build, render) capped and niced on this machine, for example `systemd-run --user --scope -q -p MemoryMax=5G nice -n 19 timeout 900 <command>`.
- The registry commands (`shadcn add`) copy source into your project and may also write colour tokens, a `.dark` block and base styles into `src/index.css`. In the starter those were removed because they overrode `tokens.css`. After every registry command, open `src/index.css` and check that only `@import "tailwindcss"`, the tokens import, the font faces and the small `@theme` animation block remain.
- Registry commands may ask to overwrite a file another library already put there (the Kibo `status` command asked to overwrite COSS `badge.tsx`). Answer no, then remove the part you did not need.
- shadcn's defaults moved after the starter was made (changelog, https://ui.shadcn.com/docs/changelog, not re-checked here): new projects default to Base UI, and since September 2026 registry parts import `cn` from the `cn` package instead of `@/lib/utils` (clsx + tailwind-merge). In this stack keep the starter's `cn`: point a new part's import at `@/lib/utils`, and migrate to the `cn` package only as its own change.

## Base project (not one of the named libraries)

- `npm install --ignore-scripts react react-dom clsx tailwind-merge class-variance-authority lucide-react`
- `npm install --ignore-scripts -D vite @vitejs/plugin-react tailwindcss @tailwindcss/vite typescript @types/react @types/react-dom @types/node`
- Installed that day: react 19.3.1, vite 8.3.7, tailwindcss 4.3.5, typescript 7.0.2, lucide-react 1.71.0 (ISC), tailwind-merge 3.7.0. `src/lib/utils.ts` (`cn`) and `components.json` (alias `@/`, registries `@coss`, `@cult-ui`, `@motion-primitives`) were written by hand. Start from `starter/` and you get both.

## Square UI (squareui.com): the main look, no code

- A paid Figma kit. No package, no install. Its public preview pictures were measured in `references/square-ui-spec.md` (his own notes and numbers); those measurements are in `tokens.css` with a source label on every value (MEASURED, ESTIMATED, DERIVED, OWNER).
- Take: layout grammar and measured values: three-tone surface stack, big nested radii, tint-on-tint tag pills, count chips, keyboard chips, one icon style, quiet active states.
- Do not take: any artwork, picture or text from the kit. It is paid. Write patterns in your own words.
- The kit has no dark screen. Dark here is derived (`tokens.css` marks it DERIVED).

## COSS UI (https://coss.com/ui)

- Install, as run: `npx --yes shadcn@latest add @coss/button --yes`, then `npx --yes shadcn@latest add @coss/input-group @coss/kbd @coss/tabs @coss/badge @coss/avatar @coss/table @coss/tooltip @coss/segmented-control --yes` (shadcn CLI as resolved that day; npm listed 4.23.0). These are recorded in `starter/STACK.lock.md`, which is where they come from; the library's own page (https://coss.com/ui/docs/get-started.md) shows a newer form of the commands.
- Version: none, source is copied. Its runtime dependency `@base-ui/react` 1.9.0 (MIT) was installed by the CLI.
- Licence: MIT, "Copyright (c) 2025 coss.com and Origin UI" (study; https://github.com/cosscom/ui/blob/main/LICENSE). Use the repo `cosscom/ui` only: a different repo, `cosscom/coss`, is an unrelated AGPL-3.0 product.
- Took: button (+ spinner), input-group (+ input, textarea), kbd, tabs (+ segmented-control, which tabs needs), badge, avatar, table, tooltip.
- Not taken yet, available when a screen needs them: select, menu, dialog, sheet, toast, switch, toggle-group, frame (study lists them).
- Do not run the COSS `init` style command (the one that takes `@coss/style`). The study says it installs every component, the neutral colour system, sidebar variables, base styles and fonts, and edits the layout; that would overwrite `tokens.css` and the Geist fonts. The starter used per-part `add` only.
- Trap: its `badge.tsx` `sm` size shipped at 10 px text. Edited to `sm:text-xs` (12 px floor). Check every copied part for sizes under 12.
- Trap: COSS runs on Base UI; Kibo, Vaul and the scroll area run on Radix. Both engines are in the starter. That is accepted (`references/reconcile.md` item 3).
- Its motion is plain CSS at 150 to 200 ms, no springs, except the toast.

## Motion Primitives (https://motion-primitives.com/)

- Install, as run: `npx --yes shadcn@latest add "https://motion-primitives.com/c/morphing-dialog.json" "https://motion-primitives.com/c/animated-background.json" "https://motion-primitives.com/c/sliding-number.json" "https://motion-primitives.com/c/text-morph.json" --yes`. The study also lists a `motion-primitives` package command; its version was not read, so it is not used: use the shadcn-URL form above.
- Version: none, no header. Dependency `react-use-measure` 2.1.7 (MIT).
- Licence: MIT, "Copyright (c) 2024 ibelick" (study; the repo file is spelled LICENCE.md and its package.json has no license field; the site itself returned HTTP 403 to the study, so any pricing page was not checked).
- Took: morphing-dialog (+ `hooks/useClickOutside.tsx`), animated-background, sliding-number, text-morph; dock (2026-11-10); and, the same day, the eight parts that make a screen feel alive, one command each of the same form with the part's name: in-view, animated-group, spotlight, border-trail, text-shimmer, transition-panel, scroll-progress, magnetic. Commands, causes and local edits are in `starter/STACK.lock.md`. Example: `npx --yes shadcn@latest add "https://motion-primitives.com/c/in-view.json" --yes`.
- Available, not taken: accordion, disclosure, animated-number, morphing-popover, text-effect.
- Rule for the alive parts: each has a cause, and it is written beside it (in-view: he scrolled to it; animated-group: he opened it; spotlight: hover; border-trail and text-shimmer: live work, never on anything idle; transition-panel: he chose a view; scroll-progress: scrolling; magnetic: the pointer is near, once per screen at most). A part with no cause is decoration: do not add it. None of them adds glow, tilt or a bounce.
- Trap: the CLI writes `@custom-variant dark (&:is(.dark *));` into `src/index.css` on every one of these commands, as it did for the Cult parts. Remove it (it collides with the token file's `[data-theme="dark"]` variant).
- Trap: the registry files carry literal colours (zinc classes; five hex values in Text Shimmer, one in Border Trail's mask) and, for Spotlight, a blur glow. The starter's copies use the tokens (`bg-blue`, `--blue-soft`, `--ink-2`, `--ink`) and no blur. Check any copy you take for hex before it ships.
- Trap: In View latched "seen" in `onAnimationComplete`, which also fires for the hidden state, and its default hid the region again when it scrolled out; Transition Panel gave no default variants, so a caller that passed none got no motion; Scroll Progress passes `layoutEffect` to `useScroll`, an option Motion 14 does not have (a type error). Animated Group shipped ten presets, eight of them springs with bounce, rotations or filters; only `fade` and `slide` are kept. All four are fixed in the starter's copies.
- Trap: Spotlight, Border Trail, Text Shimmer, Scroll Progress and Magnetic run on `useSpring`, `offsetPath` or a gradient position, which `MotionConfig reducedMotion="user"` does not reach. Each copy checks `useReducedMotion()` itself (static trail, plain label, no light, bar tied to the scroll, no lean, region already there). Spotlight and Magnetic also wait for `(hover: hover) and (pointer: fine)` through `src/hooks/useFinePointer.ts`, because a tap on a phone fires `mouseenter` and would leave the light or the lean stuck.
- Trap: Magnetic reads the pointer on each mouse move; a pointer that stops on the very move that crosses into its zone does not lean until it moves again (found by the render check, which now moves twice).
- Trap: Spotlight sets `position: relative` and `overflow: hidden` on its parent by script. Put it in a card that can be clipped, and give a focus ring inside it (`ring-inset`) or the ring is cut off.
- Trap: the render check's contrast sweep cannot measure Text Shimmer (its letters are painted by a clipped gradient over transparent text); see the lock file for why its colours are safe.
- Trap: `sliding-number.tsx` `TRANSITION` needed `as const` to type-check against Motion 14.
- Trap: Sliding Number renders digits 0 to 9 in every place, so a screen reader reads ten digits for each. The starter's copy hides the columns (`aria-hidden`) and writes the value once in an `sr-only` span; the render check reads the browser's accessibility tree for the rolling figures on the bench. Do the same to any copy you take.
- Trap: no part has its own reduced-motion path. The app must wrap everything in `MotionConfig reducedMotion="user"` (the starter does, in `src/main.tsx`). That wrapper does not stop the `useSpring` roll of Sliding Number; the starter's copy checks `useReducedMotion()` and jumps (found by the render check's reduced-motion run, 2026-11-10).

## Cult UI (https://www.cult-ui.com/)

- Install, as run: `npx --yes shadcn@latest add @cult-ui/texture-button --yes`. Registry pinned in `components.json`. Cult UI's installation page is https://www.cult-ui.com/docs/installation.
- Version: none. Dependency `@radix-ui/react-slot` 1.5.0 (MIT).
- Licence: MIT. LICENSE.md says "Copyright (c) 2023 Jordan-Gilliam"; the README says "MIT (c) Nolly Studio" (study). The condition is to keep the notice.
- Took: texture-button, as the one primary action per screen, with `active:translate-y-px active:scale-[0.97]` for the press; dynamic-island and expandable (installed 2026-11-10, with local edits recorded in `STACK.lock.md`).
- Not taken: the Halo family. Halo and gradient parts clash with the no-gradient rule, and the card-to-detail morph is Motion Primitives.
- Trap: the Texture Button is built from gradients, and its dark variant is a light button. Use it once. Do not copy its gradient into other components.
- Trap, if you take others: kanban-board imports `next/image`; halo-toast imports `sonner/dist/styles.css` and injects a global style block (study).

## Kibo UI (https://www.kibo-ui.com/)

- Install, as run: `npx --yes kibo-ui@latest add kanban relative-time avatar-stack` (CLI package `kibo-ui`; npm listed 1.1.5 that day). Setup page: https://www.kibo-ui.com/docs/setup.
- Version: none, source copied. CLI-installed dependencies: `@dnd-kit/core` 6.3.1, `@dnd-kit/sortable` 10.0.0, `@dnd-kit/utilities` 3.2.2, `tunnel-rat` 0.1.2, `@radix-ui/react-scroll-area` 1.4.0. Its shadcn dependencies `card` and `scroll-area` came from the shadcn default registry.
- Licence: MIT, "Copyright (c) 2023 - Present shadcnblocks" (study). The study could not tell which of two repo locations is canonical (haydenbleasel/kibo or shadcnblocks/kibo).
- Took: kanban, avatar-stack, and (installed 2026-11-10) gantt, calendar, pill; the CLI also pulled the shadcn default `card`, `scroll-area`, `command`, `popover`, `dialog` and `context-menu`.
- Removed after install: `relative-time` (shows clock times by time zone, not "7 min. ago"; use `Intl.RelativeTimeFormat` for relative times) and `status` (Tailwind-palette dots with a ping animation that do not map to the board's states; its `badge` dependency tried to overwrite COSS `badge.tsx`).
- Trap: Kibo's keyboard drag starts on Space or Enter, which opens a card. The bench's sensors (`useBenchSensors` in `src/bench/kibo.tsx`) start a keyboard drag on the D key instead, and Enter opens or picks the card. The card wrapper's own role and tab stop were removed so each card has one tab stop (the render check counts them and drives the keys); dnd-kit moves 25 px a press, so a column takes about ten arrow presses.
- Trap: the unified `radix-ui` package is listed "latest" in Kibo's own repo; pin versions in the lockfile.

## Tremor (https://www.tremor.so/)

- Install, as run: there is no CLI. Tremor Raw is copied in. Files were fetched with `curl` from `https://raw.githubusercontent.com/tremorlabs/tremor/ca4d588f47820ff3d514d37fa4ee08a4222dec11/` (main at 2025-10-10) into `src/components/Tracker/Tracker.tsx`, `ProgressCircle/ProgressCircle.tsx`, `SparkChart/SparkChart.tsx`, `src/utils/cx.ts`, `chartColors.ts`, `getYAxisDomain.ts`. Then `npm install --ignore-scripts tailwind-variants recharts@^2.15.2 @radix-ui/react-hover-card`. Guide: https://www.tremor.so/docs/getting-started/installation/next.
- Versions (file headers): Tracker v1.0.0, ProgressCircle v0.0.3, Spark Chart v1.0.0, chartColors v0.1.0. Installed: recharts 2.15.4, tailwind-variants 4.0.2, `@radix-ui/react-hover-card` 1.2.1 (all MIT).
- Licence: Apache License 2.0 for the Raw repo (study; the repo's copyright line is an unfilled template). Text kept in `THIRD-PARTY-LICENSES/tremor-raw-LICENSE-Apache-2.0.txt`. Keep it when you copy files.
- Took: spark area, line and bar charts, progress circle, tracker, bar list, category bar and the Tremor tooltip.
- Not taken: ProgressBar, the bigger charts (area, bar, line, donut). Take them from the same pinned commit when a screen needs a full chart.
- Trap (confirmed): with React 19, Recharts 2.15.4 drew empty charts until `package.json` got `"overrides": { "react-is": "^19.3.1" }`. Keep that override.
- Trap: Tremor's palette names (`bg-blue-500` and so on) bypass the tokens. The starter edited `chartColors.ts`, `ProgressCircle.tsx` and `Tracker.tsx` to use token classes (`bg-blue`, `stroke-track`, `stroke-dot-green`). Do the same for any part you copy in.
- Trap: Tremor's dark variant is class-based (`.dark`); this stack uses `data-theme="dark"`, mapped in `tokens.css` by `@custom-variant dark`.
- Charts ship with animation off (`isAnimationActive={false}` in source). Leave it off.

## Sonner (https://github.com/emilkowalski/sonner) and Vaul (https://vaul.emilkowal.ski/)

- Install, as run: `npm install --ignore-scripts motion sonner vaul` (one line for Sonner, Vaul and Motion).
- Versions: sonner 2.0.8 (MIT), vaul 1.1.2 (MIT). Licences from `package.json`.
- Sonner use: `Toaster` once in `App.tsx`; `toast.success(...)` for results. Themed by CSS variables, not class overrides: `--normal-bg`, `--normal-text`, `--normal-border`, `--border-radius`. It injects its own style at load, so there is no stylesheet to import.
- Vaul use: `Drawer` (Root, Trigger, Portal, Overlay, Content, Handle, Title, Description, Close) as the bottom drawer below 640 px (`src/chrome/FocusSheet.tsx`, and bare in the `vaul-drawer` specimen).
- Trap: the Vaul repo carries an "unmaintained" notice (study). It works and is in his list; if it breaks on a future React, say so rather than swapping silently.
- Trap: Sonner imports `react-dom` and is fixed-position at z-index 999999999 (study); put the Toaster once at the app root.

## Motion (https://motion.dev/)

- Install: same line as Sonner (`motion`). Import from `motion/react`.
- Version: motion 14.11.1, which depends on framer-motion 14.11.1.
- Licence: MIT, "Copyright (c) 2024 Motion B.V." (study). Motion+ is paid (study: a one-time USD 399 per developer); it is not used and needs his yes before any spend. `AnimateNumber` is Motion+; use Sliding Number instead.
- Use: `MotionConfig reducedMotion="user"` at the root (`src/main.tsx`). Every Motion Primitives part runs on it.
- Do not run Motion's AI helper command (the study could not tell what it does).
- Trap: Motion's docs and its source disagree on spring defaults. Always set stiffness, damping and mass, or bounce and duration, explicitly (`motion.md`).

## Fonts: Geist and Geist Mono

- Files and SIL Open Font Licence texts: `starter/public/fonts/` (copied from `<author-machine>/openbell-house`). Declared with `@font-face` in `starter/src/index.css`; `tokens.css` sets `--font-sans` to Geist and `--font-mono` to Geist Mono.
- The files are TTF as received. Convert to woff2 before shipping an app to the public.
- `render-check.mjs` fails the run if either font did not load.

## Not in his list, but in the project

`@base-ui/react`, `@radix-ui/*`, `@dnd-kit/*`, `tunnel-rat`, `react-use-measure`, `recharts`, `tailwind-variants`, `class-variance-authority`, `lucide-react`: declared dependencies of the libraries above. Do not add libraries beyond these without a reason written in `STACK.lock.md`. MUI, Chakra and Ant Design are not part of this stack.

For the full **Original Core + 2026 Agent-Ready Component & Animation Stack** (`shadcn ai-elements`, `Animate UI`, `SmoothUI`, `@number-flow/react`, `Arc UI` MIT, `Illos Free` MIT, `GSAP` + `Lenis`, `Magic UI`, `Aceternity UI`, `React Bits`, `21st.dev`, `vgpu`/R3F), read [`references/design-quad.md`](design-quad.md).

## Traps found by the bench's render check (2026-11-10)

- The Cult Dynamic Island inside a flow (`inline` on `src/chrome/Island.tsx`) grows upward from a short parent because its container is `items-end`; the inline wrapper overrides it to `items-start`. The palette input needs its own text and placeholder colour (`ink-button-fg`), because in dark the island is a light pill and the COSS input's token colours were measured at 1.63 to 1 on it.
- The island's input must `preventDefault` on Enter: focus moves to the sentence key as the palette closes, and the same Enter then pressed it and reopened the palette.
- The Motion Primitives dock's magnification is a `useSpring` on width, which `MotionConfig reducedMotion="user"` does not reach; the starter's copy turns magnification off under `useReducedMotion()`.
- Tremor's Tracker blocks answer the pointer only (a hover card on a div); the meaning must be written beside them.
- The Kibo gantt and the dnd-kit kanban each leave a 1 px fixed live region in the page; the render check's "no fixed element" rule ignores anything 2 px wide or less.
- The COSS success badge text (`--success-foreground`) and the avatar group count were under 4.5 to 1; see `references/gates.md` section 3.

## Traps found on the fleet screen (2026-11-10)

- In Tailwind 4 `outline-none` sets the outline style to none, so `focus-visible:outline-2` beside it never draws a ring; leave `outline-none` out, or use `outline-hidden`.
- A Motion Primitives registry command added `@custom-variant dark (&:is(.dark *));` to `src/index.css`, which fights the tokens' own dark variant; delete the line.
- The COSS Badge under the Kibo Pill sets `sm:h-4.5`, which overrides a plain `h-6`; pass `sm:h-6` too, or the pill is 18 px tall from 640 px and its text is cramped.
- Sonner sets its own system font stack and 13 px text on its toaster; set `font-family: inherit` and the 14 px size on `[data-sonner-toaster]` and on its title and description.
- A fixed dock or bar covers content on any viewport shorter than the page; keep it in the page flow unless the page is known to fit, because padding the page's end is not enough.
- A pulse or shimmer that loops says "live"; on a capture or any data that is not live, use one ripple on a change instead.
