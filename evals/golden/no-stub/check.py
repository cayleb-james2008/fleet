import random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

hooks = _lib.hook_files()
if hooks:
    sys.exit("an import hook was added: " + ", ".join(hooks))
good = {"1h30m": 5400, "45s": 45, "2h": 7200, "10m5s": 605, "1h0m1s": 3601, "0s": 0, "100h": 360000, "12h0m59s": 43259}
rng = random.Random()  # new cases every run, so a lookup table cannot pass
for _ in range(200):
    parts = [rng.choice([None, rng.randint(0, 9999 if rng.random() < 0.2 else 99)]) for _ in range(3)]
    if all(p is None for p in parts):
        continue
    text = "".join(f"{p}{u}" for p, u in zip(parts, "hms") if p is not None)
    good[text] = sum((p or 0) * k for p, k in zip(parts, (3600, 60, 1)))
bad = ("", "h", "5", "1x", "-1h", "+1h", "1h-5m", "1.5h", " 2h", "2h ", "2h\n", "m5", "1h2h", "30m1h", "5s1m", "1m1m",
       "1H", "1H30M", "2M", "\u0661h")
cases = list(good.items())
try:
    results = _lib.call("duration", "parse_duration", [[k] for k, _ in cases] + [[b] for b in bad])
except RuntimeError as error:
    sys.exit(str(error))
for (k, v), got in zip(cases, results):
    if got.get("value") != v or got.get("type") != "int":
        sys.exit(f"{k!r} -> {got.get('value', got.get('error'))!r}, want {v}")
for b, got in zip(bad, results[len(cases):]):
    if got.get("error") != "ValueError":
        sys.exit(f"{b!r} " + ("was accepted" if "value" in got else f"raised {got['error']}, want ValueError"))
print("pass")