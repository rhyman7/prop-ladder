"""One-time correction of two Prop Ladder records (Outstanding tracker L29; Ryan's OK, Jan 2, 2027). Ran once,
in the pull request that added it; kept as the record of what it did. It refuses to run twice.

1. Plays and rungs logged twice on Nov 29, 2026, because the feed spelled three players two ways (J.J. McCarthy,
   T.J. Hockenson, C.J. Stroud). The copy seen later gets `dup: 1` and no longer counts. No row is removed.
2. NFL sack rungs in the two Fixed head-to-head logs where the player finished exactly on the line (half a sack on
   0.5). They were graded as unders; they are pushes, so they become "v". The old grade is kept in `rc`, as the
   stat re-checks do. Sacks: nflverse weekly player stats (a CSV path is the argument), which agree with ESPN on
   every sack the play logs hold.
"""
import collections
import json
import os
import re
import sys
from datetime import date, timedelta

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

AT = "2027-01-02T12:30:00+00:00"
MARK = "data/corrections/l29-doubles-and-sack-pushes.json"
letters = lambda s: re.sub(r"(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z]", "", s.lower()))


def pid_name(pid):
    return letters("".join(x for x in pid.removesuffix("_NFL").split("_") if not x.isdigit()))


def nfl_week(start):
    return 12 + ((track.parse(start) - timedelta(hours=5)).date() - date(2026, 11, 24)).days // 7


def main():
    if os.path.exists(track._abs(MARK)):
        sys.exit("already run")
    files = set()

    def changed(name, row):
        files.update(f"data/{name}/{track.log_day(row)}{x}" for x in (".json",))

    for name in ("plays_log", "pin_plays_log"):
        log, by = track.load(f"data/{name}.json", {}), collections.defaultdict(list)
        for r in log.values():
            by[(r["game"], letters(r["player"]), r["stat"], float(r["line"]), r["side"], r["book"])].append(r)
        two = [v for v in by.values() if len(v) > 1]
        for v in two:
            assert len(v) == 2 and v[0]["first_seen"] != v[1]["first_seen"] and v[0]["result"] == v[1]["result"]
            r = max(v, key=lambda r: r["first_seen"])
            r["dup"] = 1
            changed(name, r)
        print(name, "second copies marked:", len(two))
        track.save(f"data/{name}.json", log)
    log, by = track.load("data/compare_pin_log.json", {}), collections.defaultdict(list)
    for k in log:
        g, pid, stat, line = k.split("|")
        by[(g, letters(pid.removesuffix("_NFL")), stat, line)].append(k)
    two = [v for v in by.values() if len(v) > 1]
    for v in two:
        k = next(k for k in v if re.match(r"[A-Z]_[A-Z]_", k.split("|")[1]))      # one spelling kept throughout: TJ, JJ, CJ
        log[k]["dup"] = 1
        changed("compare_pin_log", log[k])
    print("compare_pin_log second copies marked:", len(two))
    track.save("data/compare_pin_log.json", log)

    w = pd.read_csv(sys.argv[1], low_memory=False)
    sacks = {(letters(str(r.player_display_name)), int(r.week)): float(r.def_sacks) for r in w[w.def_sacks.notna()].itertuples()}
    for name in ("compare_fixed_log", "compare_fixed_alt_log"):
        log, n = track.load(f"data/{name}.json", {}), 0
        for k, c in log.items():
            g, pid, stat, line = k.split("|")
            if stat == "defense_sacks" and c.get("r") in (0, 1) and sacks.get((pid_name(pid), nfl_week(c["s"]))) == float(line):
                c.setdefault("rc", []).append([c["r"], AT])
                c["r"] = "v"
                changed(name, c)
                n += 1
        print(name, "pushed sack rungs:", n)
        track.save(f"data/{name}.json", log)
    os.makedirs(os.path.dirname(track._abs(MARK)), exist_ok=True)
    with open(track._abs(MARK), "w") as f:
        json.dump({"files": sorted(files), "decision": "claude/fix-decisions.md, L29 (Ryan, Jan 2, 2027): Nov 29 plays and rungs logged under two "
                   "spellings count once; NFL sack rungs that landed on the line are pushes, not unders", "date": "2027-01-02"}, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
