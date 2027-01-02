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


def _ok(rs, arm, job=None):
    return [r for r in rs if r['arm'] == arm and not r.get('error') and (job is None or r['job'] == job)]


def better(edit, name, runs=3, model=run.MODEL):
    """True when `edit` ({file: new text}) makes that case come out right more often and no other one less often."""
    case = [j for j in run.find(name) if run.ready(j / 'job.json')]
    if not case: print(f'No checked case {name}: `fleet case check {name}` first.'); return False
    c_spec = run.read_json(case[0] / 'job.json')
    if isinstance(c_spec, dict) and c_spec.get('checked') == 'later':
        if run.cases.check(str(case[0].relative_to(run.cases.root())), None) != 0:
            print(f'Case {name} still has unjudged pictures: not kept.'); return False
    kind = c_spec.get('kind') if isinstance(c_spec, dict) else None
    others = [j for j in run.find() if j.name != name and j.parent.name != 'sealed']
    others.sort(key=lambda j: (s.get('kind') if isinstance(s := run.read_json(j / 'job.json'), dict) else None) != kind)
    with tempfile.TemporaryDirectory(prefix='fleet-rule-', dir=run.state_dir()) as tmp:
        out = Path(tmp); arms.build(out / '_arms/now'); arms.build(out / '_arms/new', edit=edit)
        rs = run.play(case, ['now', 'new'], runs, model, out, out / '_arms')
        now_ok, new_ok = _ok(rs, 'now'), _ok(rs, 'new')
        if not now_ok or not new_ok: print(f'{name}: runs errored, cannot judge: not kept.'); return False
        now, new = share(now_ok), share(new_ok)
        print(f'{name}: right {now:.0%} of the time now, {new:.0%} with the change')
        if new <= now or new < .6: print('It does not fix the case: not kept.'); return False
        others = [j for j in others if not (isinstance(s := run.read_json(j / 'job.json'), dict) and s.get('checked') == 'later') or run.cases.check(str(j.relative_to(run.cases.root())), None) == 0]
        others = run.fit(others, out)[:MOST]
        first = run.play(others, ['new'], 1, model, out, out / '_arms') if others else []
        if any(r.get('error') for r in first): print('Regression check had errored runs, cannot confirm: not kept.'); return False
        fell = [j for j in others for r in first if r['job'] == j.name and not r.get('pass')]
        if fell:  # one miss can be chance: see how often it misses without the change
            rs = run.play(fell, ['now', 'new'], runs, model, out, out / '_arms')
            for j in fell:
                a_ok, b_ok = _ok(rs, 'now', j.name), _ok(rs, 'new', j.name)
                if not a_ok or not b_ok: print(f'{j.name}: regression re-run errored, cannot judge: not kept.'); return False
                a, b = share(a_ok), share(b_ok)
                if b < a: print(f'It breaks {j.name}: right {a:.0%} now, {b:.0%} with it: not kept.'); return False
        run.room.clear(out / '_arms')
    print(f'It fixes the case and breaks none of the {len(others)} others.')
    return True


def main(argv):
    p = argparse.ArgumentParser(prog='fleet prove rule', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('file', type=Path); p.add_argument('--case', required=True); p.add_argument('--runs', type=int, default=3); o = p.parse_args(argv)
    if not o.file.is_file(): print(f'No rule file {o.file}.'); return 1
    text, half = read(o.file), {'CORE.md': 'core', 'owner.md': 'owner'}.get(o.file.name)  # the always-on page is made of these two
    if not better({'AGENTS.md': rules(**{half: text})} if half else {f'rules/{o.file.name}': text}, o.case, o.runs): return 1
    print('Kept. Put it in place: ' + ('CORE.md, then `fleet setup`' if half == 'core' else short(vault_root() / 'rules' / o.file.name) + (', then `fleet setup`' if half else '')))
    return 0