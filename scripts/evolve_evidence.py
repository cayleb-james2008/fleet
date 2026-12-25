"""What a run learns from: public signals, lessons, the archive of earlier tries and what sessions lost."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import sys

from evolve_gate import CONFIG, PLUGIN, run
from harness_runtime.core import state_dir, vault_root


def _read_talk_transcript(path: Path) -> str:
    """Read a talk transcript in full (cleaning VTT tags/duplicates without raw [:1800] truncation)."""
    if not path.is_file():
        return ''
    raw = path.read_text(encoding='utf-8', errors='replace')
    if path.suffix.lower() != '.vtt':
        return raw
    out, cur_ts, seen = [], None, set()
    for line in raw.splitlines():
        m = re.match(r'^(\d{2}:\d{2}:\d{2})\.\d+ -->', line)
        if m:
            cur_ts = m.group(1)
            continue
        if line.startswith(('WEBVTT', 'Kind:', 'Language:')) or not line.strip():
            continue
        clean = re.sub(r'<[^>]+>', '', line).replace('&nbsp;', ' ').strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(f'[{cur_ts}] {clean}' if cur_ts else clean)
            cur_ts = None
    return '\n'.join(out)


def collect(state):
    """Public signals only. Lessons are handled separately and never reach the web scout."""
    signals = {'releases': [], 'trending': [], 'swarm_upstream': {}, 'talks': []}
    done = run([sys.executable, str(PLUGIN / 'harness.py'), 'research', 'check'], check=False, timeout=300)
    report = state_dir() / 'research' / 'research-report.json'
    if report.is_file():
        for item in json.loads(report.read_text(encoding='utf-8')).get('pending_changes', [])[-20:]:
            release = item.get('release', {})
            signals['releases'].append({'source_id': item.get('source_id'), 'sha256': release.get('sha256'),
                                        'title': str(release.get('title'))[:200], 'url': release.get('url')})
    elif done.returncode:
        signals['releases_error'] = done.stderr[-200:]
    if shutil.which('harness-radar'):
        done = run(['harness-radar', '--refresh', '--json'], check=False, timeout=300)
        try:
            for domain in json.loads(done.stdout[done.stdout.index('{'):])['domains'].values():
                signals['trending'] += [{'repo': r['full_name'], 'stars': r['stars'],
                                         'about': str(r.get('description'))[:160]} for r in domain['repos'][:4]]
        except (ValueError, KeyError, TypeError):
            signals['trending_error'] = 'harness-radar gave no readable result'
    upstream = run([sys.executable, str(PLUGIN / 'scripts' / 'swarm_upstream.py'), 'check', '--json'], check=False, timeout=30)
    try:
        signals['swarm_upstream'] = json.loads(upstream.stdout)
    except (ValueError, TypeError):
        signals['swarm_upstream'] = {'status': 'unavailable'}
    talks = state_dir() / 'intake' / 'videos.jsonl'
    if talks.is_file():
        cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime('%Y-%m-%d')
        for line in talks.read_text(encoding='utf-8', errors='replace').splitlines()[-80:]:
            try:
                video = json.loads(line)
            except ValueError:
                continue
            if not isinstance(video, dict) or video.get('area') != 'harness' or str(video.get('seen', '')) < cutoff:
                continue
            transcript = Path(str(video.get('transcript') or ''))
            excerpt = _read_talk_transcript(transcript) if video.get('transcript') and transcript.is_file() else ''
            signals['talks'].append({'channel': str(video.get('channel'))[:80], 'title': str(video.get('title'))[:200],
                                     'url': str(video.get('url'))[:80], 'published': str(video.get('published'))[:10],
                                     'description': str(video.get('description', ''))[:400],
                                     'transcript_path': str(transcript) if video.get('transcript') else '',
                                     'transcript_excerpt': excerpt})
        signals['talks'] = signals['talks'][-8:]
    return signals


def lessons():
    base = state_dir()
    folder = base / 'lessons'
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in folder.glob('*.md') if p.is_file() and not p.is_symlink())[:20]
    notes = [p.read_text(encoding='utf-8', errors='replace')[:1500] for p in files]
    vault = vault_root()
    for extra, limit in (('top-lessons.md', 3000), ('proposals.md', 3000), (vault / 'inbox.md', 4000), (vault / 'lessons.md', 3000)):
        path = extra if isinstance(extra, Path) else base / extra
        if isinstance(extra, Path) and not (vault / 'Home.md').is_file():
            continue
        if path.is_file() and (isinstance(extra, Path) or not path.is_symlink()):
            text = path.read_text(encoding='utf-8', errors='replace').strip()
            if text:
                notes.append(f'## {path.name}\n{text[:limit]}')
    return files, notes


def pick_areas(history, count=None):
    limit = CONFIG.get('areas_per_run', 2) if count is None else count
    return sorted(CONFIG['areas'], key=lambda area: (history.get(area, ''), CONFIG['areas'].index(area)))[:limit]


def archive_path(home=None):
    return (home or (state_dir() / 'evolve')) / 'archive.jsonl'


def load_archive(home=None, limit=None):
    path = archive_path(home)
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            entries.append(obj)
    return entries[-limit:] if limit else entries


def record_archive(home, entry):
    path = archive_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
    return path


def rejected_diff_hashes(home=None):
    return {
        str(item['diff_sha256'])
        for item in load_archive(home)
        if item.get('outcome') == 'REJECTED' and item.get('diff_sha256')
    }


def recent_archive_summary(home=None, limit=8):
    rows = load_archive(home, limit=limit)
    if not rows:
        return 'No prior variants recorded.'
    lines = []
    for r in rows:
        reason = f" ({r['reject_reason'][:120]})" if r.get('reject_reason') else ''
        areas = ','.join(r.get('areas') or []) or 'general'
        lines.append(f"- {r.get('variant_id', '?')} [{r.get('outcome', '?')}] areas={areas} delta={r.get('bytes_delta', 0)}B: {str(r.get('summary', ''))[:140]}{reason}")
    return '\n'.join(lines)


def _session_losses_summary():
    """What real sessions lost in the last 48 hours, from the meter; no model call."""
    try:
        from harness_runtime.efficiency import report
        text = report.text(report.measure(48))
        # session titles stay on this machine: the editor writes into a public repository
        return '\n'.join(line for line in text.splitlines() if not line.startswith('  Most in:'))[:1500]
    except Exception:
        return 'Session losses unavailable.'


def acknowledge(signals):
    for item in signals.get('releases', []):
        if item.get('source_id') and item.get('sha256'):
            run([sys.executable, str(PLUGIN / 'harness.py'), 'research', 'acknowledge',
                 '--source-id', item['source_id'], '--sha256', item['sha256']], check=False)
