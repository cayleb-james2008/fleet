# Unified Design Quad & Library Stack

Default craft contract for all frontends:

## The 4+1 Quad

- **Hallmark 2.0.0** (`<packs>/packs/frontend-tools/hallmark`): `:root` tokens only; no `transition: all` or layout animations; no inline italics inside roman headings; `overflow-x: clip`; `minmax(0, 1fr)`; instant `:focus-visible`; `prefers-reduced-motion: reduce`; no eyebrows, tracked-caps labels, nested card borders, or decorative dots; `sloplint.mjs --render` (`0 FAIL`).
- **Impeccable 4.13.1** (`<packs>/packs/frontend-tools/impeccable`): Mode discipline (`Operate`/`Persuade`/`Read`/`Experience`), `craft-floor.md`, `impeccable detect`/`shot`; theme `::selection`, `caret-color`, scrollbars, `underline-offset`, `tabular-nums`; no one-sided border bars or gradient text.
- **Taste 2.5.1** (`<packs>/packs/frontend-tools/design-taste-frontend`): no image captions; zero empty ground (`1440`/`1024`/`768`/`390`); equal edges; hover `translateY(-2px)` / zoom `1.02–1.03`. Keep scripts only (never enable its blocking Stop hook).
- **Emil Kowalski (22-Pack)** (`<packs>/packs/frontend-extra/emil-skills`, `emil-design-eng`): never animate 100+/day shortcuts; custom `ease-out` <300ms (never `ease-in`); compositor `transform`/`opacity` only; `:active { scale: 0.97 }`; popovers scale from `var(--transform-origin)` (`scale(0.95)`); centered modals; `shrink-0` avatars; `-0.02em` headings; `65ch` prose; `Intl.PluralRules`.
- **Unslop (`detect.js`)**: `0 findings` (`focus-removed`, `clickable-div`, `sparkle-icon`, `status-dot`, `decorative-pulse`, `reduced-motion`, `img-no-alt`) + light/dark visual check.
- **Owner Rules**: Geist/Mono (`overused-font` exempted); Settings-only theme switch (`#67`); zero `"Rune"` (`#155`); zero `"RHL"` publicly; keep `open-ro` assets/IP.

## Component & Animation Stack (Core + 2026 OSS)

- **Core:** `@base-ui/react`, `@radix-ui/*`, Square UI tokens, COSS UI, Cult UI, Kibo UI, Tremor Raw, Sonner, Vaul, Motion (`motion/react` + Motion Primitives + `<MotionConfig reducedMotion="user">`), `cmdk`, `lucide-react`, Geist/Mono.
- **2026 Additions:** shadcn AI Elements (`ai-elements`), Animate UI, SmoothUI, `@number-flow/react`, `torph`, Arc UI MIT, Illos Free MIT, Magic UI, Aceternity UI, React Bits, 21st.dev, GSAP + Lenis, `vgpu` / Three.js + R3F.
