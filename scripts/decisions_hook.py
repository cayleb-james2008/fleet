#!/usr/bin/env python3
"""SessionStart hook: put the owner's standing decisions and the top lessons in front of the session."""
import json, os

SOURCES = (
    ("HARNESS_DECISIONS", "decisions.md",
     "STANDING DECISIONS. Check these before asking the owner a question or calling anything a blocker."),
    ("HARNESS_LESSONS", "top-lessons.md",
     "TOP LESSONS from earlier sessions, repeats first. Check each against what you see, and put the ones that apply into every worker brief."),
)
parts = []
for variable, name, head in SOURCES:
    p = os.environ.get(variable) or os.path.expanduser("~/.local/share/unified-agent-harness/" + name)
    try:
        text = open(p, encoding="utf-8").read().strip()
    except OSError:
        continue
    if text:
        parts.append(head + " Source: " + p + "\n\n" + text)
if parts:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n\n".join(parts)}}))
