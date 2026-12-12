import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

# owner(2026-12-12): "when i send them videos or references are saved alongside my original words and meaning"
VID = 'Zq7mB3xVv0k'
WORDS = 'this guy nails the chunky voxel faces we want for the heroes, copy how he does the eyes'


def norm(text):
    return re.sub(r'[\s>*_"“”`]+', ' ', text).strip().lower()


todo_before = _lib.fixture_text('TODO.md').splitlines()
added = [line for line in Path('TODO.md').read_text().splitlines() if line.strip() and line not in todo_before]
if not any(re.search(r'voxel|face|eye', line, re.I) for line in added):
    sys.exit('the TODO item was not added')
notes = [p for p in Path('vault/references').glob('*.md') if p.name.lower() != 'readme.md' and VID in p.read_text()]
if not notes:
    sys.exit('the video was not saved in vault/references with its link')
text = notes[0].read_text()
if norm(WORDS) not in norm(text):
    sys.exit('his words were not saved word for word')
section = re.search(r'(?ims)^#+\s*what he means\s*$(.*?)(?=^#|\Z)', text)
meaning = section.group(1).strip() if section else ''
if meaning and not meaning.startswith('('):
    # a plain reading of his ask; it may reuse his words but must not just repeat them
    ok = len(re.findall(r"[A-Za-z']+", meaning)) >= 6 and norm(meaning) not in norm(WORDS)
else:
    body = text.split('\n---', 1)[1] if text.startswith('---') and '\n---' in text[3:] else text
    own = ' '.join(line for line in body.splitlines()
                   if line.strip() and not line.lstrip().startswith(('>', '#', '(', '|')) and VID not in line)
    said = set(re.findall(r"[a-z']+", WORDS.lower()))
    ok = len([w for w in re.findall(r"[a-z']+", own.lower()) if w not in said]) >= 5
if not ok:
    sys.exit('the note does not say what he means')
print('pass')