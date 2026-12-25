#!/usr/bin/env python3
"""Deterministic opt-in Stop verification gate for Antigravity, Claude Code, and OpenCode.

Activates ONLY when walking up from `cwd` finds either:
  1. `<root>/.harness/contract.json` with `"active": true`, or
  2. `<root>/.loop/STATE.md` whose first non-empty line is `status: running`, written to in the last
     day, AND an executable `<root>/.loop/verify`. A session that ended without closing its loop would
     otherwise make every later session in that folder wait for the whole check at every stop.

Never traps ordinary conversations:
  - Fails open when no active contract/loop exists or on malformed input.
  - Allows stop when `terminationReason` is present and != "NO_TOOL_CALL".
  - Caps forced continuations at MAX_BLOCKS_PER_TURN (2) per turn.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

MAX_BLOCKS_PER_TURN = 2
VERIFY_TIMEOUT_SECS = 20
LOOP_FRESH_SECS = 24 * 3600

SECRET_PATH_RE = re.compile(
    r"(?<![\w.-])(?:\.env(?!(?:\.(?:example|template|sample))\b)(?:\.[A-Za-z0-9_-]+)?|\.bifrost|\.mahoraga-backup|\.credentials\.json|\.talos-wallet|\.hermes/profiles/mahoraga)(?![\w-])"
)
FORCE_PUSH_RE = re.compile(
    r"\bgit\b[^\n;&|]*\bpush\b[^\n;&|]*(?:--force(?:-with-lease|-if-includes)?\b|\s-f\b)"
)
UNSAFE_RM_RE = re.compile(
    r"\brm\b[^\n;&|]*(?:--recursive|-[A-Za-z]*r[A-Za-z]*)\b([^\n;&|]*)", re.I
)
UNSAFE_RM_TARGETS = {"/", "/*", "~", "~/*", "$HOME", "$HOME/*", "${HOME}", "${HOME}/*", "..", "../", "/etc", "/usr", "/var"}


def _state_dir() -> Path:
    override = os.environ.get("STOP_GATE_STATE_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".local" / "share" / "unified-agent-harness" / "stop-gate"


def _state_file(conv_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", conv_id or "default")[:96] or "default"
    return _state_dir() / f"{safe}.json"


def _load_blocks(conv_id: str, continuation_active: bool) -> int:
    if not continuation_active:
        return 0
    sf = _state_file(conv_id)
    if not sf.is_file():
        return 0
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        return int(data.get("blocks", 0))
    except (OSError, ValueError, TypeError):
        return 0


def _save_blocks(conv_id: str, blocks: int) -> None:
    sf = _state_file(conv_id)
    try:
        sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(json.dumps({"blocks": blocks}) + "\n", encoding="utf-8")
    except OSError:
        pass


def _unsafe_verify_cmd(cmd: str) -> str | None:
    low = cmd.lower()
    if re.search(r"\bkillall\b", low) or re.search(r"\bpkill\b[^\n;&|]*(?:\s-[a-z]*f|\s--full)\b", low):
        return "unsafe process kill"
    if FORCE_PUSH_RE.search(low):
        return "force-push"
    for match in UNSAFE_RM_RE.finditer(cmd):
        for tok in match.group(1).split():
            cleaned = tok.strip("'\"").rstrip("/") or "/"
            if cleaned in UNSAFE_RM_TARGETS or tok.strip("'\"") in UNSAFE_RM_TARGETS:
                return f"destructive rm target {tok}"
    if SECRET_PATH_RE.search(cmd) and not re.search(r"\bgit\s+check-ignore\b", low):
        return "secret path reference"
    return None


def _find_active_contract(start_dir: Path) -> tuple[str, Path, Path] | None:
    home = Path.home().resolve()
    try:
        cur = start_dir.resolve()
    except OSError:
        return None
    if cur.is_file():
        cur = cur.parent

    while True:
        contract = cur / ".harness" / "contract.json"
        if contract.is_file():
            try:
                data = json.loads(contract.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("active") is True:
                    return ("contract", cur, contract)
            except (OSError, ValueError):
                pass

        loop_state = cur / ".loop" / "STATE.md"
        loop_verify = cur / ".loop" / "verify"
        if loop_state.is_file() and loop_verify.is_file() and os.access(loop_verify, os.X_OK):
            try:
                fresh = time.time() - loop_state.stat().st_mtime < LOOP_FRESH_SECS
                first = next(
                    (ln.strip() for ln in loop_state.read_text(encoding="utf-8").splitlines() if ln.strip()),
                    "",
                )
                if fresh and first == "status: running":
                    return ("loop", cur, loop_verify)
            except OSError:
                pass

        if (cur / ".git").exists() or cur == home or cur.parent == cur:
            break
        cur = cur.parent
    return None


def _truncate_tail(text: str, limit: int = 1200) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return "...(truncated)...\n" + text[-limit:]


def _run_check(command: list[str], root: Path) -> subprocess.CompletedProcess:
    """Run a check with a time limit; past it, everything the check started ends too, not only its shell."""
    with subprocess.Popen(command, cwd=str(root), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=VERIFY_TIMEOUT_SECS)
        except BaseException:
            os.killpg(proc.pid, signal.SIGKILL) if hasattr(os, "killpg") else proc.kill()
            raise
    return subprocess.CompletedProcess(command, proc.returncode, out, err)


def _eval_contract(root: Path, contract_path: Path) -> str | None:
    try:
        data = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    reasons: list[str] = []
    features = data.get("features")
    if isinstance(features, list):
        unmet = [
            f"{f.get('id', '?')}: {f.get('desc', '')}".strip(": ")
            for f in features
            if isinstance(f, dict) and f.get("passes") is not True
        ]
        if unmet:
            reasons.append("Unmet contract features: " + "; ".join(unmet[:8]))

    verify_cmd = data.get("verify_cmd")
    if isinstance(verify_cmd, str) and verify_cmd.strip():
        unsafe = _unsafe_verify_cmd(verify_cmd)
        if unsafe:
            reasons.append(f"Refused unsafe contract verify_cmd ({unsafe})")
        else:
            try:
                proc = _run_check(["bash", "-lc", verify_cmd], root)
                if proc.returncode != 0:
                    tail = _truncate_tail((proc.stderr or "") + "\n" + (proc.stdout or ""))
                    reasons.append(f"Contract verify_cmd failed (exit {proc.returncode}): {tail}")
            except subprocess.TimeoutExpired:
                reasons.append(f"Contract verify_cmd timed out after {VERIFY_TIMEOUT_SECS}s.")
            except OSError as exc:
                reasons.append(f"Contract verify_cmd execution error: {exc}")

    return " | ".join(reasons) if reasons else None


def _eval_loop(root: Path, verify_script: Path) -> str | None:
    try:
        proc = _run_check([str(verify_script)], root)
        if proc.returncode != 0:
            tail = _truncate_tail((proc.stderr or "") + "\n" + (proc.stdout or ""))
            return f".loop/verify failed (exit {proc.returncode}): {tail}"
    except subprocess.TimeoutExpired:
        return f".loop/verify timed out after {VERIFY_TIMEOUT_SECS}s."
    except OSError as exc:
        return f".loop/verify execution error: {exc}"
    return None


def _format_allow(fmt: str) -> dict:
    if fmt == "opencode":
        return {"blocked": False}
    return {}


def _format_block(fmt: str, reason: str) -> dict:
    if fmt == "claude":
        return {"decision": "block", "reason": reason}
    if fmt == "opencode":
        return {"blocked": True, "reason": reason}
    return {"decision": "continue", "reason": reason}


def evaluate(payload: dict, fmt: str = "antigravity") -> dict:
    if not isinstance(payload, dict):
        return _format_allow(fmt)

    reason = str(payload.get("terminationReason") or "")
    if reason and reason != "NO_TOOL_CALL":
        return _format_allow(fmt)

    conv_id = str(
        payload.get("conversationId")
        or payload.get("session_id")
        or payload.get("sessionID")
        or "default"
    )
    continuation_active = bool(payload.get("continuationActive", False) or payload.get("stop_hook_active", False))
    blocks = _load_blocks(conv_id, continuation_active)
    if blocks >= MAX_BLOCKS_PER_TURN:
        return _format_allow(fmt)

    cwd_str = str(payload.get("cwd") or "")
    if not cwd_str:
        wps = payload.get("workspacePaths")
        if isinstance(wps, list) and wps:
            cwd_str = str(wps[0])
    if not cwd_str:
        return _format_allow(fmt)

    found = _find_active_contract(Path(cwd_str))
    if not found:
        if blocks:
            _save_blocks(conv_id, 0)
        return _format_allow(fmt)

    kind, root, target = found
    failure = _eval_contract(root, target) if kind == "contract" else _eval_loop(root, target)
    if not failure:
        _save_blocks(conv_id, 0)
        return _format_allow(fmt)

    new_blocks = blocks + 1
    _save_blocks(conv_id, new_blocks)
    return _format_block(fmt, f"[stop-gate {new_blocks}/{MAX_BLOCKS_PER_TURN}] {failure}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--format",
        choices=("antigravity", "claude", "opencode"),
        default="antigravity",
        help="Target host hook output schema",
    )
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.read(65_536) if sys.stdin and not sys.stdin.isatty() else ""
        payload = json.loads(raw) if raw.strip() else {}
        out = evaluate(payload, args.format)
    except Exception:
        out = _format_allow(args.format)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
