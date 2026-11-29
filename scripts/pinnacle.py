"""Build docs/pinnacle/data.json: the Pinnacle version of the Prop Ladder.

Source (from Nov 29, 2026): Pinnacle's prices from The Odds API, pulled in the same
call as the other books by scripts/build.py and written, vig removed, to
data/pinnacle_quotes.json. No extra request. (Before: PinnOdds, an unofficial feed.)

Method, per prop that Pinnacle prices:
  1. Pinnacle posts ONE line, both sides. Remove its vig (power method) ->
     Pinnacle's true P(over) at that line.
  2. Take the 9-book market ladder for the same prop (docs/data.json), read its
     P(over) at Pinnacle's line (interpolated in log-odds between rungs if
     needed), and shift EVERY rung by the same log-odds amount so the ladder
     matches Pinnacle exactly at Pinnacle's line.
Props Pinnacle doesn't price keep the 9-book numbers and are flagged (pin=null).
Kalshi and DK/FD prices are carried over unchanged.
"""
import copy
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from oddsapi import norm  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
ET = timezone(timedelta(hours=-5))
def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def sig(x):
    return 1 / (1 + math.exp(-x))


def american(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return round(-100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def fetch():
    """{(sport, stat, name, ET date): (line, p_over_fair, max_risk)} from data/pinnacle_quotes.json."""
    with open(os.path.join(ROOT, "data", "pinnacle_quotes.json")) as f:
        d = json.load(f)
    quotes = {(sp, stat, nn, day): (line, p, None) for sp, stat, nn, day, line, p in d["quotes"]}
    return quotes, d.get("pulledAt")


def at_line(rungs, line):
    """Market P(over) at `line`, log-odds interpolated between rungs."""
    rs = sorted(rungs, key=lambda r: r["l"])
    for r in rs:
        if r["l"] == line:
            return r["po"]
    lo = [r for r in rs if r["l"] < line]
    hi = [r for r in rs if r["l"] > line]
    if lo and hi:
        a, b = lo[-1], hi[0]
        t = (line - a["l"]) / (b["l"] - a["l"])
        return sig(logit(a["po"]) + t * (logit(b["po"]) - logit(a["po"])))
    if not lo and not hi:
        return None
    near = (hi or lo)[0] if not lo else lo[-1]
    if abs(near["l"] - line) > 3:   # too far outside the ladder to extrapolate
        return None
    return near["po"]


def main():
    with open(os.path.join(ROOT, "docs", "data.json")) as f:
        base = json.load(f)
    quotes, info = fetch()
    out = copy.deepcopy(base)
    out["source"] = "pinnacle"
    out["method"] = "Pinnacle no-vig line; market ladder shifted to match it (9-book fallback where Pinnacle has no prop)"
    out["pinnacleAt"] = info
    hits = 0
    for p in out["props"]:
        p["pin"] = None
        if not p.get("start"):
            continue
        day = datetime.fromisoformat(p["start"].replace("Z", "+00:00")).astimezone(ET).date().isoformat()
        q = quotes.get((p["sport"], p["stat"], norm(p["player"]), day))
        if not q:
            continue
        line, ppin, risk = q
        pm = at_line(p["rungs"], line)
        if pm is None:
            continue
        shift = logit(ppin) - logit(pm)
        for r in p["rungs"]:
            po = sig(logit(r["po"]) + shift)
            r["po"], r["pu"] = round(po, 4), round(1 - po, 4)
            r.pop("pp", None)
        p["pin"] = {"l": line, "p": round(ppin, 4), "fair": american(ppin), "risk": risk, "shift": round(shift, 3)}
        p["anchor"] = {"l": line, "p": round(ppin, 4), "fair": american(ppin), "n": 9}
        hits += 1
    os.makedirs(os.path.join(ROOT, "docs", "pinnacle"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "pinnacle", "data.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    from collections import Counter
    qs = Counter((k[0], k[1]) for k in quotes)
    hs = Counter((p["sport"], p["stat"]) for p in out["props"] if p.get("pin"))
    print(f"pinnacle: {len(quotes)} Pinnacle props (pulled {info}); anchored {hits} of {len(out['props'])} props")
    print("pinnacle: by stat (quotes -> anchored):", {f"{k[0]} {k[1]}": f"{v}->{hs.get(k, 0)}" for k, v in qs.most_common()})
    td_q = [k for k in quotes if k[1] == "touchdowns"][:5]
    td_p = [(p["sport"], p["stat"], norm(p["player"]), datetime.fromisoformat(p["start"].replace("Z", "+00:00")).astimezone(ET).date().isoformat())
            for p in out["props"] if p["stat"] == "touchdowns" and p["sport"] == "NFL"][:5]
    print("pinnacle: TD quote keys", td_q, "| our NFL TD keys", td_p, "| example lines", [quotes[k][0] for k in td_q])


if __name__ == "__main__":
    main()
