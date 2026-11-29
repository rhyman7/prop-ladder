"""One-time archive of the SportsGameOdds-era Results (runs before build.py in every refresh;
does nothing once done).

On the first Odds API refresh (docs/data.json not yet marked feed "oddsapi"), moves the
play logs, head-to-head logs and Results summaries to data/sgo/ and docs/sgo/, and writes
data/sgo/games_index.json from the last SportsGameOdds docs/data.json so that the
archived plays still pending can be graded from ESPN (matched on team names). The Wide
version's pages and data stay where they are, frozen at the last SportsGameOdds pull.
"""
import json
import os
import shutil

ROOT = os.path.join(os.path.dirname(__file__), "..")
MOVES = [
    ("data/plays_log.json", "data/sgo/plays_log.json"),
    ("data/wide_plays_log.json", "data/sgo/wide_plays_log.json"),
    ("data/pin_plays_log.json", "data/sgo/pin_plays_log.json"),
    ("data/compare_log.json", "data/sgo/compare_log.json"),
    ("data/compare_pin_log.json", "data/sgo/compare_pin_log.json"),
    ("docs/results.json", "docs/sgo/results.json"),
    ("docs/results_plays.json", "docs/sgo/results_plays.json"),
    ("docs/wide/results.json", "docs/sgo/wide/results.json"),
    ("docs/wide/results_plays.json", "docs/sgo/wide/results_plays.json"),
    ("docs/pinnacle/results.json", "docs/sgo/pinnacle/results.json"),
    ("docs/pinnacle/results_plays.json", "docs/sgo/pinnacle/results_plays.json"),
    ("docs/compare.json", "docs/sgo/compare.json"),
    ("docs/compare_pin.json", "docs/sgo/compare_pin.json"),
]
LEAGUE = {"NFL": "NFL", "CFB": "NCAAF", "NBA": "NBA", "NCAAB": "NCAAB"}


def main():
    p = lambda rel: os.path.join(ROOT, rel)
    try:
        with open(p("docs/data.json")) as f:
            cur = json.load(f)
    except Exception:
        cur = {}
    if cur.get("feed") == "oddsapi" or os.path.exists(p("data/sgo/games_index.json")):
        print("archive_sgo: already done")
        return
    for a, b in MOVES:
        if os.path.exists(p(a)):
            os.makedirs(os.path.dirname(p(b)), exist_ok=True)
            shutil.move(p(a), p(b))
    names = {}
    for pr in cur.get("props", []):
        names.setdefault(pr["game"], {})[pr["pid"]] = pr["player"]
    index = {g["id"]: {"id": g["id"], "league": LEAGUE.get(g["sport"], g["sport"]), "start": g["start"],
                       "home": None, "away": None, "homeName": (g.get("home") or {}).get("name"),
                       "awayName": (g.get("away") or {}).get("name"), "players": names.get(g["id"], {})}
             for g in cur.get("games", []) if g.get("start")}
    os.makedirs(p("data/sgo"), exist_ok=True)
    with open(p("data/sgo/games_index.json"), "w") as f:
        json.dump(index, f, separators=(",", ":"))
    print(f"archive_sgo: moved the SportsGameOdds Results to data/sgo and docs/sgo; {len(index)} games indexed for grading")


if __name__ == "__main__":
    main()
