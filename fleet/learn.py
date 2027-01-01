"""fleet learn: what a session found out, filed where the next one that needs it will be handed it.

  fleet learn                                 the pages and how full they are
  fleet learn --topic games "one line"        a fact or trap for that kind of work (a project's own facts go in its note)
  fleet learn --topic games --case NAME "…"   a rule: kept only if it fixes that case and breaks no other (runs `fleet prove rule`)
Nothing is dropped for being old. A full page is made shorter by saying two lines in one, never by losing the oldest.
Each line keeps a comment with its day and its case; chats are not given comments."""
import argparse, re, time
from .store import read, short, told, vault_root, write

PAGE, LINE = 2700, 320


def pages(): return sorted((vault_root() / 'rules').glob('*.md'))
def tokens(text): return set(re.findall(r'[a-z0-9]{4,}', text.lower()))
def size(text): return len(told(text).encode())


def put(topic, line, case=None):
    """(the page's new text, why not)"""
    f = vault_root() / 'rules' / f'{topic}.md'; text = read(f).rstrip('\n'); line = ' '.join(line.split()).lstrip('- ')
    if not text.startswith('when: '): return None, f'There is no page {short(f)}. Pages: ' + ', '.join(p.stem for p in pages() if read(p).startswith('when: '))
    if len(line) > LINE: return None, f'{len(line)} characters: say it in {LINE}.'
    for old in re.findall(r'(?m)^- (.+)$', told(text)):
        a, b = tokens(old), tokens(line)
        if b and len(a & b) / len(b) > .7: return None, f'The page already says: {old}\nMake that line better in {short(f)} if yours adds something.'
    if size(text) + len(line.encode()) > PAGE: return None, f'{short(f)} is full ({size(text)} of {PAGE} bytes). Say two of its lines in one, then run this again:\n{text}'
    return f"{text}\n- {line} <!-- proposed(fleet learn, {time.strftime('%Y-%m-%d')}){f': case {case}' if case else ''} -->\n", None


def main(argv):
    p = argparse.ArgumentParser(prog='fleet learn', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('line', nargs='*'); p.add_argument('--topic'); p.add_argument('--case'); o = p.parse_args(argv)
    if not o.line:
        for f in pages():
            t = read(f)
            if t.startswith('when: '): print(f"{f.stem}: {size(t)} of {PAGE} bytes · {(re.findall(r'(?m)^# (.+)$', t) or [''])[0]}")
        return 0
    if not o.topic: raise SystemExit('Say which page: --topic NAME. `fleet learn` lists them.')
    text, why = put(o.topic, ' '.join(o.line), o.case)
    if why: print(why); return 1
    f = vault_root() / 'rules' / f'{o.topic}.md'
    if o.case:
        from .proof import rule
        if not rule.better({f'rules/{o.topic}.md': text}, o.case): return 1
    write(f, text, 0o644); print(f'Filed in {short(f)}.')
    return 0