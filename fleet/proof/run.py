"""fleet prove: what of the harness earns its place, on the user's own past requests.

  fleet prove                      the plain model against this harness, 5 runs of each case
  fleet prove --parts              also this harness minus each part: a part that does not help can go
  fleet prove --only a,b --runs 3 --model M --use plain,fleet,no-skills --out DIR      (without --only: 20 cases, the newest of every kind; --most 50)
  fleet prove table DIR [--by kind]
A case is a folder: job.json, home/ or repo snapshots (the start), setup.sh, check.py (exit 0: what they complained about is not there),
good/ and bad/ (known results). Cases under sealed/ count only in totals. Runs are kept: the same command goes on where it stopped."""
import argparse, collections, itertools, json, math, os, random, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .. import case as cases
from ..store import HOME, read, read_json, state_dir
from . import arms, room
from .judge import settle

HERE = Path(__file__).resolve().parent
MODEL = os.environ.get('FLEET_PROVE_MODEL', 'gemini-4-neon-medium')
home = lambda p: Path(str(p).replace('~', str(HOME), 1))


def parse(path):
    """The last words, tokens, steps and tool calls in Antigravity's event stream."""
    text, names, use, steps = '', collections.Counter(), {}, 0
    for line in read(path).splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if e.get('event') == 'result': r = e.get('result') or e; text = r.get('response') or text; use = r.get('usage') or use
        s = e.get('step_update') or {}
        if s.get('state') == 'DONE': steps += s.get('step_type') == 'agent_response'; names.update([s.get('tool_name') or 'tool'] if s.get('step_type') == 'tool' else [])
    return {'reply': text if isinstance(text, str) else json.dumps(text), 'in': use.get('input_tokens', 0), 'out': use.get('output_tokens', 0), 'cached': use.get('cache_read_tokens', 0), 'steps': steps, 'tools': sum(names.values()), 'names': dict(names)}


def ground(job, arm, folder, tag='start'):
    """The home folder of a run, bottom to top: the harness, the memory as it stood that day, the case's own files."""
    spec = read_json(job / 'job.json'); homes, config = [], None
    if arm not in ('plain', 'none'):
        homes, config = [folder / arm / 'home'], folder / arm / 'config'
        if not (folder / arm / 'no-memory').exists(): homes.append(arms.memory(None if spec.get('asof') == 'now' else spec.get('asof'), folder / '_days'))
    laid = cases.lay(job, tag)
    return spec, homes + [d for d in (laid, job / 'home') if d and d.is_dir()], config


def inside(run, homes, spec, script, name, seconds, **kw):
    """Run one of the case's own scripts in the room, without internet."""
    code, _ = room.go(room.room(run, homes, kw.pop('cwd', HOME), script, agy=False, net=False, ro=[home(p) for p in spec.get('ro', [])], env=kw.pop('env', spec.get('env')), **kw), run / f'{name}.out', run / f'{name}.err', seconds)
    return code, (read(run / f'{name}.out') + read(run / f'{name}.err')).strip()[-600:]


def setup(job, run, homes, spec):
    if not (job / 'setup.sh').exists(): return
    code, why = inside(run, homes, spec, ['bash', '/tmp/setup.sh'], 'setup', 180, binds=[(job / 'setup.sh', '/tmp/setup.sh')])
    if code != 0: raise RuntimeError('setup: ' + why)


def check(job, run, homes, spec, seconds, wait=None, judged=True):
    """The case's own check; questions it leaves for eyes go to the judge."""
    out = run / 'checked'; shutil.rmtree(out, ignore_errors=True); out.mkdir()
    for f in ('reply.txt', 'events.jsonl'): (run / f).touch()
    env = {**spec.get('env', {}), 'JOB_REPLY': '/tmp/job/reply.txt', 'JOB_EVENTS': '/tmp/job/events.jsonl', 'JOB_SECONDS': seconds, 'JOB_START': '/tmp/start', 'JOB_OUT': '/tmp/out'}
    binds = [(job / 'check.py', '/tmp/check/check.py'), (HERE / 'see.py', '/tmp/check/see.py'), (HERE / 'see.py', '/tmp/check/look.py'), (run / 'reply.txt', '/tmp/job/reply.txt'), (run / 'events.jsonl', '/tmp/job/events.jsonl')]
    start = cases.lay(job, 'start') or job / 'home'
    if start.is_dir(): binds.append((start, '/tmp/start'))
    if (job / 'hidden').is_dir(): binds.append((job / 'hidden', '/tmp/check/hidden'))
    code, why = inside(run, homes, spec, ['python3', '-B', '/tmp/check/check.py'], 'check', 420, cwd=home(spec.get('cwd', '~')), env=env, binds=binds, rw=[(out, '/tmp/out')])
    return settle(out, wait) if judged and code == 0 and (out / 'judge.json').exists() else (code == 0, why)


def one(job, arm, n, model, out, folder):
    """One run and its check. Whatever goes wrong here is this run's own error, never the end of the others."""
    try: return attempt(job, arm, n, model, out, folder)
    except Exception as e: return {'job': job.name, 'arm': arm, 'n': n, 'model': model, 'sealed': job.parent.name == 'sealed', 'error': f'{type(e).__name__}: {e}'}


def attempt(job, arm, n, model, out, folder):
    run = out / arm / job.name / str(n); done = read_json(run / 'result.json')
    if done: return done
    room.clear(run); run.mkdir(parents=True); who = {'job': job.name, 'arm': arm, 'n': n, 'model': model, 'sealed': job.parent.name == 'sealed'}
    spec, homes, config = ground(job, arm, folder); ask = (spec['before'].rstrip() + '\n\n' if spec.get('before') else '') + spec['ask']
    try: setup(job, run, homes, spec)
    except RuntimeError as e: return {**who, 'error': str(e)}
    if model.startswith('claude'): from . import claude; talk = claude.talk
    else: talk = agy
    for again in range(4):
        code, seconds, stats = talk(run, homes, home(spec.get('cwd', '~')), ask, model, config, spec)
        if stats['reply'] or stats['tools'] or code == 'timeout': break
        time.sleep(20 * (again + 1))
    else: return {**who, 'error': 'the model did not answer: ' + read(run / 'stderr.txt')[-300:]}
    if code in (137, -9): return {**who, 'error': 'killed from outside, most likely out of memory: play fewer at once; the same command plays it again'}
    (run / 'reply.txt').write_text(stats.pop('reply')); ok, why = check(job, run, homes, spec, seconds)
    r = {**who, 'kind': spec.get('kind', ''), 'pass': bool(ok), 'why': why, 'exit': code, 'seconds': seconds, **stats, **({'error': 'judge: ' + why} if ok is None else {})}
    (run / 'result.json').write_text(json.dumps(r)); room.clear(run / 'wk')
    return r


def agy(run, homes, cwd, ask, model, config, spec):
    argv = ['agy', '--no-server', '-p', ask, '--model', model, '--output-format', 'stream-json', '--dangerously-skip-permissions']
    env = {'HARNESS_NO_HINDSIGHT': 1, **spec.get('env', {})}
    code, seconds = room.go(room.room(run, homes, cwd, argv, config=config, env=env, ro=[home(p) for p in spec.get('ro', [])]), run / 'events.jsonl', run / 'stderr.txt', int(spec.get('minutes', 12)) * 60)
    return code, seconds, parse(run / 'events.jsonl')


def known(job, out, tag, wait=None, judged=True):
    """(the check's answer, why) about a result the case came with. No answer: it has none like that, or nobody judged its pictures."""
    have = (job / tag).is_dir() or any(r.get(tag) for r in read_json(job / 'job.json').get('repos', []))
    if tag != 'nothing' and not have: return None, 'MISSING'
    run = out / job.name / tag; room.clear(run); run.mkdir(parents=True); spec, homes, _ = ground(job, 'plain', out, tag if have else 'start'); setup(job, run, homes, spec)
    if (job / tag / 'home').is_dir(): shutil.copytree(job / tag / 'home', run / 'up', dirs_exist_ok=True, symlinks=True)
    if (job / tag / 'apply.sh').exists():
        code, why = inside(run, homes, spec, ['bash', '/tmp/apply.sh'], 'apply', 180, binds=[(job / tag / 'apply.sh', '/tmp/apply.sh')])
        if code != 0: raise RuntimeError('apply: ' + why)
    if (job / tag / 'reply.txt').exists(): shutil.copyfile(job / tag / 'reply.txt', run / 'reply.txt')
    return check(job, run, homes, spec, 60, wait, judged)


def vet(job, out, wait=None):
    """A case is a test when its good result passes and both the bad one and doing nothing fail."""
    def look(tag, want):
        try: ok, why = known(job, out, tag, wait)
        except RuntimeError as e: return f'{tag}: {e}'
        if ok is None: return f'{tag}: MISSING' if why == 'MISSING' else f'{tag}: LATER, the pictures were not judged'
        return f"{tag}: {'right' if ok == want else 'WRONG'} ({'passes' if ok else 'fails'}) {why[:260]!r}"
    with ThreadPoolExecutor(3) as pool: return list(pool.map(lambda x: look(*x), (('good', True), ('bad', False), ('nothing', False))))


def fit(jobs, out, workers=8):
    """The cases whose check can do its work here. One that fails the case's own good result (a program it needs is gone) would be a miss for everybody, and in a sealed case nobody would see it."""
    done = read_json(out / '_fit.json', {})
    def look(job):
        try: ok, why = (True, '') if done.get(job.name) else known(job, out / '_fit', 'good', judged=False)
        except RuntimeError as e: ok, why = False, str(e)
        return ok is not False, why
    with ThreadPoolExecutor(workers) as pool: seen = list(pool.map(look, jobs))
    for job, (ok, why) in zip(jobs, seen):
        if not ok: print('Left out, its check fails its own good result here:', '(a sealed case)' if job.parent.name == 'sealed' else f'{job.name}: {why[-200:]}')
    room.clear(out / '_fit'); (out / '_fit.json').write_text(json.dumps({j.name: True for j, (ok, _) in zip(jobs, seen) if ok})); return [j for j, (ok, _) in zip(jobs, seen) if ok]


def sure(k, n, z=1.96):
    """Where the true share lies, 19 times in 20 (Wilson)."""
    if not n: return 0, 1
    p = k / n; d = 1 + z * z / n; m = (p + z * z / 2 / n) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d
    return max(0, m - h), min(1, m + h)


def cost(r): return (r['in'] + .1 * r['cached'] + 6 * r['out']) / 1e6  # one unit is a million fresh input tokens; cached a tenth, output six times, as the big plans weigh them


def table(out, by='job'):
    every = [r for r in (read_json(p) for p in Path(out).glob('*/*/*/result.json')) if r]; good = [r for r in every if not r.get('error')]; use = sorted({r['arm'] for r in good}, key=lambda a: (a != 'plain', a != 'fleet', a))
    name = lambda r: '(sealed)' if r.get('sealed') else r[by]; keys = sorted({name(r) for r in good}); w = max(map(len, [*keys, 'cost/right'])); of = lambda a, k=None: [r for r in good if r['arm'] == a and k in (None, name(r))]
    print(' ' * w, *[f'{a:>12}' for a in use])
    for k in keys: print(f'{k:<{w}}', *[(f"{sum(r['pass'] for r in x)}/{len(x)}" if (x := of(a, k)) else '-').rjust(12) for a in use])
    lines = {'right': lambda x: f"{100 * sum(r['pass'] for r in x) / len(x):.0f}%", 'range': lambda x: '-'.join(f'{100 * v:.0f}' for v in sure(sum(r['pass'] for r in x), len(x))), 'runs': lambda x: str(len(x)),
             'seconds': lambda x: f"{sorted(r['seconds'] for r in x)[len(x) // 2]:.0f}", 'cost': lambda x: f'{sum(map(cost, x)) / len(x):.3f}', 'cost/right': lambda x: f"{sum(map(cost, x)) / max(1, sum(r['pass'] for r in x)):.3f}"}
    for label, f in lines.items(): print(f'{label:<{w}}', *[f(of(a)).rjust(12) for a in use])
    if len(every) > len(good): print(len(every) - len(good), 'runs did not count:', next(r['error'] for r in every if r.get('error'))[:200])


def find(only=''):
    want = [x for x in only.split(',') if x]; return [p.parent for p in sorted(cases.root().rglob('job.json')) if '.' not in p.parent.name and (p.parent.name in want if want else read_json(p, {}).get('checked') is not False)]


def pick(jobs, most):
    """The newest of every kind in turn: a year of corrections is too many to play again each time."""
    kinds = {}
    for j in sorted(jobs, key=lambda j: j.name, reverse=True): kinds.setdefault((j.parent.name == 'sealed', read_json(j / 'job.json', {}).get('kind')), []).append(j)
    turns = [j for row in itertools.zip_longest(*kinds.values()) for j in row if j]; return sorted(turns[:most], key=lambda j: j.name)


def play(jobs, use, runs, model, out, folder, workers=8, quiet=False):
    todo = [(j, a, n) for n in range(runs) for j in jobs for a in use]; random.Random(1).shuffle(todo); got = []
    with ThreadPoolExecutor(workers) as pool:
        for r in pool.map(lambda t: one(t[0], t[1], t[2], model, out, folder), todo):
            got.append(r)
            if not quiet and not r.get('sealed'): print(r['arm'], r['job'], r['n'], r.get('error') or ('ok' if r['pass'] else 'MISS ' + r['why'][:140].replace('\n', ' ')), r.get('seconds', ''), flush=True)
    return got


def main(argv):
    if argv[:1] == ['rule']: from . import rule; return rule.main(argv[1:])
    p = argparse.ArgumentParser(prog='fleet prove', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('what', nargs='*'); p.add_argument('--parts', action='store_true'); p.add_argument('--use', default='plain,fleet')
    p.add_argument('--runs', type=int, default=5); p.add_argument('--model', default=MODEL); p.add_argument('--only', default=''); p.add_argument('--out', type=Path); p.add_argument('--by', default='job'); p.add_argument('--most', type=int, default=20); p.add_argument('--workers', type=int, default=8); p.add_argument('--quiet', action='store_true'); o = p.parse_args(argv)
    if o.what[:1] == ['table']: table(o.what[1], o.by); return 0
    if room.missing(): print('fleet prove needs: ' + ', '.join(room.missing())); return 2
    out = (o.out or state_dir() / 'proof' / time.strftime('%Y-%m-%d')).resolve(); jobs = find(o.only) if o.only else pick(find(), o.most); use = o.use.split(',') + ([f'no-{x}' for x in arms.PARTS] if o.parts else [])
    os.nice(10)  # the user's own work goes first
    jobs = [j for j in jobs if read_json(j / 'job.json', {}).get('checked') != 'later' or cases.check(j.name, None) == 0]  # nobody could judge its pictures when it was made
    if not jobs: print('No cases yet: `fleet case` saves one from a correction.'); return 2
    out.mkdir(parents=True, exist_ok=True); jobs = fit(jobs, out, o.workers)
    for a in use:
        if a != 'plain' and not (out / '_arms' / a).is_dir(): arms.build(out / '_arms' / a, off=[a[3:]] if a.startswith('no-') else ())
    print(f'{len(jobs)} cases, {len(use)} harnesses, {o.runs} runs each on {o.model}: {out}'); play(jobs, use, o.runs, o.model, out, out / '_arms', o.workers, o.quiet); table(out, o.by)
    return 0