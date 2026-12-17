"""Fleet Signal Factory: ingestion, deduplicated clustering, adaptive attention inbox,
post-ship follow-up checks, and persistent-memory meta-scouts.

All state is stored under ``<state_root>/signals/``:
  - ``raw_signals.jsonl``
  - ``reports.json``
  - ``checks.json``
  - ``scouts/<name>.json``
  - ``scouts/<name>.memory.md`` (capped at 8 KiB per scout)

All ingested external text (vault inbox items, transcripts, logs, tool outputs)
is scrubbed for home paths and treated strictly as untrusted data.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any

from .core import state_dir, vault_root

SIGNALS_SUBDIR = "signals"
SCOUT_MEMORY_MAX_BYTES = 8 * 1024
REPORT_STATUSES = ("open", "acked", "resolved", "dismissed", "regressed")
CHECK_KINDS = ("command", "metric_threshold")
RETRO_LAYER_PRIORITY = {"checks": 1, "standards": 2, "environment": 3}
MECHANICAL_CORRECTION_RE = re.compile(
    r"\b(?:lint|type|tsc|selene|ruff|mypy|pyright|syntax|import|path|/home/|/tmp|secret|regex|"
    r"line\s+cap|file\s+cap|format|schema|json|null|missing\s+(?:file|flag|test|check)|hook|permission|shell)\b",
    re.I,
)
NOOP_SIGNAL_RE = re.compile(r"\b(?:no[- ]?op|bloat|unused|stale|dead\s+shim|redundant|noisy)\b", re.I)

MAX_TITLE = 160
MAX_BRIEF = 800
MAX_EVIDENCE = 1200

HOME_PATH_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SCOUT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}\Z")

STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "your",
    "are", "was", "were", "will", "have", "has", "had", "not", "but",
    "can", "could", "should", "would", "use", "using", "about", "a", "an",
    "in", "on", "of", "to", "is", "it", "at", "by", "as", "be", "or",
})

# proposed(antigravity, 2026-12-17): reject unsafe follow-up check commands and secret-store paths
UNSAFE_CHECK_ARG_PATTERNS = (
    ("sensitive .env path", re.compile(r"(?:^|[\s/\\])\.env(?:\.(?!example\b|template\b|sample\b)[A-Za-z0-9_.-]+)?(?=$|[\s/\\])")),
    ("sensitive .ssh path", re.compile(r"(?:^|[\s/\\])\.ssh(?=$|[\s/\\])")),
    ("sensitive .bifrost path", re.compile(r"\.bifrost\b")),
    ("sensitive .mahoraga-backup path", re.compile(r"\.mahoraga-backup\b")),
    ("sensitive .talos-wallet path", re.compile(r"\.talos-wallet\b")),
    ("sensitive mahoraga profile", re.compile(r"\.hermes/profiles/mahoraga\b")),
    ("destructive rm -rf /", re.compile(r"\brm\s+-[A-Za-z]*r[A-Za-z]*f\b.*\s+/(?:\s|$)")),
    ("pkill -f primitive", re.compile(r"\bpkill\s+-f\b")),
    ("killall primitive", re.compile(r"\bkillall\b")),
)
# proposed(antigravity, 2026-12-17): disallow privileged or shell-wrapper check executables
DISALLOWED_CHECK_BINARIES = frozenset({"sudo", "su", "doas", "sh", "bash", "zsh", "fish", "dash", "pkill", "killall"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime | None = None) -> str:
    return (dt or _utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = str(ts).strip()
    if not raw:
        return None
    try:
        if len(raw) == 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        norm = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(norm)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _scrub_home(text: str) -> str:
    if not text:
        return ""
    home = str(Path.home())
    out = text.replace(home, "~") if home else text
    return HOME_PATH_RE.sub("~", out)


def _sanitize_text(text: Any, *, max_len: int, single_line: bool = False) -> str:
    cleaned = CONTROL_CHAR_RE.sub(" ", _scrub_home(str(text or "")))
    if single_line:
        cleaned = " ".join(cleaned.split())
    else:
        cleaned = cleaned.strip()
    return cleaned[:max_len].strip()


def _resolve_state_root(state_root: Path | str | None = None) -> Path:
    if state_root is None:
        return state_dir()
    return Path(state_root).expanduser().resolve()


def _resolve_vault_root(state_root: Path | str | None = None, vault_path: Path | str | None = None) -> Path:
    if vault_path is not None:
        return Path(vault_path).expanduser().resolve()
    env_vault = os.environ.get("FLEET_VAULT")
    if env_vault:
        return Path(env_vault).expanduser().resolve()
    resolved_state = _resolve_state_root(state_root)
    if state_root is not None and resolved_state != state_dir().resolve():
        return resolved_state / "vault"
    return vault_root()


def signals_dir(state_root: Path | str | None = None) -> Path:
    """Return ``<state_root>/signals``."""
    return _resolve_state_root(state_root) / SIGNALS_SUBDIR


def _ensure_layout(sdir: Path) -> None:
    sdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    (sdir / "scouts").mkdir(parents=True, exist_ok=True, mode=0o700)


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return default
    return data


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    part.replace(path)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{2,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def token_jaccard(left: str, right: str) -> float:
    """Compute Jaccard similarity over normalized non-stopword tokens."""
    a = _tokens(left)
    b = _tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _clamp_severity(value: Any) -> int:
    try:
        iv = int(value)
    except (TypeError, ValueError):
        iv = 2
    return max(1, min(4, iv))


def _clamp_feasibility(value: Any) -> float:
    try:
        fv = float(value)
    except (TypeError, ValueError):
        fv = 0.7
    return round(max(0.1, min(1.0, fv)), 3)


def _normalize_area(area: str) -> str:
    clean = _sanitize_text(area or "general", max_len=64, single_line=True).lower()
    clean = re.sub(r"[^a-z0-9._-]+", "-", clean).strip("-")
    return clean or "general"


def _normalize_kind(kind: str) -> str:
    clean = _sanitize_text(kind or "friction", max_len=48, single_line=True).lower()
    clean = re.sub(r"[^a-z0-9._-]+", "_", clean).strip("_")
    return clean or "friction"


def _raw_id(payload: str) -> str:
    return "raw_" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _report_id(seed: str) -> str:
    return "sig_" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


def _check_id(seed: str) -> str:
    return "chk_" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]


def _build_raw_signal(
    *,
    kind: str,
    area: str,
    title: str,
    brief: str = "",
    severity: int = 2,
    feasibility: float = 0.7,
    source: str = "manual",
    signature: str = "",
    tool_name: str = "",
    evidence: str = "",
    ts: str | None = None,
    count: int = 1,
    source_key: str = "",
) -> dict[str, Any]:
    clean_kind = _normalize_kind(kind)
    clean_area = _normalize_area(area)
    clean_title = _sanitize_text(title, max_len=MAX_TITLE, single_line=True)
    if not clean_title:
        raise ValueError("signal title must be non-empty")
    clean_brief = _sanitize_text(brief or clean_title, max_len=MAX_BRIEF, single_line=False)
    clean_source = _sanitize_text(source or "manual", max_len=80, single_line=True)
    clean_sig = _sanitize_text(signature, max_len=120, single_line=True)
    clean_tool = _sanitize_text(tool_name, max_len=80, single_line=True)
    clean_evidence = _sanitize_text(evidence, max_len=MAX_EVIDENCE, single_line=False)
    ts_str = _iso_utc(_parse_iso(ts)) if ts else _iso_utc()
    key = _sanitize_text(source_key, max_len=160, single_line=True)
    rid_seed = key or f"{ts_str}|{clean_kind}|{clean_area}|{clean_title}|{clean_source}|{os.urandom(4).hex()}"
    return {
        "id": _raw_id(rid_seed),
        "ts": ts_str,
        "kind": clean_kind,
        "area": clean_area,
        "title": clean_title,
        "brief": clean_brief,
        "severity": _clamp_severity(severity),
        "feasibility": _clamp_feasibility(feasibility),
        "source": clean_source,
        "signature": clean_sig,
        "tool_name": clean_tool,
        "evidence": clean_evidence,
        "count": max(1, int(count or 1)),
        "source_key": key,
        "untrusted_data": True,
    }


def ingest_signal(
    kind: str,
    area: str,
    title: str,
    *,
    brief: str = "",
    severity: int = 2,
    feasibility: float = 0.7,
    source: str = "manual",
    signature: str = "",
    tool_name: str = "",
    evidence: str = "",
    ts: str | None = None,
    count: int = 1,
    source_key: str = "",
    auto_cluster: bool = True,
    window_minutes: int = 15,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Ingest a signal into ``raw_signals.jsonl`` and optionally cluster into reports."""
    sdir = signals_dir(state_root)
    _ensure_layout(sdir)
    raw_path = sdir / "raw_signals.jsonl"
    rec = _build_raw_signal(
        kind=kind,
        area=area,
        title=title,
        brief=brief,
        severity=severity,
        feasibility=feasibility,
        source=source,
        signature=signature,
        tool_name=tool_name,
        evidence=evidence,
        ts=ts,
        count=count,
        source_key=source_key,
    )
    with _locked(raw_path):
        existing = _read_jsonl(raw_path)
        if rec["source_key"] and any(r.get("source_key") == rec["source_key"] for r in existing):
            matched = next(r for r in existing if r.get("source_key") == rec["source_key"])
            return {"raw": matched, "duplicate": True, "reports": load_reports(state_root=state_root)}
        existing_ids = {r.get("id") for r in existing}
        if rec["id"] in existing_ids:
            rec["id"] = _raw_id(f"{rec['id']}|{len(existing)}|{os.urandom(4).hex()}")
        _append_jsonl(raw_path, rec)
    reports = cluster_signals(state_root=state_root, window_minutes=window_minutes) if auto_cluster else load_reports(state_root=state_root)
    return {"raw": rec, "duplicate": False, "reports_count": len(reports)}


def _infer_inbox_area(text: str) -> tuple[str, str, int]:
    lower = text.lower()
    if "intake:" in lower:
        return "intake", "intake", 1
    if "methods:" in lower:
        return "methods", "methods", 2
    if "guard" in lower or "always-on budget" in lower:
        return "guard", "friction", 3
    if "open-ro" in lower or "studio" in lower or "roblox" in lower:
        return "open-ro", "friction", 2
    if "evolve" in lower or "ratchet" in lower:
        return "evolve", "friction", 3
    if "shell" in lower or "hook" in lower or "rtk" in lower:
        return "hooks", "friction", 2
    if "crash" in lower or "oom" in lower or "fail" in lower or "bug" in lower:
        return "runtime", "friction", 3
    return "harness", "vault_inbox", 2


def _harvest_feedback(resolved_state: Path) -> list[dict[str, Any]]:
    candidates = [resolved_state / "feedback" / "feedback.jsonl", resolved_state / "feedback.jsonl"]
    fb_path = next((p for p in candidates if p.is_file()), None)
    if fb_path is None:
        return []
    out: list[dict[str, Any]] = []
    for rec in _read_jsonl(fb_path):
        status = str(rec.get("status") or "open")
        if status in ("resolved", "retired"):
            continue
        kind = str(rec.get("kind") or "friction")
        count = max(1, int(rec.get("count") or 1))
        base_sev = 4 if kind == "regression" else 3 if kind == "tool_failure" else 2
        if count >= 3:
            base_sev = max(base_sev, 3)
        if kind == "correction" and count >= 2:
            base_sev = max(base_sev, 3)
        summary = str(rec.get("summary") or rec.get("id") or "")
        if not summary.strip():
            continue
        rec_id = str(rec.get("id") or "")
        sig = str(rec.get("signature") or rec_id)
        out.append(_build_raw_signal(
            kind=kind,
            area=str(rec.get("area") or "general"),
            title=summary,
            brief=summary + (f"\nEvidence: {rec.get('evidence')}" if rec.get("evidence") else ""),
            severity=base_sev,
            feasibility=0.85 if rec.get("tool_name") else 0.75,
            source="feedback.jsonl",
            signature=sig,
            tool_name=str(rec.get("tool_name") or ""),
            evidence=str(rec.get("evidence") or ""),
            ts=str(rec.get("last_seen") or rec.get("ts") or ""),
            count=count,
            source_key=f"feedback:{rec_id or sig}:{count}",
        ))
    return out


def _harvest_vault_inbox(vault: Path) -> list[dict[str, Any]]:
    inbox = vault / "inbox.md"
    if not inbox.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in inbox.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        body = stripped[2:].strip()
        if not body or "[resolved]" in body.lower() or "[done]" in body.lower():
            continue
        date_match = re.match(r"^(\d{4}-\d{2}-\d{2})\b[:,]?\s*(.*)$", body)
        ts = date_match.group(1) if date_match else None
        rest = date_match.group(2) if date_match else body
        area, kind, sev = _infer_inbox_area(rest)
        if any(w in rest.lower() for w in ("fail", "bug", "oom", "over budget", "refused", "stalled")):
            sev = max(sev, 3)
        digest = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
        out.append(_build_raw_signal(
            kind=kind,
            area=area,
            title=rest[:MAX_TITLE],
            brief=body,
            severity=sev,
            feasibility=0.7 if kind != "intake" else 0.5,
            source="vault/inbox.md",
            signature=f"inbox:{digest}",
            evidence=body,
            ts=ts,
            source_key=f"vault_inbox:{digest}",
        ))
    return out


def _harvest_forged_runs(resolved_state: Path) -> list[dict[str, Any]]:
    runs_path = resolved_state / "forged-tools" / "runs.jsonl"
    if not runs_path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for idx, rec in enumerate(_read_jsonl(runs_path)):
        ok = rec.get("ok")
        exit_code = int(rec.get("exit_code") or 0)
        if ok is True or (ok is None and exit_code == 0):
            continue
        name = str(rec.get("name") or "unknown-tool")
        err_kind = str(rec.get("error_kind") or f"exit_{exit_code}")
        ts = str(rec.get("ts") or "")
        digest = hashlib.sha1(f"{name}|{err_kind}|{exit_code}|{ts}|{idx}".encode("utf-8")).hexdigest()[:12]
        out.append(_build_raw_signal(
            kind="tool_failure",
            area="forge",
            title=f"Forged tool '{name}' failed ({err_kind}, exit {exit_code})",
            brief=f"Tool {name} v{rec.get('version', '?')} exited {exit_code} ({err_kind})",
            severity=3,
            feasibility=0.85,
            source="forged-tools/runs.jsonl",
            signature=f"forge_fail:{name}:{err_kind}:{exit_code}",
            tool_name=name,
            evidence=json.dumps(rec, ensure_ascii=False),
            ts=ts,
            source_key=f"forge_run:{digest}",
        ))
    return out


def _harvest_intake_videos(resolved_state: Path) -> list[dict[str, Any]]:
    videos_path = resolved_state / "intake" / "videos.jsonl"
    if not videos_path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for rec in _read_jsonl(videos_path)[-50:]:
        title = str(rec.get("title") or "").strip()
        if not title:
            continue
        vid = str(rec.get("id") or hashlib.sha1(title.encode("utf-8")).hexdigest()[:12])
        channel = str(rec.get("channel") or "youtube")
        area = str(rec.get("area") or "intake")
        desc = str(rec.get("description") or "")[:360]
        url = str(rec.get("url") or "")
        brief = f"{channel}: {title}"
        if desc:
            brief += f" — {desc}"
        if url:
            brief += f" ({url})"
        out.append(_build_raw_signal(
            kind="intake",
            area=area,
            title=f"[{channel}] {title}",
            brief=brief,
            severity=1 if area != "harness" else 2,
            feasibility=0.55,
            source="intake/videos.jsonl",
            signature=f"video:{vid}",
            evidence=url or title,
            ts=str(rec.get("seen") or rec.get("published") or ""),
            source_key=f"intake_video:{vid}",
        ))
    return out


def _harvest_evolve_log(resolved_state: Path) -> list[dict[str, Any]]:
    log_path = resolved_state / "evolve" / "log.md"
    if not log_path.is_file():
        return []
    entries: list[tuple[str, str, str]] = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s*-\s+(\S+)\s+(SHIPPED|REJECTED|FAILED|ROLLED BACK|RESTORED):\s*(.*)$", line)
        if m:
            entries.append((m.group(1), m.group(2), m.group(3).strip()))
    if not entries:
        return []

    out: list[dict[str, Any]] = []
    streak: list[tuple[str, str, str]] = []

    def _flush_streak(items: list[tuple[str, str, str]]) -> None:
        if len(items) < 2:
            return
        last_ts, _, _ = items[-1]
        reasons = [f"{kind}: {detail[:140]}" for _, kind, detail in items[-3:]]
        streak_key = hashlib.sha1("|".join(f"{t}:{k}:{d}" for t, k, d in items).encode("utf-8")).hexdigest()[:12]
        out.append(_build_raw_signal(
            kind="evolve_failure",
            area="evolve",
            title=f"Evolve loop hit {len(items)} consecutive rejections/failures",
            brief=" | ".join(reasons),
            severity=4 if len(items) >= 3 else 3,
            feasibility=0.8,
            source="evolve/log.md",
            signature=f"evolve_streak:{len(items)}:{streak_key}",
            evidence="\n".join(reasons),
            ts=last_ts,
            count=len(items),
            source_key=f"evolve_streak:{streak_key}",
        ))

    for entry in entries:
        if entry[1] in ("REJECTED", "FAILED"):
            streak.append(entry)
        else:
            _flush_streak(streak)
            streak = []
    _flush_streak(streak)
    return out


def scan_sources(
    *,
    state_root: Path | str | None = None,
    vault_path: Path | str | None = None,
    window_minutes: int = 15,
) -> dict[str, Any]:
    """Harvest signals from feedback, vault inbox, forged runs, intake videos, and evolve log."""
    resolved_state = _resolve_state_root(state_root)
    vault = _resolve_vault_root(resolved_state, vault_path)
    sdir = signals_dir(resolved_state)
    _ensure_layout(sdir)
    raw_path = sdir / "raw_signals.jsonl"

    harvested: list[dict[str, Any]] = []
    harvested.extend(_harvest_feedback(resolved_state))
    harvested.extend(_harvest_vault_inbox(vault))
    harvested.extend(_harvest_forged_runs(resolved_state))
    harvested.extend(_harvest_intake_videos(resolved_state))
    harvested.extend(_harvest_evolve_log(resolved_state))

    added = 0
    skipped = 0
    by_source: dict[str, int] = {}
    with _locked(raw_path):
        existing = _read_jsonl(raw_path)
        seen_keys = {r.get("source_key") for r in existing if r.get("source_key")}
        existing_ids = {r.get("id") for r in existing}
        for rec in harvested:
            key = rec.get("source_key")
            if key and key in seen_keys:
                skipped += 1
                continue
            if rec["id"] in existing_ids:
                rec["id"] = _raw_id(f"{rec['id']}|{len(existing) + added}")
            _append_jsonl(raw_path, rec)
            if key:
                seen_keys.add(key)
            existing_ids.add(rec["id"])
            added += 1
            src = rec["source"]
            by_source[src] = by_source.get(src, 0) + 1

    reports = cluster_signals(state_root=resolved_state, window_minutes=window_minutes)
    return {
        "scanned": len(harvested),
        "added": added,
        "skipped_duplicates": skipped,
        "by_source": by_source,
        "reports_total": len(reports),
        "open_reports": sum(1 for r in reports if r.get("status") in ("open", "acked", "regressed")),
    }


def load_reports(*, state_root: Path | str | None = None) -> list[dict[str, Any]]:
    sdir = signals_dir(state_root)
    data = _read_json(sdir / "reports.json", [])
    return data if isinstance(data, list) else []


def _act_rate_stats(reports: list[dict[str, Any]]) -> dict[tuple[str, str], tuple[int, int]]:
    stats: dict[tuple[str, str], list[int]] = {}
    for rep in reports:
        key = (str(rep.get("area") or "general"), str(rep.get("kind") or "friction"))
        st = rep.get("status")
        if st not in ("resolved", "acked", "dismissed"):
            continue
        bucket = stats.setdefault(key, [0, 0])
        if st in ("resolved", "acked"):
            bucket[0] += 1
        else:
            bucket[1] += 1
    return {k: (v[0], v[1]) for k, v in stats.items()}


def _compute_attention_score(
    report: dict[str, Any],
    outcome_stats: dict[tuple[str, str], tuple[int, int]],
    *,
    now: datetime | None = None,
) -> float:
    severity = float(_clamp_severity(report.get("severity")))
    evidence_count = max(1, int(report.get("evidence_count") or 1))
    feasibility = _clamp_feasibility(report.get("feasibility"))
    ref_now = now or _utc_now()
    last_dt = _parse_iso(str(report.get("last_seen") or report.get("first_seen") or ""))
    if last_dt is None:
        age_hours = 0.0
    else:
        age_hours = max(0.0, (ref_now - last_dt).total_seconds() / 3600.0)
    recency_decay = max(0.2, min(1.0, math.exp(-age_hours / 168.0)))

    key = (str(report.get("area") or "general"), str(report.get("kind") or "friction"))
    acted, dismissed = outcome_stats.get(key, (0, 0))
    act_rate = (acted + 1.0) / (acted + dismissed + 2.0)
    act_rate_boost = 0.5 + act_rate
    score = severity * math.log1p(evidence_count) * feasibility * recency_decay * act_rate_boost
    return round(score, 4)


def _matches_cluster(raw: dict[str, Any], cluster: dict[str, Any], window_minutes: int) -> bool:
    if window_minutes > 0:
        raw_dt = _parse_iso(raw.get("ts"))
        cluster_dt = _parse_iso(cluster.get("last_seen"))
        if raw_dt is not None and cluster_dt is not None:
            diff_min = abs((raw_dt - cluster_dt).total_seconds()) / 60.0
            if diff_min > window_minutes:
                return False

    sig = str(raw.get("signature") or "").strip()
    if sig and sig in cluster["_signatures"]:
        return True
    tool = str(raw.get("tool_name") or "").strip()
    if tool and tool in cluster["_tools"]:
        return True
    if _normalize_area(str(raw.get("area") or "general")) == cluster["area"]:
        raw_text = f"{raw.get('title', '')} {raw.get('brief', '')}"
        cluster_text = f"{cluster['title']} {cluster['brief']}"
        if token_jaccard(raw_text, cluster_text) >= 0.35:
            return True
    return False


def cluster_signals(
    *,
    state_root: Path | str | None = None,
    window_minutes: int = 15,
) -> list[dict[str, Any]]:
    """Cluster raw signals into deduplicated SignalReport dicts and persist ``reports.json``."""
    sdir = signals_dir(state_root)
    _ensure_layout(sdir)
    reports_path = sdir / "reports.json"
    raw_path = sdir / "raw_signals.jsonl"

    with _locked(reports_path):
        raw_items = _read_jsonl(raw_path)
        existing_reports = load_reports(state_root=state_root)

        # Preserve terminal / historical outcome reports (resolved, dismissed) and acked state.
        frozen_reports: list[dict[str, Any]] = []
        claimed_raw_ids: set[str] = set()
        acked_seeds: dict[str, dict[str, Any]] = {}
        regressed_seeds: dict[str, dict[str, Any]] = {}

        for rep in existing_reports:
            st = rep.get("status")
            if st in ("resolved", "dismissed"):
                frozen_reports.append(rep)
                for rid in rep.get("raw_ids") or []:
                    claimed_raw_ids.add(rid)
            elif st == "acked":
                for rid in rep.get("raw_ids") or []:
                    acked_seeds[rid] = rep
            elif st == "regressed":
                for rid in rep.get("raw_ids") or []:
                    regressed_seeds[rid] = rep

        unclaimed = [r for r in raw_items if r.get("id") not in claimed_raw_ids]
        unclaimed.sort(key=lambda r: str(r.get("ts") or ""))

        clusters: list[dict[str, Any]] = []
        for raw in unclaimed:
            raw_id = str(raw.get("id") or "").strip()
            title = _sanitize_text(raw.get("title") or "", max_len=MAX_TITLE, single_line=True)
            if not raw_id or not title:
                continue
            area = _normalize_area(str(raw.get("area") or "general"))
            kind = _normalize_kind(str(raw.get("kind") or "friction"))
            brief = _sanitize_text(raw.get("brief") or title, max_len=MAX_BRIEF, single_line=False)
            source = _sanitize_text(raw.get("source") or "unknown", max_len=80, single_line=True)
            ts = str(raw.get("ts") or _iso_utc())
            try:
                count = max(1, int(raw.get("count") or 1))
            except (TypeError, ValueError):
                count = 1
            sig = str(raw.get("signature") or "").strip()
            tool = str(raw.get("tool_name") or "").strip()

            matched_cluster = None
            for cluster in clusters:
                if _matches_cluster(raw, cluster, window_minutes):
                    matched_cluster = cluster
                    break
            if matched_cluster is None:
                seed = f"{area}|{sig or tool or title}|{raw_id}"
                clusters.append({
                    "id": _report_id(seed),
                    "title": title,
                    "brief": brief,
                    "area": area,
                    "kind": kind,
                    "severity": _clamp_severity(raw.get("severity")),
                    "feasibility": _clamp_feasibility(raw.get("feasibility")),
                    "evidence_count": count,
                    "sources": [source],
                    "status": "regressed" if kind == "regression" else "open",
                    "dismissal_note": "",
                    "attention_score": 0.0,
                    "first_seen": ts,
                    "last_seen": ts,
                    "updated_at": _iso_utc(),
                    "signature": sig,
                    "tool_name": tool,
                    "raw_ids": [raw_id],
                    "_signatures": {sig} if sig else set(),
                    "_tools": {tool} if tool else set(),
                })
            else:
                c = matched_cluster
                c["severity"] = max(c["severity"], _clamp_severity(raw.get("severity")))
                c["feasibility"] = max(c["feasibility"], _clamp_feasibility(raw.get("feasibility")))
                c["evidence_count"] += count
                if source not in c["sources"]:
                    c["sources"].append(source)
                if ts > str(c.get("last_seen") or ""):
                    c["last_seen"] = ts
                if ts < str(c.get("first_seen") or ""):
                    c["first_seen"] = ts
                c["raw_ids"].append(raw_id)
                if sig:
                    c["_signatures"].add(sig)
                    if not c["signature"]:
                        c["signature"] = sig
                if tool:
                    c["_tools"].add(tool)
                    if not c["tool_name"]:
                        c["tool_name"] = tool
                if kind == "regression":
                    c["kind"] = "regression"
                    c["status"] = "regressed"

        # Restore preserved acked/regressed status and stable IDs where raw_ids overlap.
        active_reports: list[dict[str, Any]] = []
        for c in clusters:
            c.pop("_signatures", None)
            c.pop("_tools", None)
            for rid in c["raw_ids"]:
                if rid in regressed_seeds:
                    c["id"] = regressed_seeds[rid]["id"]
                    c["status"] = "regressed"
                    break
                if rid in acked_seeds:
                    c["id"] = acked_seeds[rid]["id"]
                    c["status"] = "acked"
                    break
            active_reports.append(c)

        all_reports = frozen_reports + active_reports
        # Deduplicate IDs just in case two clusters reused a seed
        seen_ids: set[str] = set()
        for rep in all_reports:
            if rep["id"] in seen_ids:
                rep["id"] = _report_id(f"{rep['id']}|{','.join(rep.get('raw_ids') or [])}")
            seen_ids.add(rep["id"])

        outcome_stats = _act_rate_stats(all_reports)
        now = _utc_now()
        for rep in all_reports:
            rep["attention_score"] = _compute_attention_score(rep, outcome_stats, now=now)

        _write_json(reports_path, all_reports)
        return all_reports


def rank_inbox(
    top_k: int = 5,
    *,
    area: str | None = None,
    statuses: tuple[str, ...] = ("open", "acked", "regressed"),
    state_root: Path | str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return top_k reports sorted by adaptive attention score."""
    sdir = signals_dir(state_root)
    reports_path = sdir / "reports.json"
    with _locked(reports_path):
        reports = load_reports(state_root=state_root)
        outcome_stats = _act_rate_stats(reports)
        ref_now = now or _utc_now()
        for rep in reports:
            rep["attention_score"] = _compute_attention_score(rep, outcome_stats, now=ref_now)
        if reports:
            _write_json(reports_path, reports)

    norm_area = _normalize_area(area) if area else None
    filtered = [
        r for r in reports
        if r.get("status") in statuses
        and (norm_area is None or r.get("area") == norm_area)
    ]
    filtered.sort(
        key=lambda r: (
            float(r.get("attention_score") or 0.0),
            int(r.get("severity") or 1),
            int(r.get("evidence_count") or 1),
            str(r.get("last_seen") or ""),
        ),
        reverse=True,
    )
    return filtered[:max(0, int(top_k))]


def _mutate_report(
    report_id: str,
    *,
    state_root: Path | str | None = None,
    updater: Any,
) -> dict[str, Any]:
    sdir = signals_dir(state_root)
    reports_path = sdir / "reports.json"
    with _locked(reports_path):
        reports = load_reports(state_root=state_root)
        target = next((r for r in reports if r.get("id") == report_id), None)
        if target is None:
            raise KeyError(f"signal report not found: {report_id}")
        updater(target)
        target["updated_at"] = _iso_utc()
        outcome_stats = _act_rate_stats(reports)
        target["attention_score"] = _compute_attention_score(target, outcome_stats)
        _write_json(reports_path, reports)
        return dict(target)


def ack_report(report_id: str, *, state_root: Path | str | None = None) -> dict[str, Any]:
    """Acknowledge an inbox report."""
    def _upd(rep: dict[str, Any]) -> None:
        rep["status"] = "acked"
        rep["acked_at"] = _iso_utc()
    return _mutate_report(report_id, state_root=state_root, updater=_upd)


def dismiss_report(report_id: str, note: str, *, state_root: Path | str | None = None) -> dict[str, Any]:
    """Dismiss a signal report with a required reason note."""
    clean_note = _sanitize_text(note, max_len=400, single_line=True)
    if not clean_note:
        raise ValueError("dismissal note must be non-empty")

    def _upd(rep: dict[str, Any]) -> None:
        rep["status"] = "dismissed"
        rep["dismissal_note"] = clean_note
        rep["dismissed_at"] = _iso_utc()

    return _mutate_report(report_id, state_root=state_root, updater=_upd)


def resolve_report(
    report_id: str,
    *,
    note: str = "",
    check_argv: list[str] | None = None,
    due_hours: float = 24.0,
    expect_exit: int = 0,
    expect_stdout_contains: str = "",
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve a signal report and optionally attach a post-ship follow-up check."""
    clean_note = _sanitize_text(note, max_len=400, single_line=True)

    def _upd(rep: dict[str, Any]) -> None:
        rep["status"] = "resolved"
        if clean_note:
            rep["resolution_note"] = clean_note
        rep["resolved_at"] = _iso_utc()

    rep = _mutate_report(report_id, state_root=state_root, updater=_upd)
    check = None
    if check_argv is not None:
        check = schedule_check(
            report_id,
            kind="command",
            argv=check_argv,
            due_hours=due_hours,
            expect_exit=expect_exit,
            expect_stdout_contains=expect_stdout_contains,
            state_root=state_root,
        )
    return {"report": rep, "check": check}


def _validate_check_argv(argv: list[str]) -> list[str]:
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x.strip() for x in argv):
        raise ValueError("check argv must be a non-empty list of non-empty strings")
    binary = Path(argv[0]).name.lower()
    # proposed(antigravity, 2026-12-17): block shell wrappers and privileged binaries in follow-up checks
    if binary in DISALLOWED_CHECK_BINARIES:
        raise ValueError(f"disallowed check executable: {binary}")
    joined = " ".join(argv)
    for label, pattern in UNSAFE_CHECK_ARG_PATTERNS:
        if pattern.search(joined):
            raise ValueError(f"unsafe follow-up check argument rejected ({label})")
    return list(argv)


def schedule_check(
    report_id: str = "",
    *,
    kind: str = "command",
    argv: list[str] | None = None,
    metric_path: str | Path | None = None,
    metric_key: str = "",
    min_value: float | None = None,
    max_value: float | None = None,
    due_hours: float = 24.0,
    due_at: str | None = None,
    expect_exit: int = 0,
    expect_stdout_contains: str = "",
    cwd: str | Path | None = None,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Schedule a post-ship follow-up check (``command`` or ``metric_threshold``)."""
    if kind not in CHECK_KINDS:
        raise ValueError(f"invalid check kind {kind!r}; expected one of {', '.join(CHECK_KINDS)}")

    validated_argv: list[str] | None = None
    m_path: str = ""
    if kind == "command":
        validated_argv = _validate_check_argv(argv or [])
    else:
        if not metric_path or not metric_key:
            raise ValueError("metric_threshold check requires metric_path and metric_key")
        if min_value is None and max_value is None:
            raise ValueError("metric_threshold check requires min_value or max_value")
        m_path = str(Path(metric_path).expanduser())

    due_dt = _parse_iso(due_at) if due_at else (_utc_now() + timedelta(hours=float(due_hours)))
    if due_dt is None:
        raise ValueError(f"invalid due_at timestamp: {due_at!r}")

    sdir = signals_dir(state_root)
    _ensure_layout(sdir)
    checks_path = sdir / "checks.json"
    with _locked(checks_path):
        checks = _read_json(checks_path, [])
        if not isinstance(checks, list):
            checks = []
        seed = f"{report_id}|{kind}|{validated_argv or m_path}|{len(checks)}|{_iso_utc()}"
        rec = {
            "id": _check_id(seed),
            "report_id": str(report_id or ""),
            "kind": kind,
            "argv": validated_argv,
            "metric_path": m_path,
            "metric_key": str(metric_key or ""),
            "min_value": min_value,
            "max_value": max_value,
            "due_at": _iso_utc(due_dt),
            "expect_exit": int(expect_exit),
            "expect_stdout_contains": str(expect_stdout_contains or ""),
            "cwd": str(cwd) if cwd else "",
            "status": "pending",
            "created_at": _iso_utc(),
            "last_run_at": "",
            "result": {},
        }
        checks.append(rec)
        _write_json(checks_path, checks)
    return rec


def _extract_metric_value(payload: Any, dotted_key: str) -> float:
    cur = payload
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(f"metric key not found: {dotted_key}")
    if isinstance(cur, bool) or not isinstance(cur, (int, float)):
        raise ValueError(f"metric {dotted_key} is not numeric: {cur!r}")
    return float(cur)


def _eval_check(check: dict[str, Any], *, timeout: int = 30) -> tuple[bool, dict[str, Any]]:
    kind = check.get("kind")
    if kind == "command":
        argv = _validate_check_argv(check.get("argv") or [])
        cwd = check.get("cwd") or None
        try:
            proc = subprocess.run(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return False, {"error": _sanitize_text(str(exc), max_len=400, single_line=True)}
        stdout = _scrub_home(proc.stdout or "")
        stderr = _scrub_home(proc.stderr or "")
        expected_code = int(check.get("expect_exit") or 0)
        needle = str(check.get("expect_stdout_contains") or "")
        ok = proc.returncode == expected_code and (not needle or needle in stdout)
        return ok, {
            "exit_code": proc.returncode,
            "expect_exit": expected_code,
            "matched_stdout": (needle in stdout) if needle else True,
            "stdout_tail": stdout[-400:],
            "stderr_tail": stderr[-300:],
        }

    if kind == "metric_threshold":
        mpath = Path(str(check.get("metric_path") or ""))
        if not mpath.is_file():
            return False, {"error": f"metric file not found: {_scrub_home(str(mpath))}"}
        try:
            data = json.loads(mpath.read_text(encoding="utf-8"))
            val = _extract_metric_value(data, str(check.get("metric_key") or ""))
        except (OSError, ValueError, KeyError) as exc:
            return False, {"error": _sanitize_text(str(exc), max_len=300, single_line=True)}
        min_v = check.get("min_value")
        max_v = check.get("max_value")
        ok = True
        if min_v is not None and val < float(min_v):
            ok = False
        if max_v is not None and val > float(max_v):
            ok = False
        return ok, {"value": val, "min_value": min_v, "max_value": max_v}

    return False, {"error": f"unknown check kind: {kind}"}


def run_due_checks(
    *,
    now: datetime | None = None,
    state_root: Path | str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Run all pending follow-up checks whose ``due_at <= now``.

    Failed checks mark the associated report as ``regressed`` and emit a
    severity-4 regression signal into the inbox.
    """
    ref_now = now or _utc_now()
    sdir = signals_dir(state_root)
    _ensure_layout(sdir)
    checks_path = sdir / "checks.json"

    with _locked(checks_path):
        checks = _read_json(checks_path, [])
        if not isinstance(checks, list):
            checks = []
        due_items: list[dict[str, Any]] = []
        for chk in checks:
            if chk.get("status") != "pending":
                continue
            due_dt = _parse_iso(chk.get("due_at"))
            if due_dt is not None and due_dt <= ref_now:
                due_items.append(chk)

        passed = 0
        failed = 0
        regressed_reports: list[str] = []
        emitted_signals: list[str] = []
        results: list[dict[str, Any]] = []

        for chk in due_items:
            ok, detail = _eval_check(chk, timeout=timeout)
            chk["last_run_at"] = _iso_utc(ref_now)
            chk["status"] = "passed" if ok else "failed"
            chk["result"] = detail
            results.append({"check_id": chk["id"], "report_id": chk.get("report_id"), "ok": ok, "detail": detail})
            if ok:
                passed += 1
                continue

            failed += 1
            rep_id = str(chk.get("report_id") or "")
            rep_area = "regression"
            rep_title = chk["id"]
            if rep_id:
                try:
                    updated = _mutate_report(
                        rep_id,
                        state_root=state_root,
                        updater=lambda r: r.__setitem__("status", "regressed"),
                    )
                    rep_area = str(updated.get("area") or "regression")
                    rep_title = str(updated.get("title") or rep_id)
                    regressed_reports.append(rep_id)
                except KeyError:
                    pass

            reg_res = ingest_signal(
                kind="regression",
                area=rep_area,
                title=f"Follow-up check failed ({chk['id']}): {rep_title}"[:MAX_TITLE],
                brief=f"Post-ship check {chk['id']} failed: {json.dumps(detail, ensure_ascii=False)}",
                severity=4,
                feasibility=0.9,
                source="follow-up-check",
                signature=f"regression:{chk['id']}",
                evidence=json.dumps(detail, ensure_ascii=False),
                source_key=f"regression_check:{chk['id']}",
                state_root=state_root,
            )
            emitted_signals.append(reg_res["raw"]["id"])

        _write_json(checks_path, checks)

    return {
        "checked": len(due_items),
        "passed": passed,
        "failed": failed,
        "regressed_reports": regressed_reports,
        "emitted_signals": emitted_signals,
        "results": results,
    }


def _scout_paths(name: str, state_root: Path | str | None = None) -> tuple[Path, Path]:
    if not SCOUT_NAME_RE.match(name or ""):
        raise ValueError(f"invalid scout name: {name!r}")
    sdir = signals_dir(state_root) / "scouts"
    return sdir / f"{name}.json", sdir / f"{name}.memory.md"


def scout_register(
    name: str,
    *,
    description: str = "",
    sources: list[str] | None = None,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Register or update a persistent-memory scout."""
    meta_path, mem_path = _scout_paths(name, state_root)
    meta_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _locked(meta_path):
        existing = _read_json(meta_path, None)
        if isinstance(existing, dict):
            if description:
                existing["description"] = _sanitize_text(description, max_len=240, single_line=True)
            if sources is not None:
                existing["sources"] = list(sources)
            meta = existing
        else:
            meta = {
                "name": name,
                "description": _sanitize_text(description, max_len=240, single_line=True),
                "sources": list(sources or []),
                "registered_at": _iso_utc(),
                "last_run_at": "",
                "run_count": 0,
                "emitted_signatures": [],
            }
        _write_json(meta_path, meta)
        if not mem_path.is_file():
            mem_path.write_text(f"# Scout memory: {name}\n\n", encoding="utf-8")
    return meta


def scout_memory_append(
    name: str,
    entry: str,
    *,
    max_bytes: int = SCOUT_MEMORY_MAX_BYTES,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Append a home-scrubbed timestamped entry to a scout's memory file, enforcing ``<= max_bytes``."""
    meta_path, mem_path = _scout_paths(name, state_root)
    if not meta_path.is_file():
        scout_register(name, state_root=state_root)
    clean_entry = _sanitize_text(entry, max_len=1000, single_line=True)
    if not clean_entry:
        raise ValueError("scout memory entry must be non-empty")

    with _locked(mem_path):
        existing = mem_path.read_text(encoding="utf-8", errors="replace") if mem_path.is_file() else f"# Scout memory: {name}\n\n"
        lines = existing.splitlines()
        header: list[str] = []
        body: list[str] = []
        for idx, line in enumerate(lines):
            if idx == 0 and line.startswith("# "):
                header.append(line)
            elif idx == 1 and header and not line.strip():
                header.append("")
            elif line.strip():
                body.append(line)
        if not header:
            header = [f"# Scout memory: {name}", ""]
        line_text = f"- [{_iso_utc()}] {clean_entry}"
        body.append(line_text)

        def _render(h: list[str], b: list[str]) -> bytes:
            return ("\n".join(h + b).rstrip() + "\n").encode("utf-8")

        while len(_render(header, body)) > max_bytes and len(body) > 1:
            body.pop(0)

        rendered = _render(header, body)
        if len(rendered) > max_bytes:
            # Single entry exceeds cap; trim the entry text safely on UTF-8 boundary.
            overhead = len(_render(header, [""]))
            allowed = max(32, max_bytes - overhead - 4)
            trimmed = body[-1].encode("utf-8")[:allowed].decode("utf-8", errors="ignore") + "..."
            body[-1] = trimmed
            rendered = _render(header, body)

        mem_path.write_bytes(rendered)
        return {"name": name, "path": str(mem_path), "bytes": len(rendered), "lines": len(body)}


def run_meta_scout(
    name: str = "agent-feedback-scout",
    *,
    state_root: Path | str | None = None,
) -> dict[str, Any]:
    """Run the persistent-memory meta-scout (built-in ``agent-feedback-scout``)."""
    resolved_state = _resolve_state_root(state_root)
    scout_register(
        name,
        description="Inspects evolve/log.md, feedback.jsonl, and forged-tools/runs.jsonl for recurring patterns.",
        sources=["evolve/log.md", "feedback/feedback.jsonl", "forged-tools/runs.jsonl"],
        state_root=resolved_state,
    )
    meta_path, mem_path = _scout_paths(name, resolved_state)
    meta = _read_json(meta_path, {})
    seen_sigs = set(meta.get("emitted_signatures") or [])

    observations: list[dict[str, Any]] = []

    # 1. Inspect evolve/log.md rejection rate
    evolve_log = resolved_state / "evolve" / "log.md"
    if evolve_log.is_file():
        lines = evolve_log.read_text(encoding="utf-8", errors="replace").splitlines()
        outcomes = [m.group(1) for ln in lines if (m := re.match(r"^\s*-\s+\S+\s+(SHIPPED|REJECTED|FAILED):", ln))]
        if outcomes:
            rej = sum(1 for o in outcomes if o in ("REJECTED", "FAILED"))
            shipped = sum(1 for o in outcomes if o == "SHIPPED")
            if rej >= 2 and rej > shipped:
                sig = f"meta:evolve_reject_rate:{rej}:{shipped}"
                observations.append({
                    "kind": "meta_signal",
                    "area": "evolve",
                    "title": f"High evolve rejection/failure ratio ({rej} rejected/failed vs {shipped} shipped)",
                    "brief": f"agent-feedback-scout observed {rej} rejected/failed vs {shipped} shipped evolve runs.",
                    "severity": 3 if rej < 5 else 4,
                    "feasibility": 0.85,
                    "signature": sig,
                    "source": f"scout:{name}",
                })

    # 2. Inspect feedback.jsonl for hot areas
    fb_candidates = [resolved_state / "feedback" / "feedback.jsonl", resolved_state / "feedback.jsonl"]
    fb_path = next((p for p in fb_candidates if p.is_file()), None)
    if fb_path is not None:
        by_area: dict[str, int] = {}
        for rec in _read_jsonl(fb_path):
            if rec.get("status") in ("resolved", "retired"):
                continue
            area = str(rec.get("area") or "general")
            by_area[area] = by_area.get(area, 0) + max(1, int(rec.get("count") or 1))
        for area, total_hits in sorted(by_area.items(), key=lambda kv: kv[1], reverse=True):
            if total_hits >= 3:
                sig = f"meta:feedback_hotspot:{area}:{total_hits}"
                observations.append({
                    "kind": "meta_signal",
                    "area": area,
                    "title": f"Recurring unresolved feedback hotspot in '{area}' ({total_hits} hits)",
                    "brief": f"Feedback hits in area={area} reached {total_hits}; consider a static gate or forged verifier.",
                    "severity": 3,
                    "feasibility": 0.8,
                    "signature": sig,
                    "source": f"scout:{name}",
                })

    # 3. Inspect forged-tools/runs.jsonl for failing tools
    runs_path = resolved_state / "forged-tools" / "runs.jsonl"
    if runs_path.is_file():
        tool_stats: dict[str, list[int]] = {}
        for rec in _read_jsonl(runs_path):
            tname = str(rec.get("name") or "")
            if not tname:
                continue
            bucket = tool_stats.setdefault(tname, [0, 0])
            ok = rec.get("ok") is True or (rec.get("ok") is None and int(rec.get("exit_code") or 0) == 0)
            bucket[0 if ok else 1] += 1
        for tname, (ok_n, fail_n) in sorted(tool_stats.items()):
            if fail_n >= 2:
                sig = f"meta:tool_flaky:{tname}:{fail_n}:{ok_n}"
                observations.append({
                    "kind": "meta_signal",
                    "area": "forge",
                    "title": f"Forged tool '{tname}' has {fail_n} failing runs (vs {ok_n} passes)",
                    "brief": f"Tool {tname} failed {fail_n} times out of {ok_n + fail_n} runs; inspect or improve via fleet forge.",
                    "severity": 3,
                    "feasibility": 0.9,
                    "signature": sig,
                    "tool_name": tname,
                    "source": f"scout:{name}",
                })

    new_signals: list[str] = []
    skipped_dups = 0
    for obs in observations:
        sig = obs["signature"]
        if sig in seen_sigs:
            skipped_dups += 1
            continue
        res = ingest_signal(
            kind=obs["kind"],
            area=obs["area"],
            title=obs["title"],
            brief=obs["brief"],
            severity=obs["severity"],
            feasibility=obs["feasibility"],
            source=obs["source"],
            signature=sig,
            tool_name=obs.get("tool_name", ""),
            source_key=sig,
            auto_cluster=False,
            state_root=resolved_state,
        )
        if not res.get("duplicate"):
            new_signals.append(res["raw"]["id"])
        seen_sigs.add(sig)

    if new_signals:
        cluster_signals(state_root=resolved_state)

    summary_note = (
        f"observations={len(observations)} new_signals={len(new_signals)} skipped={skipped_dups}; "
        + ("; ".join(o["title"] for o in observations[:3]) if observations else "no anomalies detected")
    )
    mem_res = scout_memory_append(name, summary_note, state_root=resolved_state)

    with _locked(meta_path):
        meta = _read_json(meta_path, {})
        meta["last_run_at"] = _iso_utc()
        meta["run_count"] = int(meta.get("run_count") or 0) + 1
        meta["emitted_signatures"] = sorted(seen_sigs)
        _write_json(meta_path, meta)

    return {
        "scout": name,
        "memory_bytes": mem_res["bytes"],
        "memory_path": mem_res["path"],
        "observations": len(observations),
        "new_signals": new_signals,
        "skipped_duplicates": skipped_dups,
        "summary": summary_note,
    }


def retro_loop(
    *,
    days: int = 7,
    state_root: Path | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Automated Retro loop: analyze recent resolved/dismissed signals and feedback repeats,
    emitting concrete environment, standards, and deterministic check upgrades.
    """
    resolved_state = _resolve_state_root(state_root)
    ref_now = now or _utc_now()
    cutoff = ref_now - timedelta(days=max(1, int(days)))

    reports = load_reports(state_root=resolved_state)
    recent_reports: list[dict[str, Any]] = []
    for rep in reports:
        if rep.get("status") not in ("resolved", "dismissed", "regressed"):
            continue
        ts = _parse_iso(str(rep.get("updated_at") or rep.get("last_seen") or rep.get("first_seen") or ""))
        if ts is None or ts >= cutoff:
            recent_reports.append(rep)

    fb_candidates = [resolved_state / "feedback" / "feedback.jsonl", resolved_state / "feedback.jsonl"]
    fb_path = next((p for p in fb_candidates if p.is_file()), None)
    fb_repeats: list[dict[str, Any]] = []
    if fb_path is not None:
        for rec in _read_jsonl(fb_path):
            ts = _parse_iso(str(rec.get("last_seen") or rec.get("ts") or ""))
            if ts is not None and ts < cutoff:
                continue
            if int(rec.get("count") or 1) >= 2 or rec.get("status") in ("open", "routed"):
                fb_repeats.append(rec)

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for rep in recent_reports:
        key = (str(rep.get("area") or "general"), str(rep.get("kind") or "friction"))
        bucket = grouped.setdefault(key, {"area": key[0], "kind": key[1], "hits": 0, "dismissed": 0, "regressed": 0, "resolved": 0, "examples": []})
        bucket["hits"] += max(1, int(rep.get("evidence_count") or 1))
        st = rep.get("status")
        if st in ("dismissed", "regressed", "resolved"):
            bucket[st] += 1
        if len(bucket["examples"]) < 3:
            bucket["examples"].append(str(rep.get("title") or "")[:120])

    for rec in fb_repeats:
        key = (_normalize_area(str(rec.get("area") or "general")), _normalize_kind(str(rec.get("kind") or "friction")))
        bucket = grouped.setdefault(key, {"area": key[0], "kind": key[1], "hits": 0, "dismissed": 0, "regressed": 0, "resolved": 0, "examples": []})
        bucket["hits"] += max(1, int(rec.get("count") or 1))
        if len(bucket["examples"]) < 3:
            bucket["examples"].append(str(rec.get("summary") or "")[:120])

    themes = sorted(grouped.values(), key=lambda b: (b["regressed"], b["hits"], b["area"]), reverse=True)
    upgrades: list[dict[str, Any]] = []
    for theme in themes[:8]:
        area, kind = theme["area"], theme["kind"]
        examples_text = " ".join(theme["examples"])
        is_noop = (
            (theme["dismissed"] > theme["resolved"] and theme["dismissed"] >= 2)
            or kind in ("noop", "bloat")
            or bool(NOOP_SIGNAL_RE.search(examples_text))
        )
        is_mechanical = bool(MECHANICAL_CORRECTION_RE.search(examples_text))

        # Priority: 1. deterministic checks > 2. CODING_STANDARDS.md judgement calls > 3. delete no-ops
        if kind in ("tool_failure", "regression", "evolve_failure") or theme["regressed"] > 0:
            upgrades.append({
                "layer": "checks",
                "tier": "deterministic_check",
                "priority": RETRO_LAYER_PRIORITY["checks"],
                "hits": theme["hits"],
                "area": area,
                "title": f"Promote '{area}/{kind}' into frozen regression + follow-up check",
                "action": f"Add a planted-failure test and attach a 24h follow-up check when resolving {area} items.",
                "evidence": theme["examples"],
            })
        elif is_noop:
            upgrades.append({
                "layer": "environment",
                "tier": "delete_noops",
                "priority": RETRO_LAYER_PRIORITY["environment"],
                "hits": theme["hits"],
                "area": area,
                "title": f"Delete no-op / noisy '{area}/{kind}' signal or prose",
                "action": f"Remove stale/no-op rule or tighten harvester filter for {area}/{kind}.",
                "evidence": theme["examples"],
            })
        elif kind in ("correction", "missed_skill") and is_mechanical:
            upgrades.append({
                "layer": "checks",
                "tier": "deterministic_check",
                "priority": RETRO_LAYER_PRIORITY["checks"],
                "hits": theme["hits"],
                "area": area,
                "title": f"Convert mechanical '{area}/{kind}' rule into a deterministic check",
                "action": f"Enforce {area} check in lint/typecheck/hook/verifier instead of prose ({theme['hits']} hits).",
                "evidence": theme["examples"],
            })
        elif kind in ("correction", "missed_skill"):
            upgrades.append({
                "layer": "standards",
                "tier": "coding_standards",
                "priority": RETRO_LAYER_PRIORITY["standards"],
                "hits": theme["hits"],
                "area": area,
                "title": f"Codify '{area}' judgement standard in CODING_STANDARDS.md",
                "action": f"Promote recurring {area} judgement call ({theme['hits']} hits) into CODING_STANDARDS.md.",
                "evidence": theme["examples"],
            })
        else:
            upgrades.append({
                "layer": "checks",
                "tier": "deterministic_check",
                "priority": RETRO_LAYER_PRIORITY["checks"],
                "hits": theme["hits"],
                "area": area,
                "title": f"Automate verification for '{area}/{kind}'",
                "action": f"Forge a read-only verifier or preflight check covering {area} ({theme['hits']} hits).",
                "evidence": theme["examples"],
            })

    upgrades.sort(key=lambda u: (u["priority"], -u["hits"], u["area"]))

    return {
        "days": int(days),
        "analyzed": {
            "reports": len(recent_reports),
            "feedback_repeats": len(fb_repeats),
        },
        "recurring_themes": themes[:10],
        "upgrades": upgrades,
        "summary": (
            f"Retro ({days}d): {len(recent_reports)} reports, {len(fb_repeats)} feedback repeats -> "
            f"{len(upgrades)} upgrade proposals."
        ),
    }
