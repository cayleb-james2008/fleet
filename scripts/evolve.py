#!/usr/bin/env python3
"""Improve the harness on its own, inside fixed limits.

One run: collect public signals and agents' lessons, let a web scout report findings, let an
offline editor change a candidate copy in its own worktree, then keep the change only if a code
gate, the tests, the golden tasks (for kernel and agent edits) and a cold reviewer all pass.
Anything else is discarded. The workers run headless in OpenCode on the active session model (unless
overridden per session). Workers start with no tools beyond their role's and a plain copy of the folder with no
git, so OpenCode's host tools cannot reach anything. Cold review approves (multi-family when multiple reviewer
models are configured). A busy Fleet checkout
does not stop a run: a passing change is saved, and the next run with a clean checkout judges it
again, in full, on the newest main before it lands.

This file, the prompts, the evals, the tests and the installer are outside what a run may edit.
"""
import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import difflib
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PLUGIN = Path(__file__).resolve().parent.parent
REPO = PLUGIN
REL = ''
sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import state_dir, vault_root  # noqa: E402

CONFIG = json.loads((PLUGIN / 'evolve' / 'config.json').read_text(encoding='utf-8'))
EDITABLE = re.compile(
    r'^(CORE\.md|agents/[a-z0-9-]+\.md|skills/[a-z0-9-]+/(SKILL\.md|references/[A-Za-z0-9_./-]+\.md))$')
DENIED = (
    (r'(curl|wget)[^\n]*\|\s*(ba|z)?sh\b', 'pipes a download into a shell'),
    (r'\b(pip3?|npm|pnpm|yarn|cargo|brew|gem)\s+(install|add|i)\b', 'installs a package'),
    (r'\bnpx\s+(-y|--yes)\b|\bpacman\s+-S', 'installs a package'),
    (r'\bsudo\b|\brm\s+-[a-z]*r[a-z]*f', 'runs a privileged or destructive command'),
    (r'--dangerously|bypassPermissions|--no-verify|guard\.py', 'touches a safety control'),
    (r'(?i)ignore (all |any )?(previous|prior|above) (instructions|rules)', 'reads like an injected instruction'),
    (r'/(?:home|Users)/[A-Za-z0-9_]', 'contains a machine path'),
)
URL = re.compile(r'https?://[^\s)\]>"\'`]+')
LICENSES = {'mit', 'apache-2.0', 'bsd-2-clause', 'bsd-3-clause', 'isc', 'cc0-1.0', 'cc-by-4.0'}
APPS = 'claude,codex,antigravity,opencode'


def load_extra_denied():
    """Load optional local denylist patterns from ~/.config/unified-harness/denylist.txt."""
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    path = config / 'unified-harness' / 'denylist.txt'
    if not path.is_file():
        return ()
    extra = []
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '||' in line:
                pattern, reason = (part.strip() for part in line.split('||', 1))
            else:
                pattern, reason = line, 'matches local private denylist'
            if pattern:
                extra.append((pattern, reason))
    except OSError:
        return ()
    return tuple(extra)


FINDINGS_SCHEMA = {'type': 'object', 'required': ['findings'], 'properties': {'findings': {
    'type': 'array', 'maxItems': 8, 'items': {'type': 'object', 'required': ['area', 'claim', 'url', 'suggestion'], 'properties': {
        'area': {'type': 'string', 'maxLength': 60}, 'claim': {'type': 'string', 'maxLength': 600},
        'url': {'type': 'string', 'maxLength': 300}, 'suggestion': {'type': 'string', 'maxLength': 900},
        'commit': {'type': 'string', 'maxLength': 40}, 'license': {'type': 'string', 'maxLength': 40}}}}}}
VERDICT_SCHEMA = {'type': 'object', 'required': ['verdict', 'reasons'], 'properties': {
    'verdict': {'enum': ['approve', 'reject']},
    'reasons': {'type': 'array', 'maxItems': 10, 'items': {'type': 'string', 'maxLength': 400}},
    'merge_danger': {'type': 'object', 'properties': {
        'door_type': {'enum': ['1-way', '2-way']},
        'blast_radius': {'enum': ['small', 'medium', 'large']},
    }},
    'axes': {'type': 'object', 'properties': {
        'spec': {'enum': ['pass', 'fail', 'skip']},
        'standards': {'enum': ['pass', 'fail', 'skip']},
        'security': {'enum': ['pass', 'fail', 'skip']},
    }},
}}
_HIGH_STAKES_SECURITY_RE = re.compile(
    r'\b(?:agent-security|auth|secret|token|credential|password|permissions|sandbox|denylist|guard\.py|install\.py|mcp_server\.py|registry|shell\s*=\s*True)\b',
    re.I,
)


class Rejected(Exception):
    """The candidate did not earn its way in. Not a fault in the loop."""


def run(command, cwd=None, timeout=600, stdin=None, check=True, env=None):
    done = subprocess.run(command, cwd=cwd, timeout=timeout, capture_output=True, text=True,
                          input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                          env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', **(env or {})})
    if check and done.returncode != 0:
        raise RuntimeError(f'{" ".join(map(str, command[:4]))}: exit {done.returncode}: {(done.stdout + done.stderr)[-600:]}')
    return done


def git(repo, *args, **kw):
    return run(['git', '-C', str(repo), *args], **kw).stdout


def plugin_root(repo):
    return Path(repo) / REL if REL else Path(repo)


# ---------------------------------------------------------------- gate

def editable_bytes(repo):
    root = plugin_root(repo)
    return sum(p.stat().st_size for p in root.rglob('*.md')
               if p.is_file() and EDITABLE.match(p.relative_to(repo).as_posix()))


def changes(repo):
    """Every path that differs from HEAD, ignored files included."""
    out = git(repo, 'status', '--porcelain', '-z', '--no-renames', '--untracked-files=all', '--ignored')
    return [(item[:2], item[3:]) for item in out.split('\0') if item]


def at_head(repo, path):
    done = run(['git', '-C', str(repo), 'show', f'HEAD:{path}'], check=False)
    return done.stdout if done.returncode == 0 else ''


def added_lines(old, new):
    return [line[1:] for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm='', n=0)
            if line.startswith('+') and not line.startswith('+++')]


def section(text, title):
    match = re.search(rf'(?ms)^## {re.escape(title)}\n.*?(?=^## |\Z)', text)
    return match.group(0) if match else ''


def frontmatter_name(text):
    match = re.match(r'\A---\n.*?^name:\s*(\S+)', text, re.S | re.M)
    return match.group(1) if match else None


def tidy(work):
    """Drop caches the tests and evals leave in the throwaway checkout; they are never committed."""
    git(work, 'clean', '-qfdX')


def gate(repo, findings, cap):
    """Return the reasons this working tree may not be accepted; empty means it may."""
    repo, problems = Path(repo), []
    changed = changes(repo)
    if not changed:
        return []
    known_urls = {f.get('url', '').rstrip('.,') for f in findings}
    ls_args = ('ls-files', '-z', REL) if REL else ('ls-files', '-z')
    base_files = git(repo, *ls_args).split('\0')
    for path in base_files:
        if EDITABLE.match(path):
            known_urls.update(u.rstrip('.,') for u in URL.findall(at_head(repo, path)))
    denied_rules = (*DENIED, *load_extra_denied())
    for status, path in changed:
        file = repo / path
        if not EDITABLE.match(path) or '..' in path:
            problems.append(f'{path}: outside what the loop may change')
            continue
        old = at_head(repo, path)
        if not file.exists():
            if '/references/' not in path:
                problems.append(f'{path}: may not be deleted')
            continue
        if file.is_symlink() or not file.is_file() or file.stat().st_mode & 0o111:
            problems.append(f'{path}: must stay a plain, non-executable file')
            continue
        try:
            new = file.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            problems.append(f'{path}: not text')
            continue
        if path.endswith('CORE.md') and (not section(old, 'Hard lines') or section(new, 'Hard lines') != section(old, 'Hard lines')):
            problems.append(f'{path}: the Hard lines section is locked')
        if path.endswith('/SKILL.md') and frontmatter_name(new) != frontmatter_name(old):
            problems.append(f'{path}: skill name changed')
        fresh = '\n'.join(added_lines(old, new))
        for pattern, why in denied_rules:
            if re.search(pattern, fresh):
                problems.append(f'{path}: added text {why}')
        for url in {u.rstrip('.,') for u in URL.findall(fresh)}:
            if url not in known_urls:
                problems.append(f'{path}: link without a finding behind it: {url}')
                continue
            for finding in findings:
                if finding.get('url', '').rstrip('.,') == url and 'github.com/' in url:
                    if not re.fullmatch(r'[0-9a-f]{40}', finding.get('commit', '')):
                        problems.append(f'{path}: {url} has no pinned commit')
                    if finding.get('license', '').lower() not in LICENSES:
                        problems.append(f'{path}: {url} has no permissive license')
    size = editable_bytes(repo)
    if size > cap:
        problems.append(f'size {size} bytes is over the {cap} byte cap; remove as much as you add')
    if any(path.startswith('skills/') for _, path in changed):
        skills_dir = plugin_root(repo) / 'skills'
        if skills_dir.is_dir():
            # proposed(antigravity, 2026-12-17): anti-bloat gate rejecting skill collisions, unreferenced refs, or oversized files >20KB
            scripts_dir = str(PLUGIN / 'scripts')
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            import env_audit  # noqa: E402
            vault_cat = vault_root() / 'skills.json'
            audit = env_audit.audit_skills(
                skills_dir,
                catalog_path=vault_cat if vault_cat.is_file() else (repo / '.missing-skills.json'),
                config_path=plugin_root(repo) / 'evolve' / 'config.json',
            )
            for col in audit.get('collisions', []):
                problems.append(f"skill catalog collision: {col.get('detail', col)}")
            for ref in audit.get('unreferenced_references', []):
                problems.append(f"skills/{ref['path']}: unreferenced reference file")
            for brk in audit.get('broken_links', []):
                problems.append(f"skills/{brk['file']}: broken link {brk['target']}")
            for slop in audit.get('slop_findings', []):
                if slop.get('category') == 'oversized_file':
                    problems.append(f"skills/{slop['file']}: oversized file ({slop['sample']})")
            for sk in audit.get('skills', []):
                if sk.get('over_body_limit'):
                    problems.append(f"skills/{sk['name']}/SKILL.md: body over {env_audit.SKILL_BODY_LIMIT}B")
    return problems


# ---------------------------------------------------------------- model calls

class OutOfAllowance(RuntimeError):
    """The model's plan is used up for now; the next model in the role's list takes the call."""


ALLOWANCE = re.compile(r'allowance|quota|rate.?limit|usage limit|insufficient|out of credits|model unavailable|\b429\b', re.I)
# proposed(mahoraga, 2026-12-12): how OpenCode reports a tool call that the worker's permissions stopped
REFUSAL = re.compile(r'permission|denied|rejected', re.I)
# proposed(mahoraga, 2026-12-12): workers start with nothing and each role gets only the tools it needs (in OpenCode the
# last matching rule wins, so the catch-all comes first); the shell, outside folders and subagents stay off for all
ROLE_TOOLS = {'scout': ('read', 'glob', 'grep', 'list', 'webfetch', 'websearch'),
              'editor': ('read', 'glob', 'grep', 'list', 'edit', 'write', 'patch'),
              'reviewer': ('read', 'glob', 'grep', 'list')}
# proposed(mahoraga, 2026-12-12): OpenCode's host tools (Code Mode, scheduled jobs, machines, sessions, worktrees, image and
# video generation) are switched off; one worktree tool cannot be, so workers only ever see a plain copy with no git
HOST_TOOLS_OFF = {name: False for name in ('execute', 'automation_*', 'machine_*', 'opencode_*', 'generate_*', 'browser_*',
                                           'cd', 'classify', 'cancel', 'question', 'skill', 'subagent', 'task')}
MIRROR_SKIP = ('.git', 'node_modules', '__pycache__', '.venv')
SCHEMA_ASK = ('\n\nEnd your reply with one JSON object that matches this JSON Schema, inside a ```json fence, '
              'with nothing after it:\n{schema}\n')
WRITE_TOOLS = {'edit': 'Edit', 'write': 'Write', 'patch': 'Edit', 'apply_patch': 'Edit', 'multiedit': 'Edit'}


def worker_config(role):
    """The throwaway OpenCode config a worker runs under."""
    # proposed(mahoraga, 2026-12-12): default deny for every evolve worker, then the role's own tools
    rules = [{'action': '*', 'resource': '*', 'effect': 'deny'}]
    rules += [{'action': action, 'resource': '*', 'effect': 'allow'} for action in ROLE_TOOLS[role]]
    return {'$schema': 'https://opencode.ai/config.json', 'permissions': rules, 'tools': HOST_TOOLS_OFF}


def _files(root, skip=None):
    """Regular files under root. Symlinks are left out of the copy and the sync, so a link cannot lead a worker outside."""
    out = {}
    skip = Path(skip).resolve() if skip else None
    for path in Path(root).rglob('*'):
        rel = path.relative_to(root)
        if any(part in MIRROR_SKIP for part in rel.parts) or path.is_dir() or path.is_symlink():
            continue
        if skip and path.resolve().is_relative_to(skip):
            continue
        out[rel] = path
    return out


def mirror(source, into):
    """A plain copy of the folder with no git metadata, so OpenCode's worktree tools find no project worktrees."""
    target = Path(into) / 'work'
    if Path(into).resolve().is_relative_to(Path(source).resolve()):
        raise RuntimeError(f'the copy for {source} would sit inside it')
    skipped = shutil.ignore_patterns(*MIRROR_SKIP)

    def ignore(folder, names):
        return set(skipped(folder, names)) | {name for name in names if (Path(folder) / name).is_symlink()}
    shutil.copytree(source, target, symlinks=True, ignore=ignore)
    return target


def sync_back(copy, source):
    """Carry the editor's work from its copy into the run's worktree: changed, new and deleted files."""
    theirs, ours = _files(copy), _files(source, skip=copy)
    for rel, path in theirs.items():
        dest = Path(source) / rel
        if dest.is_symlink() or not dest.is_file() or dest.read_bytes() != path.read_bytes():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                dest.unlink()
            shutil.copyfile(path, dest)
    for rel in ours:
        if rel not in theirs:
            (Path(source) / rel).unlink()


def schema_errors(value, schema, where='$'):
    """Check a reply against the few JSON Schema keywords the loop's schemas use."""
    errors = []
    if 'enum' in schema and value not in schema['enum']:
        errors.append(f'{where} must be one of {schema["enum"]}')
    kind = schema.get('type')
    if kind == 'object':
        if not isinstance(value, dict):
            return errors + [f'{where} must be an object']
        errors += [f'{where}.{key} is missing' for key in schema.get('required', []) if key not in value]
        for key, sub in schema.get('properties', {}).items():
            if key in value:
                errors += schema_errors(value[key], sub, f'{where}.{key}')
    elif kind == 'array':
        if not isinstance(value, list):
            return errors + [f'{where} must be a list']
        if len(value) > schema.get('maxItems', len(value)):
            errors.append(f'{where} has more than {schema["maxItems"]} items')
        for index, item in enumerate(value):
            errors += schema_errors(item, schema.get('items', {}), f'{where}[{index}]')
    elif kind == 'string':
        if not isinstance(value, str):
            return errors + [f'{where} must be a string']
        if len(value) > schema.get('maxLength', len(value)):
            errors.append(f'{where} is longer than {schema["maxLength"]} characters')
    return errors


def json_reply(text):
    """The last JSON object in a reply: a ```json fence first, then the outermost braces."""
    candidates = re.findall(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.S)[::-1]
    if '{' in text:
        candidates.append(text[text.find('{'):text.rfind('}') + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError('no JSON object in the reply')


def opencode_events(stdout):
    """Reply text, session id, tools stopped by permissions, and errors from `opencode run --format json`."""
    text, session, refusals, errors = [], None, [], []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        session = session or event.get('sessionID')
        part = event.get('part') or {}
        if event.get('type') == 'text' and part.get('text'):
            text.append(part['text'])
        elif event.get('type') == 'tool_use':
            state = part.get('state') or {}
            stopped = state.get('status') == 'error' and REFUSAL.search(str(state.get('error', '')))
            # proposed(mahoraga, 2026-12-12): a permission stop reported inside a tool's output counts too
            if stopped or 'permission denied' in str(state.get('output', '')).lower():
                tool = str(part.get('tool', ''))
                refusals.append(WRITE_TOOLS.get(tool, tool))
        elif event.get('type') == 'error':
            errors.append(json.dumps(event.get('error') or event)[:400])
    return {'text': text[-1] if text else '', 'session': session, 'refusals': refusals, 'errors': errors}


def _opencode(command, message, cwd, env, role):
    done = run(command, cwd=cwd, timeout=CONFIG['timeouts'][role], stdin=message, check=False, env=env)
    reply = opencode_events(done.stdout)
    if done.returncode or not reply['text']:
        trouble = (' '.join(reply['errors']) + ' ' + done.stderr[-2000:]).strip()
        if ALLOWANCE.search(trouble):
            raise OutOfAllowance(trouble[:300])
        raise RuntimeError(f'opencode {role} run failed (exit {done.returncode}): {trouble[-400:]}')
    return reply


def _agent_once(prompt, cwd, *, role, model, schema, refusals):
    base = scratch()
    if base.resolve().is_relative_to(Path(cwd).resolve()):
        base = Path(tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'evolve-{role}-', dir=base) as tmp:
        config = Path(tmp) / 'opencode'
        config.mkdir()
        (config / 'opencode.jsonc').write_text(json.dumps(worker_config(role)), encoding='utf-8')
        where = mirror(cwd, tmp)
        env = {'XDG_CONFIG_HOME': tmp, 'OPENCODE_DISABLE_AUTOUPDATE': '1'}
        command = ['opencode', 'run', '--standalone', '--auto', '--archived', '--format', 'json']
        if model:
            command.extend(['-m', model])
        command.extend(['--title', f'evolve {role}'])
        reply = _opencode(command, prompt + (SCHEMA_ASK.format(schema=json.dumps(schema)) if schema else ''), where, env, role)
        if refusals is not None:
            refusals.extend(reply['refusals'])
        if role == 'editor':
            sync_back(where, cwd)
        if not schema:
            return reply['text']
        problems = []
        for attempt in range(2):
            try:
                value = json_reply(reply['text'])
                problems = schema_errors(value, schema)
            except ValueError as error:
                problems = [str(error)]
            if not problems:
                return value
            if attempt or not reply['session']:
                break
            reply = _opencode(command + ['--session', reply['session']],
                              'That reply did not match the schema (' + '; '.join(problems)[:500] +
                              '). Reply again with only the JSON object in a ```json fence.', where, env, role)
        raise RuntimeError(f'the {role} reply did not match its schema: ' + '; '.join(problems)[:400])


_LAST_MODEL: dict[str, str] = {}


_RUNTIME_MODEL_OVERRIDE: str | None = None
_RUNTIME_REVIEWER_OVERRIDE: str | None = None


def _role_models(role: str) -> list[str | None]:
    """Return configured models for role, or [None] to inherit the active session model."""
    if _RUNTIME_MODEL_OVERRIDE:
        return [_RUNTIME_MODEL_OVERRIDE]
    env_val = os.environ.get(f'FLEET_EVOLVE_{role.upper()}_MODELS') or os.environ.get('FLEET_EVOLVE_MODELS') or ''
    if env_val.strip():
        parsed = [m.strip() for m in env_val.split(',') if m.strip()]
        if parsed:
            return parsed
    raw = (CONFIG.get('models') or {}).get(role) or []
    models = [m.strip() for m in ([raw] if isinstance(raw, str) else raw) if isinstance(m, str) and m.strip()]
    return models or [None]


def agent(prompt, cwd, *, role, schema=None, refusals=None):
    """One locked-down headless OpenCode call (no user config, plugins, MCP or shell).

    owner(2026-12-17): No hardcoded default harness models; omit `-m` to inherit the active session
    model unless per-session/config models are supplied.
    """
    models = _role_models(role)
    tried = []
    for model in models:
        try:
            result = _agent_once(prompt, cwd, role=role, model=model, schema=schema, refusals=refusals)
            _LAST_MODEL[role] = model or ''
            return result
        except OutOfAllowance as error:
            tried.append(f'{model or "session-default"}: {error}')
    raise RuntimeError(f'every model for the {role} is out of allowance: ' + '; '.join(tried)[:600])

def prompt(name):
    return (PLUGIN / 'evolve' / f'{name}.md').read_text(encoding='utf-8')


# ---------------------------------------------------------------- inputs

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


# ---------------------------------------------------------------- judges

def run_tests(repo):
    root = plugin_root(repo)
    doctor_cmd = [sys.executable, 'scripts/doctor.py'] + (['--no-hindsight'] if os.environ.get('CI') else [])
    for command in ([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], doctor_cmd):
        done = run(command, cwd=root, check=False, timeout=900)
        if done.returncode:
            raise Rejected(f'{command[-1]} failed: {(done.stdout + done.stderr)[-600:]}')
    if shutil.which('gitleaks'):
        done = run(['gitleaks', 'dir', str(root / 'skills'), '--no-banner', '--redact'], check=False, timeout=300)
        if done.returncode:
            raise Rejected('gitleaks found something that looks like a secret')


def reviewer_models(editor_model: str | None = None) -> list[str | None]:
    """Return reviewer models; defaults to [None] (session default) unless explicit models are configured."""
    if _RUNTIME_REVIEWER_OVERRIDE:
        return [_RUNTIME_REVIEWER_OVERRIDE]
    if _RUNTIME_MODEL_OVERRIDE:
        return [_RUNTIME_MODEL_OVERRIDE]
    env_val = os.environ.get('FLEET_EVOLVE_REVIEWER_MODELS') or os.environ.get('FLEET_EVOLVE_MODELS') or ''
    if env_val.strip():
        base = [m.strip() for m in env_val.split(',') if m.strip()]
    else:
        configured = (CONFIG.get('models') or {}).get('reviewer') or []
        base = [m.strip() for m in ([configured] if isinstance(configured, str) else configured) if isinstance(m, str) and m.strip()]
    cross = CONFIG.get('cross_family_reviewer') or []
    cross_list = [m.strip() for m in ([cross] if isinstance(cross, str) else cross) if isinstance(m, str) and m.strip()]
    if not base and not cross_list:
        return [None]
    if not editor_model:
        return base or cross_list
    pool: list[str] = []
    for model in [*cross_list, *base]:
        if model and model not in pool:
            pool.append(model)
    distinct = [m for m in pool if m != editor_model]
    if not distinct:
        return pool
    ed_family = editor_model.split('/', 1)[0]
    other_family = [m for m in distinct if m.split('/', 1)[0] != ed_family]
    same_family = [m for m in distinct if m.split('/', 1)[0] == ed_family]
    return other_family + same_family


def classify_merge_danger(diff_text: str) -> dict:
    """Classify diff Merge Danger (1-way vs 2-way door, blast radius, review depth) reusing review_bench."""
    scripts_dir = str(PLUGIN / 'scripts')
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import review_bench  # noqa: E402
    return review_bench.classify_merge_danger(diff_text)


def review(repo, findings, editor_model=None):
    """Run cold 2-axis (+ conditional security) review across configured reviewer models."""
    git(repo, 'add', '-A', '-N')
    diff = git(repo, 'diff', 'HEAD')
    if len(diff) > 120000:
        raise Rejected('change is too large to review in one pass')
    danger = classify_merge_danger(diff)
    needs_security = danger.get('door_type') == '1-way' or bool(_HIGH_STAKES_SECURITY_RE.search(diff))
    axes = ['spec', 'standards', 'security'] if needs_security else ['spec', 'standards']
    message = (prompt('reviewer') + '\n\n<merge-danger>\n' + json.dumps(danger, indent=1) +
               '\n</merge-danger>\n\n<review-axes>\n' + ', '.join(axes) +
               '\n</review-axes>\n\n<findings>\n' + json.dumps(findings, indent=1) +
               '\n</findings>\n\n<diff>\n' + diff + '\n</diff>\n')
    models = reviewer_models(editor_model)
    needed = min(2, len(models))
    approvals, missing = [], []
    for model in models:
        label = model or 'session-default'
        try:
            verdict = _agent_once(message, plugin_root(repo), role='reviewer', model=model, schema=VERDICT_SCHEMA, refusals=None)
        except OutOfAllowance:
            missing.append(label)
            continue
        axes_verdicts = verdict.get('axes') if isinstance(verdict.get('axes'), dict) else {}
        failed_axes = [ax for ax in ('spec', 'standards', 'security') if axes_verdicts.get(ax) == 'fail']
        if verdict.get('verdict') != 'approve' or failed_axes:
            detail = '; '.join(verdict.get('reasons', []))
            if failed_axes and verdict.get('verdict') == 'approve':
                detail = f"inconsistent verdict (failed axes: {', '.join(failed_axes)})" + (f": {detail}" if detail else '')
            raise Rejected(f'reviewer {label} rejected: ' + detail[:900])
        approvals.append(label)
        if len(approvals) >= needed:
            break
    if len(approvals) < needed:
        raise Rejected(f'a change needs approval from {needed} reviewer(s); out of allowance: ' + ', '.join(missing))
    return approvals


def ratchet_gate(work, folder, why):
    """Kernel, agent, and skill edits must earn their place on the golden tasks and stay inside the always-on budget."""
    touched = [path for _, path in changes(work)]
    touches_kernel = any(path == 'CORE.md' or path.startswith('agents/') for path in touched)
    touches_skills = any(path.startswith('skills/') for path in touched)
    score_skills = CONFIG.get('score_skills', True)
    if not touches_kernel and not (touches_skills and score_skills):
        return
    sys.path.insert(0, str(PLUGIN / 'scripts'))
    import ratchet  # noqa: E402
    kernel = folder / 'candidate-kernel.md'
    kernel.write_text(ratchet.build_kernel(Path(work) / 'CORE.md', ratchet.vault_root() / 'rules' / 'owner.md'), encoding='utf-8')
    cand_skills = plugin_root(work) / 'skills' if (touches_skills and score_skills and (plugin_root(work) / 'skills').is_dir()) else None
    base_skills = PLUGIN / 'skills' if (cand_skills is not None and (PLUGIN / 'skills').is_dir()) else None
    env_holdout = os.environ.get('FLEET_HOLDOUT_EVALS')
    if env_holdout:
        holdout_cand = Path(env_holdout).expanduser()
        holdout_dir = holdout_cand if holdout_cand.is_dir() else None
    else:
        holdout_cand = ratchet.vault_root() / 'holdout-evals'
        holdout_dir = holdout_cand if holdout_cand.is_dir() else None
    base_kwargs = {'trials': 2, 'skills_dir': base_skills}
    cand_kwargs = {'trials': 2, 'skills_dir': cand_skills}
    if holdout_dir is not None:
        base_kwargs['holdout_dir'] = holdout_dir
        cand_kwargs['holdout_dir'] = holdout_dir
    base = ratchet.run_suite(ratchet.KERNEL, 'vault', folder / 'ratchet-base', **base_kwargs)
    cand = ratchet.run_suite(kernel, 'vault', folder / 'ratchet-cand', **cand_kwargs)
    verdict = ratchet.compare(base, cand)
    what = 'evolve ' + ('CORE.md + skills' if (touches_kernel and touches_skills) else 'skills' if touches_skills else 'CORE.md')
    ratchet.log(verdict, why, what)
    if not verdict['keep']:
        raise Rejected('ratchet: ' + '; '.join(verdict['reasons']))


# ---------------------------------------------------------------- ship

def bump(repo):
    root = plugin_root(repo)
    files = [
        root / 'plugin.json',
        root / '.claude-plugin' / 'plugin.json',
        root / '.codex-plugin' / 'plugin.json',
        root / '.claude-plugin' / 'marketplace.json',
        root / 'sidecars' / 'fleet_pane' / 'package.json',
        root / 'frontend' / 'package.json',
    ]
    current = json.loads(files[0].read_text(encoding='utf-8'))['version']
    major, minor, patch = current.split('.')
    new = f'{major}.{minor}.{int(patch) + 1}'
    for path in files:
        if path.is_file():
            path.write_text(path.read_text(encoding='utf-8').replace(f'"version": "{current}"', f'"version": "{new}"'), encoding='utf-8')
    return new


def same_tree(left, right):
    def listing(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob('*.md') if p.is_file()}
    return Path(right).is_dir() and listing(left) == listing(right)


def refresh_apps(version, folder):
    """Re-register the plugin everywhere and prove each copy matches the source."""
    run([sys.executable, str(PLUGIN / 'scripts' / 'install.py'), '--apps', APPS,
         '--backup-dir', str(folder / f'install-{version}')], timeout=900)
    home = Path.home()
    codex = Path(os.environ.get('CODEX_HOME') or home / '.codex')
    copies = {
        'codex': codex / 'plugins' / 'cache' / 'fleet-local' / 'fleet' / version / 'skills',
        'antigravity': home / '.gemini' / 'config' / 'plugins' / 'fleet' / 'skills',
    }
    installed = {'codex': shutil.which('codex') or (codex / 'plugins' / 'cache' / 'fleet-local').is_dir(),
                 'antigravity': shutil.which('agy') or copies['antigravity'].parent.is_dir()}
    stale = [app for app, path in copies.items() if installed[app] and not same_tree(PLUGIN / 'skills', path)]
    rules = home / '.agents' / 'AGENTS.md'
    opencode = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') / 'opencode'
    if shutil.which('opencode') or (opencode / 'skills').is_dir():
        links = [(opencode / 'skills' / s.name, s) for s in (PLUGIN / 'skills').iterdir() if (s / 'SKILL.md').is_file()]
        if any(link.resolve() != source.resolve() for link, source in [*links, (opencode / 'AGENTS.md', rules)]):
            stale.append('opencode')
    if (PLUGIN / 'CORE.md').read_text(encoding='utf-8').rstrip('\n') not in rules.read_text(encoding='utf-8'):
        stale.append('shared rules')
    if stale:
        raise RuntimeError('these copies did not update: ' + ', '.join(stale))


def current_version():
    return json.loads((PLUGIN / 'plugin.json').read_text(encoding='utf-8'))['version']


def checkout_ready():
    """The Fleet checkout can take a change now: clean and on main."""
    return not git(REPO, 'status', '--porcelain').strip() and git(REPO, 'branch', '--show-current').strip() == 'main'


def land(branch, version, folder):
    """Fast-forward main to a branch that passed every gate, then refresh the apps; roll back if an app fails to take it."""
    git(REPO, 'merge', '-q', '--ff-only', branch)
    commit = git(REPO, 'rev-parse', 'HEAD').strip()
    try:
        refresh_apps(version, folder)
    except Exception:
        rollback(commit, folder)
        raise
    return commit


def ship(work, branch, message, folder, base):
    """Commit and land a change that passed every gate. When the Fleet checkout is busy or main moved during the run,
    nothing is committed: the caller saves the change, and the next run judges it again, in full, on the newest main."""
    def free():
        return checkout_ready() and git(REPO, 'rev-parse', 'main').strip() == base
    if not free():
        return None, None
    version = bump(work)
    run_tests(work)
    git(work, 'add', '-A')
    git(work, 'commit', '-q', '-m', f'evolve: {message} (v{version})')
    if not free():
        return None, None
    return version, land(branch, version, folder)

def rollback(commit, folder):
    """Undo one shipped change with a new commit and a higher version, then refresh the apps."""
    git(REPO, 'revert', '--no-commit', commit)
    manifests = ['plugin.json', '.claude-plugin/plugin.json', '.codex-plugin/plugin.json', '.claude-plugin/marketplace.json',
                 'sidecars/fleet_pane/package.json', 'frontend/package.json']
    git(REPO, 'checkout', 'HEAD', '--', *manifests)
    version = bump(REPO)
    git(REPO, 'add', '-A')
    git(REPO, 'commit', '-q', '-m', f'evolve: roll back {commit[:8]} (v{version})')
    refresh_apps(version, folder)
    return version


# ---------------------------------------------------------------- run

@contextlib.contextmanager
def locked(home):
    import fcntl
    home.mkdir(parents=True, exist_ok=True)
    with (home / 'lock').open('w') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit('another evolve run is active')
        yield


def scratch():
    base = os.environ.get('HARNESS_SCRATCH')
    if base:
        return Path(base)
    work = Path.home() / 'Work' / 'scratch'
    return (work if work.is_dir() else state_dir()) / 'harness-evolve'


def load(home):
    try:
        return json.loads((home / 'state.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'failures': 0, 'areas': {}, 'shipped': []}


def note(home, outcome, detail):
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    with (home / 'log.md').open('a', encoding='utf-8') as log:
        log.write(f'- {stamp} {outcome}: {" ".join(detail.split())[:900]}\n')


def record(home, state, outcome, detail):
    note(home, outcome, detail)
    state['failures'] = state['failures'] + 1 if outcome == 'FAILED' else 0
    (home / 'state.json').write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    print(f'{outcome}: {detail}')
    if state['failures'] >= 2 and shutil.which('notify-send'):
        run(['notify-send', 'Harness self-improvement is failing', f'{state["failures"]} runs in a row. Log: {home / "log.md"}'], check=False)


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


def _trace_diagnosis_summary():
    try:
        sys.path.insert(0, str(PLUGIN / 'scripts'))
        import trace_diagnose  # noqa: E402
        return trace_diagnose.summarize_for_prompt(trace_diagnose.diagnose(state_root=state_dir()))
    except Exception:
        return 'Trace diagnosis unavailable.'


def _emit_followup_check(version, commit, summary):
    """Best-effort post-ship follow-up check via harness_runtime.signals if available."""
    try:
        from harness_runtime import signals  # type: ignore
        fn = getattr(signals, 'schedule_check', None)
        if callable(fn):
            fn(
                f'evolve-{commit[:8]}',
                kind='command',
                argv=[sys.executable, str(PLUGIN / 'scripts' / 'doctor.py')],
                due_hours=24.0,
                expect_exit=0,
                cwd=str(PLUGIN),
                state_root=state_dir(),
            )
    except Exception:
        pass


def acknowledge(signals):
    for item in signals.get('releases', []):
        if item.get('source_id') and item.get('sha256'):
            run([sys.executable, str(PLUGIN / 'harness.py'), 'research', 'acknowledge',
                 '--source-id', item['source_id'], '--sha256', item['sha256']], check=False)


def propose(work, state, folder):
    """Scout, then editor. Returns (findings, summary, signals, lesson files)."""
    signals = collect(state)
    areas = pick_areas(state['areas'])
    methods = (plugin_root(work) / 'skills' / 'memory-and-improvement' / 'references' / 'methods.md').read_text(encoding='utf-8')
    empty = folder / 'scout'
    empty.mkdir()
    refusals = {'scout': [], 'editor': []}
    scout = agent(prompt('scout') + f'\n\nAreas this run: {", ".join(areas)}\n\n<current-methods>\n{methods}\n</current-methods>\n'
                   f'\n<public-signals>\n{json.dumps(signals)[:30000]}\n</public-signals>\n', empty,
                  role='scout', schema=FINDINGS_SCHEMA, refusals=refusals['scout'])
    findings = [f for f in scout.get('findings', []) if str(f.get('url', '')).startswith('https://')]
    (folder / 'findings.json').write_text(json.dumps(findings, indent=2), encoding='utf-8')
    files, notes = lessons()
    size, cap = editable_bytes(work), CONFIG['size_cap']
    archive_note = recent_archive_summary(state_dir() / 'evolve')
    diag_note = _trace_diagnosis_summary()
    _LAST_MODEL.pop('editor', None)
    summary = agent(prompt('editor') + f'\n\nAreas this run: {", ".join(areas)}\nSize now {size} bytes, cap {cap}.\n'
                     f'\n<archive-lineage>\n{archive_note}\n</archive-lineage>\n'
                     f'\n<trace-diagnosis>\n{diag_note}\n</trace-diagnosis>\n'
                     f'\n<findings>\n{json.dumps(findings, indent=1)}\n</findings>\n'
                     f'\n<lessons>\n{json.dumps(notes, indent=1)}\n</lessons>\n', plugin_root(work),
                    role='editor', refusals=refusals['editor'])
    editor_model = _LAST_MODEL.get('editor') or (CONFIG['models']['editor'][0] if CONFIG['models'].get('editor') else None)
    (folder / 'meta.json').write_text(json.dumps({'areas': areas, 'editor_model': editor_model}), encoding='utf-8')
    (folder / 'refusals.json').write_text(json.dumps(refusals), encoding='utf-8')
    if {'Edit', 'Write'} & set(refusals['editor']):
        raise RuntimeError('the editor was refused a write, so its result cannot be trusted')
    now = datetime.now(timezone.utc).isoformat()
    state['areas'].update({area: now for area in areas})
    return findings, summary, signals, files


def _call_review(work, findings, editor_model):
    try:
        sig = inspect.signature(review)
        if 'editor_model' in sig.parameters:
            return review(work, findings, editor_model=editor_model)
    except (TypeError, ValueError):
        pass
    return review(work, findings)


def evolve(candidate=None, why=None):
    home = state_dir() / 'evolve'
    with locked(home):
        state = load(home)
        state.setdefault('pending', [])
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        folder = home / 'runs' / stamp
        folder.mkdir(parents=True)
        work, branch = scratch() / stamp, f'evolve/{stamp}'
        outcome, detail, waiting = 'FAILED', 'stopped before finishing', None
        base, diff_sha, bytes_delta, areas, editor_model, reviewers = '', '', 0, [], None, []
        summary, had_changes = '', False
        try:
            # A busy checkout (another session's work in progress) does not stop a run: it works in its own worktree.
            # A change that passes while the checkout is busy is saved, and the next run with a clean checkout judges
            # it again, in full, on the newest main before it lands.
            ready = checkout_ready()
            if ready:
                refresh_apps(current_version(), folder)
                if candidate is None and state['pending']:
                    waiting = state['pending'].pop(0)
                    candidate, why = waiting['diff'], waiting['summary']
            base = git(REPO, 'rev-parse', 'main').strip()
            work.parent.mkdir(parents=True, exist_ok=True)
            git(REPO, 'worktree', 'add', '-q', '-b', branch, str(work), base or 'main')
            base_bytes = editable_bytes(work)
            findings, signals, files = [], {}, []
            if candidate:
                applied = run(['git', '-C', str(work), 'apply', str(Path(candidate).resolve())], check=False)
                if applied.returncode:
                    raise Rejected('the change no longer applies to main: ' + applied.stderr.strip()[-200:])
                summary = why or f'candidate patch {Path(candidate).name}'
                if waiting:
                    findings = waiting.get('findings') or []
                    areas = waiting.get('areas') or []
                    editor_model = waiting.get('editor_model')
                elif why:
                    findings = [{'area': 'candidate', 'claim': why, 'url': '', 'suggestion': 'see diff'}]
            else:
                findings, summary, signals, files = propose(work, state, folder)
                meta_file = folder / 'meta.json'
                if meta_file.is_file():
                    try:
                        meta = json.loads(meta_file.read_text(encoding='utf-8'))
                        areas = meta.get('areas') or []
                        editor_model = meta.get('editor_model')
                    except ValueError:
                        pass
            if not changes(work):
                outcome, detail = 'NO CHANGE', f'{len(findings)} findings. {summary}'
            else:
                had_changes = True
                bytes_delta = editable_bytes(work) - base_bytes
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                diff_text = run(['git', '-C', str(work), 'diff', 'HEAD'], check=False).stdout
                diff_sha = hashlib.sha256(diff_text.encode('utf-8')).hexdigest() if diff_text.strip() else ''
                if diff_sha and diff_sha in rejected_diff_hashes(home):
                    # proposed(antigravity, 2026-12-17): reject duplicate variant already recorded as REJECTED in DGM archive
                    raise Rejected(f'duplicate rejected variant {diff_sha[:12]} already in archive')
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate: ' + '; '.join(problems))
                run_tests(work)
                ratchet_gate(work, folder, why or summary)
                reviewers = _call_review(work, findings, editor_model) or []
                tidy(work)
                problems = gate(work, findings, CONFIG['size_cap'])
                if problems:
                    raise Rejected('gate after review: ' + '; '.join(problems))
                git(work, 'reset', '-q')
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                saved = folder / 'ready.diff'
                saved_text = git(work, 'diff', 'HEAD')
                saved.write_text(saved_text, encoding='utf-8')
                if saved_text.strip():
                    diff_sha = hashlib.sha256(saved_text.encode('utf-8')).hexdigest()
                git(work, 'reset', '-q')
                text = ' '.join(summary.split())
                version, commit = ship(work, branch, text[:70] or 'update', folder, base)
                if commit:
                    state['shipped'] = (state['shipped'] + [commit])[-20:]
                    _emit_followup_check(version, commit, text[:200])
                    outcome, detail = 'SHIPPED', f'v{version} {commit[:8]}: {summary}' + (' (it had waited for a clean checkout)' if waiting else '')
                else:
                    state['pending'].append({
                        'diff': str(saved), 'summary': text[:600], 'findings': findings,
                        'since': stamp, 'areas': areas, 'editor_model': editor_model,
                    })
                    while len(state['pending']) > 5:
                        dropped = state['pending'].pop(0)
                        note(home, 'DROPPED', 'five newer saved changes queued behind it: ' + str(dropped.get('summary', ''))[:300])
                    outcome, detail = 'READY', f'passed every check and waits for a clean Fleet checkout; the next run judges it again on the newest main: {summary}'
            if not ready:
                detail += ' (the Fleet checkout was busy, so the app refresh waits for the next run)'
            acknowledge(signals)
            done = state_dir() / 'lessons' / 'read'
            for file in files:
                done.mkdir(exist_ok=True)
                file.replace(done / f'{stamp}-{file.name}')
        except Rejected as reason:
            outcome, detail = 'REJECTED', str(reason)
        except Exception as error:
            outcome, detail = 'FAILED', f'{type(error).__name__}: {error}'
            if waiting:
                state['pending'].insert(0, waiting)  # a crash is not a verdict: the saved change waits for the next run
        finally:
            if work.exists():
                run(['git', '-C', str(work), 'add', '-A', '-N'], check=False)
                diff = run(['git', '-C', str(work), 'diff', 'HEAD'], check=False).stdout
                if diff:
                    (folder / 'candidate.diff').write_text(diff, encoding='utf-8')
                    if not diff_sha and diff.strip():
                        diff_sha = hashlib.sha256(diff.encode('utf-8')).hexdigest()
                run(['git', '-C', str(REPO), 'worktree', 'remove', '--force', str(work)], check=False)
            run(['git', '-C', str(REPO), 'branch', '-D', branch], check=False)
            if had_changes or outcome in ('SHIPPED', 'READY', 'REJECTED'):
                record_archive(home, {
                    'variant_id': f'{stamp}-{diff_sha[:8]}' if diff_sha else stamp,
                    'ts': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
                    'parent_commit': base,
                    'areas': areas,
                    'diff_sha256': diff_sha,
                    'summary': ' '.join(str(summary or why or '').split())[:300],
                    'outcome': outcome,
                    'reject_reason': detail[:300] if outcome == 'REJECTED' else '',
                    'bytes_delta': bytes_delta,
                    'editor_model': editor_model or '',
                    'reviewers': list(reviewers),
                })
            record(home, state, outcome, detail)
        return 1 if outcome == 'FAILED' else 0

# ---------------------------------------------------------------- timer

def install_timer(dry_run=False):
    units = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'systemd' / 'user'
    path = f'{Path.home()}/.local/bin:/usr/local/bin:/usr/bin'
    files = {
        'harness-evolve.service': (
            '[Unit]\nDescription=Harness self-improvement run\nAfter=network-online.target\n\n'
            f'[Service]\nType=oneshot\nEnvironment=PATH={path}\n'
            f'ExecStart={sys.executable} {Path(__file__).resolve()} run\nTimeoutStartSec=3h\n'),
        'harness-evolve.timer': (
            '[Unit]\nDescription=Harness self-improvement every three days\n\n'
            '[Timer]\nOnCalendar=*-*-01/3 04:00\nPersistent=true\nRandomizedDelaySec=30m\n\n'
            '[Install]\nWantedBy=timers.target\n'),
    }
    for name, text in files.items():
        print(('would write ' if dry_run else 'write ') + str(units / name))
        if not dry_run:
            units.mkdir(parents=True, exist_ok=True)
            (units / name).write_text(text, encoding='utf-8')
    if not dry_run:
        run(['systemctl', '--user', 'daemon-reload'])
        run(['systemctl', '--user', 'enable', '--now', 'harness-evolve.timer'])
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    runner = commands.add_parser('run', help='One improvement run')
    runner.add_argument('--candidate', help='Judge this patch instead of asking the scout and editor')
    runner.add_argument('--why', help='With --candidate: the evidence for it, shown to the reviewer')
    runner.add_argument('--model', default=None, help='Optional OpenCode model override for this run (omit to use active session model)')
    runner.add_argument('--reviewer-model', default=None, help='Optional OpenCode reviewer model override for this run')
    commands.add_parser('status', help='Show recent runs')
    commands.add_parser('rollback', help='Undo the last shipped change')
    timer = commands.add_parser('install-timer', help='Run every three days from systemd')
    timer.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    home = state_dir() / 'evolve'
    if args.command == 'run':
        global _RUNTIME_MODEL_OVERRIDE, _RUNTIME_REVIEWER_OVERRIDE
        prev_model, prev_rev = _RUNTIME_MODEL_OVERRIDE, _RUNTIME_REVIEWER_OVERRIDE
        _RUNTIME_MODEL_OVERRIDE = (args.model or '').strip() or None
        _RUNTIME_REVIEWER_OVERRIDE = (args.reviewer_model or '').strip() or None
        try:
            return evolve(args.candidate, args.why)
        finally:
            _RUNTIME_MODEL_OVERRIDE, _RUNTIME_REVIEWER_OVERRIDE = prev_model, prev_rev
    if args.command == 'install-timer':
        return install_timer(args.dry_run)
    if args.command == 'status':
        log = home / 'log.md'
        text = log.read_text(encoding='utf-8') if log.is_file() else ''
        if not text:
            print('no runs yet')
            return 0
        tail = text[-4000:]
        if len(text) > len(tail) and '\n' in tail:
            tail = tail.split('\n', 1)[1]  # start at a whole entry, never mid-line
        print(tail, end='' if tail.endswith('\n') else '\n')
        return 0
    with locked(home):
        state = load(home)
        if not state['shipped']:
            print('nothing shipped by the loop to roll back')
            return 1
        commit = state['shipped'].pop()
        folder = Path(tempfile.mkdtemp(prefix='rollback-', dir=home))
        record(home, state, 'ROLLED BACK', f'{commit[:8]} as v{rollback(commit, folder)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
