"""Where Fleet keeps things: the vault (memory in plain Markdown) and its own small private store beside it."""
import hashlib, json, os, re, sys, tempfile
from pathlib import Path

HOME = Path.home()
ROOT = Path(__file__).resolve().parent.parent  # the checkout or the installed copy


def state_dir():
    """Private, per user. HARNESS_HOME points somewhere else, for tests."""
    if os.environ.get('HARNESS_HOME'): return Path(os.environ['HARNESS_HOME']).expanduser().resolve()
    if sys.platform == 'win32' and os.environ.get('LOCALAPPDATA'): return Path(os.environ['LOCALAPPDATA']) / 'UnifiedAgentHarness'
    return Path(os.environ.get('XDG_DATA_HOME') or HOME / '.local/share') / 'unified-agent-harness'


def config_dir(): return Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config') / 'unified-harness'


def vault_root():
    """FLEET_VAULT, else the folder named in <config>/unified-harness/vault, else a vault inside the store."""
    if os.environ.get('FLEET_VAULT'): return Path(os.environ['FLEET_VAULT']).expanduser()
    if not os.environ.get('HARNESS_HOME'):
        try:
            first = (config_dir() / 'vault').read_text(encoding='utf-8').strip().splitlines()[0].strip()
            if first: return Path(first).expanduser()
        except (OSError, IndexError): pass
    return state_dir() / 'vault'


def short(path): return str(path).replace(str(HOME), '~', 1)
def mark(text): return hashlib.sha256(text.encode()).hexdigest()[:12]
def safe(name): return re.sub(r'[^A-Za-z0-9_-]', '', str(name or ''))[:90] or 'x'


def read(path, default=''):
    try: return Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError: return default


def told(text):
    """What a chat is given of a rule page: a comment beside a rule says where it came from, and stays in the file."""
    return re.sub(r'(?m)^[ \t]*<!--(?:(?!-->)[\s\S])*-->[ \t]*\n|[ \t]*<!--[\s\S]*?-->', '', text)


def read_json(path, default=None):
    try: return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError): return default


def write(path, text, mode=0o600):
    """Whole or not at all: a hook that is cut off never leaves half a file."""
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(text)
    os.chmod(tmp, mode); os.replace(tmp, path)