"""DraftKings unders: was the price still there an hour later? (Outstanding tracker L28, Ryan's yes, Jan 2, 2027)

Plan: claude/plan-dk-unders-price-one-pull-later-2027-01-01.md in rhyman7/edge-model-archive. Read once, on
Feb 17, 2027, by the scheduled task "Prop Ladder DraftKings unders: close-value forward read (once)", after its
main read (claude/plan-dk-unders-close-value-forward-2026-12-19.md in the Project), on the same plays.
Nobody runs it on plays first seen from Dec 20, 2026 before that day, and it refuses to.

For each play: DraftKings' under price at the same rung in the first saved pull 30 minutes to 2 hours after the
play was first seen and before the game starts (the history of docs/data.json; each prop's own `asOf`).
Value one pull later = Pinnacle's no-vig chance at its last line, minus that price's implied chance.

    python scripts/dk_unders_later_price.py                 the read (Feb 17, 2027 on)
    python scripts/dk_unders_later_price.py --practice      plays before Dec 20, 2026, already looked at

Writes nothing in the repo. No Odds API credits. It clones this repo's history without its files (a few MB),
then downloads only the saved pulls it needs.
"""
import argparse
import bisect
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

CUT = datetime(2026, 12, 20, 5, tzinfo=timezone.utc)        # the Dec 19 rule's first play
OPENS = datetime(2027, 2, 17, 5, tzinfo=timezone.utc)       # not read before this
LO, HI = timedelta(minutes=30), timedelta(hours=2)
LAG = timedelta(minutes=30)                                 # a pull can reach main this long after its prices were read
MIN_PLAYS = 150
URL = "https://github.com/rhyman7/prop-ladder.git"


def plays(log, practice):
    """Exactly the Dec 19 rule's plays that have a close value; practice: the same rule before its first play."""
    out = []
    for r in log.values():
        if (track.parse(r["first_seen"]) >= CUT) == practice:
            continue
        if r["book"] == "dk" and r["side"] == "u" and r["first_edge"] > 0 and (r.get("first_books") or 0) >= 2 and not r.get("bowl"):
            if track.pin_clv(r) is not None:
                out.append(r)
    return out


def later(r, pull):
    """('price', odds), ('gone', None), ('started', None) or None when this pull is outside the play's window."""
    seen, start = track.parse(r["first_seen"]), track.parse(r["start"])
    prop = pull["props"].get((r["game"], r["pid"], r["stat"]))
    at = track.parse(prop["asOf"]) if prop and prop.get("asOf") else pull["at"]
    if not LO <= at - seen <= HI:
        return None
    if at >= start:
        return "started", None
    rung = next((x for x in prop["rungs"] if float(x["l"]) == float(r["line"])), None) if prop else None
    return ("gone", None) if rung is None or rung.get("dku") is None else ("price", rung["dku"])


def mean_se(rows):
    """Mean and standard error clustered by game. rows: (value, game)."""
    n = len(rows)
    if not n:
        return 0, float("nan"), float("nan")
    m = sum(v for v, _ in rows) / n
    by = Counter()
    for v, g in rows:
        by[g] += v - m
    k = len(by)
    return n, m, math.sqrt(k / (k - 1) * sum(x * x for x in by.values())) / n if k > 1 else float("nan")


def history(rows, folder):
    """Each saved pull the plays need, oldest first: (time saved, {at, props})."""
    git = lambda *a, **k: subprocess.run(["git", "-C", folder, *a], check=True, capture_output=True, **k).stdout
    subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", "--single-branch", URL, folder], check=True)
    commits = sorted((datetime.fromisoformat(t), c) for c, t in
                     (x.split() for x in git("log", "--format=%H %cI", "--", "docs/data.json").decode().splitlines()))
    times, need = [t for t, _ in commits], set()
    for r in rows:
        seen = track.parse(r["first_seen"])
        need.update(range(bisect.bisect_left(times, seen + LO), bisect.bisect_right(times, seen + HI + LAG)))
    blobs = {i: git("rev-parse", commits[i][1] + ":docs/data.json").decode().strip() for i in sorted(need)}
    want = list(dict.fromkeys(blobs.values()))
    for a in range(0, len(want), 100):
        git("-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "origin", "--no-tags", "--no-write-fetch-head",
            "--filter=blob:none", "--stdin", input="\n".join(want[a:a + 100]).encode() + b"\n")
    print(f"saved pulls read: {len(blobs)}")
    for i, b in blobs.items():
        d = json.loads(git("cat-file", "blob", b))
        yield commits[i][0], {"at": track.parse(d["pulledAt"]), "props": {(p["game"], p["pid"], p["stat"]): p for p in d["props"]}}


def line(label, rows):
    n, m, se = mean_se(rows)
    print(f"{label:44s} {n:4d} plays  {100 * m:+.2f} ± {100 * se:.2f} points" if n else f"{label:44s}    0 plays")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args()
    if not a.practice and datetime.now(timezone.utc) < OPENS:
        sys.exit("Not before Feb 17, 2027: these plays are read once (L28).")
    rows = plays(track.load("data/plays_log.json", {}), a.practice)
    found = {}
    with tempfile.TemporaryDirectory() as tmp:
        for saved, pull in history(rows, os.path.join(tmp, "h")):
            for r in rows:
                if r["key"] not in found and timedelta(0) < saved - track.parse(r["first_seen"]) <= HI + LAG:
                    x = later(r, pull)
                    if x:
                        found[r["key"]] = x
    print("plays with a close value:", len(rows))
    kind = Counter(found.get(r["key"], ("no pull in the window", None))[0] for r in rows)
    print("a later price:", kind["price"], "| rung gone:", kind["gone"], "| left out, game started first:", kind["started"],
          "| left out, no pull in the window:", kind["no pull in the window"])
    got = [(r, found[r["key"]][1]) for r in rows if found.get(r["key"], ("",))[0] == "price"]
    if len(got) < MIN_PLAYS:
        sys.exit(f"THIS STEP: {len(got)} plays with a later price, under {MIN_PLAYS}: no result is shown or read")
    move = Counter("same" if o == r["first_odds"] else "worse" if track.imp(o) > track.imp(r["first_odds"]) else "better" for r, o in got)
    print("against the first price:", dict(move))
    val = lambda r, o: track.pin_clv(r) + track.imp(r["first_odds"]) - track.imp(o)
    line("close value one pull later", [(val(r, o), r["game"]) for r, o in got])
    line("  the same plays at the first price", [(track.pin_clv(r), r["game"]) for r, _ in got])
    for s in sorted({r["sport"] for r, _ in got}):
        line(f"  one pull later, {s}", [(val(r, o), r["game"]) for r, o in got if r["sport"] == s])
    hrs = lambda r: (track.parse(r["start"]) - track.parse(r["first_seen"])).total_seconds() / 3600
    for lo, hi in ((0, 3), (3, 12), (12, 24), (24, 9999)):
        line(f"  first seen {lo} to {hi} hours out" if hi < 9999 else f"  first seen over {lo} hours out",
             [(val(r, o), r["game"]) for r, o in got if lo <= hrs(r) < hi])
    pay = {"win": lambda o: track.imp(o) ** -1 - 1, "loss": lambda o: -1.0, "push": lambda o: 0.0}
    line("return at the later price (% of stake)", [(pay[r["result"]](o), r["game"]) for r, o in got if r["status"] == "graded"])
    n, m, se = mean_se([(val(r, o), r["game"]) for r, o in got])
    print("THIS STEP:", "above zero by 1 SE" if m - se > 0 else "not above zero by 1 SE",
          "(bettable by hand only if the Dec 19 rule passed too)")


if __name__ == "__main__":
    main()
