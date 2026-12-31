"""Eyes and a reader for what a script cannot decide. A check leaves OUT/judge.json: a list of questions, each about his own
complaint, with the answer that means it is not there: {"ask": "...", "want": "yes|no", "images": ["a.png"], "text": "..."}.
Two model families vote on every question, and a third voice when they differ; the majority counts. The judge never learns which harness did the work."""
import json, re, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..store import HOME, read
from . import room
PANEL = ('gemini-4-neon-high', 'gemini-4-carbon-high', 'gemini-4-neon-high')

def vote(q, folder, model, where, until=None):
    left = lambda: until - time.monotonic() if until else 999
    imgs = [Path(i).name for i in q.get('images', [])]
    t = 'You check one thing about a finished piece of work. Judge only what you are asked, strictly and literally, from what is in front of you.\n'
    if imgs: t += 'First open and look at every one of these pictures with your file viewing tool: ' + ', '.join(f'/tmp/look/{i}' for i in imgs) + '\n'
    if q.get('text'): t += 'The text to judge stands between the lines.\n----------\n' + q['text'][:24000] + '\n----------\n'
    t += '\nQuestion: ' + q['ask'] + '\n\nReply with only this JSON: {"answer": "yes" or "no", "because": "at most 25 words, what you saw"}'
    for n in range(4):
        if left() < 5: break
        if n and 'carbon' in model: model = 'gemini-4-neon-medium'  # the second family is sometimes stuck: another voice instead of none
        run = where / f'{model}-{time.monotonic_ns()}'; run.mkdir(parents=True)
        room.go(room.room(run, [], HOME, ['agy', '--no-server', '-p', t, '--model', model, '--output-format', 'json', '--dangerously-skip-permissions'], binds=[(folder, '/tmp/look')] if imgs else []), run / 'o', run / 'e', max(5, min(left(), 75 if 'carbon' in model else 110)))
        try:
            r = json.loads((run / 'o').read_text())['response']; j = json.loads(re.search(r'\{[^{}]*"answer"[^{}]*\}', r, re.S).group(0)); a = str(j['answer']).strip().lower()
            if a in ('yes', 'no'): return a, str(j.get('because', ''))[:200]
        except Exception:
            if until and re.search(r'(?i)quota|limit reached|exhausted|sign in|permission denied', read(run / 'o') + read(run / 'e')): break  # no use in waiting
            time.sleep(max(0, min(left(), 8 * (n + 1))))
    return None, 'the judge gave no answer'

def settle(folder, wait=None):
    """(True | False | None, why): all questions must come out as wanted. None: nobody answered (within `wait` seconds, when somebody waits for it)."""
    until = time.monotonic() + wait if wait else None
    qs = json.loads((Path(folder) / 'judge.json').read_text()); why = []; good = True; where = Path(folder).parent / 'votes'; shutil.rmtree(where, ignore_errors=True)
    def ask(q):
        with ThreadPoolExecutor(2) as two: v = [g for g in two.map(lambda m: vote(q, folder, m, where, until), PANEL[:2]) if g[0]]
        return v if len(v) == 2 and v[0][0] == v[1][0] else v + [g for g in [vote(q, folder, PANEL[2], where, until)] if g[0]]  # two that agree decide it
    with ThreadPoolExecutor(6) as p: got = list(p.map(ask, qs))
    for q, v in zip(qs, got):
        if len(v) < 2: return None, 'the judge did not answer'
        yes = sum(a == 'yes' for a, _ in v); ans = 'yes' if yes * 2 > len(v) else 'no'; ok = ans == q['want']; good &= ok
        why.append(f"{'ok' if ok else 'NOT OK'} [{yes}/{len(v)} yes, want {q['want']}] {q['ask'][:90]} :: " + next((b for a, b in v if a == ans), ''))
    shutil.rmtree(where, ignore_errors=True)
    return good, '\n'.join(why)