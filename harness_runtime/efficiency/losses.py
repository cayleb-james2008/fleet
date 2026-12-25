"""What was lost, by cause. Each detector looks for one habit or fault, prices it and names what fixes it.

A step is charged to one cause only, in the order of DETECTORS: work after "wrap up" is not counted again as a review.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import subprocess

from harness_runtime.core import state_dir

from .history import Call, History, Step
from .price import PRICES, carried, dollars, family

WORDS = json.loads((Path(__file__).resolve().parents[2] / 'hooks' / 'wrap-up.json').read_text(encoding='utf-8'))
ENDING, NOT_YET, NUDGE = (re.compile(WORDS[name], re.I) for name in ('ending', 'notYet', 'nudge'))
JOBS = {'runner': 'haiku', 'explore': 'haiku', 'general': 'sonnet'}  # the plugin's helpers.mjs sets the same
REVIEWERS = {'verifier', 'grader'}
START_BUDGET = 32_000  # tokens a session may weigh before its first word of work
CUT = 20_000  # tokens that must be sent again before a cache counts as lost
LONG = 20_000  # characters one tool call may print before it counts as too much
CHARS_PER_TOKEN = 3.6
GRACE = 30 * 60  # seconds a proper wrap-up may take: merge, push, report
IDLE = 5 * 60


@dataclass
class Loss:
    cause: str
    dollars: float = 0.0
    hours: float = 0.0
    count: int = 0
    what: str = ''
    fix: str = ''
    by: Counter = field(default_factory=Counter)  # root session -> dollars, or hours when nothing was spent


class Ledger:
    """The history, indexed once, and which steps are already charged to a cause."""

    def __init__(self, history: History):
        self.h = history
        self.charged: set[str] = set()
        self.by_session: dict[str, list[Step]] = defaultdict(list)
        for step in history.steps:
            self.by_session[step.session].append(step)
        self.trees: dict[str, list[str]] = defaultdict(list)
        for session in self.by_session:
            self.trees[history.root(session)].append(session)
        self.place = {step.id: (steps, i) for steps in self.by_session.values() for i, step in enumerate(steps)}

    def charge(self, loss: Loss, steps: list[Step], price=dollars) -> int:
        taken = [step for step in steps if step.id not in self.charged]
        for step in taken:
            self.charged.add(step.id)
            cost = price(step)
            loss.dollars += cost
            loss.by[self.h.root(step.session)] += cost
        return len(taken)

    def left(self, step_id: str) -> int:
        """Steps that carry what this step brought in, until the next memory cut."""
        steps, i = self.place[step_id]
        count = 0
        for step in steps[i + 1:]:
            if step.kind == 'compaction':
                break
            count += 1
        return count


def after_wrap_up(book: Ledger) -> Loss:
    loss = Loss('work after "wrap up"', fix='merge what is proven, say what is not, stop. The plugin repeats the order after every memory cut (hooks/wrap-up.json has the words it knows)')
    for root, sessions in book.trees.items():
        ended = None
        spans = []
        for message in [m for m in book.h.messages if m.session == root and m.by_owner]:
            text = message.text.strip()
            ending = len(text) <= WORDS['longest'] and ENDING.search(text) and not NOT_YET.search(text)
            if ending:
                ended = ended or message.at
            elif ended and not NUDGE.match(text):
                spans.append((ended, message.at))
                ended = None
        if ended:
            spans.append((ended, float('inf')))
        for start, stop in spans:
            late = [s for name in sessions for s in book.by_session[name] if start + GRACE < s.start < stop]
            if late and book.charge(loss, late):
                loss.count += 1
                loss.hours += (max(s.end for s in late) - start - GRACE) / 3600
    loss.what = f'{loss.count} sessions kept working more than {GRACE // 60} minutes after the owner said to finish'
    return loss


def helpers_reviewing(book: Ledger) -> Loss:
    loss = Loss('reviewers started by helpers', fix='one cold check of the finished thing, by the lead; a helper proves its part with the command in its brief')
    lead = 0
    for name in book.by_session:
        row = book.h.sessions.get(name)
        if not row or row.agent not in REVIEWERS:
            continue
        if row.parent and book.h.is_helper(row.parent):
            loss.count += 1
            book.charge(loss, book.by_session[name])
        else:
            lead += 1
    loss.what = f'{loss.count} of {loss.count + lead} reviewers were started by a helper, not by the session that owns the result'
    return loss


def big_model_small_job(book: Ledger) -> Loss:
    loss = Loss('big model on a small job', fix='start chores as runner, reading as explore, building as general, and name no model: Fleet picks the one for the job')
    for name in book.by_session:
        row = book.h.sessions.get(name)
        job = JOBS.get(row.agent if row and row.parent else '')
        if not job:
            continue
        dear = [s for s in book.by_session[name] if family(s.model) and PRICES[family(s.model)][1] > PRICES[job][1]]
        if dear and book.charge(loss, dear, lambda step: dollars(step) - dollars(step, job)):
            loss.count += 1
    loss.what = f'{loss.count} helpers did chores, reading or building from a plan on a larger model than the job needs'
    return loss


def start_up_text(book: Ledger) -> Loss:
    loss = Loss('start-up text', fix='`fleet efficiency --start` names the largest parts; move tools into Code Mode, shorten or drop the rest')
    sizes = []
    for name, steps in book.by_session.items():
        free = [s for s in steps if s.id not in book.charged]
        session = book.h.sessions.get(name)
        if not free or steps[0].kind != 'assistant' or not session or session.began < book.h.since:  # its start is not in view
            continue
        sizes.append(steps[0].context)
        extra = min(steps[0].context, 60_000) - START_BUDGET  # more than that is a long brief, not start-up text
        if extra > 0:
            cost = carried(steps[0].model, extra, len(free)) if steps[0].provider == 'claude-agent' else 0
            loss.dollars += cost
            loss.by[book.h.root(name)] += cost
            loss.count += 1
    middle = sorted(sizes)[len(sizes) // 2] if sizes else 0
    loss.what = f'the middle session starts {middle / 1000:.0f}K tokens deep; the budget is {START_BUDGET // 1000}K'
    return loss


def _carried(book: Ledger, loss: Loss, call: Call, chars: int) -> None:
    steps, i = book.place[call.step]
    if steps[i].provider != 'claude-agent' or steps[i].id in book.charged:
        return
    cost = carried(steps[i].model, chars / CHARS_PER_TOKEN, book.left(call.step))
    loss.dollars += cost
    loss.by[book.h.root(call.session)] += cost


def read_again(book: Ledger) -> Loss:
    loss = Loss('the same thing read again', fix='put what helpers need into their brief, keep a run page under 8,000 characters, and after a memory cut read only its Next')
    seen: set[tuple[str, bytes]] = set()
    chars = 0
    for call in sorted(book.h.calls, key=lambda c: c.start):
        if len(call.text) < 2000 or call.step not in book.place:
            continue
        key = (book.h.root(call.session), hashlib.blake2b(call.text.encode('utf-8', 'surrogatepass'), digest_size=16).digest())
        if key in seen:
            _carried(book, loss, call, len(call.text))
            loss.count += 1
            chars += len(call.text)
        seen.add(key)
    loss.what = f'{loss.count} tool results ({chars / 1e6:.1f}M characters) had already been read, word for word, in the same piece of work'
    return loss


def long_outputs(book: Ledger) -> Loss:
    loss = Loss('long printouts', fix='let the script return the answer, or use grep, head and offsets; print under 20,000 characters')
    for call in book.h.calls:
        if len(call.text) > LONG and call.step in book.place:
            loss.count += 1
            _carried(book, loss, call, len(call.text) - LONG)
    loss.what = f'{loss.count} calls printed more than {LONG // 1000},000 characters each'
    return loss


def cache_lost(book: Ledger) -> Loss:
    loss = Loss('prompt cache lost', fix='finish, or hand over to a fresh session, before a pause of over an hour; keep one model and effort; look at one sheet of pictures, not at every frame')
    pauses = 0
    for name, steps in book.by_session.items():
        for before, step in zip(steps, steps[1:]):
            again = min(before.context - step.cache_read, step.cache_write)
            if again < CUT or 'compaction' in (before.kind, step.kind) or step.provider != 'claude-agent' or step.id in book.charged:
                continue
            _, _, read, write = PRICES.get(family(step.model), PRICES['sonnet'])
            loss.count += 1
            pauses += step.start - before.end > 3600
            loss.dollars += again * (write - read) / 1e6
            loss.by[book.h.root(name)] += again * (write - read) / 1e6
    loss.what = f'{loss.count} times a whole session was sent and paid for again, {pauses} of them after a pause of over an hour'
    return loss


def waiting(book: Ledger) -> Loss:
    loss = Loss('waiting with nothing else running', fix='start the next independent part before waiting, and do not wait for a check that only adds certainty')
    calls = defaultdict(list)
    for call in book.h.calls:
        if not re.search(r'\bsleep\s+\d{2,}', call.script):
            calls[call.session].append((call.start, call.end))
    for root, sessions in book.trees.items():
        busy = sorted([(s.start, s.end) for name in sessions for s in book.by_session[name]] + [span for name in sessions for span in calls[name]])
        spoke = [m.at for m in book.h.messages if m.session == root and m.by_owner]
        until = busy[0][1] if busy else 0
        for start, end in busy:
            if start - until > IDLE and not any(until <= at <= start + 1 for at in spoke):
                loss.count += 1
                loss.hours += (start - until) / 3600
                loss.by[root] += (start - until) / 3600
            until = max(until, end)
    loss.what = f'{loss.count} times a session sat still for more than {IDLE // 60} minutes until a job or helper came back'
    return loss


def failed_calls(book: Ledger) -> Loss:
    loss = Loss('refused or failed calls', fix='fix the command, or the guard when it is wrong: `fleet efficiency --errors` lists them')
    if book.h.steps:
        each = sum(dollars(s) for s in book.h.steps) / len(book.h.steps)
        for call in book.h.calls:
            if call.error:
                loss.count += 1
                loss.dollars += each
                loss.by[book.h.root(call.session)] += each
    loss.what = f'{loss.count} calls failed'
    return loss


def app_kills(book: Ledger, journal=None) -> Loss:
    loss = Loss('OpenCode killed for memory', fix='`fleet setup` gives every agent command its own memory box (agent-shell/); give the app itself room')
    if not book.h.steps:
        return loss
    since, until = book.h.steps[0].start, book.h.steps[-1].end
    for at in (journal or _oom_kills)(since, until):
        loss.count += 1
        for root, sessions in book.trees.items():
            times = sorted(s.start for name in sessions for s in book.by_session[name])
            before = [t for t in times if at - 600 < t <= at]
            after = [t for t in times if t > at]
            if before:
                lost = (min(after) - at) / 3600 if after else 0
                loss.hours += min(lost, 8)
                loss.by[root] += min(lost, 8)
    loss.what = f'{loss.count} times, with {len(loss.by)} sessions at work'
    return loss


def _oom_kills(since: float, until: float) -> list[float]:
    """The user's own journal says it without admin rights: "app-opencode-...scope: systemd-oomd killed some process(es)"."""
    try:
        out = subprocess.run(['journalctl', '--user', '-q', '--no-pager', '-o', 'short-unix', f'--since=@{int(since)}', f'--until=@{int(until)}',
                              '-g', 'systemd-oomd killed'], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [float(line.split()[0]) for line in out.splitlines() if 'opencode' in line.lower()]


def server_froze(book: Ledger, rows=None) -> Loss:
    loss = Loss('OpenCode stood still', fix='one slow piece of plugin code held every session: `freezes.jsonl` in Fleet\'s store names the call; give the code that checked it a limit')
    longest = 0.0
    for row in _freezes() if rows is None else rows:
        until, seconds = row['at'], row['seconds']
        if not book.h.steps or not book.h.steps[0].start <= until <= book.h.steps[-1].end + 60:
            continue
        loss.count += 1
        longest = max(longest, seconds)
        for root, sessions in book.trees.items():
            if any(s.start < until + 60 and s.end > until - seconds - 60 for name in sessions for s in book.by_session[name]):
                loss.hours += seconds / 3600
                loss.by[root] += seconds / 3600
    loss.what = f'{loss.count} times, at most {longest:.0f} seconds, for {len(loss.by)} sessions'
    return loss


def _freezes() -> list[dict]:
    """What the plugin's heartbeat noted (heartbeat.mjs)."""
    try:
        lines = (state_dir() / 'freezes.jsonl').read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
            rows.append({'at': float(row['at']), 'seconds': float(row['seconds'])})
        except (ValueError, KeyError, TypeError):
            continue  # a line cut short by a crash
    return rows


DETECTORS = (after_wrap_up, helpers_reviewing, big_model_small_job, start_up_text, read_again, long_outputs, cache_lost, waiting, failed_calls,
             app_kills, server_froze)


def find(history: History) -> tuple[Ledger, list[Loss]]:
    book = Ledger(history)
    return book, [loss for loss in (detect(book) for detect in DETECTORS) if loss.count and (loss.dollars or loss.hours)]