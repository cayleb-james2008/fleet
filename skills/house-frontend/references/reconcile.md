# How this skill sits with what already exists

This skill changes nothing outside itself. Part A maps how `house-frontend` fits each existing authority. Part B logs every place where his 10 Nov 2026 words ("square.ui being the main one", 01:37 EST; skill request, 01:47 EST) contradict an older rule, with the reading taken until he answers. External file proposals (Parts C–D) live in repo-root `PROPOSALS.md`.

## Part A. Authority map

| Authority | Relationship |
|---|---|
| `company-app-workflow/FRONTEND-LIBRARY.md` | Fleet product-surface shelf. `house-frontend` keeps its gates, Floor/Reflex tiers, typography, and raw-part admission rule; replaces its library pick (item 2) and Lumen direction (item 6). |
| `<author-machine>/UNSLOP-REVIEW-GATE.md` | Runs unchanged at `gates.md` §6 after render; Reflex overlaps require logged reasons (item 7). |
| `<author-machine>/front-end-standard.md` (069) | Stays authoritative for Ergon owner surfaces. Supplies Geist/Geist Mono, hairline/flat-colour discipline, 44 px targets; conflicts on dark-first, colour-only-as-state, gradients, radii, type scale (items 1, 4, 5, 8–10). |
| Fleet Frontend Reference Gate rev 2 | Compatible 7-step mapping (`SKILL.md` steps, `tokens.css`, `starter/`, `STACK.lock.md`, `gates.md` §6). |
| Fleet Polish + UX Quality Standard | Runs after `house-frontend` gates for fleet builds; polish never alters a confirmed look. |
| `.omni-loop/v5/design/FEEL-BRIEF.md` | Superseded look (judged "very boring/basic" 10 Nov); motion fallback values carried in `motion.md` §4 (items 4, 5, 11, 12). |
| `build-and-verify/references/interfaces.md` | Floor numbers in `gates.md` §2; states-before-polish order. Conflicts: item 1 (project override), item 8 (16 px body), item 13 (contrast). |
| Memory notes `frontend-base-style.md`, `pictures-show-real-setup.md` | Carried in `SKILL.md` rules 4 and 7; `starter/STACK.lock.md` is now the install source. |
| `impeccable`, `emil-design-eng`, `frontend-design`, `design-taste-frontend`, `ui-ux-pro-max`, `web-experience` | Craft advice inside steps 3–8 only (`emil-design-eng` + `motion.md` for motion; `impeccable` for audit/Operate). `house-frontend` wins on parts/tokens/fonts; stricter check wins (item 15). |
| `site-studio` | Marketing/landing sites (`house-frontend` owns product UI); share fonts only when same brand. |
| Claude Design (`intent: "design"`) | Mockups/prototypes before code; `starter/` + `house-frontend` take over for working product screens (item 14). |
| `roblox-gui`, `roblox-art-director` | Out of scope; Roblox UI stays with those skills. |

## Part B. Contradictions ledger (for the owner)

| # | Topic | Older Rule | Newer Word (10 Nov 2026) | Reading Taken | Owner Question |
|---:|---|---|---|---|---|
| 1 | Existing signed-off product | Project design system outranks skills; Standard 069 owns Ergon. | "square.ui being the main one"; future apps match. | Existing signed-off products keep tokens/structure and adopt libraries/motion/gates; new apps or requested restyles take full `tokens.css`. | Move Ergon to Square UI or keep white design? |
| 2 | Main libraries | shadcn/ui, MUI, Radix (`FRONTEND-LIBRARY.md`). | Motion Primitives, COSS UI, Cult UI, Kibo UI, Tremor, Sonner, Motion, Vaul, Square UI. | shadcn CLI installs parts; Radix kept where dependencies use it; MUI dropped for new UI unless dense data grid needs it. | — |
| 3 | Behaviour engine | Standardize on Radix; never hand-roll. | COSS UI uses Base UI. | Run Base UI (COSS) + Radix (Kibo/Vaul/ScrollArea); never hand-roll. | — |
| 4 | Dark first | Standard 069 `#0A0A0A` dark everywhere. | Rejected restrained dark as "very boring/basic"; approved light Ergon & Square UI. | Light is default; derived dark theme via `data-theme`/system (unmeasured). | Keep derived dark or use Standard 069 dark set? |
| 5 | Colour only as state | Colour allowed only for state. | Square UI tinted tag pills, avatars, status dots, one blue accent. | One blue accent + quiet tint-on-tint category/identity pills; no decorative gradients/glows; Ergon keeps stricter rule. | — |
| 6 | Lumen direction | Translucent layered panels (Lumen). | Square UI is main look. | Use `tokens.css` Square UI look; keep Lumen bans (no gradients/glows/blur/rainbow). | — |
| 7 | Reflex rejects | Bans tracked uppercase labels, pills, sparklines, mono labels, bouncy springs. | Square UI uses 12 px tracked labels, pills, sparklines; Geist Mono for ids/times; 0.05–0.1 bounce. | Logged Reflex override for the Square UI + Geist Mono house look only; excess (glowing pills, bounce > 0.2) stays rejected. | — |
| 8 | Type scale | 14–17 px / `interfaces.md` 16 px body; SPEC had 9–11 px labels. | 8–13 px text flagged "TOO SMALL". | Body 14, card title 15, base 16, page 20, stat 28; landing pages keep 16 px; 9–11 px kit labels raised to 12 px (`OWNER`). | Is 12 px acceptable for tags/chips? |
| 9 | Gradients | Banned in shipped CSS (`Standard 069`, `interfaces.md`). | Named Cult UI (`TextureButton` uses gradients). | Allow `TextureButton` once per screen as primary action (logged override); easy swap to COSS `Button`. | — |
| 10 | Radii & shadow | Radii 6/8/10/14; no shadow outside floating layers. | Square UI: shell ~40, panels 24–28, dialog 20, card 9, chip 6 + low shell / 1 px card shadows. | Use `tokens.css` nested radii; dark mode drops card shadows for hairlines. | — |
| 11 | Tactile button | Feel brief chose Kitchen `TactileButton`. | Named Cult UI `texture-button`. | Use Cult UI `TextureButton` with press-only shift (`active:translate-y-px active:scale-[0.97]`). | — |
| 12 | Motion & bounce | One ease-out curve + `linear()` springs; bounce open. | "current animations are underwhelming"; match named libraries. | Library values first (`motion.md` §3); brief fallback only where unset. | — |
| 13 | Contrast | 4.5:1 for text < 24 px including placeholders. | Measured Square `#858c9d` (`3.37` on white, `3.14` on board). | Floor wins: darkened Ops/mint tags, count chip, and `--ink-3` to `#6c717f` (`4.88` white / `4.54` board; dark `4.60`). | Keep darker `#6c717f` or revert to `#858c9d` and log shortfall? |
| 14 | Where design starts | Mockups/prototypes start in Claude Design. | Future apps share component libraries. | Prototypes in Claude Design (synced to `tokens.css`); working UI starts from `starter/`. | — |
| 15 | Cited skills | Originals only (`FRONTEND-LIBRARY.md` §5). | Default design method cites `impeccable`, `emil-design-eng`, `frontend-design`. | Cited as craft advice only; repo files + carried gates remain rule source. | — |
| 16 | House layout | Finished Operations board / six moves / 3 studies (`format.md`). | "meant to be its own unique thing", built from job & assets. | Starter ships parts + specimen bench only; `composing.md` derives layout from product job (`gates.md` §9). | Recorded removal; nothing to decide. |
| 17 | Light, shimmer & trail | Gradients limited to `TextureButton`. | Asked for subtle live micro-interactions (10 Nov 10:34 EST). | Three Motion Primitives exceptions (Spotlight on hover-to-open; Text Shimmer & Border Trail on live work only; static under reduced motion). | — |
| 18 | Unslop skill name | `gates.md` §6 unslop review. | Asked for open-source skill "by the director of cursor" removing sloppy design (10:33 EST). | Searched 10 Nov (`impeccable`, `taste-skill`/`design-taste-frontend`, `ui-skills`, `unslop`; no Cursor/X link found). Polish runs unslop + `impeccable` + `design-taste-frontend`. | Name the skill or send its URL if another was meant? |
| 19 | Alive vs motion floor | No hover scale, no keyboard/frequent anim, no load entrance, no idle loops. | Wants subtle functional micro-interactions keeping screen alive. | Meet "alive" inside floor (colour/shadow/Spotlight/<=1 px shift; press sink; instant keyboard/filter); `Magnetic` optional on single primary action only. | Is "alive" met, or override hover-scale / load-entrance / idle-loop? |
