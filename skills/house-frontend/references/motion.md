# Motion

His words, 10 Nov: "current animations are underwhelming" and "dont be held down with your improvement". Earlier he rejected motion that was "nonexistent, stagnant, uninteresting". On 10 Nov at 10:34 EST he asked for micro interactions and subtle animations that keep the screen alive and functional, intentional and purposeful, and matching (`SKILL.md` rule 15). So motion is wanted, and it must be earned: **every movement has a cause, and every value has a source.** Richer physics at the same calm, not more things moving.

Values below are as the libraries' own sources give them (from `references/studies/lib-*.json`, which cite the source files). Where a library's docs and its source disagree, the source is used and the clash is said. Values marked "(the registry's)" come from the registry's own file, as the starter's copy holds it (`starter/src/components/ui/<file>`, named beside each), not from the studies. Values marked "starter" are what `starter/src` passes today. Values marked "feel brief" are from `references/studies/feel-brief.md`; that brief says no direct statement of ms or easing exists from the owner, so those are the brief's choices, not his words.

## 1. Cause first, and the inventory

Write the cause beside every motion before you write the value. If you cannot, delete the motion. The other way round holds too: a thing that can be pressed, that changes, or that runs, and shows nothing, is a gap. `SKILL.md` step 7 asks for an inventory (`ALIVE.md`), one row per interactive or changing thing on the screen. This table is what its rows are built from: the kinds of answer, the cause of each, the part that already does it and the value it takes. Parts are in `starter/src/components/ui/`, values in `starter/src/motion.ts` (section 4), and each part has a specimen on the bench.

| Kind | What answers | Cause | Part | Value |
|---|---|---|---|---|
| Hover | A card, key or button that opens or acts answers with colour, shadow, or a shift of at most 1 px, on the reveal token | The pointer is over it | COSS parts and the tokens' `hover:` classes | `duration-(--dur-reveal)` (180 ms), strictly inside `@media (hover: hover) and (pointer: fine)` |
| Hover | A row he scans in a list or table changes colour | The pointer is over it | the tokens' `hover:` classes | instant, no transition (section 2) |
| Hover | A soft light follows the pointer inside a card that opens | The pointer is over something that responds to a press | Motion Primitives Spotlight | the part's own: spring bounce 0 on the light, 200 ms fade; none under reduced motion |
| Hover | A highlight glides between items | The pointer moves between items | Motion `layoutId` | `glide` |
| Hover | The element itself moves toward the pointer: optional, the one primary action only, once per screen; a recorded exception to the hover floor of section 4 | The pointer is near it | Motion Primitives Magnetic | the part's own spring, stiffness 26.7, damping 4.1, mass 0.2 (the registry's, `starter/src/components/ui/magnetic.tsx`) |
| Press | A button sinks | He pressed it | Monochrome ink primary (`#111318` / `#F3F4F6`) or Cult UI Texture Button with `active:scale-[0.97]`; flat controls `active:scale-[0.97]` | `--dur-press` (150 ms; v1 baseline was (120 ms)) or `press` |
| Focus | A ring shows, an outline or a token shadow | He tabbed to it | COSS parts, `focus-visible` classes | instant |
| Change | A card grows into its detail | He opened it; shows where the detail came from | Motion Primitives Morphing Dialog | `open` |
| Change | A pill glides to the chosen segment | He chose a view; shows the choice landed | Motion Primitives Animated Background | `glide` |
| Change | The panel swaps with the chosen view | He chose a view by click | Motion Primitives Transition Panel, beside a Segmented Control or Tabs | `dur.enter` with `ease`, a fade with a 4–6 px translate (`dur.enter`, section 1); instant by key |
| Change | A count rolls | The number changed while he watched | Motion Primitives Sliding Number | `roll` |
| Change | A status word changes its letters | The state changed | Motion Primitives Text Morph | `roll` |
| Change | A card lifts while dragged and leaves a dashed slot | He is dragging it | Kibo UI Kanban (dnd-kit) | the library's own |
| Change | A toast slides in | Something finished that he is not looking at | Sonner | the library's own |
| Change | A sheet rises | He opened the detail on a phone | Vaul | the library's own |
| Change | A progress ring or bar moves | The value changed | Tremor Progress Circle, the slots bar | 300 ms, on the stroke or `scaleX` |
| Change | An item moves to where it now belongs | The product moved it while he watched (not a sort or a filter he asked for) | Motion `layout` | `layout` |
| Arrival | A region below the first screenful arrives once, a fade with an 8 px rise | He scrolled to it | Motion Primitives In View | `dur.enter` with `ease` |
| Arrival | The pieces of a detail or a menu arrive one after the other | He just opened it | Motion Primitives Animated Group (`fade` or `slide`) | `stagger`, each piece `dur.enter` |
| Arrival | A bar shows how far down a long page he is | He is scrolling | Motion Primitives Scroll Progress | the part's own spring, stiffness 200, damping 50; tied to the scroll under reduced motion |
| Live work | A line runs around the edge of the thing that is running | Work is running; mounted only while it runs | Motion Primitives Border Trail | the part's own, 5 s linear; the whole edge, still, under reduced motion |
| Live work | A shimmer crosses the label of the work | Work is running | Motion Primitives Text Shimmer | the part's own, 2 s linear; plain text under reduced motion |
| Live work | A spinner turns; a status dot pulses | A named loading indicator or a live status | Sonner's spinner, Kibo Pill `pulse` on a live status | the library's own, 1.2 s linear |

Each row is one cause and one value; two rows on one cause is stacking (section 6). "Alive" is not a cause of its own. It is what the inventory adds up to: every control answers, every change shows, every arrival and every running thing says what it is. Not a cause: "on load", "because it is the hero". Nothing loops except running work (a Border Trail, a Text Shimmer, a named loading indicator or a live status).

## 2. The frequency rule

**Anything he does a hundred times a day, or triggers from the keyboard, does not animate.** It changes instantly. This is also the interface floor in `build-and-verify/references/interfaces.md` and the Floor of `FRONTEND-LIBRARY.md` section 7 (no override). It narrows what "alive" may do: pointer interactions answer, and keyboard-driven and bulk changes stay instant.

- Instant: typing in search, command-K, tab keys, keyboard drags and any change a key event caused, refiltering and sorting (rows appear, vanish and reorder at once), table sorts, hover colour on the rows he scans (section 1), and everything in the first screenful on load (nothing there plays an entrance).
- Answers, for the pointer: a press sinks; hover answers as the floor of section 4 says; a click on a tab or segment glides the highlight (`glide`) and swaps the panel (`dur.enter`, section 1); opening a detail, a dialog, a drawer or a toast; a region below the first screenful arrives once when scrolled to; a count or label that changes while he watches rolls or morphs; running work shows that it runs.
- Delight: only at rare or first-time moments.

If a part animates and the same action can come from a keyboard shortcut, render the keyboard path without the motion (pass `instant` when the change came from a key event).

## 3. Values from the libraries

### Motion (motion.dev), source of motion 14.11.1

- Default layout transition: `{ duration: 0.45, ease: [0.4, 0, 0.1, 1] }`, used when the element sets no `transition` (source: `packages/motion-dom/src/projection/node/create-projection-node.ts`). The shipped layout default is a tween, not a spring.
- Spring generator defaults in source (`packages/motion-dom/src/animation/generators/spring.ts`): stiffness 100, damping 10, mass 1, duration 800 ms, bounce 0.3, visual duration 0.3 s. The docs page lists different numbers (stiffness 1, bounce 0.25, restSpeed 0.1). **Source wins. Always set stiffness, damping and mass, or bounce and duration, yourself.**
- Per-property defaults on motion components (`default-transitions.ts`, read from a summary): transforms `{ type: "spring", stiffness: 500, damping: 25, restSpeed: 10 }`; scale `{ type: "spring", stiffness: 550, damping: 30 }` (damping 2 x sqrt(550) when the target is 0); opacity and colours `{ type: "keyframes", ease: [0.25, 0.1, 0.35, 1], duration: 0.3 }`; more than two keyframes `{ duration: 0.8 }`.
- Physics springs (stiffness, damping, mass) carry the velocity of an animation already running, so they stay smooth if interrupted; duration-based springs (bounce, duration) do not (docs: motion.dev/docs/react-transitions). For anything he can interrupt (a pill he clicks twice), prefer stiffness and damping.

### Motion Primitives

- Morphing Dialog: no default spring in the component. Its own demo passes `{ type: "spring", bounce: 0.05, duration: 0.25 }` with the description entering from `{ opacity: 0, scale: 0.8, y: 100 }` to `{ opacity: 1, scale: 1, y: 0 }` and leaving the same way. Starter: `{ type: "spring", bounce: 0.05, duration: 0.3 }`.
- Sliding Number: `{ type: "spring", stiffness: 280, damping: 18, mass: 0.3 }`, one spring per digit. No duration or ease.
- Text Morph: default `{ type: "spring", stiffness: 280, damping: 18, mass: 0.3 }`.
- Animated Background (sliding pill): the component sets none; the caller passes it. Library landing value: 200 ms ease-in-out `cubic-bezier(0.42, 0, 0.58, 1)`; its toolbar demo uses `{ bounce: 0.1, duration: 0.2 }`. Starter: `{ type: "spring", bounce: 0.1, duration: 0.35 }`.
- Morphing Popover default: `{ type: "spring", bounce: 0.1, duration: 0.4 }` through `MotionConfig`.
- Text Shimmer (only for the label of running work): 2 s, linear, infinite.
- Animated Group: stagger 0.1 s per child (the registry's); the starter's copy has two presets, `fade` and `slide` (8 px), and each piece arrives in 250 ms on the house ease (a local edit, `STACK.lock.md`).
- In View and Transition Panel: no timing in the registry; the starter's copies use 250 ms on `cubic-bezier(0.23, 1, 0.32, 1)`, an 8 px rise and a fade (a local edit, the house enter timing of section 4). In View latches once.
- Spotlight: spring bounce 0 on the light's position, a 200 ms opacity fade; no blur.
- Magnetic: spring stiffness 26.7, damping 4.1, mass 0.2, intensity 0.6, range 100 (the registry's, `starter/src/components/ui/magnetic.tsx`).
- Scroll Progress: spring stiffness 200, damping 50 (the registry's, `starter/src/components/ui/scroll-progress.tsx`).
- Border Trail: 5 s, linear, infinite (the registry's, `starter/src/components/ui/border-trail.tsx`).

### COSS UI (CSS only, no springs, except the toast)

- Tabs indicator: `transition-[width,translate] duration-200 ease-in-out motion-reduce:transition-none`. Segmented control indicator: the same 200 ms.
- Dialog: backdrop `transition-all duration-200`, popup `transition-[scale,opacity,translate] duration-200 ease-in-out`, scales from 98 percent (`scale-98`) and fades. Menu and tooltip popups: no duration in the source, so they do not animate.
- Switch: track 200 ms; thumb `translate .15s, border-radius .15s, scale .1s .1s`, stretching to `scale-x-110` while pressed.
- Toast: slide `transform .5s cubic-bezier(.22,1,.36,1)`; success keyframes scale 1, 1.025, 0.99, 1 over 0.32 s `cubic-bezier(0.5,1,0.89,1)`; error shake x 0, -3, 3, -3, 0 px over 0.28 s.
- Badge and button: `transition-shadow`, no duration.

### Cult UI (only if you take the part)

- Texture Button: `transition duration-300 ease-in-out` on its layers (read in the starter's copy).
- Direction Aware Tabs: bubble `{ type: "spring", bounce: 0.19, duration: 0.4 }`; default `{ duration: 0.4, type: "spring", bounce: 0.2 }`.
- Rolling Number: `useSpring` with mass 0.8, stiffness 75, damping 15.
- Halo Progress: spring `{ bounce: 0.12, damping: 34, stiffness: 420 }`; indeterminate bar 1.15 s ease-in-out, infinite.
- Kanban Board (not taken): spring stiffness 500, damping 30; gentle 300 and 26; card hover y -2 with spring 400 and 20. Reference only.
- Dynamic Island, Expandable, Morph Surface: stiffness 400 and 30, 200 and 20, 550 and 45 (mass 0.7). Not taken.

### Sonner and Vaul

- Sonner: toast lifetime 4000 ms; time before unmount 200 ms (equals the exit); swipe-out `200ms ease-out forwards`; swipe dismisses above velocity 0.11; position and stack transitions 400 ms `ease`; spinner 1.2 s linear (a loading indicator, allowed); no spring.
- Vaul: sheet `transform` 0.5 s `cubic-bezier(0.32, 0.72, 0, 1)`; overlay fade 0.5 s; closes when release velocity is above 0.4 or the drag passes 25 percent of the visible height; ignores drags for 500 ms after opening; tapping the handle cycles snap points. No spring. Vaul ignores `prefers-reduced-motion`; the starter's `index.css` cuts the `animation-duration` and `transition-duration` of `[data-vaul-drawer]` and `[data-vaul-overlay]` (the sheet travels with CSS animations `slideFromBottom` and `slideToBottom`; an earlier rule matched `[vaul-drawer]`, which Vaul 1.x does not set, and cut only the transition, so the slide still ran), so keep that rule when you copy `index.css`.

### Tremor Raw

- Hover card and tooltip: 150 ms `cubic-bezier(0.16, 1, 0.3, 1)` with a 6 px slide. Accordion 150 ms `cubic-bezier(0.87, 0, 0.13, 1)`. Dialog overlay 150 ms. Drawer slide 150 ms.
- Progress Circle and Progress Bar: `transform-gpu transition-all duration-300 ease-in-out` (the starter changes it to `transition-[stroke-dashoffset]`; the interface floor forbids `transition-all`).
- Charts: animation is off in the source (`isAnimationActive={false}`).

## 4. One source: `src/motion.ts` and the CSS tokens (Emil Kowalski Motion Contract v2.0)

Screen code takes every motion value it must set from one place. In TypeScript it is `starter/src/motion.ts`: `ease`, `dur`, `press`, `glide`, `open`, `roll`, `island`, `layout`, `reveal`, `stagger` and `instant`, each with its source written beside it. In CSS it is the tokens in `references/tokens.css`: `--dur-press` 150 ms, `--dur-reveal` 180 ms, `--dur-swap` 200 ms, `--dur-enter` 220 ms, `--dur-sheet` 220 ms and the one easing `--ease-house`; Tailwind takes them as `duration-(--dur-press)` and `ease-(--ease-house)`. `scripts/motion-source.mjs` (rule M1, run by the render check) fails a literal stiffness, damping, bounce, mass, duration or delay, a literal Tailwind duration or easing, and `transition-all`, and checks that the two tables are the same numbers. The copied library files and the bench are exempt: their values are the libraries' own (section 3).

| Preset | Value | Source |
|---|---|---|
| `ease`, `--ease-house` | `cubic-bezier(0.23, 1, 0.32, 1)` | Emil Kowalski strong exponential UI ease-out (also feel brief / near Ergon curve) |
| `dur` and the `--dur-*` tokens | 150, 180, 200, 220, 220 ms | v2.0 contract: press 150 ms, hover/reveal 180 ms, swap 200 ms, drawers/modals 180–220 ms |
| `press` | 150 ms tween on `ease` | Emil Kowalski press feedback (`scale(0.97)` 150 ms on `:active`; v1 baseline was (120 ms)) |
| `glide` | spring, stiffness 450, damping 35, mass 0.7 | Emil Kowalski spring indicator (`layoutId` glides; interruptible physics) |
| `open` | spring, bounce 0.05, duration 0.3 | the Morphing Dialog's own demo |
| `roll` | spring, stiffness 280, damping 18, mass 0.3 | Sliding Number and Text Morph |
| `island` | spring, stiffness 400, damping 30 | Cult UI Dynamic Island |
| `layout` | spring, stiffness 550, damping 30 | Motion's per-property default for scale; carries velocity when interrupted |
| `reveal` | 180 ms tween on `ease` | Hover strictly inside `@media (hover: hover) and (pointer: fine)` and small popovers |
| `stagger` | 0.1 s | Motion Primitives Animated Group |
| `instant` | duration 0 | a keyboard-driven or hundred-a-day change (section 2), zero first-load reveal lag on app UI |

Rules for what the presets do not set (Emil Kowalski Craft Bar):

- **Frequency gate:** 100+/day and keyboard-initiated actions (search, Cmd+K, tab switches, table sorts, first-screenful mount) animate **zero** (`instant`). Zero first-load reveal lag on app UI.
- **Press & Hover:** `scale(0.97)` 150 ms on `:active` (`press` / `--dur-press`). Hover is 180 ms (`reveal` / `--dur-reveal`) gated strictly inside `@media (hover: hover) and (pointer: fine)` — touch devices fire false hovers on tap.
- **Drawers, modals, popovers:** 180–220 ms `opacity` + `4–6 px` translate (or `scale(0.95)`–`scale(0.98)`), NEVER `scale(0)`. Trigger-anchored popovers/menus use `transform-origin: var(--transform-origin)` (Base UI / COSS). Modals stay centered.
- **Interruptible + GPU-only:** Prefer CSS transitions over `@keyframes` for dynamic/rapid UI (toasts, toggles). Animate `transform`, `opacity`, and `clip-path` only; never `width`, `height`, `margin`, `padding`, `top`, `left`, or `transition: all`. Never `ease-in` alone on UI.
- **Hover floor:** This is the hover floor, stated once — hover answers by colour, shadow, a light under the pointer (Spotlight) or a shift of at most 1 px, never `scale` on hover. Magnetic is the one recorded exception: optional, the one primary action only, once per screen (`references/reconcile.md` item 19).

## 5. Reduced motion

- Root: `<MotionConfig reducedMotion="user">` (starter `src/main.tsx`). Motion Primitives has no reduced-motion path of its own; this wrapper is what carries it. It does not reach a spring on a `useSpring` value: Sliding Number needed `useReducedMotion()` to jump instead of roll (starter local edit).
- CSS you write: add `motion-reduce:transition-none` (and `motion-safe:` in front of a press shift such as `active:scale-[0.97]`, which is a transform transition: Tailwind's `transition` includes transform, translate and scale; a Tremor `transition-[stroke-dashoffset]` needs `motion-reduce:transition-none` too). COSS parts already carry `motion-reduce:transition-none` on the tab and segment indicators.
- The eight Motion Primitives parts added on 10 Nov each check `useReducedMotion` themselves and are static under it: In View shows its region at once, Animated Group its pieces, Transition Panel swaps at once, Scroll Progress is tied to the scroll with no spring, Border Trail draws the whole edge still, Text Shimmer is plain text, Spotlight is hidden and Magnetic does not lean. Spotlight and Magnetic also wait for a hover-capable fine pointer (`src/hooks/useFinePointer.ts`).
- With reduced motion on, the screen must still be fully usable; state changes show by colour, label and position, not by travel. Live indicators and the loading spinner may keep their small loop; nothing else moves.
- Check it: `scripts/render-check.mjs` runs the screen with reduced motion emulated at 1440 and 390 and fails if anything still moves 50 ms after an action (`gates.md` section 1); then look at it yourself (`gates.md` section 2).

## 6. Do not

- Add motion with no cause (an entrance on load, a loop on something idle), or ship a control that does not answer a hover, a press and a focus (`SKILL.md` rule 15, red flags).
- Write a spring, a duration, a delay or an easing of your own in screen code; take a preset or a token (section 4, M1).
- Stack two motions on one cause (a pill glides and the label morphs and the card bounces).
- Entrance-animate a table, a board on load, the first screenful or a list that refilters. A region below the first screenful may arrive once, when scrolled to.
- Scale on hover (the hover floor, section 4).
- Bouncy springs. His libraries sit at bounce 0.05 to 0.1 for dialogs and pills; anything above 0.2 needs a reason in the hand-over.
- Run a loop on something that is not live.
