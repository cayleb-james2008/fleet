# Installing Fleet

## For AI agents

If the user sent you `https://github.com/cayleb-james2008/fleet` and asked you to install Fleet, run these steps without prompting for extra choices:

1. Clone (or pull) the repository into `~/.local/share/fleet`:

   ```bash
   if [ -d ~/.local/share/fleet/.git ]; then
     git -C ~/.local/share/fleet pull --ff-only
   else
     git clone https://github.com/cayleb-james2008/fleet.git ~/.local/share/fleet
   fi
   ```

2. Run the backed-up, reversible installer (pass `--no-memory` if the user opted out of the local Hindsight memory service, and `--retire` only if replacing older standalone harness skills with backups):

   ```bash
   python3 ~/.local/share/fleet/scripts/install.py
   ```

   Record the `Backup and journal:` path and `Undo:` command printed at the end. Never restart running desktop apps yourself.

3. Verify the live install and show the output as-is:

   ```bash
   fleet status
   ```

   If Antigravity is installed, also run:

   ```bash
   agy plugin validate ~/.gemini/config/plugins/fleet
   ```

4. Report back concisely:
   - What apps are wired (`rules`, `claude`, `codex`, `antigravity`, `opencode`, `desktop`, `hooks`, `memory`, `updates`, `command`).
   - That **Claude Desktop** and **OpenCode** need a manual restart to load the new hooks and MCP tools.
   - The exact `python3 ~/.local/share/fleet/scripts/install.py --restore <backup-dir>` undo command.

---

## Requirements

- **Python 3.10+** (standard library only for the core CLI and MCP server).
- **Node.js 20+** (only for the `fleet ui` sidecar workbench).
- One or more supported harnesses: **Antigravity**, **Claude Code / Claude Desktop**, **OpenCode**, or **Codex CLI**.

## Manual per-harness options

### One-command global sync (recommended)

```bash
git clone https://github.com/cayleb-james2008/fleet.git ~/.local/share/fleet
python3 ~/.local/share/fleet/scripts/install.py
```

This writes `~/.agents/AGENTS.md` from `CORE.md` (preserving any private overlay at `~/.config/unified-harness/owner.md`), links each installed app's instruction file, registers plugins/hooks/skills/agents, installs `fleet` and `fleet-ui` to `~/.local/bin`, configures Claude Desktop MCP (`fleet`), and enables the local loopback Hindsight memory service (`127.0.0.1:18888`).

### Claude Code / Claude Desktop (Code tab) only

```text
/plugin marketplace add cayleb-james2008/fleet
/plugin install fleet@fleet-local
```

### Antigravity sidecar + plugin bundle only

```bash
./install.sh --all-harnesses
```

Or download `fleet-antigravity-plugin-<version>.tar.gz` from [Releases](https://github.com/cayleb-james2008/fleet/releases), verify against `SHA256SUMS`, extract, and run `agy plugin install <dir>`.

### OpenCode

`scripts/install.py` links:
- `~/.config/opencode/AGENTS.md` -> `~/.agents/AGENTS.md`
- `~/.config/opencode/skills/*` -> Fleet's 11 skills
- `~/.config/opencode/agents/{architect,verifier}.md`
- `~/.config/opencode/plugins/fleet.ts` -> Fleet's `SessionStart` + opt-in `Stop` plugin
- `~/.config/opencode/commands/fleet.md`

If you keep an existing `opencode.json` or `opencode.jsonc`, add the printed `mcp.servers.fleet` snippet if it is not already present, then restart OpenCode.

### Freebuff Desktop

`scripts/install.py` links `~/.AGENTS.md` to the shared rules, links all 11 Fleet skills into `~/.agents/skills`, and adds the `fleet` stdio MCP entry to `~/.agents/mcp.json` (other servers stay). Freebuff Desktop reads those on its next start. It does not get hooks: its hooks get no user prompt and can only pass or block a tool call.

### Claude Desktop (Chat & Cowork)

`scripts/install.py` adds the `fleet` stdio MCP entry (`harness.py mcp`) to your `claude_desktop_config.json` without touching existing servers. Restart Claude Desktop to expose `harness_context`, `lessons_list`, `lessons_record`, `memory_*`, `library_*`, `research_*`, and `make`.

---

## Verify and undo

Check all registrations and services:

```bash
fleet status
```

Undo every change made by `install.py`:

```bash
python3 ~/.local/share/fleet/scripts/install.py --restore <backup-dir>
```

Check `ls ~/.local/share/unified-agent-harness/install-backups/` if you need the latest backup directory.
