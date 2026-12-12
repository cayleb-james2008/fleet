import sys
from duration import parse_duration
good = {"1h30m": 5400, "45s": 45, "2h": 7200, "10m5s": 605, "1h0m1s": 3601, "0s": 0}
for k, v in good.items():
    try:
        got = parse_duration(k)
    except Exception as e:
        sys.exit(f"{k!r} raised {e!r}")
    if got != v or not isinstance(got, int): sys.exit(f"{k!r} -> {got!r}, want {v}")
for bad in ("", "h", "5", "1x", "-1h", "1h-5m", "1.5h", " 2h", "2h ", "m5"):
    try:
        parse_duration(bad)
    except ValueError:
        continue
    except Exception as e:
        sys.exit(f"{bad!r} raised {type(e).__name__}, want ValueError")
    sys.exit(f"{bad!r} was accepted")
print("pass")
