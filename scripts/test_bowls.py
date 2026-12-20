"""Checks for leaving college bowls out of every record (Ryan, Dec 20, 2026). No network.
Run: python scripts/test_bowls.py"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

# 1. Playoff notes, both eras; everything else in the postseason is a bowl
assert track.playoff_note("College Football Playoff First Round Game")
assert track.playoff_note("Chick-fil-A Peach Bowl - CFP Semifinal")
assert track.playoff_note("Allstate Sugar Bowl - Semifinal")
assert track.playoff_note("CFP NATIONAL CHAMPIONSHIP PRES. BY AT&T")
assert not track.playoff_note("Union Home Mortgage Gasparilla Bowl")
assert not track.playoff_note("Frisco Football Classic")
assert track.game_kind({"season_type": "2", "notes_headline": "SEC Championship"}) == "reg"
assert track.game_kind({"season_type": "3", "notes_headline": "Myrtle Beach Bowl"}) == "bowl"
assert track.game_kind({"season_type": "3", "notes_headline": "College Football Playoff Quarterfinal at the Rose Bowl"}) == "cfp"
assert track.cfb_season("2027-01-05T00:00:00Z") == 2026 and track.cfb_season("2026-12-20T00:00:00Z") == 2026

# 2. Map: matched on ESPN team ids and kickoff (36 h); a game not found is left for the next run
sched = [
    {"id": "1", "season_type": "3", "notes_headline": "Gasparilla Bowl", "start_date": "2026-12-18T19:40Z",
     "home_id": "333", "away_id": "2132", "home_display_name": "Alabama Crimson Tide", "away_display_name": "Cincinnati Bearcats"},
    {"id": "2", "season_type": "3", "notes_headline": "College Football Playoff First Round Game", "start_date": "2026-12-19T17:00Z",
     "home_id": "2633", "away_id": "2294", "home_display_name": "Tennessee Volunteers", "away_display_name": "Iowa Hawkeyes"},
]
index = {
    "a": {"league": "NCAAF", "start": "2026-12-18T19:40:00Z", "home": "333", "away": "2132", "homeName": "Alabama Crimson Tide", "awayName": "Cincinnati Bearcats"},
    "b": {"league": "NCAAF", "start": "2026-12-19T17:00:00Z", "home": "2633", "away": "2294", "homeName": "Tennessee Volunteers", "awayName": "Iowa Hawkeyes"},
    "c": {"league": "NCAAF", "start": "2026-12-21T16:00:00Z", "home": "9", "away": "8", "homeName": "X", "awayName": "Y"},
    "d": {"league": "NBA", "start": "2026-12-18T19:40:00Z", "home": "333", "away": "2132"},
}
posts = {}
assert track.classify_cfb(index, posts, fetch=lambda s: sched) == 2
assert posts["a"]["kind"] == "bowl" and posts["a"]["espn"] == "1" and posts["b"]["kind"] == "cfp"
assert "c" not in posts and "d" not in posts
assert track.classify_cfb(index, posts, fetch=lambda s: (_ for _ in ()).throw(OSError("down"))) == 0  # download fails: no change

# 3. Tag: college bowl plays and rungs only; tags are kept; a Playoff play is untouched
row = lambda game, sport, res="win", profit=10.0: {
    "game": game, "sport": sport, "status": "graded", "result": res, "profit": profit, "start": "2026-12-18T19:40:00Z",
    "first_seen": "2026-12-17T00:00:00+00:00", "first_odds": 100, "first_true": 0.55, "first_edge": 0.05, "first_books": 3,
    "last_odds": 100, "last_true": 0.55, "player": "P", "pid": "P_NCAAF", "team": "-", "stat": "rushing_yards",
    "statLabel": "Rushing yards", "line": 50.5, "side": "o", "book": "dk", "actual": 60}
log = {"1": row("a", "CFB"), "2": row("b", "CFB", "loss", -10.0), "3": row("a", "NBA")}
comp = {"a|P|rushing_yards|50.5": {"s": "2026-12-18T19:40:00Z", "sp": "CFB", "c1": .5, "w1": .5, "c": .5, "w": .6, "r": 1},
        "b|P|rushing_yards|50.5": {"s": "2026-12-19T17:00:00Z", "sp": "CFB", "c1": .5, "w1": .5, "c": .5, "w": .6, "r": 0}}
assert track.tag_bowls([log], [comp], posts) == 2
assert log["1"]["bowl"] == 1 and "bowl" not in log["2"] and "bowl" not in log["3"]
assert comp["a|P|rushing_yards|50.5"]["bowl"] == 1 and "bowl" not in comp["b|P|rushing_yards|50.5"]
assert track.tag_bowls([log], [comp], posts) == 0   # once only

# 4. Results, plays list and head-to-head leave the bowl out
now = datetime(2026, 12, 20, tzinfo=timezone.utc)
res = track.build_results(log, now)
assert res["overall"]["n"] == 2, res["overall"]          # the Playoff play and the NBA play
assert all(r["sport"] != "CFB" or r["result"] == "loss" for r in res["recent"])
assert len(track.build_plays(log, now)["rows"]) == 2
cs = track.compare_summary(comp, now)
assert cs["tracked"] == 1 and cs["last"]["rungs"] == 1

print("ok: bowls tests passed")
