#!/usr/bin/env python3
"""Discover and invoke OpenCode Fleet agents from Antigravity or any terminal.

Usage:
  fleet opencode-agent list [--json]
  fleet opencode-agent run --agent <name> (--prompt TEXT | --prompt-file PATH)
                           [--cwd DIR] [--model PROVIDER/MODEL] [--worktree NAME]
                           [--session ID] [--title TEXT] [--parent-conversation ID]
                           [--run-id ID] [--auto] [--archived] [--standalone]
                           [--timeout SEC] [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.parse

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import opencode_swarm_sync as oc_sync  # noqa: E402
from harness_runtime.core import state_dir  # noqa: E402
from harness_runtime.private_opencode import private_env  # noqa: E402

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


RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
PARENT_CONV_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,127}$")


def _validate_parent_conversation(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("parent_conversation_id must be a string")
    cleaned = value.strip()
    if not cleaned:
        return None
    if ".." in cleaned or CONTROL_CHAR_RE.search(cleaned) or not PARENT_CONV_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): validate parent conversation id
        raise ValueError(f"invalid parent_conversation_id: {value!r}")
    return cleaned


def _validate_run_id(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("run_id must be a string")
    cleaned = value.strip()
    if not cleaned:
        return None
    if ".." in cleaned or CONTROL_CHAR_RE.search(cleaned) or not RUN_ID_RE.match(cleaned):  # proposed(antigravity, 2026-12-17): validate run_id format
        raise ValueError(f"invalid run_id: {value!r}")
    return cleaned


def _slug_name(title: str | None, agent: str, run_id: str) -> str:
    base_src = title.strip() if isinstance(title, str) and title.strip() else agent
    slug = re.sub(r"[^a-z0-9_-]+", "-", base_src.lower()).strip("-_")
    if not slug:
        slug = agent
    return slug[:40] if title else f"{slug[:32]}-{run_id[-4:]}"


def _detect_parent_conversation(
    title: str | None,
    cwd: Path,
    brain_root: Path | None = None,
) -> str:
    for env_key in ("FLEET_PARENT_CONVERSATION_ID", "ANTIGRAVITY_CONVERSATION_ID", "OPENCODE_SESSION_ID"):
        raw = os.environ.get(env_key, "").strip()
        if raw and ".." not in raw and PARENT_CONV_RE.match(raw):
            return raw

    root = brain_root if brain_root is not None else (Path.home() / ".gemini" / "antigravity" / "brain")
    if not root.is_dir():
        return ""

    now = time.time()
    best_score: tuple[int, int, int, float] | None = None
    best_id = ""
    title_needle = title.strip() if isinstance(title, str) and title.strip() else ""
    cwd_str = str(cwd)

    try:
        entries = list(root.iterdir())
    except OSError:
        return ""

    for conv_dir in entries:
        if not conv_dir.is_dir() or conv_dir.is_symlink() or not PARENT_CONV_RE.match(conv_dir.name):
            continue
        tr = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            st = tr.stat()
        except OSError:
            continue
        if now - st.st_mtime > 180.0 or st.st_size <= 0:
            continue
        try:
            with tr.open("rb") as fh:
                fh.seek(max(0, st.st_size - 65536))
                tail = fh.read().decode("utf-8", "replace")
        except OSError:
            continue

        matches_title = 1 if (title_needle and title_needle in tail) else 0
        matches_opencode = 1 if ("opencode-agent" in tail or "opencode_agent_run" in tail or "opencode_agent" in tail) else 0
        matches_cwd = 1 if (cwd_str and cwd_str in tail) else 0
        if not (matches_title or matches_opencode):
            continue
        has_swarm = 1 if (conv_dir / ".system_generated" / "swarm" / "members.json").is_file() else 0
        score = (has_swarm, matches_title, matches_opencode + matches_cwd, st.st_mtime)
        if best_score is None or score > best_score:
            best_score = score
            best_id = conv_dir.name

    return best_id


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _is_under_any(candidate: Path, roots: tuple[Path, ...]) -> bool:
    for root in roots:
        try:
            if candidate == root or candidate.is_relative_to(root):
                return True
        except ValueError:
            continue
    return False


class _RunLedger:
    """Streams live OpenCode agent progress into opencode-swarm runs/ and brain/ logs."""

    def __init__(
        self,
        *,
        swarm_root: Path,
        run_id: str,
        parent_conversation_id: str,
        agent: str,
        model: str,
        cwd: Path,
        worktree: str | None,
        title: str | None,
        session_id: str | None,
    ) -> None:
        self.swarm_root = swarm_root
        self.run_id = run_id
        self.parent_conversation_id = parent_conversation_id
        self.agent = agent
        self.model = model
        self.cwd = cwd
        self.worktree = worktree or ""
        self.title = title or ""
        self.name = _slug_name(title, agent, run_id)
        self.session_id = session_id or ""
        self.pid = os.getpid()
        self.child_pid: int | None = None
        self.started_at_ms = int(time.time() * 1000)
        self.updated_at_ms = self.started_at_ms
        self.finished_at_ms: int | None = None
        self.status = "running"
        self.exit_code: int | None = None
        self.last_activity = f"Starting {self.title or self.agent}"

        self.texts: list[str] = []
        self.errors: list[str] = []
        self.tools = 0
        self.steps = 0
        self.tokens = 0
        self.cost = 0.0

        self._step_index = 0
        self._last_step_type = ""
        self._last_flush_monotonic = 0.0
        self._seen_shot_hashes: set[str] = set()
        self._allowed_shot_roots = (
            cwd.resolve(),
            (Path.home() / "Work" / "scratch").resolve(),
        )

        self._run_file = swarm_root / "runs" / f"{run_id}.json"
        self._brain_dir = swarm_root / "brain" / run_id
        self._transcript_path = self._brain_dir / ".system_generated" / "logs" / "transcript.jsonl"
        self._screenshots_dir = self._brain_dir / "screenshots"

    def _append_step(self, step: dict[str, Any]) -> None:
        self._transcript_path.parent.mkdir(parents=True, exist_ok=True)
        entry = dict(step)
        entry["step_index"] = self._step_index
        self._step_index += 1
        self._last_step_type = str(entry.get("type") or "")
        with self._transcript_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()

    def _flush_manifest(self, *, force: bool = False, error: str = "") -> None:
        now_mono = time.monotonic()
        if not force and (now_mono - self._last_flush_monotonic) < 1.0:
            return
        self._last_flush_monotonic = now_mono
        self.updated_at_ms = int(time.time() * 1000)
        payload = {
            "run_id": self.run_id,
            "session_id": self.session_id,
            "parent_conversation_id": self.parent_conversation_id,
            "name": self.name,
            "title": self.title,
            "agent": self.agent,
            "model": self.model,
            "cwd": str(self.cwd),
            "worktree": self.worktree,
            "pid": self.pid,
            "child_pid": self.child_pid,
            "status": self.status,
            "started_at_ms": self.started_at_ms,
            "updated_at_ms": self.updated_at_ms,
            "finished_at_ms": self.finished_at_ms,
            "exit_code": self.exit_code,
            "tools": self.tools,
            "steps": self.steps,
            "tokens": self.tokens,
            "cost": round(self.cost, 6),
            "last_activity": self.last_activity,
            "error": error,
        }
        _atomic_write_json(self._run_file, payload)

    def _capture_screenshots(self, text: str, created_ms: int, fallback_slug: str = "capture") -> None:
        if not text or not any(ext in text.lower() for ext in (".png", ".jpg", ".jpeg", ".webp")):
            return
        for match in oc_sync._FILE_IMG_RE.finditer(text):
            raw_uri = match.group(1)
            clean = raw_uri[7:] if raw_uri.lower().startswith("file://") else raw_uri
            clean = urllib.parse.unquote(clean)
            try:
                resolved = Path(clean).resolve()
            except OSError:
                continue
            if not _is_under_any(resolved, self._allowed_shot_roots):
                continue
            data = oc_sync._read_safe_image_file(raw_uri)
            if not data:
                continue
            ext = oc_sync._image_ext_from_magic(data)
            if not ext:
                continue
            digest = hashlib.sha256(data).hexdigest()[:10]
            if digest in self._seen_shot_hashes:
                continue
            self._seen_shot_hashes.add(digest)
            slug = oc_sync._shot_slug(raw_uri, fallback_slug)
            mid_part = f"{slug}-{digest[:8]}" if slug else digest
            fname = f"shot-{max(1, created_ms):013d}-{mid_part}.{ext}"
            self._screenshots_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._screenshots_dir / f".{fname}.{self.pid}.tmp"
            tmp.write_bytes(data)
            ts = max(1, created_ms) / 1000.0
            os.utime(tmp, (ts, ts))
            os.replace(tmp, self._screenshots_dir / fname)

    def start(self, prompt: str) -> None:
        self._flush_manifest(force=True)
        now_iso = oc_sync._iso_from_ms(self.started_at_ms)
        self._append_step({
            "type": "USER_INPUT",
            "created_at": now_iso,
            "content": oc_sync._redact(prompt)[:4000],
        })
        start_step: dict[str, Any] = {
            "type": "PLANNER_RESPONSE",
            "created_at": now_iso,
            "tool_calls": [{"name": "opencode_agent", "args": {"toolSummary": self.last_activity}}],
        }
        if self.model and self.model != "session-default":
            start_step["model"] = self.model
        self._append_step(start_step)

    def handle_event(self, ev: dict[str, Any]) -> None:
        now_ms = int(time.time() * 1000)
        now_iso = oc_sync._iso_from_ms(now_ms)
        sid = ev.get("sessionID")
        saw_new_session = False
        if isinstance(sid, str) and sid.strip() and sid.strip() != self.session_id:
            self.session_id = sid.strip()
            saw_new_session = True

        ev_type = ev.get("type")
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        model_label = self.model if self.model and self.model != "session-default" else ""

        if ev_type == "tool_use":
            self.tools += 1
            tname = str(part.get("tool") or part.get("name") or ev.get("tool") or "tool")
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            inp = state.get("input") if isinstance(state.get("input"), dict) else (
                part.get("input") if isinstance(part.get("input"), dict) else {}
            )
            title_hint = str(state.get("title") or "").strip()
            summary = oc_sync._redact(title_hint) if title_hint else oc_sync.tool_summary(tname, inp)
            self.last_activity = oc_sync._one_line(summary, 110)
            step: dict[str, Any] = {
                "type": "PLANNER_RESPONSE",
                "created_at": now_iso,
                "tool_calls": [{"name": tname, "args": {"toolSummary": self.last_activity}}],
            }
            if model_label:
                step["model"] = model_label
            self._append_step(step)
            out_txt = state.get("output")
            if isinstance(out_txt, str):
                self._capture_screenshots(out_txt, now_ms, tname)
            for key_txt in (inp.get("path"), inp.get("filePath"), inp.get("file_path")):
                if isinstance(key_txt, str):
                    self._capture_screenshots(key_txt, now_ms, tname)
        elif ev_type == "reasoning" and isinstance(part.get("text"), str) and part["text"].strip():
            step = {
                "type": "PLANNER_RESPONSE",
                "created_at": now_iso,
                "thinking": oc_sync._redact(part["text"])[:8000],
            }
            if model_label:
                step["model"] = model_label
            self._append_step(step)
        elif ev_type == "text" and isinstance(part.get("text"), str):
            text_val = part["text"]
            self.texts.append(text_val)
            self._capture_screenshots(text_val, now_ms, self.agent)
            if text_val.strip():
                self.last_activity = oc_sync._one_line(oc_sync._redact(text_val), 110)
                step = {
                    "type": "PLANNER_RESPONSE",
                    "created_at": now_iso,
                    "content": oc_sync._redact(text_val)[:8000],
                }
                if model_label:
                    step["model"] = model_label
                self._append_step(step)
        elif ev_type == "step_finish":
            self.steps += 1
            tok = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
            in_tok = int(tok.get("input") or 0)
            out_tok = int(tok.get("output") or 0)
            reas_tok = int(tok.get("reasoning") or 0)
            cache = tok.get("cache") if isinstance(tok.get("cache"), dict) else {}
            cache_read = int(cache.get("read") or 0)
            self.tokens += in_tok + out_tok + reas_tok
            self.cost += float(part.get("cost") or 0.0)
            if isinstance(part.get("model"), str) and part["model"].strip():
                model_label = part["model"].strip()
            step = {
                "type": "PLANNER_RESPONSE",
                "created_at": now_iso,
                "usage": {
                    "input_tokens": in_tok,
                    "output_tokens": out_tok + reas_tok,
                    "cache_read_tokens": cache_read,
                },
            }
            if model_label:
                step["model"] = model_label
            self._append_step(step)
        elif ev_type == "error":
            err = ev.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("type") or json.dumps(err))
            else:
                msg = str(err or json.dumps(ev))
            redacted = oc_sync._redact(msg)[:300]
            self.errors.append(redacted)
            self.last_activity = oc_sync._one_line(redacted, 110)
            self._append_step({
                "type": "ERROR_MESSAGE",
                "created_at": now_iso,
                "error": redacted,
            })

        self._flush_manifest(force=saw_new_session)

    def finish(self, *, exit_code: int | None, error_summary: str, ok: bool) -> None:
        now_ms = int(time.time() * 1000)
        now_iso = oc_sync._iso_from_ms(now_ms)
        self.exit_code = exit_code
        self.finished_at_ms = now_ms
        self.status = "done" if ok else "error"
        if not ok and error_summary and self._last_step_type != "ERROR_MESSAGE":
            self._append_step({
                "type": "ERROR_MESSAGE",
                "created_at": now_iso,
                "error": oc_sync._redact(error_summary)[:300],
            })
        elif ok:
            idle_step: dict[str, Any] = {
                "type": "PLANNER_RESPONSE",
                "created_at": now_iso,
                "finish": "idle",
            }
            if self.model and self.model != "session-default":
                idle_step["model"] = self.model
            self._append_step(idle_step)
        if error_summary:
            self.last_activity = oc_sync._one_line(oc_sync._redact(error_summary), 110)
        self._flush_manifest(force=True, error=error_summary)


def run_agent(
    agent: str,
    prompt: str,
    *,
    cwd: str | Path | None = None,
    model: str | None = None,
    worktree: str | None = None,
    session_id: str | None = None,
    title: str | None = None,
    parent_conversation_id: str | None = None,
    run_id: str | None = None,
    auto: bool = False,
    archived: bool = False,
    standalone: bool = False,
    timeout: int = 600,
    xdg_config_home: Path | None = None,
    plugin_root: Path | None = None,
    swarm_root: Path | None = None,
    brain_root: Path | None = None,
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
    validated_parent = _validate_parent_conversation(parent_conversation_id)
    validated_run_id = _validate_run_id(run_id) or f"ocrun_{int(time.time()):x}_{secrets.token_hex(4)}"

    if not shutil.which("opencode"):
        raise RuntimeError("opencode binary not found on PATH")

    resolved_parent = validated_parent or _detect_parent_conversation(
        validated_title, resolved_cwd, brain_root=brain_root
    )
    resolved_swarm_root = Path(swarm_root).expanduser() if swarm_root is not None else oc_sync.swarm_root()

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
    if standalone:  # one database for all private runs, so a later --session finds its run
        private = state_dir() / "private-opencode"
        private.mkdir(parents=True, exist_ok=True)
        env.update(private_env(private))
    if xdg_config_home is not None:
        env["XDG_CONFIG_HOME"] = str(Path(xdg_config_home).expanduser().resolve())

    ledger = _RunLedger(
        swarm_root=resolved_swarm_root,
        run_id=validated_run_id,
        parent_conversation_id=resolved_parent,
        agent=validated_agent,
        model=validated_model or "session-default",
        cwd=resolved_cwd,
        worktree=validated_worktree,
        title=validated_title,
        session_id=validated_session,
    )
    ledger.start(prompt)

    stderr_chunks: list[str] = []
    stderr_len = 0
    timed_out = threading.Event()
    proc: subprocess.Popen[str] | None = None
    timer: threading.Timer | None = None
    exit_code: int | None = None
    ok = False
    error_summary = ""
    finished = False

    def _on_timeout() -> None:
        timed_out.set()
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(resolved_cwd),
            env=env,
            text=True,
            bufsize=1,
            shell=False,
        )
        ledger.child_pid = getattr(proc, "pid", None)
        ledger._flush_manifest(force=True)

        def _write_stdin() -> None:
            assert proc is not None
            if proc.stdin is None:
                return
            try:
                proc.stdin.write(prompt)
                proc.stdin.flush()
            except OSError:
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass

        def _drain_stderr() -> None:
            nonlocal stderr_len
            assert proc is not None
            if proc.stderr is None:
                return
            try:
                for line in proc.stderr:
                    if stderr_len < 32768:
                        stderr_chunks.append(line)
                        stderr_len += len(line)
            except OSError:
                pass

        stdin_thread = threading.Thread(target=_write_stdin, daemon=True)
        stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
        stdin_thread.start()
        stderr_thread.start()

        deadline = time.monotonic() + timeout
        timer = threading.Timer(timeout, _on_timeout)
        timer.daemon = True
        timer.start()

        if proc.stdout is not None:
            for raw_line in proc.stdout:
                if timed_out.is_set() or time.monotonic() > deadline:
                    _on_timeout()
                    break
                raw = raw_line.strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    ledger.handle_event(ev)

        remaining = max(0.1, deadline - time.monotonic())
        try:
            exit_code = proc.wait(timeout=2.0 if timed_out.is_set() else remaining)
        except subprocess.TimeoutExpired:
            _on_timeout()
            exit_code = proc.wait(timeout=2.0)

        stdin_thread.join(timeout=1.0)
        stderr_thread.join(timeout=1.0)
        stderr_text = "".join(stderr_chunks)

        if timed_out.is_set():
            error_summary = f"opencode timed out after {timeout}s"
            ledger.finish(exit_code=exit_code, error_summary=error_summary, ok=False)
            finished = True
            raise subprocess.TimeoutExpired(cmd, timeout, output="\n".join(ledger.texts), stderr=stderr_text)

        errors = list(ledger.errors)
        if exit_code != 0 and not errors and stderr_text.strip():
            errors.append(oc_sync._redact(stderr_text.strip()[-400:]))
        reply = ledger.texts[-1] if ledger.texts else ""
        if not errors and (exit_code != 0 or not reply.strip()):
            errors.append(f"opencode exited {exit_code} with no reply text")
        error_summary = "; ".join(errors)[:600]
        ok = (exit_code == 0) and bool(reply.strip()) and (not ledger.errors)
        ledger.finish(exit_code=exit_code, error_summary=error_summary, ok=ok)
        finished = True
        return {
            "ok": ok,
            "run_id": ledger.run_id,
            "parent_conversation_id": ledger.parent_conversation_id,
            "agent": validated_agent,
            "model": validated_model or "session-default",
            "cwd": str(resolved_cwd),
            "session_id": ledger.session_id or validated_session or "",
            "exit_code": exit_code,
            "reply": reply,
            "error": error_summary,
            "tools": ledger.tools,
            "steps": ledger.steps,
            "tokens": ledger.tokens,
            "cost": round(ledger.cost, 6),
        }
    except subprocess.TimeoutExpired:
        raise
    except Exception as exc:
        if not finished:
            ledger.finish(exit_code=exit_code, error_summary=str(exc)[:600], ok=False)
            finished = True
        raise
    finally:
        if timer is not None:
            timer.cancel()
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        if not finished:
            ledger.finish(exit_code=exit_code, error_summary=error_summary or "aborted", ok=False)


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
    rn.add_argument("--parent-conversation", "--swarm", dest="parent_conversation_id", default=None, help="Parent Antigravity or OpenCode conversation ID")
    rn.add_argument("--run-id", dest="run_id", default=None, help="Optional external run ID for Fleet telemetry")
    rn.add_argument("--auto", action="store_true", help="Auto-approve non-denied permissions")
    rn.add_argument("--archived", action="store_true", help="Create session archived out of main list")
    rn.add_argument("--standalone", action="store_true", help="Run with a private OpenCode server and its own database (no sign-ins: free models and the Claude plan only)")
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
                parent_conversation_id=args.parent_conversation_id,
                run_id=args.run_id,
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
