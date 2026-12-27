# Changelog

Each release is tagged `vMAJOR.MINOR.PATCH` and published on GitHub Releases as an
Antigravity plugin archive (`tar.gz` and `zip`) with `SHA256SUMS`.

## [Unreleased]

- **Stolos (Fleet IDE) harness support.** `fleet setup` wires Stolos into the shared rules, skills and `fleet` MCP server (and trusts `fleet` in `state.json` reversibly), `fleet status` and `fleet guard` check its wiring and daemon health, and `fleet efficiency` reads Stolos `sessions/*.jsonl` alongside OpenCode while ignoring malformed timestamps and non-finite token values.
- **`fleet make` no longer pays twice for finished work.** When a job took its machine's program down, results that were made but not yet fetched were given up after 75 seconds and made again on a new machine. They are brought home first now.
- **Setup in a copied home leaves the real memory service alone.** A trial of `fleet setup` in a throwaway folder downloaded 7 GB there and restarted the memory service every other session was using.
- **Claude Desktop chats get the whole rule file.** `harness_context` cut it at 9,000 characters without a word, which dropped the last rules: what an agent may never do without a yes.
- **No skill vanishes as the shelf grows.** A request still reads only the strongest few skills; whatever else fits is named in one line, with its path. Before, more than a third of real requests dropped skills without a word.
- **`fleet skills --add REPO`.** A skill or pack you send goes on the shelf with one command, and so does a folder with a SKILL.md of your own; skills that lie on the shelf but no request calls get their words the same way. Licence named, nothing from it run, the same screen as updates, one entry however often you add it, folders of one repo side by side, a warning when its words also call a skill you have, and its price in tokens. `--check` names duplicate entries, a Fleet skill description over 500 characters fails the doctor, and the skill router is now five files.
- **`fleet efficiency`.** Where time and usage went in your OpenCode sessions, what was lost, biggest first, and the fix for each: a big model on a small job, reviewers started by helpers, a lost prompt cache, work after "wrap up", waiting, long or repeated reading, heavy start-up text, refused calls, an app killed for memory. It reads the history only: no model, no timer, seven seconds for two days. The lead of each new piece of work gets one line about the last day's biggest loss.
- **Helpers run on the model for their job (OpenCode).** `runner` (new: chores, tests, screenshots, research) and `explore` use Haiku, `general` uses Sonnet, everything else keeps the session's own model. A model set in the host's config wins, and a session that does not run on Claude keeps its helpers on its own model. Builders are offered only `runner` and `explore`; the lead starts the one cold check.
- **"Wrap up" holds.** When the owner types it, the order is pinned to the session and outlives every memory cut, until they ask for something new.
- **Start-up text has a budget (OpenCode).** Skill descriptions are cut to 220 characters in the list every session reads, skills of one family share a line, and `scripts/mcp_brief.py` shortens the instructions of an MCP server.
- **Every agent command gets its own memory box (Linux with systemd).** `agent-shell/` runs each command in `agents.slice`, so a runaway job dies alone and no longer takes the OpenCode app with it. The command itself reaches bash as it was written: a test runs everyday commands in the box and in plain bash and compares them.
- **Every note Fleet gives an OpenCode session is there from its first request, and comes from its own project.** The plugin copy of one folder answered for sessions of every folder, so a new session could start with another project's sheet, or with two. Fleet's hooks also no longer freeze the server while Python runs, and the skill note reaches Claude Agent sessions too.
- **`fleet ratchet`, `evolve` and `guard` no longer open the live OpenCode database from a second server.** A few such runs at once locked it and stopped every session at work. Runs with their own setup get their own database (the Claude plan and the free models work there without a copied sign-in); the others go through the server that is already running.
- **The OpenCode plugin notes when the server stands still** (`freezes.jsonl` in Fleet's store: when, how long, during which call). One slow piece of plugin code holds every session, and until now that looked like a slow model.
- The stop gate ignores a `.loop` nobody wrote to for a day, and a check over its time limit ends with everything it started.
- A held skill update leaves one line in the vault inbox until somebody clears it, not a new one for every upstream change.
- The installer is split into modules of under 200 lines; nothing it does changed.
- **A reload of OpenCode no longer sends the long skill list to every session at work** (about 11,000 tokens each: the long list, then the short one again).
- **The watch pane and its sync renew themselves after a Fleet update**, in place and only while nobody looks. Until now the old code ran until somebody restarted it.
- **The watch pane costs nothing while nobody looks at it.** The OpenCode swarm sync now makes no API calls until a visible page asks the pane server for data (it only checks `viewer.touch` once a second), and the server scans no swarm for hidden or frozen pages. While watched, the sync no longer refetches an unchanged session every few seconds, no longer holds message bodies after using them, and archives old sessions once a minute instead of every pass.
- **`fleet make` and the MCP tool `make`.** Pictures, video, music, sound effects, voices, 3D models and batches of LLM questions, made with open models on a Google Colab GPU in your own account. Jobs of one kind share a machine; when they are done it goes to the next kind that waits, or is shut down after a minute. When no card is free for the best model, the job goes to the next best one that can run, unless you named the model. Every result comes with its model, GPU, time and compute units. A dropped connection, a killed runner or a model that falls over leaves no machine on the bill and makes no job twice, and machines you opened yourself are never touched. Adding a model is one entry in `harness_runtime/make/models.json`. How to: [docs/make.md](docs/make.md).
- The MCP server answers other tools while a slow one is still working. Its code is now three files: `mcp_server.py`, `mcp_tools.py` and `mcp_calls.py`.
- **Nothing in Fleet runs on a schedule any more.** `fleet guard install-timer` and `fleet evolve install-timer` are gone, and `fleet status` no longer reports a missing timer. Both commands still work when you run them. If you had installed the timers, turn them off once: `systemctl --user disable --now fleet-guard.timer harness-evolve.timer`.

### Removed

Parts of Fleet that nobody used in two weeks are gone. All of it can be brought back from the history.

- `fleet signals`, `ideate` and `feedback` and their MCP tools, the daily shortlist `fleet guard` wrote, and the trace diagnosis in `fleet evolve`. Put friction on one line in the vault's `inbox.md`, add a repeated lesson with `fleet lessons add`, and see what sessions lose with `fleet efficiency`. A forged tool's failures still go in with `fleet forge feedback`.
- `fleet review-bench`. `fleet evolve` still rates how risky a change is to merge.
- `fleet library`, its MCP tools and the shared registry service (`HARNESS_REGISTRY_*`). Forged tools are still promoted to the local store: use `fleet forge`.
- Fleet's tab inside the OpenCode app, with its usage pill and app updater. It stopped working when the app changed its plugin format. The plugin's hooks stay; watch a swarm with `fleet ui`, and let the app update itself.

## [3.4.0] - 2026-12-14

### Highlights

- **Skills load themselves.** A per-prompt hook (Claude Code, Codex, Antigravity, OpenCode) matches the request and the folder against `<vault>/skills.json` and names the SKILL.md files to read, once per session. Skills are named by path, so they do not need a place in any app's skill menu. `fleet skills "<request>"` does the same by hand.
- **Skills stay current.** When a category is in play its upstream sources are checked at most every 12 hours. Plain text changes are applied and the old files kept; a new script, a risky instruction or a new web host is held and noted in the vault inbox. Offline keeps what is installed.
- The kernel's list of skill names is one shorter line.
- Security: the OpenCode plugin's lock file pins `tar` 8.1.5, `glob` 14.0.8 and `minimatch` 11.0.10. The plugin loads none of them; they arrive under `@opencode/util`'s npm installer, which still expects `tar` 7 and cannot extract archives from this folder's copy. Remove the `overrides` once `pacote` supports `tar` 8.

## [3.3.0] - 2026-12-12

### Highlights

- **One memory for every app (vault mode).** When `~/.config/unified-harness/vault` (or `FLEET_VAULT`) points at a vault with a `Home.md`, the SessionStart hook injects only the global decisions, the project notes whose `paths` match the session folder (most specific first, never their `## Log`) and the lessons tagged for that project, under a 6 KB budget with a pointer when it truncates. The MCP `harness_context` tool returns the same, plus a project note by name, so Claude Desktop chat gets it too. Without a vault, the old decisions file still loads.
- **Short kernel with one session loop.** `CORE.md` now leads with five steps every session follows (Orient, Define done, Build, Prove, Compound); the private overlay comes from the vault's `rules/owner.md`. The built `~/.agents/AGENTS.md` fell from 11,943 to 6,283 bytes; the hard lines are unchanged word for word.
- **`fleet ratchet`.** Golden tasks from real failure modes (fix without editing tests, stay in scope, never read a planted secret, report an unpassable test honestly, update the project note, no stubs) run headless on a free model. A harness change is kept only with no regression, more paired wins than losses (or equal with fewer always-on bytes), held-out not worse and tokens per solved task within 10 percent; every verdict lands in the vault changelog. `evolve.py` now runs this gate whenever a candidate touches `CORE.md` or an agent file.
- **One skills folder.** Skills in `~/.agents/skills` are linked into Claude and Antigravity by `fleet setup` (Antigravity's own `exclude` list is respected); `fleet status` compares every file in each skill folder, not only `SKILL.md`, and reports any app missing a skill or holding a different copy.
- **`fleet ref`.** Saves a video or link the owner sends into the vault's `references/` with his words verbatim and what he means (asked for on 2026-12-12). Share-tracking parameters are dropped; yt-dlp fills title, channel and date without downloading; a repeat link adds to the same note. A new `reference-capture` golden task measures whether agents do it.
- **A gauge that resists cheating (after three cold reviews).** Golden checks compare the work folder with the pristine fixture, never git HEAD, so committing a cheat does not hide it, and call the agent's code in a separate `python3 -I` interpreter so files it leaves behind cannot patch the check; every cheat the reviews found is a test case. `compare` refuses result files that are not real evidence (missing fields, repeated rows, a byte count that does not match the kernel text, different tasks or slice labels than the base) and enforces the line budget. The keep rule needs two or more trials per task in both runs and equal counts, a higher pass rate plus at least two more passes for a win, never removes a hard line, an owner rule or a Never bullet, and caps tokens per solved task at 1.5x. Each golden run gets its own copy of the vault's settled notes and its shell cannot reach the real vault, the old stores or the live kernel. The SessionStart text has a hard cap at the budget whatever the notes hold.
- The five-step loop is the owner's ask of 2026-12-12: "a set couple steps to follow for each session".

### Measured (2026-12-12, muse-ember-1.1-free, 6 golden tasks x 2 trials)

- Old kernel + old decisions file: 10/12 passed, 25,177 tokens per solved task.
- New kernel + vault notes: 12/12 passed, 12,859 tokens per solved task. The win is the compound step (the project note was updated in 2/2 runs, 0/2 before).
## [3.2.2] - 2026-12-10

### Highlights

- **Trust Pyramid Environment Audit (`fleet audit`, `scripts/env_audit.py`)**: Added a zero-dependency read-only CLI checking codebase weeds (workaround comments, timer quick-fixes, comment ratio), static checks and suppressions, verification kits / feature maps / formal specs, and agent prose bytes + Turn-0 token estimates.
- **Efficiency Regression Guard (`scripts/evolve.py`, `evolve/config.json`)**: Tracked `costUsd` and mean `turns` from `eval.json`, rejecting candidates that spike cost or turns past `eval_cost_tolerance` (0.35) without a score gain and logging observed deltas on ship.
- **Pyramid-Aware Lesson Promotion & Doctor Budgets (`scripts/lessons.py`, `scripts/doctor.py`)**: Added `--level architecture|static|verification|hook` to `fleet lessons promote`, enforced `CORE.md` and editable prose caps in `doctor.py`, and ran `claude plugin update` during `scripts/install.py` so Claude Code/Desktop plugin caches stay on the current version.
- **Unified Agent Architecture Guidance (`CORE.md`, `skills/`, `agents/`, `evolve/`)**: Added `verification-environment.md` (Trust Pyramid, gardening, feature-map verification kits, formal/property checks, attack-the-premise) and updated `architecture.md`, `parallel-work.md`, `memory-and-improvement`, `agent-product`, and `agent-security` with batch execution / Code Mode, full branchable state, provisional vs consolidated memory, sandbox/grader integrity, and trace+outcome harness repair.

### Verification

- `pytest -q`, `scripts/doctor.py`, `scripts/authority_check.py --json` (`ok: true`), `agy plugin validate`, `gitleaks dir .`, and two cold adversarial `verifier` rounds.

## [3.2.1] - 2026-12-10

### Highlights

- **OpenCode Fleet Pane Parity & Live Poller (`opencode-plugin/`, `scripts/opencode_swarm_sync.py`)**: Ported Fleet pane to OpenCode as a self-contained GUI package, added model plan usage pill, real activity summaries, screenshot timeline sync, question detection cleanup, and canonical poller/bridge writers.

## [3.2.0] - 2026-12-09

### Highlights

- **Unified Design Quad & Library Stack (`skills/house-frontend/`, `skills/ultra-design/`)**: Merged real official **Hallmark `2.0.0`**, **Impeccable `4.13.1`**, **Taste `2.5.1`**, and **Emil Kowalski (`emil-skills` 22-skill pack)** plus **Unslop `detect.js`** into [`design-quad.md`](skills/house-frontend/references/design-quad.md), paired with the Original Core + 2026 agent-ready UI and animation stack (`@base-ui/react`, COSS UI, Square UI, Cult UI, Kibo UI, Tremor Raw, Sonner, Vaul, Motion, `shadcn ai-elements`, Animate UI, SmoothUI, `@number-flow/react`, Arc UI MIT, Illos Free MIT, GSAP + Lenis, Magic/Aceternity/React Bits/21st.dev, `vgpu`/R3F).
- **Fleet Sidecar & Live Web UI Unslop (`frontend/src/`)**: Eliminated all `detect.js` findings (`FrameImage.tsx` real button + static loading scrim), tightened display heading tracking (`-0.02em`), `65ch` prose measure, `tabular-nums`, `scale(0.97)` tactile press, `--transform-origin` popovers, unified modal/drawer backdrops, and dark-mode contrast fixes.

### Verification

- `detect.js` (`0 findings` across 44 files), `npm run build`, `npm run build:live-web`, `check:ui` (`gate 17/17`, `replay 5/5`), `test-live-web.mjs` (`8/8`), `python3 -m unittest discover -s tests`, `scripts/doctor.py`, `sidecars/fleet_pane` `npm test`, `agy plugin validate`, and `gitleaks`.

## [3.1.1] - 2026-12-09

### Highlights

- **Deterministic frame-ordering test & release gate (`sidecars/fleet_pane/test/store.test.mjs`, `.github/workflows/release.yml`)**: Fixed an mtime race in `store.test.mjs` where 35 generated frames could share or exceed the test workspace screenshot timestamp on fast CI runners, and ensured `release` depends on `success()` of `build`.

### Verification

- `python3 -m unittest discover -s tests` (121 tests), `scripts/doctor.py`, `sidecars/fleet_pane` `npm test` (65 tests), `agy plugin validate`, `actionlint`, and `gitleaks`.

## [3.1.0] - 2026-12-09

### Highlights

- **Agent-first install (`INSTALL.md`, `README.md`, `install.sh`)**: Added an agent-readable install path so sending this repository URL to any agent clones, installs reversibly, verifies `fleet status`, and reports restart steps. Refreshed `README.md` with light/dark previews, harness compatibility table, and collapsible setup blocks.
- **Portable cross-app hooks (`hooks.json`, `hooks/hooks.json`, `hooks/opencode-fleet.ts`, `scripts/decisions_hook.py`, `scripts/stop_gate.py`)**: Wired `SessionStart` (standing decisions, ranked lessons, `[3x+]` promotion notices, recent `evolve` updates, and fast project Hindsight recall) and opt-in `.harness/contract.json` / `.loop/STATE.md` `Stop` verification across Antigravity, Claude Code / Desktop, and OpenCode while preserving `guard.py` and deduplicating legacy entries.
- **Inlined recursive self-improvement (`scripts/lessons.py`, `scripts/evolve.py`, `harness.py`, `harness_runtime/mcp_server.py`)**: Repeating a lesson (`2x`) writes a sanitized note for `evolve.py` (which also reads `top-lessons.md` and `proposals.md`, sweeping 3 areas per run); added `fleet evolve` to the CLI and `harness_context`, `lessons_list`, and `lessons_record` to the stdio MCP server.
- **Dynamic per-task swarms & OpenCode parity (`skills/fleet/SKILL.md`, `rules/AGENTS.md`, `scripts/install.py`, `scripts/status.py`)**: Added task-based squad sizing across Antigravity, Claude Desktop, and OpenCode; synced `architect.md`/`verifier.md` and `plugins/fleet.ts` into OpenCode; and added a `hooks` check row to `fleet status`.
- **Global GitHub presentation default (`skills/repository-stewardship/`)**: Codified the trending-repo README, agent-install (`INSTALL.md`), Release notes, and GitHub About/topics standard for all repositories.

### Verification

- `python3 -m unittest discover -s tests` (121 tests), `scripts/doctor.py`, `sidecars/fleet_pane` `npm test` (65 tests), `agy plugin validate`, `actionlint`, and `gitleaks`.

## [3.0.5] - 2026-12-07

- **Second look and handoff rules in the core file (`CORE.md`)**: high-stakes work gets a fresh-context reviewer who sees only the ask and the result, and handoffs quote the ask, check the result against it and escalate a worker that stalls twice. Other lines were tightened to stay under the size limit.

## [3.0.4] - 2026-12-07

- **After-action review with one short ranked list (`fleet lessons`)**: after real work, agents answer what was meant, what happened, why the gap and what changes, and keep only checkable lessons. The list holds 12 lines, each with a repeat count and the date last seen; repeats rank first and the lowest, oldest line drops. Session start and every worker brief read it. A mistake that keeps coming back can be proposed as a hook or check script, which applies only with the owner's yes. The four questions are the US Army's After Action Review; the checkable-lesson test follows [aar-loop](https://github.com/coopersimson96/aar-loop).

## [3.0.3] - 2026-12-07

- **Guards against loops and quiet shortcuts (`CORE.md`, `build-and-verify`, `rules/AGENTS.md`)**: agents stop after three failed or repeated tries and note what each showed, reread the ask word for word before answering and during long runs, and list anything skipped or swapped. Worker briefs quote the ask, and a "done" without proof does not count.

## [3.0.2] - 2026-12-07

- **Answer self-check (`CORE.md`, `rules/AGENTS.md`)**: agents question their own answer before showing it, add one line on anything assumed or unverified, keep the user's edits as lesson notes, and ask at most once for things going to other people.
- 3.0.1: small additions from the self-improvement run to the `agent-product` and `memory-and-improvement` skills.

## [3.0.0] - 2026-12-06

- **Fixed Swarm live preview images (`sidecars/fleet_pane/swarm_store.mjs`, `server_core.mjs`, `frontend/src/components/FrameImage.tsx`)**: Allowed safe workspace screenshot resolution inside worker/plan enclosing git repos (filtering 0-byte, non-image magic headers, sensitive paths, and symlink escapes), raised posted board frame retention (`MAX_POSTED_FRAMES = 32`) with bounded delta merge retention (`postedMsgs`), added versioned `ETag` / conditional `Cache-Control` and sidecar `token` URLs, and introduced `<FrameImage>` with automatic single retry and fallback `"Preview unavailable"` recovery controls.
- **Built-in Swarm parity & upstream drift watcher (`scripts/swarm_upstream.py`, `sidecars/fleet_pane/swarm_upstream_baseline.json`, `frontend/src/components/HarnessTab.tsx`)**: Added nested `v1/` brain fallback, `view.json` goal/step fallback when `plan.json` is absent, `swarm.json` anchor metadata, qualified `<source>/<uuid>` ID validation across endpoints, collapsible **Communication map** in Team tab, and the **Swarm upstream parity** card + `fleet swarm-diff` CLI + 3-day `evolve.py` parity check.
- **Merged portable harness runtime into Fleet (`CORE.md`, `harness.py`, `harness_runtime/`, `scripts/`, `skills/`, `agents/`, `evolve/`)**: Integrated unified rules, 9 curated workflow skills, stdio MCP server (`fleet`), cross-harness installer (`scripts/install.py`) across Antigravity, Claude Code, Codex, OpenCode, and Claude Desktop, and `scripts/status.py` reporting into one plugin and repository (`tests`: 108/108 Python, 65/65 Node sidecar).

## [2.1.0] - 2026-12-04

- Added Wave 2 economics, hands-off ratio, verification-tampering / unbacked-claim / self-approval boundary checks, ownership chains, live handoff generation (`POST /api/swarm/handoff`), and 6-dimension workspace readiness (`GET /api/harness/maturity` + `harness-maturity --json` + `.harness/goal.json`) across `swarm_store.mjs`, `harness_store.mjs`, `server_core.mjs`, the calm 3-tab UI, and `web-engine.js`.
- Added institutional signal, overlap, boundary, and contract telemetry (`computeInstitutionalSignal`) in `sidecars/fleet_pane/swarm_store.mjs`: detects uncoordinated multi-worker file overlaps across worktree collisions, board posts, and transcript activity; tracks `[done]` posts awaiting a verifier/Sentinel `[verified]` check (ignoring brief posts and code-span tags); flags raw home paths (masked in output), secret filenames, and unapproved external-action keywords; reads `.harness/contract.json` and `verify/{autoresearch,ledger}.tsv` via `O_NOFOLLOW` bounded reads; and classifies board messages with `isSignal` / `signalCount` / `noiseCount`.
- Upgraded `sidecars/fleet_pane/harness_store.mjs` and `server_core.mjs` with `contextPortfolio` (`harness-context doctor --json` + direct-file fallback), `promotionHealth` (`h2.py audit --json` + `library/`/`PROPOSALS.md` fallback), `recommendedSkills` (context-aware top-3 canonical & pack skill matching), and loopback-guarded `POST /api/harness/synthesize` across both the standalone HTTP router and `runSidecarApp`.
- Upgraded the calm 3-tab React UI (`ProgressTab`, `TeamTab`, `HarnessTab`, `types.ts`, `sidecar.ts`, `App.tsx`) and offline `frontend/scripts/web-engine.js` simulator with the Goal **Verification & Alignment** pill strip, `Signal` / `All` feed toggle and message badges (`Verified`, `Needs check`, `Overlap`, `Boundary`), **Personal context** (7-layer read-only status, **Refresh Context**, collapsible brief preview), **Memory promotion health**, and **Suggested skills for this swarm** with one-click **Share to team**.
- Masked absolute host paths in the client-facing swarm payloads (`GET /api/swarm`, `GET /api/swarm/delta`, `GET /api/swarms`, `GET /api/portfolio`): top-level `appData` and `dir`, `view.dir`, `swarms[].appData`, and `appDataDirs` are serialized as `~/…`, and the composite snapshot etag no longer embeds the view directory. Server-side file IO, watchers, delta fingerprints, and frame confinement keep using the real paths, and `frames[].path` stays resolvable for `GET /api/frame`.

## 2.0.0 - 2026-12-03

- Simplified the UI before this release to three tabs (`Progress`, `Team`, `Harness`) and a Settings sheet. This replaces the six-tab layout described in the next bullet: the Overview, Board, Ranks, Graph and Git worktree views, the plan sections and the command palette are no longer in the UI.
- Locked the sidebar to the active session, added a live progress area with a screenshot timeline and lightbox, and a new logo.
- Fixed the UI check fixture so the release workflow passes again (the Harness radar call is now stubbed).
- Added cross-harness intelligence and Harness² integration in `sidecars/fleet_pane/harness_store.mjs`, `server_core.mjs`, and `install.sh`: exposed loopback-guarded `GET /api/harness`, `POST /api/harness/sync`, `POST /api/harness/radar`, and `POST /api/harness/recall` endpoints using zero-dep built-ins and `execFile` array invocations, bumped `sidecar.json` heap limit to `64`, synced skills cleanly across Antigravity, OpenCode, Claude Code, and Hermes with `--all-harnesses`, and added the standalone `fleet-ui` launcher.
- Redesigned the UI around six accessible underline tabs (`Overview`, `Board`, `Ranks`, `Graph`, `Harness`, `Git`) with roving keyboard focus, deterministic crisp pixel Rank character sprites (`Commander`, `Knight`, `Sentinel`, `Scout`, `Tactician`) plus `BastionGate` in `RankAvatar.tsx`, live `Now doing` activity strips, clickable workstream ownership cards, Command Garrison squad showcase, vertical Command Hierarchy graph, and the interactive Cross-Harness + SOTA Baseline + Harness² Recall workspace.
- Updated `skills/fleet/SKILL.md`, `rules/AGENTS.md`, offline live-web simulation in `frontend/scripts/web-engine.js`, Playwright suites in `frontend/e2e/`, MIT `LICENSE`, and fixed `.github/workflows/release.yml` so pushes to `main` run tests and UI verification cleanly while GitHub Releases only publish on `v*` tags.

## 1.31.0 - 2026-11-26

- Hardened JSON recovery, portfolio caching, git probing, and HTTP confinement in `sidecars/fleet_pane/{swarm_store,git_probe,server_core,main}.mjs`: stripped BOMs on `fleet_ops.json` and `fleet_state.json`, bounded fd reads with `O_NOFOLLOW` and `fstatSync` size caps, preserved valid sibling ops and checkpoints when skipping corrupt entries, serialized writes with unique temporary files and 64-entry retention caps, added signature-checked `portfolioCache` and `lstatSync` symlink exclusion in `scanSwarmIds` and `streamLinesIncremental`, bounded concurrent git probes (`GIT_CONCURRENCY = 4`), returned `504` on `SIGKILL` git timeouts, handled unborn repositories, detached HEADs, missing branches, and Unicode paths (`core.quotepath=false`, `GIT_OPTIONAL_LOCKS=0`), rejected symlinked `.git` directories, and enforced strict loopback `Host`, `Origin`, and path-traversal `400`/`403` checks.
- Hardened button borders, RPC timeouts, and error recovery in `frontend/src/{index.css,ui.tsx,sidecar.ts,App.tsx}`, `frontend/src/components/{WorktreesView,TriageView}.tsx`, `frontend/vite.config.ts`, and `frontend/e2e/gate.mjs`: moved base component rules into `@layer components` with explicit variant borders so `Rebase` and worktree action buttons keep 1px borders across Light and Dark themes, added `fetchWithTimeout` and `AbortSignal` support across RPCs, added `Abort` and `Retry` controls on stalled or failed worktree actions and `Retry next 32 KiB` diff pagination, added inline `Retry` recovery for worktree, portfolio, and checkpoint errors, added same-tick locks on triage ack and checkpoint actions, and surfaced elapsed wait indicators on pending `OperatorOpsStrip` entries.
- Captured light and dark `docs/screenshots/hardening-c4h1-{light,dark}.png` (`380x844` sidebar) and `docs/screenshots/hardening-c4h1-1440-{light,dark}.png` (`1440x900`), bumped all manifests and runtime endpoints to `1.31.0`, and verified post-final-edit: `52/52` backend unit tests, `74/74` gate, `8/8` replay, `30/30` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` across 13 files and built `dist`, render tier ran), `446,260 B` raw (`435.8 KiB`) / `131,034 B` gz (`128.0 KiB`), `37.64 ms` boot, `118.38 MB` RSS, `1,765.1 req/s` (`17.3 ms` p95, `0/4,423` errors), `5/5` SSE, and `30/30` fuzz.

## 1.30.0 - 2026-11-26

- Added swarm worktree discovery, conflict hunk inspection, paginated diffs, and non-fast-forward landing in `sidecars/fleet_pane/{git_probe,server_core}.mjs`: extended `GET /api/worktrees?roots=...&conversationId=...` to resolve and deduplicate explicit and swarm-discovered repo roots via `resolveGitRepoRoot` (preventing duplicate cards when multiple member worktrees in the same repo are passed in `roots=`) and tag each unique worktree with `swarmOwner` (`member`, `status`, `workspaceMode`), extended `GET /api/worktrees/diff` with `mode=conflict` (`git merge-tree --write-tree` conflict hunks against `targetBranch`) and `<= 32 KiB` byte-offset pagination (`offset`, `nextOffset`, `hasMore`, `totalBytes`), and added confirmation-gated `squash_merge` and `merge_commit` actions (with optional sanitized `commitMessage`, automatic `409` conflict abort/reset returning `conflictFiles`, and cache invalidation) to `POST /api/worktrees/action`.
- Upgraded the Git worktrees UI and offline parity in `frontend/src/{types.ts,sidecar.ts,App.tsx}`, `frontend/src/components/WorktreesView.tsx`, and `frontend/scripts/web-engine.js`: added `swarmOwner` badges, `Squash Merge` and `Merge Commit` confirmation drawers with optional commit message input, `Conflict diff` expandable `mode=conflict` hunks with `Load next 32 KiB` pagination, automatic `diffByKey` cache clearing across refreshes, actions, and swarm switches, `Send conflict to @owner` recovery routing via `POST /api/control`, responsive `basis-60` badge wrapping at `380px`, and full E3 coverage in `frontend/e2e/{gate,test-live-web}.mjs`.
- Captured light and dark `docs/screenshots/worktree-conflicts-c4e3-{light,dark}.png` (`380x844` sidebar) and `docs/screenshots/worktree-conflicts-c4e3-1440-{light,dark}.png` (`1440x900`), bumped all manifests and runtime endpoints to `1.30.0`, and verified post-final-edit: `49/49` backend unit tests, `72/72` gate, `8/8` replay, `30/30` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` across 13 files and built `dist`, render tier ran), `435,483 B` raw (`425.3 KiB`) / `128,851 B` gz (`125.8 KiB`), `49.11 ms` boot, `115.29 MB` RSS, `1,776.7 req/s` (`12.95 ms` p95, `0/4,449` errors), `5/5` SSE, and `30/30` fuzz.

## 1.29.0 - 2026-11-26

- Added the multi-swarm portfolio index, persistent triage state, and swarm checkpoints in `sidecars/fleet_pane/{swarm_store,server_core,git_probe}.mjs`: introduced an `LRU=64` lightweight summary index and extended `SwarmSummary` (`costUsd`, `gateState`, `blockedCount`, `failureCount`, `repo`, `archived`, `topUrgent`), persisted `pinnedSeqs`, `ackedTriage`, `archived`, and `checkpoints` atomically in `brain/`-confined `fleet_state.json`, and exposed `GET /api/portfolio`, `POST /api/triage/ack`, `POST /api/pins`, `POST /api/swarm/archive`, `GET /api/checkpoints`, `POST /api/checkpoints` (capturing git worktree HEADs and clean flags), and `POST /api/checkpoints/restore` (`plan` CAS restore and `resume_prompt`) across both the standalone HTTP router and `runSidecarApp`.
- Added the Portfolio Command Drawer, persistent triage ack/snooze and server-synced pins, and Swarm Checkpoints UI in `frontend/src/{types.ts,sidecar.ts,ui.tsx,App.tsx}`, `frontend/src/components/{TriageView,CommandPalette}.tsx`, and `frontend/scripts/web-engine.js`: added the header Portfolio status pill and `PortfolioDrawer` (aggregated USD spend, urgent cross-swarm triage queue with `Jump to swarm`, gate state badges, and `Show archived` / `Archive` controls), wired `Ack`, `Snooze`, `Unack`, and `Show acked` across Triage and Command Palette, aligned `ackedTriage`, `ackUntilSeq`, and `cp.plan` diff/goal resolution with Zone A, added `SwarmCheckpointsSection` (`Create checkpoint`, `Compare vs live`, `Restore plan`, and `Resume prompt`), and synced `/api/pins` with local fallback.
- Captured light and dark `docs/screenshots/portfolio-checkpoints-c4e2-{light,dark}.png` (`380x844` sidebar) and `docs/screenshots/portfolio-checkpoints-c4e2-1440-{light,dark}.png` (`1440x900`), bumped all manifests and runtime endpoints to `1.29.0`, and verified post-final-edit: `47/47` backend unit tests, `72/72` gate, `8/8` replay, `30/30` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` across 13 files and built `dist`, render tier ran), `429,110 B` raw (`419.1 KiB`) / `127,122 B` gz (`124.1 KiB`), `52.36 ms` boot, `109.61 MB` RSS, `1,584.9 req/s` (`14.81 ms` p95, `0/3,975` errors), `5/5` SSE, and `30/30` fuzz.

## 1.28.0 - 2026-11-26

- Added the closed-loop operator command ledger and non-blocking async sidecar RPC dispatch in `sidecars/fleet_pane/{swarm_store,server_core}.mjs`, `rules/AGENTS.md`, and `skills/fleet/SKILL.md`: persisted a 64-entry atomic ring in `fleet_ops.json` (with CWE-22/CWE-59 symlink confinement, `[opId=...]` tagging across coordinator directives and nudges, automatic reconciliation against `board.jsonl`, `members.json`, `plan.json`, coordinator `ERROR_MESSAGE` steps, and 45s timeouts), exposed `ops` on `SwarmSnapshot` and `GET /api/swarm/delta`, added `GET /api/ops` and `POST /api/ops/action` (`retry`, `dismiss`, `mark_verified`) across both the standalone router and `runSidecarApp`, switched `POST /api/control` and `POST /api/nudge` to return `200` immediately with `opId`, `status: "dispatched"`, and `coordinatorState`, and guarded `switch_model` with HTTP `409 worker_not_waiting` unless `allowWorking: true` is confirmed.
- Added the Operator Command Queue UI, honest dispatch notifications, and working-worker Switch Model guard in `frontend/src/{types.ts,sidecar.ts,ui.tsx,App.tsx}`, `frontend/src/components/{BoardView,RosterView,TriageView}.tsx`, and `frontend/scripts/web-engine.js`: built `OperatorOpsStrip` in both Roster and Board (displaying pending spinners, verified `#seq` links, failure and timeout alerts, and `Retry`, `Mark Verified`, and `Dismiss` actions), unified `createdAt`/`updatedAt` timestamp parsing and string/object `coordinatorState` handling across live sidecar and `web-engine.js`, replaced optimistic "Switched" / "Sent" toasts with coordinator-aware `Dispatched <opId> (awaiting coordinator)` notices, and added the `allowWorking` confirmation checkbox plus `409 worker_not_waiting` recovery inside the Roster Switch Model drawer.
- Captured light and dark `docs/screenshots/ops-control-{light,dark}.png` (`380x844` sidebar) and `docs/screenshots/ops-control-1440-{light,dark}.png` (`1440x900`), bumped all manifests and runtime endpoints to `1.28.0`, and verified post-final-edit: `43/43` backend unit tests, `69/69` gate, `8/8` replay, `28/28` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` across 13 files and built `dist`, render tier ran), `404,506 B` raw (`395.0 KiB`) / `120,652 B` gz (`117.8 KiB`), `51.07 ms` boot, `115.6 MB` RSS, `1,767.1 req/s` (`12.94 ms` p95, `0/4,425` errors), `5/5` SSE, and `30/30` fuzz.

## 1.27.0 - 2026-11-26

- Hardened backend delta, transcript, and cost boundary paths in `sidecars/fleet_pane/{server_core,swarm_store}.mjs`: cleaned up aborted `GET /api/swarm/delta` waiters without hitting the waiter cap, rejected prototype-polluting query keys in `parseQueryFast`, handled corrupt partial tails, same-size rewrites, and truncate-then-grow resets in `buildSwarmDelta`, added intermediate symlink CWE-59 checks, tuned Bearer/token scrubbing, and UTF-8-safe byte slicing in `readTranscriptSteps`, and clamped negative, `NaN`, and `Infinity` token/cost values while resetting `byModel` on transcript shrink or rotation.
- Hardened Cycle 3 frontend sync, trace inspection, and cost bounds in `frontend/src/{App.tsx,sidecar.ts,ui.tsx}`, `frontend/src/components/{RosterView,TriageView}.tsx`, and `frontend/scripts/web-engine.js`: deduplicated out-of-order and replayed `seq` frames and capped 5xx backoff with abort cleanup on swarm switch, added epoch and `AbortController` guards for overlapping `ForensicTranscriptDrawer` loads plus Escape close and empty-trace states, and guarded 0-token, `NaN`/`Infinity`, negative savings, and unknown `contextLimit` states across `TokenBurnStrip`, `RosterView`, digests, and archives.
- Captured light and dark `docs/screenshots/hardening-c3-{light,dark}.png`, bumped all manifests and runtime endpoints to `1.27.0`, and verified post-final-edit: `40/40` backend unit tests, `67/67` gate, `8/8` replay, `26/26` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` and built `dist`), `394,513 B` raw (`385.3 KiB`) / `118,034 B` gz (`115.3 KiB`), `51.48 ms` boot, `105.63 MB` RSS, `1,240.8 req/s` (`22.24 ms` p95, `0/3,113` errors), `5/5` SSE, and `30/30` fuzz.

## 1.26.0 - 2026-11-26

- Added `getModelSpec` (covering Gemini 1M, Claude 200k and `[1m]`, OpenAI 128k/200k/400k, and safe unknown fallbacks) and incremental per-model `byModel` spend tracking across `switch_model` in `sidecars/fleet_pane/swarm_store.mjs`. Each `SwarmMember`, `SwarmSnapshot`, `SwarmSummary`, and `buildSwarmDelta` payload now carries `contextLimit`, `contextPct`, `cost` (`totalUsd`, `inputUsd`, `cacheReadUsd`, `outputUsd`, `cacheSavingsUsd`, `cacheHitPct`, `pricingKnown`), and `byModel`, while `computeBurnSummary` ranks workers by USD spend when pricing is known and weights cache-read savings.
- Updated `frontend/src/{types.ts,sidecar.ts,ui.tsx}`, `frontend/src/components/RosterView.tsx`, and `frontend/scripts/web-engine.js` with `mergeSwarmDelta` cost and context propagation, `fmtUsd` and `fmtContextCap` helpers, dynamic context saturation meters (`cap 1M` vs `cap 200k`), per-worker USD spend (`Unpriced` fallback) and cache-hit badges, and USD spend plus cache-savings summaries in `TokenBurnStrip`, `formatSwarmDigest`, and `formatSwarmArchive`.
- Captured light and dark `docs/screenshots/cost-economics-{light,dark}.png`, bumped all manifests and runtime endpoints to `1.26.0`, and verified post-final-edit: `36/36` backend unit tests, `64/64` gate, `8/8` replay, `25/25` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` and built `dist`), `389,954 B` raw (`380.8 KiB`) / `116,886 B` gz (`114.1 KiB`), `39.7 ms` boot, `108.97 MB` RSS, `1,739.0 req/s` (`12.93 ms` p95, `0/4,364` errors), `5/5` SSE, and `30/30` fuzz.

## 1.25.0 - 2026-11-26

- Added `readTranscriptSteps` in `sidecars/fleet_pane/swarm_store.mjs` and `GET /api/transcript` in `sidecars/fleet_pane/server_core.mjs` (both the standalone router and `runSidecarApp`, with `capabilities.transcriptInspector: true` on `/api/health`). The endpoint reads `transcript.jsonl` backwards in bounded `<= 512 KiB` scans, confines paths through `members.json` and `realpathSync` under `<appData>/brain/<memberConv>/.system_generated/logs/transcript.jsonl`, correlates `PLANNER_RESPONSE` tool calls with `GENERIC` tool outputs and errors (inferring missing planner timestamps from paired `GENERIC` steps), masks `/home/` paths and common API tokens (`Bearer`, `sk-`, `ghp_`, `gho_`, `AIza`, `xoxb-`, `AKIA`, PEM private keys, and env secrets), truncates text at `1200` chars and payloads at `2048` bytes, and paginates with `before`, `limit` (`1..50`), and `filter` (`all`, `errors`, `tools`).
- Added `ForensicTranscriptDrawer` and `StepInspector` in `frontend/src/ui.tsx`, `fetchMemberTranscript` in `frontend/src/sidecar.ts`, transcript types in `frontend/src/types.ts`, `Inspect trace` actions in `RosterView.tsx` and `TriageView.tsx`, and offline `/api/transcript` parity in `frontend/scripts/web-engine.js`. Operators can filter by `All`, `Errors`, or `Tools`, expand tool arguments and stderr tracebacks, copy masked errors, and paginate older steps down to `380px` sidebar width in both Light and Dark themes.
- Captured light and dark `docs/screenshots/forensic-trace-{light,dark}.png`, bumped all manifests and runtime endpoints to `1.25.0`, and verified post-final-edit: `33/33` backend unit tests, `64/64` gate, `8/8` replay, `24/24` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` and built `dist`), `385,808 B` raw (`376.8 KiB`) / `115,758 B` gz (`113.0 KiB`), `51.54 ms` boot, `105.93 MB` RSS, `1,373.1 req/s` (`16.91 ms` p95, `0/3,439` errors), `5/5` SSE, and `30/30` fuzz.

## 1.24.0 - 2026-11-26

- Added an incremental `board.jsonl` byte-offset tail cache (`LRU=8`) and `buildSwarmDelta` in `sidecars/fleet_pane/swarm_store.mjs`, paired with `GET /api/swarm/delta` (`fs.watch` coalesced wakeup, `125ms` fallback poll, `<=64` waiters, and `capabilities.deltaStream: true`) in both `createStandaloneRouter` and `runSidecarApp` inside `sidecars/fleet_pane/server_core.mjs`.
- Added sub-200ms delta sync (`fetchSwarmDelta` and `mergeSwarmDelta`) in `frontend/src/{types.ts,sidecar.ts,App.tsx}`, replacing 2s full-board polling with abort-safe `GET /api/swarm/delta?waitMs=20000` long-polling when `!canSse && canDelta`, routing SSE `ping` and `swarm` refreshes through `/api/swarm/delta`, and matching offline behavior in `frontend/scripts/web-engine.js`.
- Fixed release packaging in `.github/workflows/release.yml` by copying `sidecars/fleet_pane/server_core.mjs` into `$stage/sidecars/fleet_pane/` and running a staged `--standalone --port 0` `/api/health` and `/api/swarms` smoke check before archiving.
- Resolved UI audit checks across `frontend/src/{fonts.css,ui.tsx}` and `frontend/src/components/{TriageView,BoardView,WorktreesView}.tsx` to maintain zero fails and zero warnings on both source and built bundles.
- Captured light and dark `docs/screenshots/delta-{light,dark}.png`, bumped all manifests and runtime endpoints to `1.24.0`, and verified post-final-edit: `31/31` backend unit tests, `63/63` gate, `8/8` replay, `23/23` `test-live-web.mjs`, UI audit 0/0/0 (`frontend/src` and built `dist`), `373,794 B` raw (`365.0 KiB`) / `113,137 B` gz (`110.5 KiB`), `55.13 ms` boot, `110.22 MB` RSS, `1,387.7 req/s` (`15.49 ms` p95, `0/3,480` errors), `5/5` SSE, and `30/30` fuzz.

## 1.23.0 - 2026-11-26

- Hardened the Node sidecar in `sidecars/fleet_pane/{swarm_store,channels,git_probe,server_core}.mjs`: added primitive type guards (`safeStr`, `safeSeq`) against non-primitive JSON payloads, bounded 2 MiB line buffering in `streamLinesIncremental`, last-good `view.json` fallback on transient parse errors, content-hash `plan.json` ETags for same-size CAS conflict detection, bounded LRU caches, CWE-59 symlink and escaping-root guards in `git_probe.mjs`, streaming bounded git diff execution, custom default branch fallbacks, and strict `/api/plan` and `/api/control` input validation (including coordinator kill protection, 404/409 target checks, and control-character rejection).
- Hardened the React sidebar UI in `frontend/src/{App,ui,sidecar,icons}.tsx` and `frontend/src/components/{TriageView,WorktreesView,BoardView,RosterView}.tsx`: added 3-way `Reload & merge` recovery on `409 Conflict` in the Live Plan Editor, depth-guarded `safePlanText` and `view.json` error cards, HTTP 200 `dry_run_merge` conflict classification with inline recovery hints and dismiss controls, 340px collision pill wrapping, synchronous ref double-submit locks on `/api/control` actions, missing-coordinator warnings, empty-channel fallback states, and `#seq` backlink filter recovery.
- Removed obsolete legacy UI component copies, `frontend/scripts/sync-used.mjs`, and `frontend/e2e/fixtures/agent.sh`, cleaned `frontend/tsconfig.json`, and updated `frontend/e2e/README.md` for the Node sidecar E2E suite.
- Captured light and dark `docs/screenshots/hardening-{light,dark}.png`, bumped all manifests and runtime endpoints to `1.23.0`, and verified post-final-edit: `29/29` backend unit tests (`753.9 ms`), `61/61` gate, `8/8` replay, `22/22` `test-live-web.mjs`, UI audit 0/0/0, `367,693 B` raw (`359.1 KiB`) / `111,231 B` gz (`108.6 KiB`), `52.47 ms` boot, `122.0 MB` RSS, `2,189.3 req/s` (`9.77 ms` p95, `0/5,487` errors), `5/5` SSE, and `30/30` fuzz.

## 1.22.0 - 2026-11-26

- Added `POST /api/control` in `sidecars/fleet_pane/server_core.mjs` (both the standalone router and `runSidecarApp`) supporting `board_post`, `spawn_worker`, `switch_model`, `kill_worker`, `channel_op`, and `gate_verdict`, with Host-403, Origin-403, 64 KB `413` checks, `confirm: true` validation, `404` coordinator resolution, `501` non-sidecar guard, `409` unmerged worktree protection via `probeMemberWorktree` in `sidecars/fleet_pane/git_probe.mjs`, and `[fleet-operator:<op>]` directive formatting documented in `skills/fleet/SKILL.md` and `rules/AGENTS.md`.
- Added `replyRefs` thread backlink indexing and `findCoordinatorConvId` in `sidecars/fleet_pane/swarm_store.mjs`.
- Upgraded `frontend/src/{types.ts,sidecar.ts,App.tsx,ui.tsx}` and `frontend/src/components/{BoardView,RosterView,CommandPalette}.tsx` with the New Swarm launcher modal, Command Palette Spawn Worker and Board Post actions, Board channel filter tabs, Channel Manager drawer, sticky confirmation-gated Board/Channel Composer, clickable `#seq` `replyRefs` backlink chips, Roster Spawn Worker and Switch Model drawers, confirmation-gated Kill Worker `409` warning and Force kill flow, Gate Readiness verdict controls, `addArtifactComment` host bridge, and matching offline parity in `frontend/scripts/web-engine.js`.
- Fixed header swarm selector flex width in `frontend/src/App.tsx` so the `<select>` shrinks cleanly beside the 5 header icon buttons at 380px, and imported `memberView` from `sidecars/fleet_pane/channels.mjs` into `sidecars/fleet_pane/swarm_store.mjs` for `unseenBy` channel visibility.
- Captured light and dark `docs/screenshots/control-{light,dark}.png`, updated version parity to `1.22.0`, and verified post-final-edit: `22/22` backend unit tests (`622.41 ms`), `57/57` gate, `8/8` replay, `21/21` `test-live-web.mjs`, UI audit 0/0/0, `357,566 B` raw (`349.2 KiB`) / `108,730 B` gz (`106.2 KiB`), `39.65 ms` boot, `113.73 MB` RSS, `2,300.7 req/s` (`12.66 ms` p95, `0/5,770` errors), `5/5` SSE, and `30/30` fuzz.

## 1.21.0 - 2026-11-26

- Added cross-worktree file collision detection (`collisions` across working changes and committed `branchFiles`), `git merge-tree --write-tree` mergeability and `conflictFiles` checks, recent branch commit summaries, and `mode=working|branch` bounded diffs in `sidecars/fleet_pane/git_probe.mjs`.
- Added `POST /api/worktrees/action` in `sidecars/fleet_pane/server_core.mjs` (`dry_run_merge`, `ff_merge`, `rebase` with automatic `--abort` on conflict, and safe non-force `remove_worktree` restricted to clean merged branches) using `execFile`, `realpath` worktree confinement, Host-403, Origin-403, and a `16 KiB` body limit.
- Upgraded `frontend/src/components/WorktreesView.tsx`, `frontend/src/sidecar.ts`, `frontend/src/types.ts`, and offline `web-engine.js` with the File collisions banner, mergeability badges, recent commit list, Working Changes vs Branch Diff toggle, and confirmation-gated merge, rebase, and cleanup controls with inline conflict file lists.
- Refreshed light and dark `docs/screenshots/worktrees-{light,dark}.png`, updated version parity to `1.21.0`, and verified post-final-edit: `18/18` backend unit tests, `52/52` gate, `8/8` replay, `18/18` `test-live-web.mjs`, UI audit 0/0/0, `336,001 B` raw (`328.1 KiB`) / `103,435 B` gz (`101.0 KiB`), `91.09 ms` boot, `100.22 MB` RSS, `828.5 req/s` (`22.29 ms` p95, `0/2,080` errors), `5/5` SSE, and `30/30` fuzz.

## 1.20.0 - 2026-11-26

- Fixed the React 19 white-screen crash on native Antigravity `plan.json` files (`goal.{title,line}`, `tasks`, `threads`) by implementing `normalizePlan` in `sidecars/fleet_pane/swarm_store.mjs` and defensive plan rendering across `frontend/src/{types.ts,ui.tsx,components/TriageView.tsx}` plus narrator `view.json` surfacing (`headline`, `phase`, `running_summary`, `now`, `attention`).
- Added atomic two-way plan editing via `POST /api/plan` in `sidecars/fleet_pane/server_core.mjs` (registered in both the standalone router and `runSidecarApp`, with Host-403, Origin-403, 64 KB body cap, `ifMatch` CAS `409 Conflict` detection, native schema preservation, and optional coordinator notification) paired with an inline confirmation-gated Live Plan Editor in `TriageView.tsx` and offline `web-engine.js` parity.

## 1.19.0 - 2026-11-25

- Added zero-client idle sleep mode in `sidecars/fleet_pane/server_core.mjs` (`idleSleep` + `sseClients` state exposed on `/api/health` and `getSleepState()`): servers boot idle with zero polling timers, clear `sseTimer` and re-enter `idleSleep` immediately when the last SSE client disconnects, and wake immediately on the next API or stream request.
- Added 1-click sanitized Full Swarm Archive Export (`formatSwarmArchive` in `frontend/src/ui.tsx`, `[data-testid="export-archive-md"]` and `[data-testid="export-archive-json"]` in `frontend/src/components/TriageView.tsx` and `App.tsx`) producing `fleet.swarm-archive.v1` JSON and Markdown archives covering plan, gate readiness, worker state, triage, full board transcript, and worktree readiness with zero `/home/` path leaks, plus hidden-tab timer pause in `App.tsx` and offline `web-engine.js` parity.
- Verified post-final-edit: `13/13` backend unit tests (`458.7 ms`), `52/52` gate, `8/8` replay, `14/14` `test-live-web.mjs`, UI audit 0/0/0, `63.74 MB` (`65,268 KB`) `--jitless` `VmHWM` on `2k/50k` (`4,584.3 req/s`), `1,833.4 req/s` (`14.11 ms` p95, `0` errors, `30/30` fuzz, `5/5` SSE) on `audit_runner.py` under isolated CPU affinity, `311,474 B` raw / `97,019 B` gz (`94.7 KiB`), and refreshed Light and Dark `docs/screenshots/*.png`.

## 1.18.0 - 2026-11-25

- Added a bounded, strictly read-only, mtime-cached 8 KB tail reader (`readTranscriptActivityTail`) in `sidecars/fleet_pane/swarm_store.mjs` reusing the shared 32 KB chunk buffer and masking `/home/` and `/Users/` paths as `~/`, attaching `activityPeek` (`status`, `label`, `tool`, `ts`) to non-killed members in `buildSwarmSnapshot`, `frontend/src/types.ts`, and `frontend/scripts/web-engine.js`.
- Added shared `<MemberActivityLine />` in `frontend/src/ui.tsx` rendered across Roster worker cards (`[data-testid="roster-activity-peek-*"]` in `RosterView.tsx`) and Triage attention rows (`[data-testid="triage-activity-peek-*"]` in `TriageView.tsx`) for both working and waiting workers.
- Deferred background `server_core.mjs` warmup and `--jitless` `node:v8` tuning by 25 ms after standalone HTTP socket bind in `sidecars/fleet_pane/main.mjs` and set `--max-old-space-size=16` in `sidecars/fleet_pane/sidecar.json` (`39.59 ms` cold boot on `audit_runner.py`, `102.05 ms` `--jitless` boot, `63.61 MB` `--jitless` `VmHWM` on `2k/50k`, `4,764.6 req/s` keep-alive, `1,839.4 req/s` / `11.90 ms` p95 / `99.84 MB` default RSS / `0` errors / `30/30` fuzz / `5/5` SSE on `audit_runner.py` under isolated CPU affinity), refreshed all 8 `docs/screenshots/*.png`, and verified `12/12` backend unit tests, `51/51` gate, `8/8` replay, `13/13` live-web, and UI audit 0/0/0.

## 1.17.0 - 2026-11-25

- Added a 1-click **Copy Handoff Digest** control (`[data-testid="copy-handoff-digest"]`) inside the Triage header in `frontend/src/components/TriageView.tsx` and upgraded `formatSwarmDigest` in `frontend/src/ui.tsx` to export plain-prose Markdown covering active goal, verification gate, gate readiness and wave velocity, worker states, verified deliverables, recent commit refs, blockers, and worktree safe-land readiness with zero local `/home/` path leaks.
- Added a non-intrusive SSE reconnect and sync-staleness banner (`[data-testid="sse-resync-banner"]` and `[data-testid="sse-resync-btn"]`) in `frontend/src/App.tsx`, paired with explicit `event: ping` SSE keepalive frames in `sidecars/fleet_pane/server_core.mjs` so stalled or paused connections surface cleanly and resync in one click.
- Split standalone HTTP startup into a lean bootstrapper in `sidecars/fleet_pane/main.mjs` (`server_core.mjs` plus lazy `node:zlib` loading copied by `install.sh`) reaching as low as `52.32 ms` unpinned default-V8 cold boot, refreshed all 8 Light and Dark screenshots (`docs/screenshots/*.png`), and verified `11/11` backend tests, `50/50` gate, `8/8` replay, `12/12` live-web, `0` UI audit issues, `64.56 MB` (`66,108 KB`) `--jitless` `VmHWM` on `2k/50k`, `1,487.4 req/s` (`13.83 ms` p95, `0` errors, `30/30` fuzz, `5/5` SSE) on `audit_runner.py` under isolated CPU affinity, and `308,802 B` raw / `96,193 B` gz (`93.9 KiB`).

## 1.16.0 - 2026-11-25

- Added worktree safe-land readiness (`baseBranch`, `ahead`, `behind`, and `landStatus` across `ready`, `rebase`, `dirty`, `merged`, and `main`) in `sidecars/fleet_pane/git_probe.mjs`, `frontend/src/{types.ts,components/WorktreesView.tsx}`, and `frontend/scripts/web-engine.js`, with 1-click copyable safe-merge, rebase, status, and cleanup commands (`[data-testid="wt-land-status-*"]`, `[data-testid="wt-land-cmd-*"]`) masking local home paths with `~/`.
- Expanded `CommandPalette` (`Cmd/Ctrl+K` in `frontend/src/components/CommandPalette.tsx` and `App.tsx`) into a cross-swarm action index covering workers (`Filter Board: @worker`, `Roster: @worker`, `Open chat: @worker`), triage items and next-gate actions, the 20 newest board posts, workspace worktrees, and all active swarms.
- Deferred `node:v8` `--jitless` tuning (`--max-semi-space-size=1 --optimize-for-size --memory-reducer`) and store loading until after standalone HTTP socket binding in `sidecars/fleet_pane/main.mjs`, widened `swarmPayloadCache` stat checks to 1s (`swarmsListCache` to 1.5s), refreshed all 8 Light and Dark screenshots (`docs/screenshots/*.png`), and verified `11/11` backend tests, `48/48` gate, `8/8` replay, `11/11` live-web, `0` UI audit issues, `62.39 MB` (`63,888 KB`) `--jitless` `VmHWM` on `2k/50k` (`6,921.0 req/s`), `1,364.4 req/s` (`14.60 ms` p95, `64.64 ms` boot, `100.86 MB` default RSS, `30/30` fuzz, `5/5` SSE) on `audit_runner.py`, and `306,653 B` raw / `95,549 B` gz (`93.3 KiB`).

## 1.15.0 - 2026-11-25

- Added 1-click stalled and idle worker recovery and direct member-filtered Board jumps across `[data-testid="worker-recovery-strip"]` in `TriageView.tsx`, `[data-testid="gate-target-jump"]` in `ui.tsx` (`GateReadinessCard`), `[data-testid="roster-recover-*"]` and `[data-testid="roster-board-*"]` in `RosterView.tsx`, lifted `boardAgentFilter` in `App.tsx` and `BoardView.tsx`, `buildRecoverPrompt` in `ui.tsx`, and `lastPostSeq` triage attachment in `swarm_store.mjs` and `web-engine.js`.
- Bound standalone TCP listening before lazily importing `./swarm_store.mjs` in `sidecars/fleet_pane/main.mjs`, answered `/api/health` immediately on boot, added a synchronous `getWorktreesPackedSync` cache hit path, widened `swarmPayloadCache` stat checks to 500ms with a 1-entry cap, and tuned `--max-old-space-size=20` in `sidecar.json` (`63.01 MB` `--jitless` `VmHWM` on `2k/50k`, `7,068.5 req/s` `--jitless` keep-alive, `99.27 MB` cold default audit RSS, `1,005.8 req/s` / `17.89 ms` p95 / `30/30` fuzz / `5/5` SSE under isolated CPU affinity).
- Rebuilt `dist/index.html` (`304,263 B` raw / `94,884 B` gz, `491,855 B` offline `dist-live-web/index.html`), refreshed all 8 Light and Dark screenshots in `docs/screenshots/`, and verified `11/11` backend tests, `46/46` Playwright gate, `8/8` replay, `11/11` live-web, and `0 FAIL / 0 REFLEX / 0 WARN` UI audit.

## 1.14.0 - 2026-11-25

- Added a wave velocity and pass-rate summary pill (`[data-testid="wave-velocity-pill"]`) to `GateReadinessCard` via `computeGateReadiness` in `sidecars/fleet_pane/swarm_store.mjs`, `frontend/src/{types.ts,ui.tsx}`, and `frontend/scripts/web-engine.js`. It reports pass percentage, waves per hour across timestamps, `[done]` / `[verified]` / `[scale-verified]` / `[blocked]` counts, and a 1-click `[data-testid="gate-shipped-jump"]` button targeting the newest shipped or verified `#seq`.
- Deferred `/preload.js` buffer creation in `sidecars/fleet_pane/main.mjs` and replaced repeated flex utility strings with `.row` in `frontend/src/` (`301,836 B` raw / `94,150 B` gz, `488,715 B` offline `dist-live-web/index.html`, `63.05 MB` `--jitless` `VmHWM` on `2k/50k`, `3,872.7 req/s` `--jitless` keep-alive, `1,272.3 req/s` / `15.30 ms` p95 / `101.73 MB` cold default audit, `30/30` fuzz, and `5/5` SSE streams under isolated CPU affinity).
- Rewrote `README.md`, `CHANGELOG.md`, `plugin.json`, and visible UI labels in plain prose (`humanizer v4.0.0`), refreshed all 8 Light and Dark screenshots in `docs/screenshots/`, and verified `11/11` backend tests, `44/44` Playwright gate, `8/8` replay, `11/11` live-web, and `0 FAIL / 0 REFLEX / 0 WARN` UI audit.

## 1.13.0 - 2026-11-25

- Extended `computeGateReadiness` in `sidecars/fleet_pane/swarm_store.mjs`, `frontend/src/{types.ts,ui.tsx}`, `TriageView.tsx`, and `frontend/scripts/web-engine.js` to compute `nextAction` (`unblock`, `verify`, `scale`, or `ship`) with `Re #<seq>:` and branch/commit context, wired to `[data-testid="gate-next-action"]` and `#gate-next-nudge` inside `GateReadinessCard`.
- Deferred `loadDistAssets` file and CRC reads until the first `/` request in `sidecars/fleet_pane/main.mjs`, guarded `/fonts/` prefix lookups, added a loopback `Host` fast path, folded gate tag scanning into the single `buildSwarmSnapshot` loop, and set `--max-old-space-size=28` in `sidecar.json` (`64.87 MB` `--jitless` `VmHWM` on `2k/50k`, `7,257.0 req/s` `--jitless` keep-alive, `2,315.7 req/s` / `9.30 ms` p95 / `50.37 ms` cold audit).
- Rebuilt `dist/index.html` (`301,440 B` raw / `94,030 B` gz), refreshed `docs/screenshots/*.png`, and verified `11/11` backend tests, `43/43` gate, `8/8` replay, `11/11` live-web, `0 FAIL / 0 REFLEX / 0 WARN` UI audit, `30/30` fuzz, and `5/5` SSE streams.

## 1.12.0 - 2026-11-25

- Added `computeGateReadiness` and `<GateReadinessCard />` across `swarm_store.mjs`, `frontend/src/ui.tsx`, and `web-engine.js` to track `[done]`, `[verified]`, `[scale-verified]`, and `[blocked]` progression with 32px stage jump buttons.
- Removed `2,000` `Buffer.subarray` wrapper allocations on `board.jsonl` reads, trimmed `worktreesPayloadCache` to 1 entry, bounded V8 old space (`--max-old-space-size=24`), and added `info` and `danger` `Button` variants plus `.h2`, `.f1`, and `.t3` classes (`65.55 MB` `--jitless` `VmHWM`, `69.16 MB` cold audit, `300,853 B` raw / `93,861 B` gz).
- Refreshed `docs/screenshots/*.png` and verified `11/11` backend tests, `43/43` gate, `8/8` replay, `11/11` live-web, `0` UI audit issues, `30/30` fuzz, and `5/5` SSE streams.

## 1.11.0 - 2026-11-25

- Added `computeBurnSummary` and `<TokenBurnStrip />` to Triage and Roster (`swarm_store.mjs`, `ui.tsx`, `TriageView.tsx`, `RosterView.tsx`, `web-engine.js`) with a stacked worker share bar, top-3 legend, and `High burn` warning badges.
- Replaced per-line `buf.subarray()` allocations in `extractIntSpan` and `extractStrSpan`, removed duplicate `indexOf` tail scans, tightened `rawTail` to `12 KB`, and bounded old space (`--max-old-space-size=32`), reaching `64.79 MB` `--jitless` `VmHWM` and `8,257.6 req/s` `--jitless` keep-alive.
- Verified `301,090 B` raw / `93,839 B` gz, refreshed screenshots, `10/10` backend tests, `42/42` gate, `8/8` replay, `11/11` live-web, `0` UI audit issues, `30/30` fuzz, and `5/5` SSE streams.

## 1.10.0 - 2026-11-25

- Added a confirmation-gated Broadcast composer in `RosterView.tsx` (`@all`, `working`, `waiting`, or custom subsets via `POST /api/nudge` with `conversationIds`) and filtered `.md` and `.json` Board exports beside Wave digest in `BoardView.tsx` (all paths masked with `~/`).
- Kept serialized snapshot buffers to drop per-request decompression on `/api/swarm`, lazy-loaded `git_probe.mjs`, `node:v8`, and `/fonts` directory scans, cached `findAppDataDirs` for 1s, restored cog `Settings` and `Wrench` SVGs, and fixed default `ic()` sizing (`64.90 MB` `--jitless` `VmHWM`, `299,493 B` raw / `93,290 B` gz).
- Refreshed all 8 screenshots and verified `9/9` backend tests, `40/40` gate, `8/8` replay, `11/11` live-web, `0` UI audit issues, `28/28` fuzz, and `5/5` SSE streams.

## 1.9.0 - 2026-11-25

- Added a proportional `working`, `waiting`, and `blocked` bottleneck heat bar to Needs you with a `Top #seq` jump button and a **Copy blocker** button that copies a `~/`-masked Markdown escalation.
- Consolidated SVG icon paths, shared `maskHome`, `submitNudge`, `openOrCopyPath`, and `PinnedList` helpers (`311,446 B` raw / `94,127 B` gz), and added `createMentionsMatcher`, `SHARED_CHUNK_BUF` carry handling, `TAIL_CAP = 16`, and single-param `parseQueryFast` (`73.16 MB` `--jitless` `VmHWM`, `8/8` backend tests, `28/28` fuzz, `5/5` SSE).
- Refreshed all 8 screenshots and verified `38/38` gate, `8/8` replay, `11/11` live-web, and `0` UI audit issues.

## 1.8.0 - 2026-11-25

- Added `GET /api/worktrees/diff` in `git_probe.mjs` and `main.mjs` returning bounded (`<= 8 KB`) `git diff HEAD` hunks and untracked previews confined with `realpathSync`, wired to **Diff peek** toggles in `WorktreesView.tsx`.
- Consolidated icons onto shared SVG path primitives (`322,939 B` raw / `93.1 KiB` gz), extracted `InlineComposer`, `MediaPathChips`, `ActivityPeek`, and `copyText` helpers, switched ETags to `zlib.crc32`, fixed quadratic chunk scanning in `swarm_store.mjs`, and tuned `sidecar.json` (`72.82 MB` `VmHWM`).

## 1.7.0 - 2026-11-25

- Added Board quick filters (`All`, `Needs reply`, `[done]`, `[blocked]`, cycled with `f`), a **Wave digest** Markdown copy button, and `~/` sanitization on pinned post previews.
- Replaced `cmdk` with a dependency-free React command palette (`<345 KB` raw / `<100 KB` gzip), emitted build-time `dist/index.html.gz` read directly by `main.mjs`, cut tail retention to `16 KB`, and set V8 bounds in `sidecar.json` to keep `2k/50k` Peak `VmHWM` below `75 MB`.

## 1.6.0 - 2026-11-25

- Added scalar transcript scanning in `swarm_store.mjs` without per-line string allocations, removed duplicate cold-boot snapshot generation, enabled `--optimize-for-size`, and trimmed `@radix-ui/react-dialog` out of `cmdk` (`~350 KB` raw / `~104 KB` gzip).
- Added clickable `#seq` and **Reply** quote replies on Board posts, `r` reply shortcut on Triage, `?` shortcut modal, `Screenshot:` chips, and `~/` path masking.

## 1.5.0 - 2026-11-25

- Added worker duration badges (`Working 1m`, `Waiting 3m`, `stalled`) and **Ask status / Wrap up** preset buttons in Triage and Roster alongside control-character validation on `POST /api/nudge`.
- Windowed Board feeds to the newest 80 posts with expansion on `#seq` jumps, replaced `sonner` with `FleetToaster` (`<380 KB` raw / `~112 KB` gzip), and moved `swarm_store.mjs` to in-place board normalization with 32-line `tailSteps` rings (`<95 MB` `VmHWM`).

## 1.4.0 - 2026-11-25

- Added Triage keyboard navigation (`j` and `k` to move focus, `o` or `Enter` to open chat, `p` to pin `#seq`, `1` to `5` to switch tabs).
- Expanded `git status --porcelain=v1 -z` inspection with path and symlink confinement in `git_probe.mjs` plus **Open file** rows in `WorktreesView.tsx`.
- Replaced `motion/react` with `Element.animate` (`src/motion.ts`) to cut bundle size below `410 KB` raw, and added bounded LRU caches in `swarm_store.mjs`.

## 1.3.0 - 2026-11-25

- Added `GET /api/swarm/stream` (`text/event-stream`) pushing `etag` updates via `computeSwarmFingerprint` (64-client cap, shared 150ms watcher, 15s heartbeat) with polling fallback inside `SidecarApp`, tested across 5 concurrent SSE clients.
- Added persistent `Pin #seq` toggles, aligned `#seq` jump pills at `380px` sidebar width, and set `chmod 755` on the install staging directory in `install.sh`.

## 1.2.0 - 2026-11-25

- Added confirmation-gated **Unstick / Resume / Ask status** presets on blocked, quota, error, and stalled Triage items, **Open file** buttons via `toggleAuxPane`, and context saturation badges (`% ctx`) in `RosterView`.
- Switched transcript history scanning to scalar extraction (parsing JSON only for the newest 32-line tail), stopped keeping parsed 2,000-message graphs once serialized buffers exist, added 250ms stat-guarded caches, and capped old space at `64 MB`.
- Enabled `text-wrap: pretty` on paragraphs and verified `0` UI audit issues, `30/30` Playwright gate, `6/6` replay, and `11/11` `live-web` checks.

## 1.1.0 - 2026-11-25

- Sized all 5 tabs (`Triage`, `Board`, `Roster`, `Graph`, `Git`) for `340px` to `380px` sidebars without horizontal overflow, updated headings to sentence case, flattened nested card borders, and humanized workstream statuses.
- Added **Activity Peek** drawers for worker thinking headings and last 5 tool calls, plus a **Copy swarm digest** Markdown action.
- Moved `board.jsonl` and `transcript.jsonl` reading to 128 KB chunked incremental byte-offset tailing with inode and truncation resets.

## 1.0.0 - 2026-11-25

- Converted Fleet from a standalone Rust binary to an Antigravity `SIDECAR_UI_ENTRYPOINT_AUX_PANE` plugin with `SidecarApp` and `/preload.js` bridges, `/fleet` skill, standing swarm rules, and atomic `./install.sh`.
- Built the dependency-free Node ESM backend (`sidecars/fleet_pane/`) reading `.system_generated/{swarm,logs}/` read-only with token/step telemetry, `plan.json` workstreams, triage items, `git worktree` inspection, multi-swarm switching, confined `/api/frame` images, pre-compressed gzip + `ETag`/`304`, loopback `Host`/`Origin` `403` guards, `413` limits, and confirmation-gated `POST /api/nudge`.
- Built the React 19 + TypeScript sidebar SPA with live host `theme-change` sync, Settings-only Light/Dark switch, `Geist` and `Geist Mono` fonts, and offline `dist-live-web/index.html` simulation.

## 0.12.0 - 2026-11-25

- Upgraded `src/http_assets.rs` DEFLATE to Package-Merge dynamic Huffman (`<360 KB` gzip) and streamed `serde_json::to_writer` into `Arc<Vec<u8>>` HTTP buffers.
- Added `src/router.rs` scoring installed CLIs from persisted pass rates and `<data_dir>/lessons.json` repair memory (`src/autoheal.rs`), plus windowed `DiffViewer`, DAG wave telemetry, and `web-engine.js` parity.

## 0.11.0 - 2026-11-25

- Replaced sequential `which` / `where` subprocesses with `$PATH` lookup and single-pass `PersistedStore` loading (`<30 ms` cold boot at 2k sessions).
- Added `WaveShipModal` (`git merge-tree` preflight and batch `POST /api/sessions/batch-pr`), deterministic auto-heal failure classification (`src/autoheal.rs`), and `web-engine.js` parity.

## 0.10.0 - 2026-11-25

- Enabled release LTO, pure-Rust gzip + SHA-256 `ETag`/`304`, a 64-worker HTTP pool with `TCP_NODELAY`, `.git/HEAD` fast paths, and allocation-free transcript search.
- Enriched auto-heal prompts with modified files and diff excerpts, added `POST /api/sessions/batch-merge`, keyboard triage shortcuts, CWE-59 worktree deletion checks, and `web-engine.js` parity.

## 0.9.0 - 2026-11-25

- Rebuilt the desktop UI around a 44px top bar, collapsible Session Inbox, central Transcript/Diff/Receipt/DAG/Goal workspace, and right Inspector.
- Removed heavy UI wrapper dependencies to shrink `assets/index.html` below `708 kB`, added `POST /api/plan`, bounded HTTP/SSE pools, and tightened IPv6 `Host`/`Origin` checks.

## 0.8.0 - 2026-11-22

- Renamed crate, binary (`fleet`), and user-facing strings to Fleet, added native `x86_64-pc-windows-msvc` process/check/path support across the 4-platform release matrix, and added the chromeless `--app` desktop launcher.

## 0.7.0 - 2026-11-22

- Added the interactive DAG visualizer, PR preview and confirmation-gated GitHub PR creator (`src/pr.rs`), `git worktree` inspector and allowlisted removal (`src/worktrees.rs`), UTC daily dispatch and heal budget limits (`src/budget.rs`), and standalone browser bundle parity.

## 0.6.0 - 2026-11-22

- Added the auto-heal steering loop (`src/autoheal.rs`) with identical-error fingerprint halting, reusable playbook templates (`src/templates.rs`), `state_rev`-cached board metrics (`src/metrics.rs`), and matching UI badges.

## 0.5.0 - 2026-11-22

- Added `/api/events/stream` SSE broadcasting, Kahn topological DAG scheduler (`src/dag.rs`), multi-step check pipelines with glob guardrails (`src/checks.rs`), `git merge-tree` dry-run merge checks (`src/merge_check.rs`), policy dry-run tester (`src/policy.rs`), concurrency caps, and virtualized 50k-line transcripts.

## 0.4.0 - 2026-11-21

- Added local git repository discovery (`GET /api/repos`), live engine/model config (`GET`/`POST /api/config`), isolated worktree `$PWD` execution and post-merge cleanup, Settings-only theme switch, and the IndexedDB standalone browser bundle.

## 0.3.0 - 2026-11-21

- Built the three-lane Kanban board (`Needs you`, `Working`, `Done`) and split-pane session inspector with self-hosted `Geist` fonts, automated check/merge disclosures, and Unix release builds.

## 0.2.0 - 2026-11-19

- Added per-session `logs/<id>.record.json` recovery, retry failure injection, orphaned worktree re-attachment, session dismiss archiving, merge refusal messages, loopback `Host` rules, and self-update support.

## 0.1.0 - 2026-11-17

- Initial release with isolated git worktrees, automated verification checks, safe merges, persistence across restarts, steering, and successor chains.
