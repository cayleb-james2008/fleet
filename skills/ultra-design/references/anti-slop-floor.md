# Consolidated Anti-Slop Floor (`ultra-design`)

Distilled non-negotiable floor folded from `design-taste-frontend`, `impeccable` (`craft-floor.md`), and `hallmark` (`SKILL.md` / `gates.md`). Every line below binds every marketing, portfolio, landing, and brand redesign output. Full reference packs and scripts live on demand at `<packs>/packs/frontend-tools/`.

## 1. Hard Bans (Zero Tolerance)

- **Zero em-dashes (`—`) or en-dash separators (`–`)** anywhere visible (headlines, body, quotes, captions, buttons, alt text). Use periods, commas, colons, parentheses, or `-`.
- **Zero tracked ALL-CAPS eyebrows / kickers** (`uppercase tracking`), zero section-number eyebrows (`01 / INDEX`, `Stage 1`, `Step 01`), zero micro-meta sentences under headings. Let the heading speak.
- **Zero middle-dot meta strips** (`foo · bar · baz`), zero `->` glued to link/button text, zero decorative colored status dots, zero scroll cues (`↓ Scroll`), zero unrequested locale/weather strips, zero version footers (`v1.4.2`) on marketing pages.
- **Zero AI copy cliches:** `unlock`, `elevate`, `seamless`, `effortless`, `robust`, `empower`, `cutting-edge`, `world-class`, `next-gen`, `revolutionize`, `"not just X, but Y"`, `"Welcome to"`, `"Quietly in use at"`, `"From the field"`, fake `"Acme"`/`"Jane Doe"` data, or invented metrics/testimonials/logos.
- **Zero div-based fake product UIs:** Never build fake dashboards/terminals/task lists out of styled `<div>` rectangles. Use real app captures, `chatgpt-image-gen` visuals, or real interactive component previews.
- **Zero pills/badges overlaid on photos**, zero decorative fake photo-credit captions, zero emoji/unicode stand-ins for icons (use one consistent icon family: `@phosphor-icons/react`, `hugeicons-react`, `@radix-ui/react-icons`, `@tabler/icons-react`, or `lucide-react` if project-standard; never hand-roll SVG icon paths).

## 2. Typography & Color Discipline

- **Tokens first:** Every color and font family declared in `:root` (`tokens.css`); zero literal hex or `font-family` scattered in components; zero pure `#000000` or `#ffffff`.
- **Type:** Self-host `woff2` (`@font-face` / `next/font`); max 2 font families (plus mono only for code/figures/data); body >= 16px on sites (>= 14px in app views), floor >= 12px; tabular numerals; balanced headings (`text-wrap: balance`), `overflow-wrap: break-word; min-width: 0` on display heads; italic descender clearance (`leading-[1.1]` + `pb-1`); **never** one italic word from a different font family inside a roman heading; **never** `Inter`, `Roboto`, `Arial`, `Space Grotesk`, `Fraunces`, or `Instrument_Serif` as lazy defaults.
- **Color & Theme Lock:** One theme per page (never invert light/dark sections mid-scroll unless explicitly briefed as a single intentional transition); max 1 accent color locked sitewide; zero purple-to-blue AI glow gradients; zero gradient text; **never** default to warm beige/cream + brass/clay/oxblood + espresso on premium-consumer briefs (rotate Cold Luxury, Forest, Black & Tan, Cobalt + Cream, Terracotta + Slate, Olive + Brick, or monochrome + single pop).
- **Browser Surfaces:** Theme `::selection`, `caret-color`, custom subtle scrollbars, `:focus-visible` rings (instant, >= 3:1 contrast), and `text-underline-offset`.

## 3. Composition, Layout & Viewport Invariants

- **Hero:** Fits 1280x800 without scroll (`min-h-[100dvh]`, never `h-screen`, `overflow-x: clip` on `html`/`body`, never `100vw`); top padding <= `6rem` (`pt-24`); max 2-line display headline, <= 20-word subtext, 1 primary + max 1 secondary CTA, and a real visual or interactive signature.
- **Navigation & Container:** Single-line desktop nav <= 80px tall; capped, centered container (gutters grow at 1920, measure stays <= 65-75ch); explicit `< 768px` mobile collapse; `minmax(0, 1fr)` on image-bearing grid tracks.
- **Anti-Clone Composition:** Zero 3-equal-card horizontal feature rows; zero card-in-card nesting; zero colored left-border bars; zero split-header filler (`left H2 + right floating paragraph`); max 1 marquee per page; max 2 consecutive zigzag splits; >= 4 distinct layout families across an 8-section page; bento grids have exact cell counts and visual variation across cells; logo walls show SVG logos only (no category labels underneath); long spec sheets use grouped clusters, 2-col cards, or tabs instead of 10-row `divide-y` tables.
- **CTA & Contrast Invariants:** WCAG AA contrast >= 4.5:1 on all body text, buttons, inputs, placeholders, and labels (>= 3:1 on large text 24px+ / bold 18.66px+ and UI edges); zero CTA text wrapping at desktop; zero duplicate CTA intent across the page.

## 4. Motion & State Invariants

- **Fixed Emil Kowalski values:** Press `scale(.97)` 150ms on `:active`; hover 180ms only inside `@media (hover: hover) and (pointer: fine)`; UI transitions < 300ms; site scroll reveals 600-900ms staggered 30-80ms using `transform` only (content visible at rest, never stranded at `opacity: 0`); exponential ease-out `[0.23, 1, 0.32, 1]`.
- **Hard motion bans:** Never `transition: all`; never animate `width`, `height`, `top`, `left`, `margin`, or `padding`; never `ease-in` on UI; never `scale(0)` entrances; never `window.addEventListener('scroll')` (use Motion `useScroll`, GSAP `ScrollTrigger`, `IntersectionObserver`, or CSS scroll-driven animations); full `prefers-reduced-motion: reduce` support.
- **Complete states:** Every interactive element has hover, focus-visible, active, disabled, loading (matching skeleton), empty, and error states.
