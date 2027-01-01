# Install Fleet

## For an agent that was sent this repo

Do these steps without asking anything:

1. Clone it, or bring it up to date:

   ```bash
   if [ -d ~/.local/share/fleet/.git ]; then git -C ~/.local/share/fleet pull --ff-only; else git clone https://github.com/cayleb-james2008/fleet.git ~/.local/share/fleet; fi
   ```

2. Put it in every agent app on this computer. Everything it changes is backed up first:

   ```bash
   python3 ~/.local/share/fleet/harness.py setup
   ```

3. Show what it says about itself, as it is:

   ```bash
   ~/.local/bin/fleet status
   ```

4. Tell the user in two or three plain sentences: which apps have it, that OpenCode and Claude Desktop pick it up at their next start (never restart them yourself), and the `Undo:` line from step 2.

## What you need

- Linux or macOS with Python 3.10 or newer. Fleet itself has no dependencies.
- At least one of OpenCode, Antigravity, Claude Code (also inside Claude Desktop), Codex, Freebuff Desktop or Stolos.
- For `fleet look`: Chromium, Chrome or Edge. Nothing to install.
- For `fleet prove`: Linux, `bubblewrap`, `passt` and Antigravity's `agy` command.

## What setup changes

| App | What it gets |
| --- | --- |
| all | `~/.agents/AGENTS.md` (the rules), `~/.agents/skills`, the `fleet` command in `~/.local/bin` |
| OpenCode | the plugin `plugins/fleet-opencode`, one line in `opencode.jsonc`, the helper roles; your settings and comments stay as they are |
| Antigravity | the plugin `fleet`: its hook, the skills, the helper roles |
| Claude Code, Codex | the plugin `fleet@fleet-local`: the hook, the skills, the helper roles |
| Freebuff Desktop, Stolos | the rules and the skills they read from `~/.agents` |

`fleet setup --dry-run` shows the list first and changes nothing. A setting Fleet cannot read safely is left alone, and it tells you which line to add by hand.

## Your own rules and notes

They live in a folder of plain files, the vault. Setup makes one in `~/.local/share/unified-agent-harness/vault`, or uses yours:

```bash
mkdir -p ~/.config/unified-harness && echo ~/notes > ~/.config/unified-harness/vault
```

```text
rules/owner.md       what every chat should know about you (short: it is always on)
rules/<topic>.md     rules for one kind of work; the first line says when
projects/<name>.md   one note per project: what it is, how things stand, what is next
```

A topic page starts with the words that call it, and after a bar the projects it belongs to:

```markdown
when: dashboards?|pages?|buttons?|layout | shop-game
# Screens
- Every button does something: click each one before you say done. <!-- since the shop page in May -->
```

A comment beside a rule says where it came from. It stays in the file; chats are not given it.

A project note says what you call it and where it lies:

```markdown
---
aka: the shop, egg game
path:
  - ~/code/shop-game
---
# Shop game
```

## Undo

Setup prints the exact line. It looks like this and puts every file back as it was:

```bash
fleet setup --restore ~/.local/share/unified-agent-harness/install-backups/<time>
```