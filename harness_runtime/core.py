"""Shared paths and interfaces for the local harness runtime."""
from pathlib import Path
import json
import os
import re
import sys

# Single source for budgets/patterns shared by doctor, ratchet, env_audit, evolve, signals, feedback.
# Budget rule: over the limit fails, exactly at the limit passes (core_bytes <= 3500).
CORE_LIMIT = 3500
EDITABLE_RE = re.compile(
    r'^(CORE\.md|agents/[a-z0-9-]+\.md|skills/[a-z0-9-]+/(SKILL\.md|references/[A-Za-z0-9_./-]+\.md))$'
)
HOME_PATH_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")
SKILL_CALL_RE = re.compile(r'\bcall\s+the\s+skill\s+tool\b[^\n.]{0,160}', re.I)


def state_dir():
    """One user-scoped store shared across supported local hosts.

    HARNESS_HOME explicitly selects a different store. This is a filesystem
    convenience, not tenant isolation; protect it using OS permissions.
    """
    override = os.environ.get('HARNESS_HOME')
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == 'win32' and os.environ.get('LOCALAPPDATA'):
        return Path(os.environ['LOCALAPPDATA']) / 'UnifiedAgentHarness'
    if os.environ.get('XDG_DATA_HOME'):
        return Path(os.environ['XDG_DATA_HOME']) / 'unified-agent-harness'
    return Path.home() / '.local' / 'share' / 'unified-agent-harness'


def vault_root():
    """The user's vault: plain Markdown memory shared by every agent app.

    FLEET_VAULT wins; an explicit HARNESS_HOME, HARNESS_DECISIONS or HARNESS_LESSONS keeps that store's own vault folder;
    then the first line of <config>/unified-harness/vault; then <state_dir>/vault. The folder may not exist (callers fall back).
    """
    override = os.environ.get('FLEET_VAULT')
    if override:
        return Path(override).expanduser()
    if any(os.environ.get(name) for name in ('HARNESS_HOME', 'HARNESS_DECISIONS', 'HARNESS_LESSONS')):
        return state_dir() / 'vault'  # an explicit store or file override keeps its own sources
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    pointer = config / 'unified-harness' / 'vault'
    try:
        first = pointer.read_text(encoding='utf-8').strip().splitlines()[0].strip()
        if first:
            return Path(first).expanduser()
    except (OSError, IndexError):
        pass
    return state_dir() / 'vault'

class RemoteRegistry:
    """Adapt authenticated service operations to the local registry interface.

    Author and reviewer identities are assigned by the service, not by the
    caller's strings. The credential belongs in the process environment.
    """
    def __init__(self, url, token, ca=None):
        from .registry_http import RegistryHTTPClient
        self.client = RegistryHTTPClient(url, token, tls_ca=ca)
    def __getattr__(self, name):
        return getattr(self.client, name)
    def create_draft(self, kind, name, version, source, provenance, author=None):
        return self.client.propose(kind, name, version, source, provenance)
    def review(self, draft_id, reviewer, notes):
        return self.client.review(draft_id, notes)


def registry(root):
    url = os.environ.get('HARNESS_REGISTRY_URL')
    if url:
        token = os.environ.get('HARNESS_REGISTRY_TOKEN')
        if not token:
            raise ValueError('Set HARNESS_REGISTRY_TOKEN for the configured registry service')
        return RemoteRegistry(url, token, os.environ.get('HARNESS_REGISTRY_CA') or None)
    from .registry import Registry
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Registry(root / 'library.sqlite3')


def _hindsight_defaults():
    """Local service settings written by scripts/hindsight_setup.py; environment variables win."""
    base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    try:
        found = json.loads((base / 'unified-harness' / 'hindsight.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def hindsight_client(scope="default", timeout=30):
    from .hindsight import HindsightClient
    banks = {'default': 'HINDSIGHT_BANK_ID', 'personal': 'HINDSIGHT_PERSONAL_BANK_ID', 'shared': 'HINDSIGHT_SHARED_BANK_ID'}
    if scope not in banks:
        raise ValueError('memory scope must be default, personal, or shared')
    local = _hindsight_defaults()
    endpoint = os.environ.get('HINDSIGHT_API_URL') or local.get('url')
    bank = os.environ.get(banks[scope]) or (local.get('bank') if scope == 'default' else None)
    if not endpoint or not bank:
        raise ValueError(f'Run scripts/hindsight_setup.py, or set HINDSIGHT_API_URL and {banks[scope]} for the authorized Hindsight scope')
    return HindsightClient(endpoint, bank, timeout=timeout)


def memory_call(action, text, scope="default"):
    client = hindsight_client(scope, timeout=90 if action == 'reflect' else 30)  # reflect runs an LLM loop
    key = os.environ.get('HINDSIGHT_API_KEY') or None
    return getattr(client, action)(text, api_key=key)


def configured_review_runner():
    """Select an explicit generic runner or the bundled configured API runner."""
    custom = os.environ.get('HARNESS_REVIEWER_COMMAND')
    if custom:
        try:
            command = json.loads(custom)
        except ValueError:
            raise ValueError('HARNESS_REVIEWER_COMMAND must be a JSON argv array') from None
        if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
            raise ValueError('HARNESS_REVIEWER_COMMAND must be a nonempty JSON argv array')
        return command
    endpoint = os.environ.get('HARNESS_REVIEW_API_URL')
    model = os.environ.get('HARNESS_REVIEW_MODEL')
    if bool(endpoint) != bool(model):
        raise ValueError('Set both HARNESS_REVIEW_API_URL and HARNESS_REVIEW_MODEL for automated reviews')
    if endpoint and model:
        return [sys.executable, str(Path(__file__).resolve().parent.parent / 'scripts' / 'research-reviewer.py')]
    return None


def dispatch_research(root, *, retry_failed=False, retry_uncertain=False, max_jobs=1, cancel_event=None):
    from .maintenance import dispatch_reviews
    return dispatch_reviews(Path(root) / 'research', configured_review_runner(), retry_failed=retry_failed,
                            retry_uncertain=retry_uncertain, max_jobs=max_jobs, cancel_event=cancel_event)


def review_callback(root, cancel_event=None):
    """Return a worker callback only when an operator opted into a runner."""
    if configured_review_runner() is None:
        return None
    def callback(_report):
        try:
            dispatch_research(root, max_jobs=1, cancel_event=cancel_event)
        except Exception:
            # Never log configured runner arguments, source material or credentials.
            print('Automated research review failed; inspect maintenance status.', file=sys.stderr)
    return callback
