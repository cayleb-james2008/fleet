"""Eyes and a reader for what a script cannot decide. A check leaves OUT/judge.json: a list of questions, each about his own
complaint, with the answer that means it is not there: {"ask": "...", "want": "yes|no", "images": ["a.png"], "text": "..."}.
Three votes from two model families per question; the majority counts. The judge never learns which harness did the work."""
import json, re, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..store import HOME
from . import room
PANEL = ('gemini-4-neon-high', 'gemini-4-carbon-high', 'gemini-4-neon-high')

def vote(q, folder, model, where):
    imgs = [Path(i).name for i in q.get('images', [])]
    t = 'You check one thing about a finished piece of work. Judge only what you are asked, strictly and literally, from what is in front of you.\n'
    if imgs: t += 'First open and look at every one of these pictures with your file viewing tool: ' + ', '.join(f'/tmp/look/{i}' for i in imgs) + '\n'
    if q.get('text'): t += 'The text to judge stands between the lines.\n----------\n' + q['text'][:24000] + '\n----------\n'
    t += '\nQuestion: ' + q['ask'] + '\n\nReply with only this JSON: {"answer": "yes" or "no", "because": "at most 25 words, what you saw"}'
    for n in range(4):
        if n and 'carbon' in model: model = 'gemini-4-neon-medium'  # the second family is sometimes stuck: another voice instead of none
        run = where / f'{model}-{time.monotonic_ns()}'; run.mkdir(parents=True)
        room.go(room.room(run, [], HOME, ['agy', '--no-server', '-p', t, '--model', model, '--output-format', 'json', '--dangerously-skip-permissions'], binds=[(folder, '/tmp/look')] if imgs else []), run / 'o', run / 'e', 75 if 'carbon' in model else 110)
        try:
            r = json.loads((run / 'o').read_text())['response']; j = json.loads(re.search(r'\{[^{}]*"answer"[^{}]*\}', r, re.S).group(0)); a = str(j['answer']).strip().lower()
            if a in ('yes', 'no'): return a, str(j.get('because', ''))[:200]
        except Exception: time.sleep(8 * (n + 1))
    return None, 'the judge gave no answer'

def settle(folder):
    """(True | False | None, why): all questions must come out as wanted."""
    qs = json.loads((Path(folder) / 'judge.json').read_text()); why = []; good = True; where = Path(folder).parent / 'votes'; shutil.rmtree(where, ignore_errors=True)
    with ThreadPoolExecutor(6) as p: got = list(p.map(lambda x: vote(x[0], folder, x[1], where), [(q, m) for q in qs for m in PANEL]))
    for i, q in enumerate(qs):
        v = [g for g in got[i * len(PANEL):(i + 1) * len(PANEL)] if g[0]]
        if len(v) < 2: return None, 'the judge did not answer'
        yes = sum(a == 'yes' for a, _ in v); ans = 'yes' if yes * 2 > len(v) else 'no'; ok = ans == q['want']; good &= ok
        why.append(f"{'ok' if ok else 'NOT OK'} [{yes}/{len(v)} yes, want {q['want']}] {q['ask'][:90]} :: " + next((b for a, b in v if a == ans), ''))
    shutil.rmtree(where, ignore_errors=True)
    return good, '\n'.join(why)