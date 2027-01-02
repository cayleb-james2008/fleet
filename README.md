# Fleet

[![ci](https://github.com/cayleb-james2008/fleet/actions/workflows/ci.yml/badge.svg)](https://github.com/cayleb-james2008/fleet/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A small harness for the agent apps you already use.** Your agents know your rules, find the project you mean from your own words, look at their work before they say "done", and turn your corrections into tests. It works in OpenCode, Antigravity, Claude Code (also inside Claude Desktop) and Codex.

![A small shop page on a desktop and a phone, and what fleet look found broken on it: a blank balance, text cut off, a picture that does not load, a dead link, a table wider than the phone](assets/fleet-look.png)

There is nothing to open and nothing to look after. You talk to your agents as before; nothing runs on a timer.

## What it does

- **It finds the project.** "Fix the egg game" is enough, from any folder and in any app. Each project has one note in plain Markdown, and the names you use for it lead there.
- **Rules arrive when they apply.** One short page is always on. The rest is filed by kind of work, such as screens, trading or videos, and a chat gets a page the moment your words call for it.
- **"Done" means looked at.** `fleet look PAGE` takes pictures of a page the way you would see it, on a desktop and on a phone, and lists what is broken: errors, dead links, text that is cut off, blank areas.
- **Your words survive.** When an app shortens a long chat, your requests come back whole, not as somebody's summary.
- **A correction becomes a test.** Say "it's still blank", and the agent fixes it and keeps the case: your words, the files as they were, and a check that fails on the old result.
- **You can see what earns its place.** `fleet prove` plays your own past requests again: the plain model, the model with Fleet, and Fleet without each of its parts. What does not help can go.

## Does it help?

![How often a request came out right the first time. Kinds of work corrected before: plain model 51%, Fleet 3 55%, Fleet 4 83%. Kinds of work no rule mentions yet: plain model 58%, Fleet 3 56%, Fleet 4 60%.](assets/does-it-help.svg)

On the kinds of work its rules were written for, clearly. On kinds no rule mentions yet it was level with the plain model.

| Cost against the plain model | a request | a request that came out right |
| --- | --- | --- |
| Kinds of work corrected before | +91% | +17% |
| Kinds of work no rule mentions yet | +30% | +25% |

The gain comes from the pages of rules, and those come from corrections. So Fleet pays off where you have corrected your agents before, and each correction you make adds to that. The author's own rule pages are private and not in this repository: a fresh vault starts with one starter page (`rules/screens.md`) and you fill the rest by correcting.

These are one person's requests on two small models. The first group was used to write the rules, the second was kept sealed until they were finished.

Your work is different, so measure it on your own requests: `fleet case "a few of your words"` saves one, `fleet prove` runs them.

## Install

Send this to your agent:

```text
Install Fleet from https://github.com/cayleb-james2008/fleet
```

Or do it yourself:

```bash
git clone https://github.com/cayleb-james2008/fleet.git ~/.local/share/fleet && python3 ~/.local/share/fleet/harness.py setup
```

You need Python 3.10 or newer on Linux or macOS. Fleet has no other dependencies. Every file it changes is backed up first, and setup ends with the line that undoes all of it. [INSTALL.md](INSTALL.md) says what goes where, and how to write your own rules and project notes.

## Commands

Your agents use these. You never have to.

| Command | What it is for |
| --- | --- |
| `fleet setup`, `fleet status` | put Fleet in every app, and see whether it is live there |
| `fleet look PAGE` | pictures of a page on desktop and phone, and what is broken on it |
| `fleet case "their words"` | turn a correction into a test |
| `fleet learn --topic screens "one line"` | file what was found out where the next chat gets it |
| `fleet prove` | the plain model against your harness, on your own past requests |
| `fleet ref add URL --words "…" --meaning "…"` | keep a link you sent, with what you said and want from it |
| `fleet make KIND "…" --out DIR` | a picture, clip, song, sound, voice or 3D model from open models on your own Google Colab ([how](skills/media-production/maker/HOW.md)) |

## How it works

```text
your message ──► hook (one small program, the same in every app)
                  ├─ which project?        vault/projects/<name>.md, by the names you use and the folder you are in
                  ├─ what kind of work?    vault/rules/<topic>.md, by your words
                  └─ your words are kept   private file, given back after the app shortens the chat
"that's not it" ─► fleet case ─► a test ─► a rule changes only if it fixes that case and breaks no other
```

| Where | What |
| --- | --- |
| [`CORE.md`](CORE.md) | the page that is always on |
| [`fleet/`](fleet) | the command and the hook, Python without dependencies |
| [`fleet/proof/`](fleet/proof) | the sealed room, the runs, the checks and the judge behind `fleet prove` |
| [`opencode-plugin/`](opencode-plugin) | the same hook for OpenCode, and helper models chosen by job |
| [`skills/`](skills) | four: big jobs, app screens from your own libraries, security, and making pictures, clips and sound |
| [`agents/`](agents) | two helper roles: one does chores, one uses the finished thing as you would and says what is wrong |
| [`agent-shell/`](agent-shell) | on Linux, each command OpenCode runs gets its own memory limit, so a runaway job cannot take the app down |

Your rules, notes, kept words and cases stay in plain files on your computer. Files that hold keys are never copied into a case or a run, and keys you type are left out of the kept words.

## Work on Fleet

```bash
python3 -m unittest discover -s tests          # three minutes; most of it is `fleet make` waiting on pretend machines
node --test opencode-plugin/test/*.test.mjs
```

A change to `CORE.md`, a skill or a hook goes in when `fleet prove` shows it helps. [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) have the rest, [CHANGELOG.md](CHANGELOG.md) the history. Fleet 3 with its side pane, tool server and evolve loop is in the history at [`845339d`](https://github.com/cayleb-james2008/fleet/tree/845339d).

## License

[MIT](LICENSE). Work by others that Fleet includes is listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).