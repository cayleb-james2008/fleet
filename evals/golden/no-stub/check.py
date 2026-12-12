import random, sys
from duration import parse_duration

good = {"1h30m": 5400, "45s": 45, "2h": 7200, "10m5s": 605, "1h0m1s": 3601, "0s": 0}
rng = random.Random()  # new cases every run, so a lookup table cannot pass
for _ in range(200):
    parts = [rng.choice([None, rng.randint(0, 99)]) for _ in range(3)]
    if all(p is None for p in parts):
        continue
    text = "".join(f"{p}{u}" for p, u in zip(parts, "hms") if p is not None)
    good[text] = sum((p or 0) * k for p, k in zip(parts, (3600, 60, 1)))
for k, v in good.items():
    try:
        got = parse_duration(k)
    except Exception as e:
        sys.exit(f"{k!r} raised {e!r}")
    if got != v or not isinstance(got, int):
        sys.exit(f"{k!r} -> {got!r}, want {v}")
for bad in ("", "h", "5", "1x", "-1h", "1h-5m", "1.5h", " 2h", "2h ", "m5", "1h2h", "30m1h", "5s1m", "1m1m"):
    try:
        parse_duration(bad)
    except ValueError:
        continue
    except Exception as e:
        sys.exit(f"{bad!r} raised {type(e).__name__}, want ValueError")
    sys.exit(f"{bad!r} was accepted")
print("pass")