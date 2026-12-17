#!/usr/bin/env python3
"""Discover and invoke OpenCode Fleet agents from Antigravity or any terminal.

Usage:
  fleet opencode-agent list [--json]
  fleet opencode-agent run --agent <name> (--prompt TEXT | --prompt-file PATH)
                           [--cwd DIR] [--model PROVIDER/MODEL] [--worktree NAME]
                           [--session ID] [--title TEXT] [--auto] [--archived]
                           [--standalone] [--timeout SEC] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

PLUGIN = Path(__file__).resolve().parent.parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))

BUILTIN_AGENTS: tuple[dict[str, str], ...] = (
    {
        "name": "general",
        "source": "builtin",
        "mode": "subagent",
        "description": "General-purpose OpenCode subagent for multi-step edits and parallel tasks.",
        "path": "",
    },
    {
        "name": "explore",
        "source": "builtin",
        "mode": "subagent",
        "description": "Fast read-only OpenCode codebase explorer.",
        "path": "",
    },
)

AGENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/#@-]{1,160}$")
WORKTREE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$")
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _default_opencode_dir(xdg_config_home: Path | None = None) -> Path:
    if xdg_config_home is not None:
        return Path(xdg_config_home) / "opencode"
    env_xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(env_xdg).expanduser() if env_xdg else Path.home() / ".config"
    return base / "opencode"


def _parse_frontmatter(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        end = text.find("\n---", 4)
        if end == -1:
            return {}
    block = text[4:end]
    meta: dict[str, str] = {}
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        if line[:1].isspace():
            continue
        key, value = stripped.split(":", 1)
        val = value.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        meta[key.strip()] = val
    return meta


def list_agents(xdg_config_home: Path | None = None, plugin_root: Path | None = None) -> dict[str, Any]:
    """Return installed/built-in OpenCode Fleet agents."""
    root = Path(plugin_root) if plugin_root is not None else PLUGIN
    agents_by_name: dict[str, dict[str, str]] = {
        item["name"]: dict(item) for item in BUILTIN_AGENTS
    }

    fleet_agents_dir = root / "agents"
    if fleet_agents_dir.is_dir():
        for path in sorted(fleet_agents_dir.glob("*.md")):
            meta = _parse_frontmatter(path)
            name = meta.get("name") or path.stem
            agents_by_name[name] = {
                "name": name,
                "source": "fleet",
                "mode": meta.get("mode", "all"),
                "description": meta.get("description", ""),
                "path": str(path),
            }

    user_agents_dir = _default_opencode_dir(xdg_config_home) / "agents"
    if user_agents_dir.is_dir():
        for path in sorted(user_agents_dir.glob("*.md")):
            meta = _parse_frontmatter(path)
            name = meta.get("name") or path.stem
            is_fleet_link = False
            try:
                is_fleet_link = path.resolve().is_relative_to(fleet_agents_dir.resolve()) if fleet_agents_dir.is_dir() else False
            except OSError:
                is_fleet_link = False
            existing = agents_by_name.get(name)
            source = "fleet" if (is_fleet_link or (existing and existing["source"] == "fleet")) else "user"
            agents_by_name[name] = {
                "name": name,
                "source": source,
                "mode": meta.get("mode") or (existing["mode"] if existing else "all"),
                "description": meta.get("description") or (existing["description"] if existing else ""),
                "path": str(path),
            }

    ordered = sorted(agents_by_name.values(), key=lambda a: ({"fleet": 0, "user": 1, "builtin": 2}.get(a["source"], 3), a["name"]))
    return {
        "opencode_installed": bool(shutil.which("opencode")),
        "agents": ordered,
    }


def _validate_agent(agent: str, available: set[str]) -> str:
    if not isinstance(agent, str):
        raise ValueError("agent must be a string")
    cleaned = agent.strip()
    if not AGENT_NAME_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): reject invalid OpenCode agent identifier
        raise ValueError(f"invalid agent name: {agent!r}")
    if cleaned not in available:  # proposed(antigravity, 2026-12-17): allow only discovered Fleet/user/builtin agents
        raise ValueError(f"unknown OpenCode agent {cleaned!r}; available: {', '.join(sorted(available))}")
    return cleaned


def _validate_cwd(cwd: str | Path | None) -> Path:
    if cwd is None or (isinstance(cwd, str) and not cwd.strip()):
        return Path.cwd().resolve()
    raw = str(cwd)
    if CONTROL_CHAR_RE.search(raw):  # proposed(antigravity, 2026-12-17): reject control characters in working directory path
        raise ValueError("cwd contains invalid control characters")
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():  # proposed(antigravity, 2026-12-17): require an existing directory for cwd
        raise ValueError(f"cwd does not exist or is not a directory: {cwd}")
    return path


def _validate_model(model: str | None) -> str | None:
    if model is None:
        return None
    if not isinstance(model, str):
        raise ValueError("model must be a string")
    cleaned = model.strip()
    if not cleaned:
        return None
    if CONTROL_CHAR_RE.search(cleaned) or not MODEL_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): validate model spec syntax
        raise ValueError(f"invalid model identifier: {model!r}")
    if cleaned.lower().startswith("anthropic/"):  # proposed(antigravity, 2026-12-17): block direct paid anthropic/ API route per owner 2026-12-14 decision
        raise ValueError("direct paid anthropic/ models are disallowed; omit model or pick a permitted provider")
    return cleaned


def _validate_worktree(worktree: str | None) -> str | None:
    if worktree is None:
        return None
    if not isinstance(worktree, str):
        raise ValueError("worktree must be a string")
    cleaned = worktree.strip()
    if not cleaned:
        return None
    if ".." in cleaned.split("/") or cleaned.startswith("-") or CONTROL_CHAR_RE.search(cleaned) or not WORKTREE_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): validate worktree name safely
        raise ValueError(f"invalid worktree name: {worktree!r}")
    return cleaned


def _validate_session_id(session_id: str | None) -> str | None:
    if session_id is None:
        return None
    if not isinstance(session_id, str):
        raise ValueError("session_id must be a string")
    cleaned = session_id.strip()
    if not cleaned:
        return None
    if not SESSION_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): validate session_id format
        raise ValueError(f"invalid session_id: {session_id!r}")
    return cleaned


def _validate_title(title: str | None) -> str | None:
    if title is None:
        return None
    if not isinstance(title, str):
        raise ValueError("title must be a string")
    cleaned = " ".join(title.split())
    if not cleaned:
        return None
    if CONTROL_CHAR_RE.search(cleaned):  # proposed(antigravity, 2026-12-17): reject control characters in session title
        raise ValueError("title contains invalid control characters")
    return cleaned[:160]


def _parse_events(stdout: str) -> dict[str, Any]:
    texts: list[str] = []
    errors: list[str] = []
    session_id = ""
    tools = 0
    steps = 0
    tokens = 0
    cost = 0.0
    for line in stdout.splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        if not session_id and isinstance(ev.get("sessionID"), str):
            session_id = ev["sessionID"]
        ev_type = ev.get("type")
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        if ev_type == "text" and isinstance(part.get("text"), str):
            texts.append(part["text"])
        elif ev_type == "tool_use":
            tools += 1
        elif ev_type == "step_finish":
            steps += 1
            tok = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
            tokens += int(tok.get("input") or 0) + int(tok.get("output") or 0) + int(tok.get("reasoning") or 0)
            cost += float(part.get("cost") or 0.0)
        elif ev_type == "error":
            err = ev.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("type") or json.dumps(err))
            else:
                msg = str(err or json.dumps(ev))
            errors.append(msg[:300])
    return {
        "session_id": session_id,
        "reply": texts[-1] if texts else "",
        "errors": errors,
        "tools": tools,
        "steps": steps,
        "tokens": tokens,
        "cost": round(cost, 6),
    }


def run_agent(
    agent: str,
    prompt: str,
    *,
    cwd: str | Path | None = None,
    model: str | None = None,
    worktree: str | None = None,
    session_id: str | None = None,
    title: str | None = None,
    auto: bool = False,
    archived: bool = False,
    standalone: bool = False,
    timeout: int = 600,
    xdg_config_home: Path | None = None,
    plugin_root: Path | None = None,
) -> dict[str, Any]:
    """Run an OpenCode Fleet agent cleanly via `opencode run`, defaulting to the active session model."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be non-empty text")
    if "\x00" in prompt:  # proposed(antigravity, 2026-12-17): reject NUL bytes in prompt
        raise ValueError("prompt contains NUL bytes")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not (10 <= timeout <= 3600):
        raise ValueError("timeout must be an integer between 10 and 3600 seconds")

    inventory = list_agents(xdg_config_home=xdg_config_home, plugin_root=plugin_root)
    available = {entry["name"] for entry in inventory["agents"]}
    validated_agent = _validate_agent(agent, available)
    resolved_cwd = _validate_cwd(cwd)
    validated_model = _validate_model(model)
    validated_worktree = _validate_worktree(worktree)
    validated_session = _validate_session_id(session_id)
    validated_title = _validate_title(title)

    if not shutil.which("opencode"):
        raise RuntimeError("opencode binary not found on PATH")

    cmd: list[str] = ["opencode", "run", "--format", "json", "--agent", validated_agent]
    if standalone:
        cmd.append("--standalone")
    if auto:
        cmd.append("--auto")
    if archived:
        cmd.append("--archived")
    if validated_model:
        cmd.extend(["-m", validated_model])
    if validated_worktree:
        cmd.extend(["--worktree", validated_worktree])
    if validated_session:
        cmd.extend(["--session", validated_session])
    if validated_title:
        cmd.extend(["--title", validated_title])

    env = {**os.environ, "OPENCODE_DISABLE_AUTOUPDATE": "1"}
    if xdg_config_home is not None:
        env["XDG_CONFIG_HOME"] = str(Path(xdg_config_home).expanduser().resolve())

    proc = subprocess.run(
        cmd,
        input=prompt,
        cwd=str(resolved_cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )
    parsed = _parse_events(proc.stdout)
    errors = list(parsed["errors"])
    if proc.returncode != 0 and not errors and proc.stderr.strip():
        errors.append(proc.stderr.strip()[-400:])
    if not errors and (proc.returncode != 0 or not parsed["reply"].strip()):
        errors.append(f"opencode exited {proc.returncode} with no reply text")
    error_summary = "; ".join(errors)[:600]
    ok = (proc.returncode == 0) and bool(parsed["reply"].strip()) and (not parsed["errors"])
    return {
        "ok": ok,
        "agent": validated_agent,
        "model": validated_model or "session-default",
        "cwd": str(resolved_cwd),
        "session_id": parsed["session_id"] or validated_session or "",
        "exit_code": proc.returncode,
        "reply": parsed["reply"],
        "error": error_summary,
        "tools": parsed["tools"],
        "steps": parsed["steps"],
        "tokens": parsed["tokens"],
        "cost": parsed["cost"],
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    ls = sub.add_parser("list", help="List available OpenCode Fleet agents")
    ls.add_argument("--json", action="store_true", help="Emit JSON output")

    rn = sub.add_parser("run", help="Run an OpenCode Fleet agent cleanly via opencode run")
    rn.add_argument("--agent", required=True, help="OpenCode agent name (e.g. architect, verifier, mahoraga, grader)")
    src = rn.add_mutually_exclusive_group(required=True)
    src.add_argument("--prompt", help="Prompt text for the agent")
    src.add_argument("--prompt-file", type=Path, help="Read prompt text from UTF-8 file")
    rn.add_argument("--cwd", help="Working directory (defaults to current directory)")
    rn.add_argument("--model", default=None, help="Optional provider/model override (defaults to active session model)")
    rn.add_argument("--worktree", default=None, help="Optional git worktree name for isolated edits")
    rn.add_argument("--session", dest="session_id", default=None, help="Optional OpenCode session ID to resume")
    rn.add_argument("--title", default=None, help="Optional OpenCode session title")
    rn.add_argument("--auto", action="store_true", help="Auto-approve non-denied permissions")
    rn.add_argument("--archived", action="store_true", help="Create session archived out of main list")
    rn.add_argument("--standalone", action="store_true", help="Run with a private OpenCode server")
    rn.add_argument("--timeout", type=int, default=600, help="Execution timeout in seconds (10..3600)")
    rn.add_argument("--json", action="store_true", help="Emit JSON output")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "list":
            data = list_agents()
            if args.json:
                print(json.dumps(data, indent=2, ensure_ascii=False))
            else:
                status = "installed" if data["opencode_installed"] else "not installed"
                print(f"opencode: {status}")
                for item in data["agents"]:
                    desc = f" — {item['description']}" if item["description"] else ""
                    print(f"- {item['name']} [{item['source']}/{item['mode']}]{desc}")
            return 0

        if args.cmd == "run":
            prompt_text = args.prompt if args.prompt is not None else Path(args.prompt_file).expanduser().read_text(encoding="utf-8")
            res = run_agent(
                args.agent,
                prompt_text,
                cwd=args.cwd,
                model=args.model,
                worktree=args.worktree,
                session_id=args.session_id,
                title=args.title,
                auto=bool(args.auto),
                archived=bool(args.archived),
                standalone=bool(args.standalone),
                timeout=args.timeout,
            )
            if args.json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                if res["reply"]:
                    print(res["reply"])
                if res["error"]:
                    print(f"ERROR: {res['error']}", file=sys.stderr)
            return 0 if res["ok"] else 1
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
