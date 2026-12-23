"""A failed price pull keeps the last prices (Dec 22, 2026; plan-silent-failure-alerts). No network: runs
build.py on a temporary copy with a made-up feed. Run: python scripts/test_keep_last_prices.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHILD = r'''
import datetime as D, json, os, runpy, sys
mode, hour, scripts = sys.argv[1], int(sys.argv[2]), sys.argv[3]
class Fixed(D.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 22, hour, 0, 0, tzinfo=tz)
D.datetime = Fixed
sys.path.insert(0, scripts)
import oddsapi
START = {"near": "2026-12-23T18:00:00Z", "far": "2026-12-24T07:00:00Z"}
GAMES = {"americanfootball_nfl": ["near", "far"], "basketball_nba": ["near", "far"]}
MK = {"americanfootball_nfl": "player_reception_yds", "basketball_nba": "player_points"}
def body(sport, gid, p):
    return {"id": gid, "home_team": "Home", "away_team": "Away", "commence_time": START[gid.split("_")[-1]], "bookmakers": [
        {"key": k, "markets": [{"key": MK[sport], "outcomes": [
            {"name": n, "description": "Player " + gid, "point": 20.5, "price": p} for n in ("Over", "Under")]}]}
        for k in ("draftkings", "fanduel", "betmgm", "pinnacle")]}
def fake(path, params):
    sport = path.split("/")[2]
    if mode == "refused" or (mode == "nba" and sport == "basketball_nba"):
        return {"error": "HTTP 401"}
    if path.endswith("/events"):
        if mode == "empty":
            return []
        return [{"id": f"{sport}_{g}", "home_team": "Home", "away_team": "Away", "commence_time": START[g]} for g in GAMES.get(sport, [])]
    gid = path.split("/")[4]
    if mode == "spent" or (mode == "game" and gid == "americanfootball_nfl_near"):
        return {"error": "HTTP 401"}
    if params["bookmakers"] == "kalshi":
        return {"bookmakers": []}
    return body(sport, gid, -110 if hour < 12 else -115)
oddsapi.odds_api = fake
oddsapi._open = lambda *a, **k: ({"error": "no network"}, {})
sys.argv = ["build.py"]
runpy.run_path(os.path.join(scripts, "build.py"), run_name="__main__")
'''
FILES = ("docs/data.json", "data/pinnacle_quotes.json", "data/kalshi_quotes.json", "data/games_index.json")


def build(root, mode, hour, full=False):
    out = os.path.join(root, "gh_out")
    open(out, "w").close()
    env = dict(os.environ, GITHUB_OUTPUT=out, ODDS_API_KEY="x")
    env.pop("FORCE_FULL", None)
    if full:
        env["FORCE_FULL"] = "1"
    r = subprocess.run([sys.executable, "-c", CHILD, mode, str(hour), os.path.join(root, "scripts")], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.load(open(os.path.join(root, "docs/data.json"))), open(out).read().strip()


def fresh(scripts=HERE):
    root = tempfile.mkdtemp()
    shutil.copytree(scripts, os.path.join(root, "scripts"), ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("docs", "data"):
        os.makedirs(os.path.join(root, d))
    for f in ("fix_params.json",):
        shutil.copy(os.path.join(ROOT, "data", f), os.path.join(root, "data", f))
    d, flag = build(root, "ok", 8, full=True)
    assert len(d["games"]) == 4 and len(d["props"]) == 4 and flag == "", (len(d["games"]), len(d["props"]), flag)
    return root, d


def snap(root):
    return {f: open(os.path.join(root, f)).read() for f in FILES}


if __name__ == "__main__":
    # refused key, or a spent balance (the free events list still answers): no price file moves, near or full
    for mode in ("refused", "spent"):
        for full in (False, True):
            root, _ = fresh()
            before = snap(root)
            _, flag = build(root, mode, 14, full)
            assert flag == "pull=failed" and snap(root) == before, (mode, full, flag)
    # one sport refused: it keeps its games, prices, times and Pinnacle lines; the other is new
    for full in (False, True):
        root, was = fresh()
        d, flag = build(root, "nba", 14, full)
        assert flag == "pull=partial" and len(d["games"]) == 4 and len(d["props"]) == 4, flag
        old = {p["game"]: p for p in was["props"]}
        for p in d["props"]:
            if p["sport"] == "NBA":
                assert p["kept"] == 1 and p["asOf"] == was["pulledAt"] and p["rungs"] == old[p["game"]]["rungs"]
            else:
                assert "kept" not in p
        assert d["sportOk"]["NBA"] == was["pulledAt"] and d["sportOk"]["NFL"] == d["pulledAt"]
        assert any(q[0] == "NBA" for q in json.load(open(os.path.join(root, "data/pinnacle_quotes.json")))["quotes"])
        d2, flag = build(root, "nba", 16, full)                      # still down: the time doesn't creep forward
        assert d2["sportOk"]["NBA"] == was["pulledAt"]
        d3, flag = build(root, "ok", 18, True)                       # back: nothing is left marked
        assert flag == "" and not any("kept" in p for p in d3["props"]) and len(set(d3["sportOk"].values())) == 1
    # one game refused: only that game keeps its prices, and the run is not failed for it
    root, was = fresh()
    d, flag = build(root, "game", 14, True)
    assert flag == "" and [p["game"] for p in d["props"] if p.get("kept")] == ["americanfootball_nfl_near"] and len(d["props"]) == 4
    # a valid empty answer is still "no games"
    root, _ = fresh()
    d, flag = build(root, "empty", 14, True)
    assert flag == "" and d["games"] == [] and d["props"] == []
    # nothing is logged from a kept price
    sys.path.insert(0, HERE)
    import track
    prop = {"game": "g", "pid": "p", "stat": "points", "sport": "NBA", "start": "2026-12-23T18:00:00Z", "player": "P", "statLabel": "Points",
            "rungs": [{"l": 20.5, "po": 0.6, "pu": 0.4, "n": 5, "a": True, "dko": 150, "sf": 1}]}
    for kept, n in ((None, 1), (1, 0)):
        data = {"pulledAt": "2026-12-22T14:00:00+00:00", "props": [dict(prop, **({"kept": 1} if kept else {}))]}
        assert track.log_plays({}, data)[0] == n and track.log_compare({}, data, data) == n
    print("keep last prices: all checks pass")
