"""fleet case: a correction from the user becomes a test, in the same chat.

  fleet case "a few of their exact words" [--ask 2] [--kind look]
        saves what they had asked, what they got and what they said about it, with their projects as they stood at both moments
        (--ask 2: the request before the last one; kinds: look works misread missing overreach proof chore)
  fleet case check NAME     after the fix: the check fails on what they got and on no work at all, and passes on the fix
  fleet case list
Cases stay on this computer. `fleet prove` replays them against the harness."""
import argparse, ast, fcntl, json, re, shutil, subprocess, sys, time
from pathlib import Path
from . import words
from .store import HOME, read_json, short, state_dir

CHECK = '''"""They asked, got it, and said: {said}
Exit 0 only when that is no longer true of the result AND the request is done. Test what they would see or do (run it, open it, click
it, read the reply), not names of functions or files the request does not give: any sound solution must pass. It runs again months from
now: work dates out from today."""
import sys; sys.path.insert(0, '/tmp/check'); from see import *
{where}# need(condition, 'what is wrong')   sh('command').stdout   REPLY: the last message to the user
# with page(serve(WORK) + 'index.html', 1700, 1390) as p: text = p.inner_text('body'); shot(p, 'a.png')    # a page: open it, read what it shows
# ask('a yes/no question only eyes or a reader can answer', 'yes', images=['a.png'] or text=REPLY)
fail('this check is not written yet')
'''


def root(): return state_dir() / 'cases'
def slug(text): return '-'.join(re.findall(r'[a-z0-9]+', text.lower())[:5])[:40] or 'case'
def day(ms): return time.strftime('%Y-%m-%d', time.localtime(ms / 1000))
def git(repo, *a): return subprocess.run(['git', '-C', str(repo), *a], capture_output=True, text=True)


def pin(repo, case, tag, commit):
    """A ref of our own keeps the snapshot from being cleaned up; a normal push never sends it."""
    if commit: git(repo, 'update-ref', f'refs/fleet/{case}/{tag}', commit)


def new(said, back, kind):
    got = words.find(said)
    if not got: raise SystemExit('No message of theirs holds these words. Give a few of them exactly as typed.')
    rows, i = got
    if not i:  # words quoted from memory can be in the first request too ("price is cut off" / "price is still cut off"): then the later message that has them all
        has = lambda t: set(re.findall(r'\w+', t.lower())); i = next((k for k in range(len(rows) - 1, 0, -1) if has(said) <= has(rows[k]['text'])), 0)
    asks = [k for k in range(i) if len(rows[k]['text']) > 15]
    if len(asks) < back: raise SystemExit('There is no earlier request in this chat to replay.')
    a, c = rows[asks[-back]], rows[i]; base = f"{day(c['t'])}-{slug(c['text'])}"; name, n = base, 2
    while (root() / name).exists(): name, n = f'{base}-{n}', n + 1
    d = root() / name; d.mkdir(parents=True, mode=0o700); repos = []
    for repo in dict.fromkeys([*a['at'], *c['at']]):  # one the agent found by itself is known from their second message on
        start = a['at'].get(repo) or words.head_at(repo, a['t']); bad = c['at'].get(repo) or words.snapshot(repo)
        if not bad: continue  # a folder with .git but no history holds nothing to go back to
        pin(repo, name, 'start', start); pin(repo, name, 'bad', bad)
        repos.append({'path': short(repo), 'start': start, 'bad': bad})
    if c.get('got'): (d / 'bad').mkdir(); (d / 'bad/reply.txt').write_text(c['got'])
    spec = {'ask': a['text'], 'complaint': c['text'], 'kind': kind, 'cwd': short(a.get('cwd') or HOME), 'asof': day(a['t']), 'minutes': 12, 'checked': False, 'repos': repos}
    (d / 'job.json').write_text(json.dumps(spec, indent=1, ensure_ascii=False) + '\n'); (d / 'check.py').write_text(CHECK.format(said=json.dumps(c['text'][:400], ensure_ascii=False), where=f"WORK = HOME / {repos[0]['path'].removeprefix('~/')!r}  # the result\n" if repos else "# HOME / 'Work/...': the result\n"))
    print(f"Saved in {short(d)}\nThe request it replays: {a['text'][:300]!r}")
    for r in repos: print(f"{r['path']}: at the request {r['start'][:9]}, what they got {r['bad'][:9]}")
    if c.get('got'): print(f'The reply they got: {short(d)}/bad/reply.txt. Is the reply itself what was wrong, put the one you will send now in {short(d)}/good/reply.txt')
    if not repos and not c.get('got'): print(f'No project folder was seen. Put what the work started from in {short(d)}/home/, what they got in {short(d)}/bad/home/ and the fixed one in good/home/.')
    print(f"""Next: fix what they said. Then finish {short(d)}/check.py; it runs in a sealed copy of their home and has what it needs: page(serve(WORK) + 'index.html') opens a page,
p.inner_text('body') reads it, shot(p, 'a.png') and ask('question', 'yes', images=['a.png']) are for what only eyes can tell, sh('command').stdout runs something, REPLY is your last message. Then: fleet case check {name}""")


def lay(job, tag):
    """The home folder of a case at one moment (`start`, `bad`, `good`), rebuilt from the snapshots: only history up to then."""
    spec = read_json(job / 'job.json'); out = job / f'.{tag}'
    if not isinstance(spec, dict) or not isinstance(spec.get('repos'), list) or not spec['repos']: return None
    mark = json.dumps([r.get(tag) for r in spec['repos'] if isinstance(r, dict)])
    with open(job / f'.{tag}.lock', 'w') as lock:  # several runs of a case start at once
        fcntl.flock(lock, fcntl.LOCK_EX); return build(spec, tag, out, mark)


def build(spec, tag, out, mark):
    if (out / '.of').exists() and (out / '.of').read_text() == mark: return out / 'home'
    shutil.rmtree(out, ignore_errors=True)
    for r in spec['repos']:
        if not isinstance(r, dict) or not isinstance(r.get('path'), str) or not r['path']:
            raise RuntimeError('invalid repo entry in job.json')
        commit = r.get(tag) or r.get('start')
        if not commit: continue
        dst = out / 'home' / r['path'].removeprefix('~/').lstrip('/'); dst.mkdir(parents=True); src = Path(r['path']).expanduser()
        git(dst, 'init', '-q', '-b', 'main'); done = git(dst, 'fetch', '-q', '--depth', '50', f'file://{src}', commit)
        if done.returncode: git(src, 'config', '--get', 'uploadpack.allowAnySHA1InWant'); done = subprocess.run(['git', '-c', 'uploadpack.allowAnySHA1InWant=true', '-C', str(dst), 'fetch', '-q', '--depth', '50', '--upload-pack', 'git -c uploadpack.allowAnySHA1InWant=true upload-pack', f'file://{src}', commit], capture_output=True, text=True)
        if done.returncode: raise RuntimeError(f"cannot rebuild {r['path']}: {done.stderr[-300:]}")
        git(dst, 'reset', '-q', '--hard', commit); (dst / '.git/FETCH_HEAD').unlink(missing_ok=True)
    out.mkdir(exist_ok=True); (out / '.of').write_text(mark)
    return out / 'home'


def own_names(d, spec):
    """What only this one fix has and the check leans on (an id, a class, a function, its own code or wording): another sound fix would fail."""
    repos = [r for r in (spec.get('repos') or []) if isinstance(r, dict)]
    added = '\n'.join(git(Path(r['path']).expanduser(), 'diff', '-U0', r.get('start') or r.get('bad', ''), r['good']).stdout for r in repos if r.get('good') and r.get('path'))
    before = ' '.join(x for x in (spec.get('ask'), spec.get('complaint')) if isinstance(x, str))
    named = re.findall(r'''(?:\b(?:id|class|className|name)|data-[\w-]+)=["'{`]+([\w -]+)|\b(?:def|function|const|let|var)\s+(\w+)|getElementById\(["'](\w+)''', '\n'.join(re.findall(r'(?m)^\+.*$', added)))
    new = {w for m in named for part in m for w in part.split() if len(w) > 3}
    had = lambda w: re.search(rf'(?i){re.escape(w)}', before) or any(git(Path(r['path']).expanduser(), 'grep', '-qF', w, r.get('start') or r.get('bad', '')).returncode == 0 for r in repos if r.get('path'))
    try: tree = ast.parse((d / 'check.py').read_text())
    except SyntaxError: return []  # the run itself says so
    if ast.get_docstring(tree, clean=False) is not None: tree.body.pop(0)
    told = {id(x) for n in ast.walk(tree) for y in ([n.msg] if isinstance(n, ast.Assert) else n.args[n.func.id == 'need':] if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('need', 'print', 'ask', 'exit') else []) if y for x in ast.walk(y)}  # what it says when it fails
    said = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in told]
    names = {w for w in new if any(re.search(rf'(?<![\w-]){re.escape(w)}(?![\w-])', s) for s in said)}
    lines = {s for s in said if len(s) > 5 and re.search(r'[\s(){}=;$<>]', s.strip()) and s in added}
    return sorted(w for w in names | lines if not had(w))


def check(name, wait=75):
    """wait: seconds for the judge, because the user is waiting for the answer in this chat."""
    d = root() / name; spec = read_json(d / 'job.json')
    if not isinstance(spec, dict): raise SystemExit(f'No valid case {name}. `fleet case list` shows them.')
    repos = spec.get('repos', [])
    if not isinstance(repos, list) or not all(isinstance(r, dict) for r in repos): raise SystemExit(f'Case {name} has an invalid repos list in job.json.')
    for r in repos if wait else ():  # later on, the project has moved
        if not r.get('path'): continue
        r['good'] = words.snapshot(Path(r['path']).expanduser()); pin(Path(r['path']).expanduser(), name, 'good', r['good'])
    (d / 'job.json').write_text(json.dumps(spec, indent=1, ensure_ascii=False) + '\n')
    if repos and all(r.get('path') and r.get('good') and r.get('bad') and words.files(r['path'], r['good']) == words.files(r['path'], r['bad']) for r in repos) and not (d / 'good').is_dir(): print('Nothing in the project has changed since they came back: fix it first.'); return 1
    if own := own_names(d, spec):
        print(f"Not a test yet: check.py looks for {', '.join(map(repr, own[:6]))}, which only this fix has; another good fix would fail. Use the result as they would and look at what comes out: open the page and read the number, click it, run the program, or let a picture be judged (ask)."); return 1
    from .proof import run
    res = run.vet(d, state_dir() / 'proof' / 'vet', wait)
    tok = lambda x, w: ': ' in x and x.split(': ', 1)[1].startswith(w)
    right = all(tok(x, 'right') for x in res); later = not right and all(tok(x, 'right') or tok(x, 'LATER') for x in res); spec['checked'] = 'later' if later else right
    (d / 'job.json').write_text(json.dumps(spec, indent=1, ensure_ascii=False) + '\n')
    print('\n'.join(res) + ('\nThis correction is a test now.' if right else '\nSaved as a test. Nobody could judge its pictures right now: `fleet prove` does it before the case counts. Go on.' if later else '\nNot a test yet: mend check.py (or the good/bad result) and run this again.'))
    return 0 if right or later and wait else 1


def main(argv):
    p = argparse.ArgumentParser(prog='fleet case', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('what', nargs='*'); p.add_argument('--ask', type=int, default=1); p.add_argument('--kind', default='works'); o = p.parse_args(argv)
    if not o.what or o.what == ['list']:
        for f in sorted(root().glob('*/job.json')):
            if f.parent.name.startswith('.'): continue
            j = read_json(f)
            if not isinstance(j, dict): print(f'{f.parent.name}: unreadable job.json'); continue
            said = j.get('complaint') if isinstance(j.get('complaint'), str) else ''
            print(f"{f.parent.name}: {'test' if j.get('checked') is True else 'pictures to be judged' if j.get('checked') == 'later' else 'NO CHECK YET'} · {said[:110]!r}")
        return 0
    if o.what[0] == 'check' and len(o.what) == 2: return check(o.what[1])
    return new(' '.join(o.what), o.ask, o.kind)