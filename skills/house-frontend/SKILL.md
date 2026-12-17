---
name: house-frontend
description: Default UI system for product interfaces (dashboards, app screens, tables, settings, forms, restyles) using the 8 named libraries + Square UI tokens. Not for marketing landing pages.
---

> Paths: `<skills>/` is the folder that holds this skill's folder. `<packs>/` is the optional external tool library (`$HARNESS_PACKS`, default `~/.skill-library`). If a gate tool is absent, report that gate as not run. `<author-machine>/` marks evidence that exists only on the author's computer.

# House frontend (v2.0)

Every app the owner has built should look and move like it came from one native desktop-workbench shop, and no two of them should share the same palette or start-screen structure. This skill is that shop. It gives you three things: **the assets** (the parts of the component libraries he named, installed and set on one token file), **the bench** (one page that shows every part at work, so you can see and try it before you use it) and **a way of building a new frontend from scratch out of them for the product at hand**. It ships no product screen. There is no board, deck, ledger or calendar to copy, on purpose (rule 12).

The core rule: **role-driven parts from his named libraries on tonal surface layering with monochrome ink primary actions (`#111318` light / `#F3F4F6` dark, subtle top specular border, `active:scale-[0.97]`), arranged around this product's own defining object, answering the job's questions in the first screenful, showing its real data, in front of his eyes early.** A bare, text-only screen is a failure here. So is a screen with loud `#2563EB` primary button slabs everywhere, a borrowed arrangement, five identical rows, an inert control, unthemed browser surfaces, or dead motion (rule 15).

## v2.0 Craft Contract (Surface, Material Worlds, Anti-Slop, Motion)

- **Tonal Surface Layering + Monochrome Ink Primary Actions:** Primary buttons use high-contrast neutral ink (`#111318` light / `#F3F4F6` dark) with subtle top specular border (`--elev-primary`) and tactile `active:scale-[0.97]` press — NEVER default to loud `#2563EB` blue slabs everywhere. Accent color is product-specific and reserved strictly for focus rings, active selection tints, links, and live indicators.
- **Four Distinct Material Worlds (Anti-Clone Rule):** Set `data-world` on `<html>` (`references/tokens.css`) or adapt tokens so no two flagship products share the same palette or start-screen structure: `claude` (warm alabaster/charcoal), `codex` (crisp architectural neutral/carbon), `studio` (slate/obsidian), `terminal` (surgical alabaster/true obsidian).
- **Strict Anti-Slop Ban List:** Zero 2x2 prompt-starter card grids with colorful pastel badges; zero card-in-card nesting; zero duplicate CTAs in the same view; zero fake numbered stepper boxes (`1. Describe | 2. Build ...`); zero tracked ALL-CAPS eyebrows; zero middle-dot meta strings; zero `->` glued to buttons; zero forced right sidebars cluttering empty start states; zero unthemed white toasts on dark mode; zero unthemed browser scrollbars, `::selection`, or carets.
- **Role-Driven Library Stack (never quota-driven):** `COSS UI` (`@base-ui/react`), `Motion` (`motion/react` `layoutId` spring glides + `AnimatePresence`), `Motion Primitives` (live-work-only `TextShimmer`/`BorderTrail`, never static decoration), `Sonner` (theme-synced light/dark), `Vaul` (gesture drawers), `Cult UI` / `Kibo UI` / `Tremor` patterns ONLY where the product genuinely earns them; `cmdk` for `Cmd+K`; `lucide-react` 1.5px stroke; `Geist` + `Geist Mono` (`tabular-nums`); `#67` Settings-only theme switch; `#155` zero `"Rune"` jargon; body >= 14px / floor >= 12px.
- **Emil Kowalski Motion Contract (`src/motion.ts`):** `glide` spring `{ type: "spring", stiffness: 450, damping: 35, mass: 0.7 }`; exponential UI `ease` `[0.23, 1, 0.32, 1]`; press `scale(0.97)` 150ms (`--dur-press`) on `:active`; hover 180ms (`--dur-reveal`) strictly inside `@media (hover: hover) and (pointer: fine)`; drawers/modals 180–220ms (`--dur-enter`/`--dur-sheet`) `opacity` + `4-6px` translate (never `scale(0)`); zero first-load reveal lag on app UI; full `prefers-reduced-motion: reduce`.
- **Themed Browser Surfaces:** `::selection`, `caret-color`, custom 6px subtle scrollbars, `focus-visible` 2px offset rings, `font-variant-numeric: tabular-nums` (`references/tokens.css`).

## When to use it, and when not

Use it as the ONE consolidated Product UI workflow skill for every app interface: dashboards, operations views, workbenches, inboxes, admin and settings screens, tables, forms, dialogs, drawers, toasts, charts, component work, and restyles of any of these. Use it on every such task, in every app, by every agent.

Do not use it for:
- A marketing landing page, portfolio, or brand site redesign ("version 2"). That uses `ultra-design` (the consolidated marketing/site skill). If one product has both, the public site follows `ultra-design` and the logged-in product app follows this skill.
- A Roblox game screen (use the Roblox skills), a video, a slide deck, or backend-only work.
- A product that already has a signed-off look of its own (for example the white Ergon design). Keep that product's tokens and take the libraries and method from here. See `references/reconcile.md` item 1; this is marked for the owner.

## The libraries, and what each is for

From his messages of 10 Nov 2026: the list at 01:43 EST (motion-primitives.com, coss.com/ui, cult-ui.com, kibo-ui.com, tremor.so, github.com/emilkowalski/sonner, motion.dev, "HERES THE FULL STACK RECCOMENDED BY GEMINI WHICH I ALSO LIKE + MATCHES THE SQUARE UI FEEL", with Vaul beside Sonner) and "square.ui being the main one" (01:37 EST). The right-hand column is what he and Gemini said each one is for. Choose by that role, not by habit. Install lines, versions and licences: `references/stack.md`, from `starter/STACK.lock.md`.

| Library | Kind | What it is for | Where on the bench |
|---|---|---|---|
| **Motion Primitives** (motion-primitives.com) | component registry | restrained, tactile micro-interactions and shared layout transitions | group "Motion Primitives" |
| **COSS UI**, formerly Origin UI (coss.com/ui) | component catalogue | surgical, compact inputs, buttons and hairline-border primitives | group "COSS UI" |
| **Cult UI** (cult-ui.com) | component registry | design-engineer blocks, spring physics and dynamic morphing cards | group "Cult UI" |
| **Kibo UI** (kibo-ui.com) | application blocks | complex functional widgets (kanban, gantt, calendars, pill groups) | group "Kibo UI" |
| **Tremor** (tremor.so) | data and dashboards | crisp, minimalist charts, sparklines and dense analytics cards | group "Tremor" |
| **Vaul** (vaul.emilkowal.ski) and **Sonner** (github.com/emilkowalski/sonner) | interaction primitives | best-in-class gesture physics for drawers and stacked notifications | group "Vaul and Sonner" |
| **Motion** (motion.dev) | animation engine | interruptible springs, `layoutId` gliding hovers and FLIP layout math | group "Motion" |
| **Square UI** (squareui.com) | a paid Figma kit, no code | the main feel: soft, nested, hairline, calm. Its measured numbers are in `references/square-ui-spec.md` and `references/tokens.css`. Its artwork and its board preview's arrangement are never used | none (it is the tokens) |
| **Geist, Geist Mono** | his fonts | text in Geist; ids, model names, times and counts in Geist Mono | everywhere |

He asked for **all** of them: "using all of the [...] libraries [...] in the ways that Gemini and I said" (rule 13). Choosing by role is therefore not enough; step 2 makes each of the eight answer for itself. The libraries overlap on purpose; `references/components.md` says which part wins when two offer one thing, and `references/composing.md` says which pairings work.

## Set up, method and red flags

Read `references/method.md` before building anything new, and its red flags again before handing over: the bench, the once-per-app setup, the numbered method and the stop signs. It is part of this skill.

## Rules from his corrections

Full dated rules 1–16 (kept verbatim as he wrote them) live in [`references/owner-corrections.md`](references/owner-corrections.md):
- **1–5 (Ingredients, feel, parts, repo adoption):** Source the 8 named libraries (`STACK.lock.md`), match Square UI richness (cards never text-only), never share an arrangement across apps.
- **6–10 (Sizes, pictures, motion, light default, fonts):** Body >= 14 px, floor >= 12 px; pictures show real config or say "example data"; alive purposeful motion; light default; Geist + Geist Mono (`tabular-nums`).
- **11–13 (Unique composition, from-scratch method):** Derive arrangement from `JOB.md` (`references/composing.md`), cover all 8 libraries (`ROLE-COVERAGE.md`), no inert controls, first-fold answers.
- **14–16 (Measured spacing, alive controls, polish pass):** S1–S7 spacing (`references/render-check-gates.md`), every control answers hover/press/focus (A1), shared row control heights & centered labels (S7), closing unslop + `impeccable` + `design-taste-frontend` polish pass (`references/gates.md` section 10).

## Hard defaults (so two agents land on the same craft, not the same layout)

- Colours, radii, shadows, spacing and type come from `references/tokens.css` and nowhere else. No literal hex in a component. Pick one of the four material worlds (`claude`, `codex`, `studio`, `terminal`) via `data-world` so products stay distinct.
- Monochrome ink primary actions (`#111318` light / `#F3F4F6` dark, subtle top specular border, `active:scale-[0.97]`). One product-specific accent colour per screen reserved strictly for focus rings, active selection tints, links and live indicators — never loud `#2563EB` blue slabs everywhere.
- Tag pills are tint on tint with same-hue text, no border. Active tab is an underline, not a pill. Active segment is a raised white pill on a grey track. No card-in-card nesting, no 2x2 starter grids with pastel badges, no duplicate CTAs, no fake steppers, no tracked ALL-CAPS eyebrows, no middle-dot meta strings, no `->` glued to buttons, no forced right sidebars cluttering empty start states.
- Theme switching is Settings-only (`#67`), never header/footer toggle clutter. Zero user-facing `"Rune"` jargon (`#155`). Sonner toasts, scrollbars, `::selection`, `caret-color`, and `focus-visible` 2px offset rings are always theme-synced.
- Weights 400 and 500 in app UI. Never pure black text. Body >= 14px, floor >= 12px. Hairlines and tonal layering separate regions; shadows only on floating layers and on a thing under the pointer or being pressed.
- Radii nest: shell 40, panel 24, dialog 20, card 9, control 9 to 10, chip 6, pill full. Inner is always smaller than outer.
- One icon set (`lucide-react`), 1.5 px stroke, grey, accent when active. No emoji. `cmdk` for `Cmd+K`.
- No gradients, glass or glows on app screens. Four exceptions are recorded (`references/reconcile.md` items 9 and 17, for the owner): the Cult UI Texture Button (once per screen at most), and three Motion Primitives light effects on the tokens: Spotlight under the pointer on something that opens, and Text Shimmer and Border Trail on live work only (never static decoration).
- Every number that must line up, and every id, time and model name, is in Geist Mono with `tabular-nums` (`font-variant-numeric: tabular-nums`).
- **One signed-in person per session.** Auth fixes the person, role and workspace. The header may say who is signed in; it never offers a "view as", profile picker or agent switch. When a demo must show another role, give it a separate entry URL or account, never a control inside the product; scope every list and action to that person's role.
- No arrangement is copied: not a reference's, not a house piece's example, not the last app's.

## What to read when

| When | Read |
|---|---|
| Applying the merged **Hallmark 2.0 + Impeccable 4.13 + Taste 2.5 + Emil Kowalski + Unslop** quad & unified library list | `references/design-quad.md` |
| Choosing parts, or wondering what a part really does | the bench: `starter/src/bench/` (one file per library group) |
| Deriving an arrangement; the hero; the first fold; pairing libraries; deciding on a dock, island, instrument or lane | `references/composing.md` |
| Installing or upgrading a library; a registry command did something odd | `references/stack.md` |
| Sourcing dynamic React/Tailwind registries, OSS components, or deterministic craft tools | `references/dynamic-sources.md` |
| Writing `ROLE-COVERAGE.md` (step 2); which part wins when two overlap | `references/components.md` |
| Setting any animation or transition value; building the aliveness inventory (step 7) | `references/motion.md` and `starter/src/motion.ts` |
| Before showing him, and before shipping; the spacing rules and the polish pass | `references/gates.md` & [`references/render-check-gates.md`](references/render-check-gates.md) |
| Full verbatim owner corrections (rules 1–16) | [`references/owner-corrections.md`](references/owner-corrections.md) |
| Where his words on spacing, polish and aliveness pull against an older rule, and the skill he could not name | `references/reconcile.md` items 18 and 19 |
| Colour, radius, size, font values | `references/tokens.css` (each value says where it came from) |
| Where a rule of his seems to clash with an older one | `references/reconcile.md` |
| The house pieces' code | `starter/src/chrome/` and `starter/src/parts.tsx` |

Consolidated craft tools live in `<packs>/packs/frontend-tools/` & `<packs>/packs/frontend-extra/` and are unified in [`references/design-quad.md`](references/design-quad.md): `hallmark` (`2.0.0`, `sloplint.mjs`), `impeccable` (`4.13.1`, `impeccable detect`/`shot`), `design-taste-frontend` (`2.5.1`), `emil-skills` (`emil-design-eng` 22-skill pack), and `unslop-anything` (`detect.js`, `0 findings` mandatory). `ultra-design` owns marketing sites/redesigns and provides `<skills>/ultra-design/kit/{probe,replay}.mjs`; `build-and-verify` runs the end-to-end verified loop (`build-and-verify/references/interfaces.md`). Where external craft references disagree with this skill about parts, tokens, or fonts, this skill wins; where they are stricter about deterministic checks, the stricter check wins.
