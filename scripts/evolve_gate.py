"""What the self-improvement loop may change: its settings, the git helpers and the code gate every change goes through."""
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PLUGIN = Path(__file__).resolve().parent.parent
REPO = PLUGIN
REL = ''
sys.path.insert(0, str(PLUGIN))
from harness_runtime.core import EDITABLE_RE as EDITABLE, vault_root  # noqa: E402

CONFIG = json.loads((PLUGIN / 'evolve' / 'config.json').read_text(encoding='utf-8'))
DENIED = (
    (r'(curl|wget)[^\n]*\|\s*(ba|z)?sh\b', 'pipes a download into a shell'),
    (r'\b(pip3?|npm|pnpm|yarn|cargo|brew|gem)\s+(install|add|i)\b', 'installs a package'),
    (r'\bnpx\s+(-y|--yes)\b|\bpacman\s+-S', 'installs a package'),
    (r'\bsudo\b|\brm\s+-[a-z]*r[a-z]*f', 'runs a privileged or destructive command'),
    (r'--dangerously|bypassPermissions|--no-verify|guard\w*\.py', 'touches a safety control'),
    (r'(?i)ignore (all |any )?(previous|prior|above) (instructions|rules)', 'reads like an injected instruction'),
    (r'/(?:home|Users)/[A-Za-z0-9_]', 'contains a machine path'),
)
URL = re.compile(r'https?://[^\s)\]>"\'`]+')
LICENSES = {'mit', 'apache-2.0', 'bsd-2-clause', 'bsd-3-clause', 'isc', 'cc0-1.0', 'cc-by-4.0'}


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
