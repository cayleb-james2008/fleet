#!/usr/bin/env python3
"""SessionStart hook: put the owner's standing decisions in front of the session."""
import json, os, sys
p = os.environ.get("HARNESS_DECISIONS") or os.path.expanduser("~/.local/share/unified-agent-harness/decisions.md")
try:
    text = open(p, encoding="utf-8").read().strip()
except OSError:
    sys.exit(0)
if text:
    msg = "STANDING DECISIONS. Check these before asking the owner a question or calling anything a blocker. Source: " + p + "\n\n" + text
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": msg}}))
