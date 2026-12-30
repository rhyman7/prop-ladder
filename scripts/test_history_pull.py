"""Checks for scripts/history_pull.py that need no key and no network: python scripts/test_history_pull.py"""
import csv
import gzip
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import history_pull as h  # noqa: E402

UTC = timezone.utc
FOUR = "player_points,player_rebounds,player_assists,player_threes"


def test_started():
    tip = datetime(2027, 4, 12, 2, 30, tzinfo=UTC)
    assert not h.started(tip, datetime(2027, 4, 12, 2, tzinfo=UTC))
    assert h.started(tip, datetime(2027, 4, 12, 11, tzinfo=UTC))


def test_markets():
    assert h.pick_markets("NBA", FOUR) == FOUR.split(",")
    assert h.pick_markets("NBA", "") == h.oddsapi.markets("NBA")
    try:
        h.pick_markets("NBA", "player_point")
    except SystemExit:
        return
    raise AssertionError("a misspelt market must stop the run")


def test_run_stops_at_unplayed_days_and_resumes():
    """The last day's game is a day away: it is not bought, and a second run buys nothing more."""
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today - timedelta(days=4), today - timedelta(days=3), today + timedelta(days=1)]
    asked = []

    def fake(path, params):
        if path.endswith("/events"):
            d = datetime.fromisoformat(params["date"].replace("Z", "+00:00"))
            return {"data": [{"id": f"g{d:%m%d}", "commence_time": h.iso(d + timedelta(hours=9)), "home_team": "H", "away_team": "A"}]}
        asked.append((path.split("/")[-2], params["markets"]))
        return {"timestamp": params["date"], "data": {"id": asked[-1][0], "commence_time": params["date"], "home_team": "H", "away_team": "A",
                "bookmakers": [{"key": "draftkings", "markets": [{"key": "player_points", "outcomes": [
                    {"name": "Over", "description": "P", "point": 20.5, "price": -110}, {"name": "Under", "description": "P", "point": 20.5, "price": -110}]}]}]}}

    h.oddsapi.odds_api, h.oddsapi.KEY = fake, "test"
    h.SEASONS["NBA"]["2099"] = (f"{days[0]:%Y-%m-%d}", f"{days[2]:%Y-%m-%d}")
    os.environ.update(LEAGUE="NBA", SEASONS="2099", MAX_CREDITS="1000", MARKETS=FOUR)
    with tempfile.TemporaryDirectory() as t:
        h.OUT = t
        h.main()
        n = len(asked)
        assert all(m == FOUR for _, m in asked)
        assert f"g{days[2]:%m%d}" not in [g for g, _ in asked]
        h.main()
        assert len(asked) == n
        with gzip.open(os.path.join(t, "NBA_2099.csv.gz"), "rt", newline="") as f:
            got = list(csv.DictReader(f))
        assert len(got) == n and got[0]["draftkings_o"] == "-110", got[0]


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
