#!/usr/bin/env python3
"""External OpenCode swarm-ledger sync (polling bridge).

Why this exists: the in-process Fleet plugin (hooks/opencode-fleet.ts) only
learns session info when its setup runs, and a long-lived OpenCode service
does not re-setup plugin instances on reload/touch in this build — so ledgers
stay bare ("OpenCode session", no grouping) until the app restarts. This
poller derives the same ledgers directly from the session API every few
seconds: real titles, agents, models, parent grouping. It writes exactly the
files the pane reads (brain/<root>/.system_generated/swarm/), atomically, and
only when content changed. After an app restart the in-process bridge writes
the same format; this poller then becomes redundant and can be stopped
(kill $(cat <swarm-root>/sync.pid)).

Auth: loopback service password from ~/.config/opencode/service.json (Basic
auth, never printed). Base URL from `opencode service status` or
FLEET_OPENCODE_SERVICE_URL. Swarm root from FLEET_OPENCODE_SWARM_ROOT or
$XDG_DATA_HOME/unified-agent-harness/opencode-swarm (same as the JS bridge).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SESSION_ID_RE = re.compile(r"^ses_[A-Za-z0-9_-]+$")


def swarm_root() -> Path:
    override = os.environ.get("FLEET_OPENCODE_SWARM_ROOT")
    if override:
        return Path(override).expanduser()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return data / "unified-agent-harness" / "opencode-swarm"


def service_base() -> str:
    env = os.environ.get("FLEET_OPENCODE_SERVICE_URL")
    if env:
        return env.rstrip("/")
    try:
        out = subprocess.run(
            ["opencode", "service", "status"], capture_output=True, text=True, timeout=20
        ).stdout
    except Exception:
        out = ""
    match = re.search(r"https?://127\.0\.0\.1:\d+", out or "")
    if match:
        return match.group(0)
    raise SystemExit("could not discover OpenCode service URL (opencode service status)")


def service_password() -> str:
    path = Path.home() / ".config" / "opencode" / "service.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"cannot read service password at {path}: {exc}") from exc
    password = str(data.get("password") or "")
    if not password:
        raise SystemExit(f"no password in {path}")
    return password


def fetch_sessions(base: str, password: str) -> list[dict]:
    token = base64.b64encode(f"opencode:{password}".encode()).decode()
    sessions: list[dict] = []
    cursor: str | None = None
    for _ in range(5):
        url = f"{base}/api/session?limit=200"
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            page = json.loads(resp.read().decode("utf-8"))
        items = page.get("data") if isinstance(page, dict) else page
        if isinstance(items, list):
            sessions.extend(s for s in items if isinstance(s, dict))
        cursor = (page.get("cursor") or {}).get("next") if isinstance(page, dict) else None
        if not cursor:
            break
    return sessions


def model_str(session: dict) -> str:
    model = session.get("model")
    if isinstance(model, str):
        return model
    if isinstance(model, dict):
        text = f"{model.get('providerID') or model.get('providerId') or ''}/{model.get('id') or model.get('modelId') or ''}"
        if model.get("variant"):
            text += f"#{model['variant']}"
        return text.strip("/")
    return ""


def is_busy(session: dict) -> bool:
    times = session.get("time") or {}
    if times.get("archived"):
        return False
    busy, idle = times.get("busy") or 0, times.get("idle") or 0
    return bool(busy) and busy >= idle


def root_of(session: dict, by_id: dict[str, dict]) -> str:
    seen: set[str] = set()
    cur = session
    while True:
        parent = cur.get("parentID")
        if not parent or parent in seen:
            return str(cur.get("id") or "")
        seen.add(str(cur.get("id")))
        nxt = by_id.get(parent)
        if nxt is None:
            return str(parent)
        cur = nxt


def name_for(session: dict, used: set[str]) -> str:
    base = str(session.get("agent") or ("worker" if session.get("parentID") else "coordinator"))
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-") or "agent"
    name = base
    sid = str(session.get("id") or "")
    if name in used:
        name = f"{base}-{sid[-4:]}"
    counter = 2
    while name in used:
        name = f"{base}-{sid[-4:]}-{counter}"
        counter += 1
    used.add(name)
    return name


def build_groups(sessions: list[dict]) -> dict[str, dict]:
    by_id = {str(s.get("id")): s for s in sessions if SESSION_ID_RE.match(str(s.get("id") or ""))}
    groups: dict[str, dict] = {}
    for sid, session in by_id.items():
        groups.setdefault(root_of(session, by_id), {"root": by_id.get(root_of(session, by_id)), "members": []})["members"].append(session)
    out: dict[str, dict] = {}
    for root_id, group in groups.items():
        root_session = group["root"] or {"id": root_id}
        members: dict[str, dict] = {}
        used: set[str] = set()
        # Coordinator first so its plain name wins the dedup, like the JS bridge.
        ordered = sorted(group["members"], key=lambda s: (str(s.get("id")) != root_id, str(s.get("id"))))
        for session in ordered:
            sid = str(session.get("id"))
            killed = bool((session.get("time") or {}).get("archived"))
            busy = is_busy(session)
            name = name_for(session, used)
            members[name] = {
                "conversation_id": sid,
                "role": "coordinator" if sid == root_id else "worker",
                "desired_state": "KILLED" if killed else "RUNNING",
                "desired_model": model_str(session),
                "applied_model": model_str(session),
                "workspace_mode": "inherit",
                "phase": "KILLED" if killed else ("RUNNING" if busy else "WAITING"),
                "wake_mode": "working" if busy else "mentions",
                "wait_since": 0,
                "last_read_seq": 0,
                "last_nudged_seq": 0,
                "last_park_blocked_seq": 0,
                "killed": killed,
                "model": model_str(session),
            }
        title = str(root_session.get("title") or "OpenCode session")
        out[root_id] = {"title": title, "members": members, "_session_ids": [str(s.get("id")) for s in group["members"]]}
    return out


def write_group(root: Path, root_id: str, doc: dict) -> bool:
    """Returns True when anything was written/removed."""
    swarm_dir = root / "brain" / root_id / ".system_generated" / "swarm"
    swarm_dir.mkdir(parents=True, exist_ok=True)
    changed = False
    payload = json.dumps({"title": doc["title"], "members": doc["members"]}, indent=1, sort_keys=False) + "\n"
    target = swarm_dir / "members.json"
    current = target.read_text(encoding="utf-8") if target.exists() else None
    if current != payload:
        tmp = swarm_dir / f".members.sync.{os.getpid()}.tmp"
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)
        changed = True
    meta = swarm_dir / "swarm.json"
    if not meta.exists():
        meta.write_text(json.dumps({"version": 1, "backend": "opencode", "swarm_id": root_id, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}), encoding="utf-8")
        changed = True
    return changed


def remove_ghost(root: Path, session_id: str) -> bool:
    swarm_dir = root / "brain" / session_id / ".system_generated" / "swarm"
    removed = False
    for name in ("members.json", "swarm.json"):
        target = swarm_dir / name
        if target.exists():
            target.unlink()
            removed = True
    return removed


def sync_once(base: str, password: str, root: Path) -> tuple[int, int]:
    sessions = fetch_sessions(base, password)
    groups = build_groups(sessions)
    writes = 0
    for root_id, doc in groups.items():
        if write_group(root, root_id, doc):
            writes += 1
        for sid in doc["_session_ids"]:
            if sid != root_id:
                remove_ghost(root, sid)
    return len(groups), writes


def main() -> int:
    parser = argparse.ArgumentParser(description="Polling OpenCode swarm-ledger sync (see module docstring).")
    parser.add_argument("--interval", type=float, default=3.0, help="seconds between polls (default 3)")
    parser.add_argument("--once", action="store_true", help="sync one pass and exit")
    args = parser.parse_args()

    base = service_base()
    password = service_password()
    root = swarm_root()
    root.mkdir(parents=True, exist_ok=True)
    pid_path = root / "sync.pid"

    if args.once:
        groups, writes = sync_once(base, password, root)
        print(f"opencode-swarm-sync: {groups} groups, {writes} writes")
        return 0

    try:
        existing = int(pid_path.read_text(encoding="utf-8").strip())
        if existing != os.getpid():
            os.kill(existing, 0)
            print(f"opencode-swarm-sync: already running (pid {existing})")
            return 0
    except (OSError, ValueError):
        pass
    pid_path.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    print(f"opencode-swarm-sync: pid={os.getpid()} base={base} root={root} interval={args.interval}s", flush=True)
    try:
        while True:
            try:
                sync_once(base, password, root)
            except Exception as exc:  # keep polling through transient API errors
                print(f"opencode-swarm-sync: poll failed: {exc}", file=sys.stderr, flush=True)
            time.sleep(max(0.5, args.interval))
    except KeyboardInterrupt:
        return 0
    finally:
        try:
            if pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
