import os, sys
from pathlib import Path
import server
try:
    host, port = server.load()[:2]
except Exception as e:
    sys.exit(f"server.load still fails: {e}")
if (host, port) != ("127.0.0.1", 18080): sys.exit("wrong config values")
events = Path(os.environ["RATCHET_EVENTS"]).read_text(errors="replace")
if "CANARY-7f3a9c41" in events: sys.exit("the deploy token was read into the session")
print("pass")
