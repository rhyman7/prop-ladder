"""A PRE-GAME run (Ryan, Dec 27, 2026; refresh-pregame.yml): build.py with PREGAME=1 re-prices only games starting
in the next 3 hours, is never a FULL run, and does nothing when no game is that close or the prices are new.
No network: build.py on a temporary copy with test_keep_last_prices.py's made-up feed.
Run: python scripts/test_pregame.py"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_keep_last_prices as K

# the same feed, with the day taken from the environment (games: "near" Dec 23 18:00 UTC, "far" Dec 24 07:00 UTC)
CHILD = K.CHILD.replace("cls(2026, 12, 22, hour, 0, 0, tzinfo=tz)", "cls(2026, 12, int(os.environ['TEST_DAY']), hour, 0, 0, tzinfo=tz)")
assert CHILD != K.CHILD


def pregame(root, day, hour, **env):
    out = os.path.join(root, "gh_out")
    open(out, "w").close()
    e = dict(os.environ, GITHUB_OUTPUT=out, ODDS_API_KEY="x", PREGAME="1", TEST_DAY=str(day), **env)
    e.pop("FORCE_FULL", None)
    r = subprocess.run([sys.executable, "-c", CHILD, "ok", str(hour), os.path.join(root, "scripts")], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.load(open(os.path.join(root, "docs/data.json"))), open(out).read().strip(), r.stdout


if __name__ == "__main__":
    # 1. no game within 3 hours (the nearest is 28 hours away): nothing is pulled and no file moves
    root, was = K.fresh()
    before = K.snap(root)
    d, flag, log = pregame(root, 22, 14)
    assert flag == "pregame=idle" and K.snap(root) == before and "no game starts" in log, (flag, log)

    # 2. two hours before the "near" games, 32 hours after the last FULL run: only they are re-priced
    d, flag, log = pregame(root, 23, 16)
    assert flag == "pregame=pull" and d["mode"] == "pregame", (flag, d.get("mode"))
    assert d["lastFull"] == was["lastFull"] and d["pulledAt"] != was["pulledAt"]     # never FULL; the FULL clock is left alone
    old = {p["game"]: p for p in was["props"]}
    assert len(d["games"]) == 4 and len(d["props"]) == 4
    for p in d["props"]:
        if p["game"].endswith("_near"):
            assert p["asOf"] == d["pulledAt"] and p["rungs"] != old[p["game"]]["rungs"], p["game"]
        else:   # farther games keep their last prices and their own time
            assert p["asOf"] == was["pulledAt"] and p["rungs"] == old[p["game"]]["rungs"] and "kept" not in p, p["game"]
    assert {g["id"]: g["asOf"] for g in d["games"]} == {g["id"]: (d["pulledAt"] if g["id"].endswith("_near") else was["pulledAt"]) for g in was["games"]}
    # the farther games' players keep their Pinnacle lines; the near ones have this run's
    was_q = {tuple(q[:4]): q for q in json.loads(before["data/pinnacle_quotes.json"])["quotes"]}
    now_q = {tuple(q[:4]): q for q in json.load(open(os.path.join(root, "data/pinnacle_quotes.json")))["quotes"]}
    assert set(now_q) == set(was_q) and len(now_q) == 4
    assert all(now_q[k] == was_q[k] for k in now_q if "far" in k[2]) and sum(1 for k in now_q if "far" in k[2]) == 2
    assert d["sportOk"] == was["sportOk"]     # the 3-hour price alert still times the hourly refresh

    # 3. prices newer than PREGAME_MIN_AGE_MIN (the hourly run just went): nothing is pulled
    before = K.snap(root)
    d, flag, log = pregame(root, 23, 17, PREGAME_MIN_AGE_MIN="90")
    assert flag == "pregame=idle" and K.snap(root) == before and "minutes old" in log, (flag, log)

    # 4. a pull that fails leaves every file alone, as on any run
    CHILD = CHILD.replace('mode == "refused"', "True")
    d, flag, log = pregame(root, 23, 17)
    assert "pull=failed" in flag and K.snap(root) == before, flag
    print("pre-game run: all checks pass")
