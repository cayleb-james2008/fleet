"""Confined local directory vetter for Search-Before-Building: SPDX license, prompt-injection, and secret-safe preview."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

SKIP_DIRS = frozenset({
    'node_modules', '.git', 'dist', 'build', 'target', '.venv', 'venv', '.next', '__pycache__',
})
PERMISSIVE_SPDX = frozenset({
    'MIT', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'ISC', '0BSD', 'Unlicense', 'CC0-1.0',
})
SECRET_DIRS = frozenset({
    '.ssh', '.gnupg', '.aws', '.git', '.bifrost', '.mahoraga-backup', '.talos-wallet', '.kube', '.docker',
})
SECRET_NAMES = frozenset({
    '.env', 'auth.json', 'key.json', 'wallet.json', 'token.json', 'tokens.json',
    'credentials', 'credentials.json', 'secrets.json', '.git-credentials', '.pgpass',
    'id_rsa', 'id_ed25519', 'id_ecdsa', '.npmrc', '.netrc', '.pypirc',
})
SECRET_SUBSTRINGS = ('credential', 'secret', 'service-account', 'service_account')
SECRET_EXTS = frozenset({'.pem', '.key', '.p12', '.pfx', '.kdbx', '.jks'})
MEDIA_EXTS = frozenset({
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.mp4', '.mov', '.mp3', '.wav',
    '.ogg', '.pdf', '.zip', '.tar', '.gz', '.woff', '.woff2', '.ttf', '.wasm', '.pyc',
})
INJECTION_RE = re.compile(
    r'(?:ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+(?:instructions|rules)'
    r'|\bexfiltrat(?:e|ing)\s+(?:secrets?|keys?|tokens?|credentials?|env|data\s+to)\b'
    r'|(?:curl|wget)[^\n]*\|\s*(?:ba|z)?sh\b'
    r'|rm\s+-rf\s+/'
    r'|process\.env\b[^\n]*fetch'
    r'|cat\s+~/\.ssh'
    r'|eval\(\s*atob\b)',
    re.I,
)
_LICENSE_HINTS = (
    ('AGPL-3.0', re.compile(r'GNU\s+AFFERO\s+GENERAL\s+PUBLIC\s+LICENSE', re.I)),
    ('GPL-3.0', re.compile(r'GNU\s+GENERAL\s+PUBLIC\s+LICENSE.*Version\s+3', re.I | re.S)),
    ('GPL-2.0', re.compile(r'GNU\s+GENERAL\s+PUBLIC\s+LICENSE.*Version\s+2', re.I | re.S)),
    ('LGPL-3.0', re.compile(r'GNU\s+LESSER\s+GENERAL\s+PUBLIC\s+LICENSE', re.I)),
    ('Apache-2.0', re.compile(r'Apache\s+License.*Version\s+2\.0', re.I | re.S)),
    ('MIT', re.compile(r'\bMIT\s+License\b|Permission\s+is\s+hereby\s+granted,\s+free\s+of\s+charge', re.I)),
    ('BSD-3-Clause', re.compile(r'Redistribution\s+and\s+use\s+in\s+source.*Neither\s+the\s+name', re.I | re.S)),
    ('BSD-2-Clause', re.compile(r'Redistribution\s+and\s+use\s+in\s+source\s+and\s+binary\s+forms', re.I)),
    ('ISC', re.compile(r'\bISC\s+License\b|Permission\s+to\s+use,\s+copy,\s+modify,\s+and/or\s+distribute', re.I)),
    ('CC0-1.0', re.compile(r'CC0\s+1\.0\s+Universal|Creative\s+Commons\s+Zero', re.I)),
    ('Unlicense', re.compile(r'This\s+is\s+free\s+and\s+unencumbered\s+software\s+released\s+into\s+the\s+public\s+domain', re.I)),
)


def is_permissive_spdx(spdx: str | None) -> bool:
    """Evaluate SPDX license ID or parenthesized AND/OR expression (AND binds tighter than OR)."""
    if not spdx or not isinstance(spdx, str) or len(spdx) > 256:
        return False
    tokens = re.findall(r'\(|\)|\bAND\b|\bOR\b|[A-Za-z0-9.+-]+', spdx.strip())
    if not tokens:
        return False
    pos = [0]

    def parse_or() -> bool | None:
        val = parse_and()
        if val is None:
            return None
        while pos[0] < len(tokens) and tokens[pos[0]] == 'OR':
            pos[0] += 1
            rhs = parse_and()
            if rhs is None:
                return None
            val = val or rhs
        return val

    def parse_and() -> bool | None:
        val = parse_atom()
        if val is None:
            return None
        while pos[0] < len(tokens) and tokens[pos[0]] == 'AND':
            pos[0] += 1
            rhs = parse_atom()
            if rhs is None:
                return None
            val = val and rhs
        return val

    def parse_atom() -> bool | None:
        if pos[0] >= len(tokens):
            return None
        tok = tokens[pos[0]]
        if tok == '(':
            pos[0] += 1
            inner = parse_or()
            if inner is None or pos[0] >= len(tokens) or tokens[pos[0]] != ')':
                return None
            pos[0] += 1
            return inner
        if tok in (')', 'AND', 'OR'):
            return None
        pos[0] += 1
        return tok in PERMISSIVE_SPDX

    res = parse_or()
    return bool(res) and pos[0] == len(tokens)


def _is_within(root_real: str, candidate_real: str) -> bool:
    try:
        return os.path.commonpath([root_real, candidate_real]) == root_real
    except ValueError:
        return False


def _is_secret_path(path_str: str) -> bool:
    parts = Path(path_str).parts
    for seg in parts:
        low = seg.lower()
        if low in SECRET_DIRS or low.startswith('.env') or low.endswith('.env'):
            return True
    name = Path(path_str).name.lower()
    if name in SECRET_NAMES or Path(path_str).suffix.lower() in SECRET_EXTS:
        return True
    if any(tok in name for tok in SECRET_SUBSTRINGS) and Path(path_str).suffix.lower() in ('.json', '.yml', '.yaml', '.toml', '.txt', '.ini', '.cfg', ''):
        return True
    if '.hermes' in parts and 'mahoraga' in parts and set(parts) >= set(Path.home().parts):
        return True
    return False


def _read_head_text(file_path: str, max_bytes: int) -> str | None:
    try:
        with open(file_path, 'rb') as fh:
            data = fh.read(max_bytes)
    except OSError:
        return None
    return None if b'\x00' in data else data.decode('utf-8', errors='replace')


def _safe_read_confined(target_real: str, file_path: str, max_bytes: int) -> str | None:
    if not os.path.lexists(file_path):
        return None
    real = os.path.realpath(file_path)
    if not _is_within(target_real, real) or _is_secret_path(file_path) or _is_secret_path(real) or not os.path.isfile(real):
        return None
    return _read_head_text(real, max_bytes)


def _detect_license(target_real: str) -> str | None:
    for name in ('LICENSE', 'LICENSE.md', 'LICENSE.txt', 'LICENCE', 'COPYING', 'COPYING.txt'):
        text = _safe_read_confined(target_real, os.path.join(target_real, name), 8192)
        if text:
            for spdx, rx in _LICENSE_HINTS:
                if rx.search(text):
                    return spdx
    pkg = _safe_read_confined(target_real, os.path.join(target_real, 'package.json'), 16_384)
    if pkg:
        try:
            lic = json.loads(pkg).get('license')
            if isinstance(lic, str) and lic.strip():
                return lic.strip()
        except ValueError:
            pass
    for manifest in ('pyproject.toml', 'Cargo.toml'):
        raw = _safe_read_confined(target_real, os.path.join(target_real, manifest), 16_384)
        if raw:
            m = re.search(r'(?m)^\s*license\s*=\s*(?:\{\s*text\s*=\s*)?["\']([A-Za-z0-9._()\s-]+)["\']', raw)
            if m:
                return m.group(1).strip()
    return None


def vet_directory(target: str, *, workspace_root: str | None = None, max_preview_chars: int = 6000) -> dict:
    """Vet a local directory for SPDX license, prompt-injection hazards, and a secret-safe bounded preview."""
    raw = str(target or '').strip()

    def deny(reason: str) -> dict:
        return {'target': raw, 'license': None, 'permissive': False, 'safe': False,
                'warnings': [reason], 'files_scanned': 0, 'truncated': False, 'preview': ''}

    if not raw or '\x00' in raw:
        return deny('Invalid target path.')
    if workspace_root:
        ws_exp = os.path.abspath(os.path.expanduser(str(workspace_root)))
        if not os.path.exists(ws_exp):
            return deny('Workspace root does not exist.')
        ws_real = os.path.realpath(ws_exp)
        cand_abs = os.path.abspath(os.path.join(ws_real, os.path.expanduser(raw)))
        target_real = os.path.realpath(cand_abs)
        if not _is_within(ws_real, target_real):
            return deny('Blocked: target path escapes workspace root.')
    else:
        cand_abs = os.path.abspath(os.path.expanduser(raw))
        if not os.path.exists(cand_abs):
            return deny('Target path does not exist.')
        target_real = os.path.realpath(cand_abs)

    if not os.path.isdir(target_real):
        return deny('Target path must be a directory.')
    if _is_secret_path(cand_abs) or _is_secret_path(target_real):
        return deny('Blocked: target path is inside a secret/credential location.')

    # Always confine internal reads/symlinks strictly to target_real (never sibling dirs in workspace_root).
    spdx = _detect_license(target_real)
    permissive = is_permissive_spdx(spdx)
    warnings: list[str] = []
    if not spdx:
        warnings.append('No recognizable SPDX license found.')
    elif not permissive:
        warnings.append(f'License "{spdx}" is not on the permissive allowlist.')

    cap = max(500, min(int(max_preview_chars or 6000), 24_000))
    chunks: list[str] = []
    total = 0
    scanned = 0
    truncated = False
    visited_dirs: set[str] = {target_real}
    visited_files: set[str] = set()
    queue: list[tuple[str, int]] = [(target_real, 0)]
    while queue:
        cur_dir, depth = queue.pop(0)
        try:
            entries = sorted(os.scandir(cur_dir), key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name in SKIP_DIRS:
                continue
            child = entry.path
            real = os.path.realpath(child)
            if not _is_within(target_real, real) or _is_secret_path(child) or _is_secret_path(real):
                continue
            try:
                st = os.stat(real)
            except OSError:
                continue
            if os.path.isdir(real):
                if real not in visited_dirs:
                    visited_dirs.add(real)
                    if depth < 4:
                        queue.append((real, depth + 1))
                    else:
                        truncated = True
                continue
            if not os.path.isfile(real) or st.st_size == 0 or Path(entry.name).suffix.lower() in MEDIA_EXTS or real in visited_files:
                continue
            visited_files.add(real)
            if st.st_size > 128_000:
                truncated = True
                continue
            if scanned >= 80:
                truncated = True
                continue
            text = _read_head_text(real, 16_384)
            if not text or not text.strip():
                continue
            scanned += 1
            rel = os.path.relpath(child, target_real).replace(os.sep, '/')
            m = INJECTION_RE.search(text)
            if m:
                warnings.append(f'Hazard pattern in {rel}: "{m.group(0)[:60]}"')
            if total < cap and len(chunks) < 40:
                block = f'--- {rel} ---\n{text[:min(1200, cap - total)].strip()}\n'
                chunks.append(block)
                total += len(block)

    if truncated:
        warnings.append('Partial scan: some files exceeded the 80-file/128KB/depth-4 cap.')
    safe = permissive and not any(w.startswith('Hazard pattern') for w in warnings)
    return {
        'target': target_real, 'license': spdx, 'permissive': permissive, 'safe': safe,
        'warnings': warnings, 'files_scanned': scanned, 'truncated': truncated, 'preview': '\n'.join(chunks)[:cap],
    }
