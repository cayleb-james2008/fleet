"""The user's own words in each chat, and how their projects stood when they typed them: one small private file per chat.

Two things read it: the memory cut (their words come back whole) and `fleet case` (what was asked, what they got, what they said
about it). Keys and tokens they paste are left out."""
import collections, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from .store import HOME, ROOT, safe, state_dir

SECRET = re.compile(r'\b(?:sk|pk|rk|ghp|gho|github_pat|xox[abp]|AIza|AKIA|whsec)[-_A-Za-z0-9]{16,}|(?<![\w/.-])(?=[\w+=-]*\d)(?=[\w+=-]*[A-Za-z])[\w+=-]{40,}(?![\w/.-])|-----BEGIN[\s\S]+?-----END[^\n]*')
PRIVATE = re.compile(r'(?:^|/)(?:\.env[^/]*|[^/]*(?:secret|credential|token)[^/]*|id_[a-z0-9]+|[^/]*\.(?:pem|key|p12|pfx|keystore))$', re.I)
CODE = re.compile(r'\.(?:[cm]?[jt]sx?|css|py|rs|go|md|html?|luau?|blood)$', re.I)  # in the project's history and only named like a secret: `tokens.css`
SMALL = 1_000_000
WRAP = re.compile(r'<(conversation-checkpoint|system-reminder|pasted_content|command-[a-z]+|local-command-[a-z]+)\b[^>]*>.*?</\1[^>]*>', re.S)


def plain(text): return WRAP.sub(' ', text).strip()  # what an app wraps around a message is not the user's words
def clean(text): return SECRET.sub('[key left out]', text)
def chat_file(chat): return state_dir() / 'words' / f'{safe(chat)}.jsonl'


def snapshot(repo):
    """The commit that holds this repo as it is now, new files too. Works on a copy of the index: nothing in the repo changes."""
    with tempfile.TemporaryDirectory(prefix='fleet-') as tmp:
        env = {**os.environ, 'GIT_INDEX_FILE': f'{tmp}/index', 'GIT_OPTIONAL_LOCKS': '0', **{f'GIT_{w}_{k}': v for w in ('AUTHOR', 'COMMITTER') for k, v in (('NAME', 'fleet'), ('EMAIL', 'fleet@localhost'))}}
        def git(*a, given=None): return subprocess.run(['git', '-C', str(repo), *a], input=given, capture_output=True, text=True, errors='surrogateescape', timeout=60, env=env).stdout.strip('\n')
        try:
            top = git('rev-parse', 'HEAD'); index = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--git-path', 'index'], capture_output=True, text=True, timeout=60).stdout.strip('\n')  # asked with our own GIT_INDEX_FILE set, git names that one
            index = Path(index) if os.path.isabs(index) else Path(repo) / index
            if index.exists(): shutil.copy2(index, env['GIT_INDEX_FILE'])  # with its time: git then looks inside a file changed in that same second
            git('add', '-u')
            if kept := [f for f in git('ls-files', '-z').split('\0') if PRIVATE.search(f) and not CODE.search(f)]: git('update-index', '--force-remove', '-z', '--stdin', given='\0'.join(kept) + '\0')
            new = [f for f in git('ls-files', '-o', '--exclude-standard', '-z').split('\0') if f and not PRIVATE.search(f) and (Path(repo) / f).is_file() and (Path(repo) / f).stat().st_size < SMALL][:500]
            if new: git('update-index', '--add', '-z', '--stdin', given='\0'.join(new) + '\0')
            tree = git('write-tree')
            return top if not tree or tree == git('rev-parse', 'HEAD^{tree}') else git('commit-tree', tree, '-p', top, '-m', 'as it stood when the user wrote')
        except (OSError, subprocess.SubprocessError): return ''


def files(repo, commit):
    """What a snapshot holds, whenever it was taken: two of the same files are the same."""
    return subprocess.run(['git', '-C', str(Path(repo).expanduser()), 'rev-parse', commit + '^{tree}'], capture_output=True, text=True, timeout=60).stdout.strip() or commit


def repo_of(path):
    path = Path(path).expanduser()
    return next((q for q in (path, *path.parents) if (q / '.git').exists() and q != HOME), None)


def flat(args):
    """The arguments of a call as the text a person would read, whatever way the app wrote them down."""
    if isinstance(args, str):
        try: args = json.loads(args)
        except ValueError: return args
    return '\n'.join(map(flat, args.values() if isinstance(args, dict) else args)) if isinstance(args, (dict, list)) else str(args)


def touched(did):
    """The repos an agent worked in, from the paths in its tool calls, the most used first."""
    paths = collections.Counter(re.findall(r'(?<![\w.:/~])~?(?:/[\w.+@-]+){2,}', '\n'.join(flat(args) for _, args in did))); found = collections.Counter()
    for path, n in paths.most_common(200):
        if repo := repo_of(path): found[repo] += n
    return [repo for repo, _ in found.most_common(3)]


def head_at(repo, ms):
    """The commit a repo stood on at that moment, for one nobody took a snapshot of."""
    return subprocess.run(['git', '-C', str(repo), 'rev-parse', '-q', '--verify', f"HEAD@{{{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ms / 1000))}}}"], capture_output=True, text=True).stdout.strip()


def add(chat, row):
    f = chat_file(chat); f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(os.open(f, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), 'a', encoding='utf-8') as h: h.write(json.dumps(row, ensure_ascii=False) + '\n')


def keep(chat, text, cwd, places=(), got='', now=None):
    """Write the message down at once, with the reply it answers; the snapshots follow beside the chat, which never waits for them.
    A follow-up seldom names its project ("no, the other one"): the repos this chat worked in before are looked at again."""
    before = [repo for row in reversed(load(chat_file(chat))) for repo in row['at']]
    row = {'t': int((now or time.time()) * 1000), 'text': clean(text)[:20000], 'cwd': str(cwd), **({'got': clean(got)[-6000:]} if got else {})}; add(chat, row)
    repos = list(dict.fromkeys(str(r) for r in (*map(repo_of, [cwd, *places]), *before) if r))[:3]
    if repos: subprocess.Popen([sys.executable, '-I', '-c', f'import sys; sys.path.insert(0, {str(ROOT)!r}); from fleet.words import later; later({str(chat)!r}, {row["t"]}, {repos!r})'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def later(chat, t, repos):
    os.nice(10); add(chat, {'of': t, 'at': {r: snapshot(r) for r in repos}})


def load(f):
    """The messages of one chat, oldest first, each with the snapshots taken then."""
    rows, at = [], {}
    try: lines = Path(f).read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError: return []
    for line in lines:
        try: r = json.loads(line)
        except ValueError: continue
        if not isinstance(r, dict): continue
        if 'of' in r:
            of = r.get('of')
            if isinstance(of, (int, float, str)) and not isinstance(of, bool) and isinstance(r.get('at'), dict): at[of] = r['at']
        elif isinstance(r.get('text'), str) and isinstance(r.get('t'), (int, float)):
            rows.append(r)
    return [{**r, 'at': at.get(r['t'], {})} for r in rows]


def cut(text, n): return text if len(text) <= n else text[:n * 2 // 3].rstrip() + ' […] ' + text[-(n // 3):].lstrip()


def told(rows, room=7000):
    """What they said, for after a memory cut: the biggest ask whole, then the latest messages that fit, oldest first."""
    if not rows: return ''
    big = max(rows, key=lambda r: len(r['text'])); size = {id(big): min(len(big['text']), room - 1500)}; left = room - size[id(big)]
    for r in reversed(rows):
        if r is big or len(r['text']) < 4: continue
        n = min(len(r['text']), 900)
        if n > left: break
        size[id(r)] = n; left -= n
    return '\n\n'.join(f"[{time.strftime('%d %b %H:%M', time.localtime(r['t'] / 1000))}] {cut(r['text'], size[id(r)] + 8)}" for r in rows if id(r) in size)


def find(part):
    """(messages, index) of the latest message in any chat that holds these words."""
    plain = lambda t: ' '.join(re.findall(r'\w+', t.lower())); want = plain(part); best = None
    for f in sorted((state_dir() / 'words').glob('*.jsonl'), key=lambda f: -f.stat().st_mtime)[:80]:
        rows = load(f)
        for i in range(len(rows) - 1, -1, -1):
            if want and want in plain(rows[i]['text']):
                if best is None or rows[i]['t'] > best[0][best[1]]['t']: best = (rows, i)
                break
    return best