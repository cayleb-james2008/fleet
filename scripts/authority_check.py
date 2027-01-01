#!/usr/bin/env python3
"""Harness authority check: one rule source, no silent gates.

Checks:
  1. Single source - every harness instruction target is a symlink to the
     canonical rule file, or a short pointer that names it.
  2. No second standard - unified-harness/CORE.md stays a pointer.
  3. Gate provenance - every gate line is either in the recorded baseline or
     carries owner(...) / proposed(...).
  4. Permission provenance - every deny/ask entry in OpenCode permissions is
     either in the baseline or carries an owner/proposed comment.
  5. Adapter drift - an active adapter target matches its source, so a sync
     cannot bring back an old rule.
  6. No real-IP bans - skills, Open-Ro, Fleet, and vault rules stay free of
     anti-IP clauses (owner(2026-12-24)).

Usage:
  authority_check.py [--json] [--update-baseline [--owner-ok]]

Exit 0 when every check passes, 1 otherwise.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
CANONICAL = HOME / ".agents" / "AGENTS.md"
BASELINE = HOME / ".local" / "share" / "unified-agent-harness" / "authority-baseline.json"

# (path, kind, max bytes)  kind: link | pointer | notes
TARGETS = [
    (HOME / ".AGENTS.md", "link", 0),
    (HOME / "AGENTS.md", "pointer", 2500),
    (HOME / ".config" / "opencode" / "AGENTS.md", "link", 0),
    (HOME / ".claude" / "CLAUDE.md", "link", 0),
    (HOME / ".codex" / "AGENTS.md", "link", 0),
    (HOME / ".gemini" / "config" / "AGENTS.md", "link", 0),
    (HOME / ".config" / "opencode" / "harness.md", "notes", 4500),
    (HOME / ".gemini" / "config" / "GEMINI.md", "notes", 4500),
    (HOME / ".config" / "opencode" / "agents" / "mahoraga.md", "notes", 6000),
    (HOME / "Work" / "AGENTS.md", "notes", 2500),
    (HOME / "Work" / "shared-workflows" / "unified-harness" / "CORE.md", "pointer", 1500),
]

# Fleet's own code that injects text into sessions or decides keep-or-revert: new gate lines here need an origin too.
FLEET = Path(__file__).resolve().parent.parent
# owner(2026-12-12): "also cover 3 more of its own files. I'm fine with that." (stop_gate, evolve, install)
# Since Fleet 4 (2026-12-31) the same jobs are done by: what a chat is told, what a correction may change, and setup.
CODE_GATES = [FLEET / "CORE.md", FLEET / "fleet" / "hooks.py", FLEET / "fleet" / "context.py",
              FLEET / "fleet" / "proof" / "rule.py", *sorted((FLEET / "fleet" / "install").glob("*.py"))]
# owner(2026-12-31): "tighten those or load them only where they apply": his rules by kind of work, one page per topic
TOPICS = sorted((HOME / "Work" / "vault" / "rules").glob("*.md"))
# Active adapter targets: (target, adapter source)
ADAPTERS = [
    (HOME / "AGENTS.md", HOME / "Work/shared-workflows/unified-harness/adapters/home-agents.md"),
    (HOME / "GEMINI.md", HOME / "Work/shared-workflows/unified-harness/adapters/home-gemini.md"),
    (HOME / "Work/AGENTS.md", HOME / "Work/shared-workflows/unified-harness/adapters/work-agents.md"),
]

GATE_RE = re.compile(
    r"\b(?:never|must not|do not|don't|deny|denied|blocked|not allowed|ask first|requires? (?:my|the owner's) (?:yes|approval)"
    r"|forbids?|forbidden|refuses?|refused|prohibits?|prohibited|disallows?|disallowed)\b",
    re.I,
)
TAG_RE = re.compile(r"\b(?:owner|proposed)\([^)]*\)")
CANONICAL_MARKS = (str(CANONICAL), "~/.agents/AGENTS.md")
PERM_YAML_RE = re.compile(
    r"-\s*action:\s*(\S+)\s*\n\s*resource:\s*([^\n]+)\n\s*effect:\s*(\w+)"
)
PERM_JSON_RE = re.compile(
    r'\{\s*"action"\s*:\s*"([^"]+)"\s*,\s*"resource"\s*:\s*"([^"]+)"\s*,\s*"effect"\s*:\s*"([^"]+)"\s*\}'
)


def sha(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def at_source():
    """The built page has no comments: a line of it is as good as the line it was made from, in CORE.md or owner.md."""
    halves = [FLEET / "CORE.md", HOME / "Work" / "vault" / "rules" / "owner.md"]
    lines = [line for p in halves if p.is_file() for line in p.read_text(encoding="utf-8", errors="replace").splitlines()]
    return {sha(re.sub(r"\s*<!--.*?-->", "", line)) for line in lines if TAG_RE.search(line)}


def gate_hashes(paths):
    out = {}
    lines = {}
    problems = []
    for p in paths:
        if p.is_symlink():
            problems.append(f"{p}: symlink not scanned for gates (points to {p.resolve()})")
            continue
        if not p.is_file():
            problems.append(f"{p}: missing or not a regular file; not scanned for gates")
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            problems.append(f"{p}: unreadable: {exc}")
            continue
        if text.startswith("---\n"):
            end = text.find("\n---\n", 4)
            if end != -1:
                text = "\n" * text[: end + 5].count("\n") + text[end + 5 :]
        lines_all = text.splitlines()
        for n, line in enumerate(lines_all, 1):
            if not GATE_RE.search(line) or line.lstrip().startswith(("#", "//", "<!--")):
                continue
            if n >= 2 and TAG_RE.search(lines_all[n - 2]):
                continue
            if re.match(r"^\s*-?\s*(action|resource|effect|permissions):", line):
                continue
            h = sha(line)
            out[h] = f"{p}:{n}"
            lines[h] = line.strip()
    return out, lines, problems


def permission_entries():
    out = {}
    srcs = [
        HOME / ".config" / "opencode" / "opencode.jsonc",
        HOME / ".config" / "opencode" / "agents" / "mahoraga.md",
    ]
    for p in srcs:
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for rx in (PERM_YAML_RE, PERM_JSON_RE):
            for m in rx.finditer(text):
                action, resource, effect = m.group(1), m.group(2).strip().strip('"'), m.group(3)
                if effect not in ("deny", "ask"):
                    continue
                prefix = text[: m.start()].splitlines()[-4:]
                tagged = any(TAG_RE.search(ln) for ln in prefix)
                h = sha(f"{action}|{resource}|{effect}")
                out[h] = {"where": str(p), "tagged": tagged, "line": f"{action} {resource} -> {effect}"}
    return out


# owner(2026-12-24): Check 6 prevents agents from re-introducing "no real IP" / anti-IP rules.
NO_REAL_IP_BAN_PATTERNS = tuple(
    re.compile(pat, re.I)
    for pat in (
        r"\bno\s+real[- ]ip\b",
        r"\bnever\s+pass\s+a\s+real[- ]ip\b",
        r"\bnot\s+who\s+to\s+draw\b",
        r"\bno\s+franchise\s+character\b",
        r"\bnever\s+(?:a\s+)?franchise\s+character\b",
        r"\b(?:original,\s*\*?inspired\*?|anime-\*?inspired\*?)\s+designs\s+only\b",
        r"\bno\s+real\s+brands\b.*\bcharacters\b",
        r"FORBIDDEN_INPUT_FRAGMENTS\s*=.*ip-pack",
    )
)
NO_REAL_IP_SKIP_NAMES = {"vault_lint.py", "authority_check.py", "guard.py"}
NO_REAL_IP_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", "target", ".venv", "graphify-out"}


def check_no_real_ip_bans() -> list[str]:
    """Scan local skills, Open-Ro, Fleet, and vault rules for banned anti-IP wording (owner(2026-12-24))."""
    roots: list[Path] = []
    skills_dir = HOME / ".agents" / "skills"
    if skills_dir.is_dir():
        roots.extend(sorted(skills_dir.rglob("*.md")))
    openro = HOME / "Work" / "projects" / "open-ro"
    for sub in ("playbook", "scripts", "docs", "decisions"):
        d = openro / sub
        if d.is_dir():
            for ext in ("*.md", "*.py"):
                roots.extend(sorted(d.rglob(ext)))
    if (openro / "AGENTS.md").is_file():
        roots.append(openro / "AGENTS.md")
    if FLEET.is_dir():
        for ext in ("*.md", "*.py"):
            roots.extend(sorted(FLEET.rglob(ext)))
    vault_rules = HOME / "Work" / "vault" / "rules"
    if vault_rules.is_dir():
        roots.extend(sorted(vault_rules.rglob("*.md")))

    hits: list[str] = []
    for p in sorted(set(roots)):
        if any(part in NO_REAL_IP_SKIP_DIRS for part in p.parts):
            continue
        if p.name in NO_REAL_IP_SKIP_NAMES or (p.name.startswith("test_") and p.suffix == ".py"):
            continue
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if "owner(2026-12-24)" in line:
                continue
            for rx in NO_REAL_IP_BAN_PATTERNS:
                if rx.search(line):
                    hits.append(f"no_real_ip_bans: {p}:{lineno}: /{rx.pattern}/ (owner(2026-12-24))")
                    break
    return hits


def check(json_out: bool, update: bool, owner_ok: bool) -> int:
    findings = []
    report = {}

    # 1. single source
    bad = []
    for p, kind, limit in TARGETS:
        if not p.exists() and not p.is_symlink():
            bad.append(f"{p}: missing")
            continue
        if kind == "link":
            if not p.is_symlink() or p.resolve() != CANONICAL.resolve():
                bad.append(f"{p}: not a symlink to {CANONICAL}")
            continue
        if p.is_symlink():
            if p.resolve() != CANONICAL.resolve():
                bad.append(f"{p}: symlink to {p.resolve()}, not {CANONICAL}")
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            bad.append(f"{p}: unreadable: {exc}")
            continue
        if not any(mark in text for mark in CANONICAL_MARKS):
            bad.append(f"{p}: does not name {CANONICAL}")
        if len(text.encode()) > limit:
            bad.append(f"{p}: {len(text.encode())} bytes > {limit} (holds rules, not a pointer)")
    report["single_source"] = bad
    findings += bad

    # 2. no second standard (covered by TARGETS CORE.md pointer limit, keep explicit)
    core = HOME / "Work/shared-workflows/unified-harness/CORE.md"
    if core.is_file() and len(core.read_bytes()) > 1500:
        msg = f"{core}: {len(core.read_bytes())} bytes; a second rule standard is not allowed"
        report.setdefault("second_standard", []).append(msg)
        findings.append(msg)

    baseline = {}
    if BASELINE.is_file():
        try:
            baseline = json.loads(BASELINE.read_text())
        except ValueError:
            baseline = {}
    known_gates = set(baseline.get("gate_lines", []))
    known_perms = set(baseline.get("permission_entries", []))

    # 3. gate provenance
    scan = [CANONICAL] + [p for p, k, _ in TARGETS if k in ("pointer", "notes")] + CODE_GATES + TOPICS
    gates, gate_text, scan_problems = gate_hashes(scan)
    told = at_source()
    untagged = [gate_text[h] for h in gates if h not in known_gates and h not in told and not TAG_RE.search(gate_text[h])]
    report["new_untagged_gates"] = untagged
    report["gate_scan_problems"] = scan_problems
    findings += [f"new gate without owner(...) or proposed(...): {t}" for t in untagged]
    findings += scan_problems

    # 4. permission provenance
    perms = permission_entries()
    new_perms = [
        v["line"] for h, v in perms.items() if not v["tagged"] and h not in known_perms
    ]
    report["new_untagged_permissions"] = new_perms
    findings += [f"new deny/ask without owner comment: {t}" for t in new_perms]

    # 5. adapter drift
    drift = []
    for dst, src in ADAPTERS:
        if not dst.is_file() or dst.is_symlink() or not src.is_file():
            continue
        if dst.read_text(encoding="utf-8", errors="replace") != src.read_text(encoding="utf-8", errors="replace"):
            drift.append(f"{dst} != {src}")
    report["adapter_drift"] = drift
    findings += [f"adapter drift: {d}" for d in drift]

    # 6. no real-IP bans (owner(2026-12-24))
    ip_bans = check_no_real_ip_bans()
    report["no_real_ip_bans"] = ip_bans
    findings += ip_bans

    if update:
        if scan_problems:
            print("refusing to bless an incomplete gate scan: " + "; ".join(scan_problems), file=sys.stderr)
            return 1
        if untagged and not owner_ok:
            print("refusing to bless untagged gates without --owner-ok", file=sys.stderr)
            return 1
        payload = {
            "gate_lines": sorted(gates),
            "permission_entries": sorted(perms),
        }
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(payload, indent=1) + "\n")
        print(f"baseline written: {BASELINE} ({len(gates)} gate lines, {len(perms)} permission entries)")
        return 0

    report["ok"] = not findings
    if json_out:
        print(json.dumps(report, indent=2))
    else:
        print("harness authority check")
        print(f"  single source      {'PASS' if not report['single_source'] else 'FAIL'} ({len(report['single_source'])} problems)")
        print(f"  second standard    {'PASS' if not report.get('second_standard') else 'FAIL'}")
        print(f"  gate provenance    {'PASS' if not untagged and not scan_problems else 'FAIL'} ({len(gates)} gate lines, {len(untagged)} new untagged, {len(scan_problems)} unscanned)")
        print(f"  permission origin  {'PASS' if not new_perms else 'FAIL'} ({len(perms)} entries, {len(new_perms)} new untagged)")
        print(f"  adapter drift      {'PASS' if not drift else 'FAIL'} ({len(drift)})")
        print(f"  no real-IP bans    {'PASS' if not ip_bans else 'FAIL'} ({len(ip_bans)})")
        for f in findings:
            print(f"  - {f}")
    return 0 if not findings else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--owner-ok", action="store_true")
    a = ap.parse_args()
    return check(a.json, a.update_baseline, a.owner_ok)


if __name__ == "__main__":
    sys.exit(main())
