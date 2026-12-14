---
name: app-test-harness
description: Build and run deterministic 4-layer testing harnesses and full app control across Web (Playwright/CDP), Desktop (Qt/Tauri/Electron/X11/Wayland), 3D/Roblox (Studio Bridge + :99 + ffmpeg), and CLI/Backend. Use when creating a test suite, adding app control/introspection, proving animations/UX with video and contact sheets, or enforcing cold visual verification before owner handback.
---

# Testing Suite Builder & Full App Control

Build a deterministic control and proof harness alongside any non-trivial app—never brittle host shortcuts or self-graded "looks good" claims. Before writing one-off verifiers, check `fleet forge search` for promoted tools or scaffold a reusable deterministic verifier via `fleet forge scaffold <name> --template verifier-visual-bar` (media/frames) or `--template verifier-contract` (JSON receipts/files).

## The 4-Layer Architecture

### Layer 1: Deterministic App-Control Bridge
Give the test driver isolated control over state, navigation, camera/viewport, input, and PID teardown without colliding with the user's session:
- Never hijack host-global desktop shortcuts or the user's active browser/window/display.
- Always seed deterministic fixtures, isolated data dirs, explicit viewport sizes, and PID cleanup.

| Target | Control Bridge | Isolation & Teardown |
|---|---|---|
| **Web (Playwright / CDP)** | Dedicated Playwright context (`page.setViewportSize`, `route` edge stubs, `window.__TEST_BRIDGE__`) | Ephemeral context; close only tabs/contexts you opened |
| **Desktop (Qt / Tauri / Electron)** | Local test IPC / WebDriver / CDP port or Qt object-tree bridge (`QTest` / offscreen); X11 `XTest` only inside `Xvfb :99` | Isolated `XDG_DATA_HOME`/temp profile, loopback `18000-19999`, PID file teardown |
| **3D / Roblox (Studio)** | Structured `Studio Bridge` / test attributes (`CaptureDebugHotkeys` for deterministic camera capture) + `:99` `Xlib`/`XTest` with `CaptureDebugHotkeys = OFF` for blind playtests | Dedicated `Xvfb :99` + `xfwm4`, explicit PID tracking + `flatpak kill <our-instance>` |
| **CLI / Backend** | Subprocess runner with temp working dir, isolated DB/config, loopback server (`--no-open`), structured `--json` | Record `app.pid`, terminate by exact PID, verify clean exit & zero stray children |

### Layer 2: Ground-Truth Geometry & Invariant Introspection
Fail layout, geometry, and runtime defects deterministically before visual review:
- **Web:** Verify `el.scrollWidth <= el.clientWidth` and `el.scrollHeight <= el.clientHeight`, `getBoundingClientRect()` zero overlaps within viewport at desktop (`1280x720` / `1920x1080`) and phone (`390x844` / `844x390`), and zero `console.error` / `pageerror` / 5xx responses.
- **Desktop:** Verify widget bounds (`width > 0`, non-clipping text metrics, zero overlapping siblings across min/max/phone sizes) and zero uncaught exceptions or stderr warnings.
- **3D / Roblox:**
  - **Anatomical joint bounds:** Validate baked keyframe rigs (`R15AnimBank.luau` / Euler XYZ) so walk/run/idle tracks stay natural (`abs(upperArm.rx) <= 75`, `upperArm.rx + lowerArm.rx <= 150`), flight poses pitch forward (`Humanoid.PlatformStand = true`), and no `Heartbeat` overwrites `Motor6D.Transform`.
  - **Text fit & layout:** Verify `TextLabel.TextFits == true` (never hide truncation via `TextTruncate` or `AutomaticSize.X` + `UIPadding` subpixel bugs) across desktop (`1280x720` / `1920x1080`) and phone (`844x390`), `overlaps == 0`, `clipped == 0`.
  - **Sightline raycasts & errors:** Raycast from `Camera.CFrame.Position` to hero, companion, and targets to catch occluding UI/parts; assert zero runtime Lua errors in logs.
- **CLI / Backend:** Verify `--describe`/`--json` contracts, exit codes, idempotency, latency/memory bounds, and clean state transitions against real dependencies (stubs only at the outside edge).

### Layer 3: Smooth Per-Feature Video + 6-Frame PNG Contact-Sheet Proof
Static screenshots hide frozen rigs, popping transitions, and Z-fighting. Prove motion and flows with video plus labeled contact sheets:
1. **Record 24fps MP4 per motion/workflow:** Playwright `recordVideo` / CDP screencast (Web), or `ffmpeg -y -f x11grab -video_size WxH -framerate 24 -i :99 -t <sec> -pix_fmt yuv420p <feature>.mp4` (Desktop / `:99`).
2. **Extract 6 uniform PNG frames & stitch labeled sheet:** Validate PNG headers, non-blankness (`stddev >= 2.0`), pairwise mean absolute pixel delta (`mad`), and `% changed pixels`; fail non-zero on blank, corrupt, or static clips (`max_mad < 0.35`).
   - Open-Ro: `python3 scripts/anim_filmstrip_check.py video-to-sheet --video <in.mp4> --out <sheet.png> --frames 6 --label "<Feature>" --json <report.json>`.
   - General apps: scaffold/run a `verifier-visual-bar` forged tool (`fleet forge scaffold <name> --template verifier-visual-bar`) so check logic and planted-blank negative tests stay reusable.
3. **Inspect visually:** Open every contact sheet (`read_file`) to verify anticipation, follow-through, framing, and clean silhouettes.

### Layer 4: Cold Adversarial Visual Critic & Blind User Playtest
Never let the author grade their own build or score `10.0 / 10.0` with zero logged observations.
1. **Cold Adversarial Critic:** Pass a fresh-context verifier ONLY the user ask, acceptance rubric, MP4s, and 6-frame contact sheets / desktop+phone renders (no author reasoning).
2. **Mandatory 10-Point Visual Audit Gate (`visual_audit.jsonl`, `>= 5` frames):** Each check requires status `pass`, cited frame filename, and concrete visual observation before `ready_for_owner = True`:
   - `boot_hero_clarity` (non-grey character/UI render on frame 0)
   - `walk_sprint_anatomy` (natural arm/leg swing, no overhead zombie limbs)
   - `companion_follow_pace` (smooth pace matching, no teleport jitter)
   - `action_anim_grip` (clean limb/tool contact and motion arc)
   - `pen_wander_sightline` (unobstructed view of units/targets)
   - `flight_pose_camera` (forward-pitched pose, clean peripheral VFX)
   - `reveal_stage_backdrop` (clear subject/backdrop lighting separation)
   - `phone_desktop_text_fit` (zero clipped/truncated text at phone + desktop)
   - `hud_collision_clean` (zero overlapping pills, badges, or TopBar traps)
   - `video_proof_smooth` (24fps video + 6-frame sheet show smooth motion, no static frames)
   *(For Web/Desktop/CLI apps, map each slot to cold-start clarity, workflow motion, desktop+phone fit, collision-free chrome, error/empty states, and video/receipt proof.)*
3. **Blind Cold-Play User Test:** Run a fresh session with debug hotkeys **OFF** (`CaptureDebugHotkeys = false`) to verify first-time discoverability and zero dead ends.

## Build-Time Checklist
1. Expose Layer 1 bridge + deterministic PID teardown first.
2. Wire Layer 2 assertions and reusable `verifier-contract` / `verifier-visual-bar` checks.
3. Capture Layer 3 24fps MP4s + 6-frame contact sheets on every visual/motion change.
4. Pass Layer 4 cold critic + blind playtest with all 10 audit checks citing real frame evidence before handback.
