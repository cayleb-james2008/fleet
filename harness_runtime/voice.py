"""Voice-dictation alias normalization, fuzzy vault project resolution, and anchored trivial-prompt gating."""
from __future__ import annotations

import json
from pathlib import Path
import re

DEFAULT_VOICE_ALIASES: dict[str, str] = {
    'solos': 'stolos',
    'stolas': 'stolos',
    'openrail': 'open-ro',
    'openrow': 'open-ro',
    'openro': 'open-ro',
    'apotheca': 'apotheka-studios',
    'apotheka': 'apotheka-studios',
    'apothekastudios': 'apotheka-studios',
    'clouddesktop': 'claude-desktop',
    'kyros': 'bounce-radar',
    'bounceradar': 'bounce-radar',
    'icaris': 'icarus',
}

DEFAULT_PHRASE_ALIASES: dict[str, str] = {
    'cloud desktop': 'claude-desktop',
    'bounce radar': 'bounce-radar',
    'open ro': 'open-ro',
    'open rail': 'open-ro',
    'apotheka studios': 'apotheka-studios',
    'apotheca studios': 'apotheka-studios',
}

PLATFORM_TOPICS = frozenset({'roblox', 'fleet', 'claude', 'gemini', 'opencode', 'blender', 'chrome'})

_COMMON_WORDS = frozenset({
    'about', 'after', 'again', 'agent', 'agents', 'anime', 'audit', 'between', 'broken', 'build', 'check',
    'cloud', 'crash', 'decide', 'desktop', 'doing', 'episode', 'failed', 'files', 'first', 'fleet', 'folder',
    'frame', 'games', 'generic', 'harness', 'highest', 'improve', 'inspect', 'index', 'kiosk', 'landing',
    'lessons', 'local', 'looking', 'memory', 'merge', 'modify', 'model', 'models', 'order', 'pages', 'pixel',
    'plain', 'plugin', 'project', 'prompt', 'python', 'question', 'quick', 'radar', 'readme', 'recent',
    'rename', 'reply', 'reverse', 'roblox', 'runs', 'safety', 'search', 'sentence', 'sheet', 'should',
    'simple', 'skill', 'skills', 'sprite', 'start', 'stops', 'studio', 'studios', 'suggest', 'system',
    'thing', 'things', 'timers', 'title', 'today', 'tools', 'update', 'using', 'variable', 'video', 'voxel',
    'where', 'which', 'works', 'write',
})

_TRIVIAL_ACK = re.compile(
    r'^(?:ok|okay|yes|yeah|yep|yup|no|nope|sure|thanks|thank you|thx|cool|got it|sounds good|looks good|'
    r'looks fine|alright|fine|continue|go ahead|ping|test|done|wrap up|finish up)[.!?,;\s]*$',
    re.I,
)
_REPLY_WITH_SHORT = re.compile(r'^(?:reply with|say)\s+[\w"\'.!?-]{1,32}[.!?\s]*$', re.I)
_SIMPLE_FILE_OP = re.compile(
    r'^(?:read|open|show|cat|print|rename|delete|remove|move)\s+(?:the\s+)?'
    r'(?:file\s+|variable\s+|function\s+|const\s+|let\s+|var\s+)?[\w./-]+'
    r'(?:\s+to\s+[\w./-]+)?(?:\s+in\s+[\w./-]+)?'
    r'(?:[\s.,;]*(?:and\s+)?(?:do not|don\'t)\s+(?:edit|modify|change)\b[^.!?\n]{0,24})?[.!?\s]*$',
    re.I,
)
_SUBSTANTIVE_VERB = re.compile(
    r'\b(?:add|audit|build|check|create|debug|design|edit|explain|find|fix|generate|implement|improve|'
    r'inspect|install|make|merge|plan|refactor|render|review|run|search|unslop|update|upgrade|verify|write)\b',
    re.I,
)
_FM_NAME_RE = re.compile(r'(?m)^name:\s*(.+?)\s*$')
_WORD_RE = re.compile(r'\b[A-Za-z][A-Za-z0-9-]{1,}\b')


def norm_slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def squash(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '', text.lower())


def phonetic(word: str) -> str:
    clean = re.sub(r'[^a-z]', '', word.lower())
    if not clean:
        return ''
    w = re.sub(r'^(?:kn|gn|pn|wr|ps)', lambda m: m.group(0)[1], clean)
    for pat, rep in (
        (r'ph', 'f'), (r'ck', 'k'), (r'sch', 's'), (r'sh|ch|zh', 'x'), (r'th', 't'),
        (r'qu', 'kw'), (r'c(?=[eiy])', 's'), (r'c', 'k'), (r'z', 's'), (r'v', 'f'),
        (r'w', ''), (r'([a-z])\1+', r'\1'),
    ):
        w = re.sub(pat, rep, w)
    return (w[0] + re.sub(r'[aeiouyh]', '', w[1:])) if w else ''


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (0 if ca == cb else 1)))
        prev = cur
    return prev[-1]


def trigram_sim(a: str, b: str) -> float:
    def grams(s: str) -> set[str]:
        p = f'  {s} '
        return {p[i:i + 3] for i in range(len(p) - 2)}
    ta, tb = grams(a), grams(b)
    return len(ta & tb) / max(1, len(ta | tb))


def load_voice_aliases(vault: Path | None = None) -> dict[str, str]:
    """Return built-in spoken mishearing map merged with optional <vault>/voice-aliases.json."""
    out = dict(DEFAULT_VOICE_ALIASES)
    out.update(DEFAULT_PHRASE_ALIASES)
    if vault is None:
        return out
    alias_file = Path(vault) / 'voice-aliases.json'
    try:
        raw = json.loads(alias_file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return out
    if isinstance(raw, dict):
        for k, v in raw.items():
            if not isinstance(k, str) or not isinstance(v, str):
                continue
            nv = norm_slug(v)
            if not nv:
                continue
            cleaned_k = ' '.join(k.lower().split())
            if ' ' in cleaned_k:
                out[cleaned_k] = nv
            sk = squash(k)
            if sk:
                out[sk] = nv
    return out


def normalize_voice_text(text: str, aliases: dict[str, str] | None = None) -> str:
    """Replace known multi-word phrases (longest first) and single-word spoken mishearings."""
    if not text:
        return text
    table = dict(DEFAULT_PHRASE_ALIASES)
    if aliases is None:
        table.update(DEFAULT_VOICE_ALIASES)
    else:
        table.update(aliases)

    phrases = sorted(((k, v) for k, v in table.items() if ' ' in k), key=lambda kv: len(kv[0]), reverse=True)
    out = text
    if phrases:
        pat = re.compile(r'\b(?:' + '|'.join(re.escape(k).replace(r'\ ', r'\s+') for k, _ in phrases) + r')\b', re.I)
        phrase_map = {k: v for k, v in phrases}
        out = pat.sub(lambda m: phrase_map.get(' '.join(m.group(0).lower().split()), m.group(0)), out)

    word_map = {k: v for k, v in table.items() if ' ' not in k}
    return _WORD_RE.sub(lambda m: word_map.get(squash(m.group(0)), m.group(0)), out)


def is_trivial_prompt(message: str) -> bool:
    """Anchored zero-FP check for short acks and trivial file ops that need no extra skill scan."""
    text = (message or '').strip()
    if not text or _REPLY_WITH_SHORT.match(text):
        return True
    if len(text) <= 80 and _SIMPLE_FILE_OP.match(text) and not _SUBSTANTIVE_VERB.search(text):
        return True
    return len(text) <= 40 and bool(_TRIVIAL_ACK.match(text)) and not _SUBSTANTIVE_VERB.search(text)


def _extract_fm_name(text: str, fallback: str) -> str:
    if not text.startswith('---\n'):
        return fallback
    end = text.find('\n---\n', 4)
    if end == -1:
        return fallback
    m = _FM_NAME_RE.search(text[4:end])
    return m.group(1).strip().strip('"\'') if m else fallback


def _vault_projects(vault: Path) -> list[dict]:
    projects_dir = Path(vault) / 'projects'
    if not projects_dir.is_dir():
        return []
    out: list[dict] = []
    for note in sorted(projects_dir.glob('*.md')):
        try:
            head = note.read_text(encoding='utf-8', errors='replace')[:1200]
        except OSError:
            continue
        name = _extract_fm_name(head, note.stem)
        keys = {norm_slug(note.stem), squash(note.stem), norm_slug(name), squash(name)}
        out.append({'slug': note.stem, 'name': name, 'path': note, 'keys': {k for k in keys if k}})
    return out


def resolve_project_note(vault: Path | None, text: str, *, aliases: dict[str, str] | None = None) -> dict | None:
    """Resolve a project name or raw voice prompt to its vault projects/<slug>.md entry."""
    if vault is None or not (text or '').strip():
        return None
    projects = _vault_projects(vault)
    if not projects:
        return None
    table = aliases if aliases is not None else load_voice_aliases(vault)
    normalized = normalize_voice_text(text, table)

    q_slug, q_sq = norm_slug(normalized), squash(normalized)
    for proj in projects:
        if q_slug in proj['keys'] or q_sq in proj['keys']:
            return {'slug': proj['slug'], 'name': proj['name'], 'path': proj['path']}

    words = _WORD_RE.findall(normalized)
    candidates = [w for w in words if squash(w) not in _COMMON_WORDS and squash(w) not in PLATFORM_TOPICS]
    bigrams = [f'{words[i]}-{words[i + 1]}' for i in range(len(words) - 1)]
    for token in bigrams + candidates:
        ts, tq = norm_slug(token), squash(token)
        if not tq or len(tq) < 4:
            continue
        for proj in projects:
            if ts in proj['keys'] or tq in proj['keys']:
                return {'slug': proj['slug'], 'name': proj['name'], 'path': proj['path']}

    best: tuple[float, dict] | None = None
    for token in candidates:
        tq = squash(token)
        if len(tq) < 5:
            continue
        tp = phonetic(tq)
        for proj in projects:
            ps = squash(proj['slug'])
            if len(ps) < 5:
                continue
            dist = levenshtein(tq, ps)
            sim = trigram_sim(tq, ps)
            score = (0.9 - dist * 0.1) if (tp and tp == phonetic(ps) and dist <= 2) else (sim if (dist <= 1 or (dist <= 2 and sim >= 0.45)) else 0.0)
            if score >= 0.45 and (best is None or score > best[0]):
                best = (score, proj)
    if best is None:
        return None
    proj = best[1]
    return {'slug': proj['slug'], 'name': proj['name'], 'path': proj['path']}
