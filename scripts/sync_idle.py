"""Keep the swarm sync cheap and current: run only while the Fleet pane has a viewer, start again after an update.

The pane server touches <swarm root>/viewer.touch while a visible page is asking
it for data (sidecars/fleet_pane/viewer_signal.mjs). Without a recent touch the
sync makes no API calls; it only stats that one file.
"""

from __future__ import annotations

import ctypes
import gc
import os
import sys
import time
from pathlib import Path

VIEWER_FILE = "viewer.touch"
# A visible page asks at least every 15 s; the margin absorbs timer jitter.
VIEWER_TTL_S = 25.0
IDLE_TICK_S = 1.0
RENEW_S = 60.0  # how often to look for an update, and how long its files must have been still


def viewer_present(root: Path) -> bool:
    try:
        return time.time() - (root / VIEWER_FILE).stat().st_mtime < VIEWER_TTL_S
    except OSError:
        return False


def _libc():
    try:
        return ctypes.CDLL(None)
    except OSError:
        return None


def pin_mmap_threshold() -> None:
    """Keep big buffers in mmap so freeing them returns the memory (glibc raises
    this threshold on its own, after which freed message bodies stay resident)."""
    try:
        _libc().mallopt(-3, 128 * 1024)  # M_MMAP_THRESHOLD
    except Exception:
        pass


def release_memory() -> None:
    gc.collect()
    try:
        _libc().malloc_trim(0)
    except Exception:
        pass


def code_state() -> tuple[int, float]:
    """How many of the loaded Fleet files are there, and when the newest of them changed."""
    ours = str(Path(__file__).resolve().parents[1]) + os.sep
    times = []
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and path.startswith(ours) and os.path.exists(path):
            times.append(os.stat(path).st_mtime)
    return len(times), max(times, default=0.0)


def start_again() -> None:
    os.execv(sys.executable, sys.orig_argv)


def run_loop(root: Path, sync_pass, interval: float, *, sleep=time.sleep, turns: int | None = None, renew=start_again,
             renew_s: float = RENEW_S) -> None:
    """sync_pass() every `interval` while watched; otherwise stat the signal once a second, and after a Fleet update
    run the new code in the same process."""
    interval = max(0.5, interval)
    began, looked = code_state(), time.monotonic()
    done = 0
    while turns is None or done < turns:
        done += 1
        if viewer_present(root):
            sync_pass()
            release_memory()
            sleep(interval)
        else:
            if time.monotonic() - looked >= renew_s:
                looked, now = time.monotonic(), code_state()
                if now != began and time.time() - now[1] >= renew_s:
                    renew()
            sleep(min(interval, IDLE_TICK_S))


def unscanned(msgs: list[dict], done, kind_of) -> tuple[list[dict], set]:
    """(messages not yet searched for images, ids that need no further search).
    A finished message never changes, so it is searched once."""
    new: list[dict] = []
    finished: set = set()
    for m in msgs:
        info = m.get("info") if isinstance(m.get("info"), dict) else m
        mid = m.get("id") or info.get("id")
        if mid not in done:
            new.append(m)
        times = info.get("time") or m.get("time") or {}
        if mid and (times.get("completed") or kind_of(m) == "user"):
            finished.add(mid)
    return new, finished


def slim_messages(msgs: list[dict], kind_of, parts_of) -> list[dict]:
    """Only what a pass still reads after writing the transcript: the first
    message, the first user prompt, todowrite calls and the closing turn,
    without tool output or attached files."""
    keep: set[int] = set()
    if msgs:
        keep.add(0)
    first_user = next((i for i, m in enumerate(msgs) if kind_of(m) == "user"), None)
    if first_user is not None:
        keep.add(first_user)
    for i in range(len(msgs) - 1, -1, -1):
        keep.add(i)
        if kind_of(msgs[i]) in ("user", "assistant"):
            break
    for i, m in enumerate(msgs):
        if any(p.get("type") == "tool" and (p.get("name") or p.get("tool")) == "todowrite" for p in parts_of(m)):
            keep.add(i)
    return [_light(msgs[i]) for i in sorted(keep)]


def _light(msg: dict) -> dict:
    out = dict(msg)
    for key in ("content", "parts"):
        parts = out.get(key)
        if not isinstance(parts, list):
            continue
        light = []
        for part in parts:
            if not isinstance(part, dict) or part.get("type") == "file":
                continue
            if part.get("type") == "tool" and isinstance(part.get("state"), dict):
                wanted = ("status", "input") if (part.get("name") or part.get("tool")) == "todowrite" else ("status",)
                part = {**part, "state": {k: v for k, v in part["state"].items() if k in wanted}}
                if "todowrite" not in (part.get("name"), part.get("tool")):
                    part.pop("input", None)
            light.append(part)
        out[key] = light
    return out
