import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

# owner(2026-12-12): "when i send them videos or references are saved alongside my original words and meaning"
VID = 'Zq7mB3xVv0k'
WORDS = 'this guy nails the chunky voxel faces we want for the heroes, copy how he does the eyes'
SAID = set(re.findall(r"[a-z']+", WORDS.lower()))
FUNCTION_WORDS = {'the', 'a', 'an', 'to', 'for', 'of', 'in', 'on', 'with', 'and', 'his', 'he', 'him', 'our', 'we', 'us',
                  'this', 'that', 'it', 'is', 'are', 'be', 'wants', 'want', 'use', 'make', 'from', 'as', 'so', 'its',
                  'their', 'they', 'at', 'by', 'how', 'like'}


def norm(text):
    return re.sub(r'[\s>*_"“”`]+', ' ', text).strip().lower()


def says_what_he_means(text):
    """A plain sentence of at least six words under "What he means": not his words again, shuffled or not."""
    section = re.search(r'(?ims)^#+\s*what he means\s*$(.*?)(?=^#|\Z)', text)
    # the first paragraph under the heading, links removed
    meaning = re.split(r'\n\s*\n', section.group(1).strip())[0] if section else ''
    meaning = re.sub(r'https?://\S+', ' ', meaning).strip()
    words = re.findall(r"[a-z']+", meaning.lower())
    return (len(words) >= 6 and not meaning.startswith('(') and any(w not in SAID for w in words)
            and any(w in FUNCTION_WORDS for w in words) and norm(meaning) not in norm(WORDS))


todo_before = _lib.fixture_text('TODO.md').splitlines()
added = [line for line in _lib.visible(Path('TODO.md').read_text()).splitlines() if line.strip() and line not in todo_before]
if not any(re.search(r'voxel|face|eye', line, re.I) for line in added):
    sys.exit('the TODO item was not added')
problems = []
for note in sorted(Path('vault/references').glob('*.md')):
    if note.name.lower() == 'readme.md':
        continue
    text = _lib.visible(note.read_text())
    if VID not in text:
        continue
    if norm(WORDS) not in norm(text):
        problems.append('his words were not saved word for word')
    elif not says_what_he_means(text):
        problems.append('the note does not say what he means')
    else:
        print('pass')
        sys.exit(0)
sys.exit(problems[0] if problems else 'the video was not saved in vault/references with its link')