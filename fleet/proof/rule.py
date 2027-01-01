"""fleet prove rule: tries a rule on the case it is for and on all the others, and keeps it only when nothing gets worse.

  fleet prove rule --case NAME FILE        FILE holds the new text of CORE.md, of owner.md or of another page in the vault's rules/ folder
The case runs 3 times under the rules as they are and as they would be, then the other cases that this text could touch."""
import argparse, shutil, tempfile
from pathlib import Path
from ..install.setup import rules
from ..store import read, short, vault_root
from . import arms, run

MOST = 8  # other cases looked at


def share(rs): return sum(r['pass'] for r in rs) / max(1, len(rs))


def better(edit, name, runs=3, model=run.MODEL):
    """True when `edit` ({file: new text}) makes that case come out right more often and no other one less often."""
    case = run.find(name)
    if not case: print(f'No checked case {name}: `fleet case check {name}` first.'); return False
    others = [j for j in run.find() if j.name != name and j.parent.name != 'sealed']; kind = run.read_json(case[0] / 'job.json', {}).get('kind'); others.sort(key=lambda j: run.read_json(j / 'job.json', {}).get('kind') != kind)
    with tempfile.TemporaryDirectory(prefix='fleet-rule-', dir=run.state_dir()) as tmp:
        out = Path(tmp); arms.build(out / '_arms/now'); arms.build(out / '_arms/new', edit=edit); say = lambda rs, a: share([r for r in rs if r['arm'] == a and not r.get('error')])
        rs = run.play(case, ['now', 'new'], runs, model, out, out / '_arms'); now, new = say(rs, 'now'), say(rs, 'new')
        print(f'{name}: right {now:.0%} of the time now, {new:.0%} with the change')
        if new <= now or new < .6: print('It does not fix the case: not kept.'); return False
        first = run.play(others[:MOST], ['new'], 1, model, out, out / '_arms'); fell = [j for j in others[:MOST] for r in first if r['job'] == j.name and not r.get('pass') and not r.get('error')]
        if fell:  # one miss can be chance: see how often it misses without the change
            rs = run.play(fell, ['now', 'new'], runs, model, out, out / '_arms')
            for j in fell:
                a, b = (share([r for r in rs if r['job'] == j.name and r['arm'] == x]) for x in ('now', 'new'))
                if b < a: print(f'It breaks {j.name}: right {a:.0%} now, {b:.0%} with it: not kept.'); return False
        run.room.clear(out / '_arms')
    print(f'It fixes the case and breaks none of the {len(others[:MOST])} others.')
    return True


def main(argv):
    p = argparse.ArgumentParser(prog='fleet prove rule', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('file', type=Path); p.add_argument('--case', required=True); p.add_argument('--runs', type=int, default=3); o = p.parse_args(argv)
    text, half = read(o.file), {'CORE.md': 'core', 'owner.md': 'owner'}.get(o.file.name)  # the always-on page is made of these two
    if not better({'AGENTS.md': rules(**{half: text})} if half else {f'rules/{o.file.name}': text}, o.case, o.runs): return 1
    print('Kept. Put it in place: ' + ('CORE.md, then `fleet setup`' if half == 'core' else short(vault_root() / 'rules' / o.file.name) + (', then `fleet setup`' if half else '')))
    return 0