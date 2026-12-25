"""The loop's model calls: locked-down headless OpenCode workers, the models each role uses and their replies."""
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from evolve_gate import CONFIG, PLUGIN, run
from harness_runtime.core import state_dir
from harness_runtime.private_opencode import PROVIDERS, private_env


class OutOfAllowance(RuntimeError):
    """The model's plan is used up for now; the next model in the role's list takes the call."""


ALLOWANCE = re.compile(r'allowance|quota|rate.?limit|usage limit|insufficient|out of credits|model unavailable|\b429\b', re.I)
# proposed(mahoraga, 2026-12-12): how OpenCode reports a tool call that the worker's permissions stopped
REFUSAL = re.compile(r'permission|denied|rejected', re.I)
# proposed(mahoraga, 2026-12-12): workers start with nothing and each role gets only the tools it needs (in OpenCode the
# last matching rule wins, so the catch-all comes first); the shell, outside folders and subagents stay off for all
ROLE_TOOLS = {'scout': ('read', 'glob', 'grep', 'list', 'webfetch', 'websearch'),
              'editor': ('read', 'glob', 'grep', 'list', 'edit', 'write', 'patch'),
              'reviewer': ('read', 'glob', 'grep', 'list')}
# proposed(mahoraga, 2026-12-12): OpenCode's host tools (Code Mode, scheduled jobs, machines, sessions, worktrees, image and
# video generation) are switched off; one worktree tool cannot be, so workers only ever see a plain copy with no git
HOST_TOOLS_OFF = {name: False for name in ('execute', 'automation_*', 'machine_*', 'opencode_*', 'generate_*', 'browser_*',
                                           'cd', 'classify', 'cancel', 'question', 'skill', 'subagent', 'task')}
MIRROR_SKIP = ('.git', 'node_modules', '__pycache__', '.venv')
SCHEMA_ASK = ('\n\nEnd your reply with one JSON object that matches this JSON Schema, inside a ```json fence, '
              'with nothing after it:\n{schema}\n')
WRITE_TOOLS = {'edit': 'Edit', 'write': 'Write', 'patch': 'Edit', 'apply_patch': 'Edit', 'multiedit': 'Edit'}


def worker_config(role):
    """The throwaway OpenCode config a worker runs under."""
    # proposed(mahoraga, 2026-12-12): default deny for every evolve worker, then the role's own tools
    rules = [{'action': '*', 'resource': '*', 'effect': 'deny'}]
    rules += [{'action': action, 'resource': '*', 'effect': 'allow'} for action in ROLE_TOOLS[role]]
    return {'$schema': 'https://opencode.ai/config.json', 'permissions': rules, 'tools': HOST_TOOLS_OFF, 'providers': PROVIDERS}


def _files(root, skip=None):
    """Regular files under root. Symlinks are left out of the copy and the sync, so a link cannot lead a worker outside."""
    out = {}
    skip = Path(skip).resolve() if skip else None
    for path in Path(root).rglob('*'):
        rel = path.relative_to(root)
        if any(part in MIRROR_SKIP for part in rel.parts) or path.is_dir() or path.is_symlink():
            continue
        if skip and path.resolve().is_relative_to(skip):
            continue
        out[rel] = path
    return out


def mirror(source, into):
    """A plain copy of the folder with no git metadata, so OpenCode's worktree tools find no project worktrees."""
    target = Path(into) / 'work'
    if Path(into).resolve().is_relative_to(Path(source).resolve()):
        raise RuntimeError(f'the copy for {source} would sit inside it')
    skipped = shutil.ignore_patterns(*MIRROR_SKIP)

    def ignore(folder, names):
        return set(skipped(folder, names)) | {name for name in names if (Path(folder) / name).is_symlink()}
    shutil.copytree(source, target, symlinks=True, ignore=ignore)
    return target


def sync_back(copy, source):
    """Carry the editor's work from its copy into the run's worktree: changed, new and deleted files."""
    theirs, ours = _files(copy), _files(source, skip=copy)
    for rel, path in theirs.items():
        dest = Path(source) / rel
        if dest.is_symlink() or not dest.is_file() or dest.read_bytes() != path.read_bytes():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                dest.unlink()
            shutil.copyfile(path, dest)
    for rel in ours:
        if rel not in theirs:
            (Path(source) / rel).unlink()


def schema_errors(value, schema, where='$'):
    """Check a reply against the few JSON Schema keywords the loop's schemas use."""
    errors = []
    if 'enum' in schema and value not in schema['enum']:
        errors.append(f'{where} must be one of {schema["enum"]}')
    kind = schema.get('type')
    if kind == 'object':
        if not isinstance(value, dict):
            return errors + [f'{where} must be an object']
        errors += [f'{where}.{key} is missing' for key in schema.get('required', []) if key not in value]
        for key, sub in schema.get('properties', {}).items():
            if key in value:
                errors += schema_errors(value[key], sub, f'{where}.{key}')
    elif kind == 'array':
        if not isinstance(value, list):
            return errors + [f'{where} must be a list']
        if len(value) > schema.get('maxItems', len(value)):
            errors.append(f'{where} has more than {schema["maxItems"]} items')
        for index, item in enumerate(value):
            errors += schema_errors(item, schema.get('items', {}), f'{where}[{index}]')
    elif kind == 'string':
        if not isinstance(value, str):
            return errors + [f'{where} must be a string']
        if len(value) > schema.get('maxLength', len(value)):
            errors.append(f'{where} is longer than {schema["maxLength"]} characters')
    return errors


def json_reply(text):
    """The last JSON object in a reply: a ```json fence first, then the outermost braces."""
    candidates = re.findall(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.S)[::-1]
    if '{' in text:
        candidates.append(text[text.find('{'):text.rfind('}') + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError('no JSON object in the reply')


def opencode_events(stdout):
    """Reply text, session id, tools stopped by permissions, and errors from `opencode run --format json`."""
    text, session, refusals, errors = [], None, [], []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        session = session or event.get('sessionID')
        part = event.get('part') or {}
        if event.get('type') == 'text' and part.get('text'):
            text.append(part['text'])
        elif event.get('type') == 'tool_use':
            state = part.get('state') or {}
            stopped = state.get('status') == 'error' and REFUSAL.search(str(state.get('error', '')))
            # proposed(mahoraga, 2026-12-12): a permission stop reported inside a tool's output counts too
            if stopped or 'permission denied' in str(state.get('output', '')).lower():
                tool = str(part.get('tool', ''))
                refusals.append(WRITE_TOOLS.get(tool, tool))
        elif event.get('type') == 'error':
            errors.append(json.dumps(event.get('error') or event)[:400])
    return {'text': text[-1] if text else '', 'session': session, 'refusals': refusals, 'errors': errors}


def _opencode(command, message, cwd, env, role):
    done = run(command, cwd=cwd, timeout=CONFIG['timeouts'][role], stdin=message, check=False, env=env)
    reply = opencode_events(done.stdout)
    if done.returncode or not reply['text']:
        trouble = (' '.join(reply['errors']) + ' ' + done.stderr[-2000:]).strip()
        if ALLOWANCE.search(trouble):
            raise OutOfAllowance(trouble[:300])
        raise RuntimeError(f'opencode {role} run failed (exit {done.returncode}): {trouble[-400:]}')
    return reply


def _agent_once(prompt, cwd, *, role, model, schema, refusals):
    base = scratch()
    if base.resolve().is_relative_to(Path(cwd).resolve()):
        base = Path(tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'evolve-{role}-', dir=base) as tmp:
        config = Path(tmp) / 'opencode'
        config.mkdir()
        (config / 'opencode.jsonc').write_text(json.dumps(worker_config(role)), encoding='utf-8')
        where = mirror(cwd, tmp)
        env = {'XDG_CONFIG_HOME': tmp, **private_env(Path(tmp))}
        command = ['opencode', 'run', '--standalone', '--auto', '--archived', '--format', 'json']
        if model:
            command.extend(['-m', model])
        command.extend(['--title', f'evolve {role}'])
        reply = _opencode(command, prompt + (SCHEMA_ASK.format(schema=json.dumps(schema)) if schema else ''), where, env, role)
        if refusals is not None:
            refusals.extend(reply['refusals'])
        if role == 'editor':
            sync_back(where, cwd)
        if not schema:
            return reply['text']
        problems = []
        for attempt in range(2):
            try:
                value = json_reply(reply['text'])
                problems = schema_errors(value, schema)
            except ValueError as error:
                problems = [str(error)]
            if not problems:
                return value
            if attempt or not reply['session']:
                break
            reply = _opencode(command + ['--session', reply['session']],
                              'That reply did not match the schema (' + '; '.join(problems)[:500] +
                              '). Reply again with only the JSON object in a ```json fence.', where, env, role)
        raise RuntimeError(f'the {role} reply did not match its schema: ' + '; '.join(problems)[:400])


_LAST_MODEL: dict[str, str] = {}
_RUNTIME_MODEL_OVERRIDE: str | None = None
_RUNTIME_REVIEWER_OVERRIDE: str | None = None


def _role_models(role: str) -> list[str | None]:
    """Return configured models for role, or [None] to inherit the active session model."""
    if _RUNTIME_MODEL_OVERRIDE:
        return [_RUNTIME_MODEL_OVERRIDE]
    env_val = os.environ.get(f'FLEET_EVOLVE_{role.upper()}_MODELS') or os.environ.get('FLEET_EVOLVE_MODELS') or ''
    if env_val.strip():
        parsed = [m.strip() for m in env_val.split(',') if m.strip()]
        if parsed:
            return parsed
    raw = (CONFIG.get('models') or {}).get(role) or []
    models = [m.strip() for m in ([raw] if isinstance(raw, str) else raw) if isinstance(m, str) and m.strip()]
    return models or [None]


def reviewer_models(editor_model: str | None = None) -> list[str | None]:
    """Return reviewer models; defaults to [None] (session default) unless explicit models are configured."""
    if _RUNTIME_REVIEWER_OVERRIDE:
        return [_RUNTIME_REVIEWER_OVERRIDE]
    if _RUNTIME_MODEL_OVERRIDE:
        return [_RUNTIME_MODEL_OVERRIDE]
    env_val = os.environ.get('FLEET_EVOLVE_REVIEWER_MODELS') or os.environ.get('FLEET_EVOLVE_MODELS') or ''
    if env_val.strip():
        base = [m.strip() for m in env_val.split(',') if m.strip()]
    else:
        configured = (CONFIG.get('models') or {}).get('reviewer') or []
        base = [m.strip() for m in ([configured] if isinstance(configured, str) else configured) if isinstance(m, str) and m.strip()]
    cross = CONFIG.get('cross_family_reviewer') or []
    cross_list = [m.strip() for m in ([cross] if isinstance(cross, str) else cross) if isinstance(m, str) and m.strip()]
    if not base and not cross_list:
        return [None]
    if not editor_model:
        return base or cross_list
    pool: list[str] = []
    for model in [*cross_list, *base]:
        if model and model not in pool:
            pool.append(model)
    distinct = [m for m in pool if m != editor_model]
    if not distinct:
        return pool
    ed_family = editor_model.split('/', 1)[0]
    other_family = [m for m in distinct if m.split('/', 1)[0] != ed_family]
    same_family = [m for m in distinct if m.split('/', 1)[0] == ed_family]
    return other_family + same_family


def agent(prompt, cwd, *, role, schema=None, refusals=None):
    """One locked-down headless OpenCode call (no user config, plugins, MCP or shell).

    owner(2026-12-17): No hardcoded default harness models; omit `-m` to inherit the active session
    model unless per-session/config models are supplied.
    """
    models = _role_models(role)
    tried = []
    for model in models:
        try:
            result = _agent_once(prompt, cwd, role=role, model=model, schema=schema, refusals=refusals)
            _LAST_MODEL[role] = model or ''
            return result
        except OutOfAllowance as error:
            tried.append(f'{model or "session-default"}: {error}')
    raise RuntimeError(f'every model for the {role} is out of allowance: ' + '; '.join(tried)[:600])


def prompt(name):
    return (PLUGIN / 'evolve' / f'{name}.md').read_text(encoding='utf-8')


def scratch():
    base = os.environ.get('HARNESS_SCRATCH')
    if base:
        return Path(base)
    work = Path.home() / 'Work' / 'scratch'
    return (work if work.is_dir() else state_dir()) / 'harness-evolve'
