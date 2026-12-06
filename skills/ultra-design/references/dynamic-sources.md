# Dynamic Performative Reference & Asset Sourcing (`ultra-design`)

Do not settle for generic Tailwind sections or hand-drawn fake UI rectangles. After `modern-web-guidance` and Step 2 (The Idea), dynamically source performative components, motion primitives, 3D/shader scenes, live visual benchmarks, and bespoke imagery from the registries below. Record every installed package and license in `STACK.lock.md`.

## 1. Performative React / Tailwind Component Registries

Use these selectively for signature hero devices, interactive product showcases, and kinetic sections — never dump multiple unrelated gimmicks onto one page:

| Source | Best Used For | Integration Notes |
|---|---|---|
| **Magic UI** (`magicui.design`) | Kinetic bento tiles, marquee bands (max 1/page), border beams on active focal elements, globe/orbit visuals, animated beam connectors | Install via shadcn CLI (`npx shadcn@latest add "https://magicui.design/r/<name>.json"`) or inspect source; strip any `transition-all`, em-dashes, or hardcoded hex colors to match `tokens.css` |
| **Aceternity UI** (`ui.aceternity.com`) | High-impact hero stages, 3D perspective cards, spotlight reveals, sticky scroll reveals, timeline/comparison slabs | Copy only the specific component needed; isolate client interactivity in leaf `'use client'` components; enforce `prefers-reduced-motion` |
| **React Bits** (`reactbits.dev`) | Split-text / kinetic typography reveals, interactive backgrounds, cursor-reactive grids, magnetic / elastic micro-interactions | Prefer Motion/GSAP variants matching the page's single animation engine; audit bundle weight and mobile touch fallback |
| **21st.dev** (`21st.dev`) | Vetted community blocks, pricing tables, interactive showcases, specialized controls | Search by functional role; replace placeholder copy/icons with real brand material and project icon family |
| **Arc UI** (`uiarc.dev`, 147 Free MIT items via `ui-registry`) | Width-preserving `CopyButton`, `ConfirmMorph`, `HoldToConfirm`, `ActionSwap`, `ExpandingButtonGroup`, `ElasticSlider`, free sections | Run `ui-registry search <q>` -> `ui-registry vendor <ids> --dest <dir> --bridge-tokens house`; MIT core only (ignore Arc Pro); guide in `<packs>/packs/frontend-tools/arc-ui/SKILL.md` |
| **Illos Free** (`illos.dev`, 83 free spot SVGs via `ui-registry` + `navedux/illos-skills` MIT) | Theme-matched animated SVG illustrations (`Shader`, `HUD`, `Isometric`, `Interface`) for empty states & technical concepts + clean-room telemetry cards | Run `ui-registry search <q> --source illos` -> `ui-registry vendor @illos/<theme>/<id> --dest <dir> --bridge-tokens house`; **one theme per site**; guides in `<packs>/packs/frontend-tools/illos-library/{SKILL,TELEMETRY-CARDS}.md` |
| **Bencho** (`bencho.dev`, MIT free blocks only) | Tactile `dock`, `action-node`, `ascii-wake`, `aspect`, `asset-swap`, `card-swap`, `carousel`, `checklist` | Use verified MIT free blocks only; **never** paid Bencho Pro / MCP; gate audio on explicit user gesture and respect `prefers-reduced-motion` |

### Free-Only Gate & Zero-Cost Procedural Craft Workflow

- **Excluded Paid / Restricted Sources (Do Not Depend On):** `HorizonX` (`$39.99/mo`), `Grainient` (`$149/yr`+ asset store), `uberdesigner.ai` (**strictly non-commercial personal-only free license**), `Jiro` (paid/login-gated prompt store), `Arc Pro`, `Bencho Pro`, `Illos Pro` (`$69`) / `Cybernetics` (`0 free`).
- **Anti-Mode-Collapse Creative Direction (`antialgorithm`):** Before locking Step 2 (The Idea) on open creative briefs, load `antialgorithm` (`seed.py visual` / `moves.py` / `references/art-direction-ladder.md` `SLOP -> DECENT -> AMAZING`) so layouts use saturated chromatic grounds, type–object physical interlock, extreme scale contrast, and concept-specific metaphors rather than safe AI SaaS defaults.
- **Zero-Cost Procedural Craft & Countable Telemetry:** On public sites/portfolios, combine compositor-only scroll reading-progress hairlines (`transform: scaleX`), `IntersectionObserver` ScrollSpy active section indicators, SVG-morphed tactile copy-command buttons, subtle `@media (hover: hover)` hairline elevation, and clean-room real-data countable unit matrices (`CountableMatrix`, `aria-hidden="true"` visual cells beneath real tabular figures).

## 2. Motion, Scroll Choreography & 3D / WebGL / Shader Stack

**Engine isolation rule:** Never mix GSAP or Three.js with Motion inside the same component subtree (they fight over frames). Keep scroll/3D controllers in isolated leaf components with strict cleanup (`ctx.revert()`, `lenis.destroy()`, `renderer.dispose()`).

- **UI & Layout Motion:** `motion` (`motion/react`) — `layoutId`, `AnimatePresence`, `useScroll`/`useTransform`, `@number-flow/react` for rolling figures, `torph` for status word swaps. Pair with `apple-design` (interruptibility, momentum projection, depth) and `mobile-native`.
- **3D Camera Motion & Studio Product Films (`3d-animator` & `blender-studio`) + Default SFX (`sfx-kit`):** For code-only WebGL/Three.js camera fly-throughs (`no Blender`), use `<packs>/packs/video-production/3d-animator/`; for physical raytraced product/hardware films (`Studio in a Folder`, `BRIEF->DIRECTION->KEY FRAME->TEST->FINAL`), use `<packs>/packs/video-production/blender-studio/` (`blender-studio` CLI + Cycles `HIP`). Pair both with `~/.local/bin/sfx-kit` (`~/.local/share/sfx-default/` 13 CC0 cues, Openverse CC0 foley, or gesture-gated `sfx-kit web-module`).
- **Scroll Choreography (sites only):** `gsap` (+ `ScrollTrigger`, `Flip`, `SplitText`) + `lenis` smooth scroll. Pin at `start: "top top"`, never leave sections invisible at `opacity: 0` if JS lags or reduced motion is active.
- **3D Scenes & Spatial Heroes:**
  - **vgpu (`vercel-labs/vgpu`, `npm i vgpu`, `<packs>/packs/frontend-tools/vgpu/`):** Agent-ready typed `.wgsl` WebGPU library (`npx vgpu doctor|docs|examples|check`, `vgpu/node`, `vgpu/mock`, read-only MCP `https://vgpu.sh/api/mcp`). **Mandatory fallback:** guard with `if (!("gpu" in navigator))` + `try/catch` around `init()` and render a crisp CSS/Canvas2D/static fallback so unsupported browsers never render an empty hero; pause on `prefers-reduced-motion: reduce` and call `gpu.dispose()` on unmount.
  - **Three.js / React Three Fiber (`three`, `@react-three/fiber`, `@react-three/drei`)**: Custom product stages, procedural shaders, interactive camera rigs, `cobe` for lightweight WebGL globes.
  - **Spline (`@splinetool/react-spline`)**: Authored interactive 3D scenes when the brief has custom 3D assets; always lazy-load (`Suspense`) with a crisp static poster fallback and `IntersectionObserver` pause offscreen.
  - **Unicorn Studio (`unicorn.studio`)**: Layered WebGL scenes / interactive shaders exported cleanly with explicit GPU budget and reduced-motion static frame fallback.
- **WebGL / Shader Sources:** Custom GLSL fragment shaders (Shadertoy-inspired / Book of Shaders noise, dither, glass refraction, grain), Three.js `ShaderMaterial` — cap DPR (`Math.min(window.devicePixelRatio, 2)`), pause when offscreen or tab hidden, and provide CSS fallback when WebGL is unavailable.

## 3. Live Visual Benchmarks & Inspiration

Inspect live award-grade craft before locking composition when the brief calls for high visual ambition (never clone a layout verbatim; extract typography scale, spacing rhythm, pacing, and interactive signature ideas):

- **Awwwards** (`awwwards.com`) — kinetic typography, art direction, scroll choreography benchmarks.
- **Godly** (`godly.website`) — modern developer/SaaS/product launch benchmarks, clean high-contrast dark & light compositions.
- **Lapa Ninja** (`lapa.ninja`) — conversion-focused landing architecture, section pacing, clear value-prop framing.

Browse live via shared `chrome-bridge` (`chrome-devtools` MCP) or `search_web` when needed.

## 4. Bespoke Visual & Raster Asset Sourcing

- **`chatgpt-image-gen` (Primary raster asset path):** Use your ChatGPT image generation workflow (`chatgpt-image-gen` skill via shared Camoufox browser, saving byte-exact original PNGs with C2PA intact) for custom hero photography, editorial textures, product stills, and atmospheric plates. **Never use Higgsfield Soul Cinema.**
- **Existing brand material:** Download real photos/SVGs from the client's existing site or product capture (`kit/capture` / Playwright shots of the running app). Never upscale low-res thumbnails; never invent fake screenshots out of `<div>` boxes.
- **Brand / tech logos:** `simple-icons` / `cdn.simpleicons.org` or `devicon` — logos only, no category sub-labels underneath.

## 5. Motion Graphics / OpenMotion Dynamic Sources & Pending Owner Reference Threads

Chrome remote debugging was not enabled during consolidation, so both owner-flagged Threads references await either live inspection via `chrome-bridge` (`chrome-devtools` MCP) or pasted items/screenshots from the owner before extracting specific tools, prompts, or motion patterns:

- **Motion Graphics / AI Video Editing / OpenMotion (`https://www.threads.com/share/BAZFCL6eUq`):** Pending owner paste or Chrome remote-debug inspection (`chrome-devtools`). Pair with `openmotion-director` / `hyperframes` for HTML/GSAP motion-graphic and AI video editing workflows once inspected.
- **Frontend & Visual Reference Thread (`https://www.threads.com/share/BAXsj_5M9H`):** Pending owner paste or Chrome remote-debug inspection (`chrome-devtools`). When starting a site task where this reference applies, inspect it via `chrome-devtools` on the connected Chrome session if accessible, or ask the owner once in Step 1 if the thread requires login/paste.
