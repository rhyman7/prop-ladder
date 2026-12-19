"""Checks for review item I6 (Dec 19, 2026): the Fixed version stamp and Pinnacle's close carried
to the play's rung. No network. Run: python scripts/test_i6.py"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

lg = lambda p: math.log(p / (1 - p))
start = "2026-12-21T18:00:00Z"
prop = {"game": "g1", "pid": "P_NBA", "stat": "points", "sport": "NBA", "start": start, "player": "P",
        "statLabel": "Points", "asOf": "2026-12-20T12:00:00+00:00",
        "rungs": [{"l": 20.5, "po": 0.60, "pu": 0.40, "n": 5, "a": False, "dko": 150, "dku": None},
                  {"l": 24.5, "po": 0.50, "pu": 0.50, "n": 5, "a": True, "dko": 105, "dku": -125}]}
fixed = {"pulledAt": "2026-12-20T12:00:00+00:00", "version": "2026-11-29", "props": [prop]}

# 1. stamp only on new rows, and only when the data file carries a version
os.environ["GITHUB_SHA"] = "abcdef1234567"
log = {}
added, _ = track.log_plays(log, fixed, stamp=track.fixed_stamp(fixed))
assert added == 2, added
assert all(r["fv"] == "2026-11-29" and r["sha"] == "abcdef1" for r in log.values())
assert track.fixed_stamp({"props": []}) is None
before = {k: dict(v) for k, v in log.items()}
track.log_plays(log, dict(fixed, pulledAt="2026-12-20T13:00:00+00:00",
                          props=[dict(prop, asOf="2026-12-20T13:00:00+00:00")]),
                stamp={"fv": "OTHER", "sha": "zzz"})
assert all(log[k]["fv"] == before[k]["fv"] for k in log), "an existing row's stamp changed"

# 2. Pinnacle's close carried to the play's rung along the Fixed ladder
closes = {"g1|P_NBA|points": ["2026-12-20T12:00:00+00:00", 24.5, 0.45]}
n = track.record_pin_rung(log, fixed, closes)
row = log["g1|P_NBA|points|20.5|o|dk"]
want = 1 / (1 + math.exp(-(lg(0.60) + lg(0.45) - lg(0.50))))
assert n == 2 and abs(row["pin_rp"] - round(want, 4)) < 1e-9 and row["pin_rl"] == 24.5, row
assert abs(track.pin_rung_clv(row) - (row["pin_rp"] - track.imp(150))) < 1e-12
# Pinnacle's line not on the ladder: nothing set
log2 = {"x": dict(row, pin_rp=None, pin_rat=None)}
log2["x"].pop("pin_rp"); log2["x"].pop("pin_rat")
assert track.record_pin_rung(log2, fixed, {"g1|P_NBA|points": ["2026-12-20T12:00:00+00:00", 22.5, 0.5]}) == 0
assert "pin_rp" not in log2["x"]
# a pull at or after kickoff is ignored; an older pull doesn't overwrite a newer one
late = dict(fixed, props=[dict(prop, asOf=start)])
assert track.record_pin_rung(log, late, closes) == 0
assert track.record_pin_rung(log, fixed, closes) == 0
print("I6 checks passed")
