"""Past prop ladders from The Odds API, for the Prop Ladder backtest (Nov 29, 2026).

Why: the true probabilities on the pages are untested and the Results page has only days of
plays. This pulls the same books and markets the live pages use (oddsapi.BOOKS, oddsapi.markets)
for past games, so the method and the sweet-spot rule can be graded on whole seasons.

What: for each day in the season, the historical events list (1 credit), then for each game one
historical event-odds call at SNAP_MIN minutes before kickoff/tip with every Prop Ladder market and
the ten named books (one region). Cost: 10 x markets returned per game (historical calls cost ten
times live ones). The Odds API keeps player props from May 2023.

Out: data/history/<LEAGUE>_<season>.csv.gz, one row per game, market, player and line, with each
book's over and under price in its own columns (blank where the book has no price). Resumable:
games already in the file are skipped, so a run that stops is continued by a new run.

    LEAGUE=NFL SEASONS=2023,2024,2025 MAX_CREDITS=400000 python scripts/history_pull.py
    SNAP_MIN=1440 ... writes data/history/NFL_<season>_s1440.csv.gz (24 hours before)
    LEAGUE=NBA SEASONS=2027 MARKETS=player_points,player_rebounds,player_assists,player_threes
        MAX_CREDITS=60000 ... only those markets (F32, Dec 30, 2026: the April 2027 NBA rechecks; about
        49,000 credits for the regular season). A game is asked for once, so a season pulled with
        MARKETS does not get its other markets from a later run.

A game that has not started is skipped, so a run started before a season ends buys only the games
already played and a later run carries on.

Data only: nothing here changes the pages, the play log or Results.
"""
import csv
import gzip
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import oddsapi  # noqa: E402

OUT = os.path.join(oddsapi.ROOT, "data", "history")
SNAP_MIN = int(os.environ.get("SNAP_MIN", 60))
# A second snapshot time (e.g. SNAP_MIN=1440, 24 hours before) goes to its own files so the
# 60-minute ones are never mixed with it (added Nov 29, 2026 for the line-movement test).
TAG = "" if SNAP_MIN == 60 else f"_s{SNAP_MIN}"
# season -> first and last day (regular season and playoffs)
SEASONS = {
    "NFL": {"2023": ("2023-09-07", "2024-02-11"), "2024": ("2024-09-05", "2025-02-09"),
            "2025": ("2025-09-04", "2026-02-08")},
    "NBA": {"2024": ("2023-10-24", "2024-06-17"), "2025": ("2024-10-22", "2025-06-22"),
            "2026": ("2025-10-21", "2026-06-21"),
            "2027": ("2026-10-20", "2027-04-11")},        # regular season only (F32, Dec 30, 2026)
    "NCAAF": {"2023": ("2023-08-26", "2024-01-08"), "2024": ("2024-08-24", "2025-01-20"),
              "2025": ("2025-08-23", "2026-01-19")},
    "NCAAB": {"2024": ("2023-11-06", "2024-04-08"), "2025": ("2024-11-04", "2025-04-07"),
              "2026": ("2025-11-03", "2026-04-06")},
}
BOOK_KEYS = list(oddsapi.BOOKS)
COLS = (["event_id", "commence", "snapshot", "home", "away", "market", "player", "line"]
        + [f"{oddsapi.BOOKS[b]}_{s}" for b in BOOK_KEYS for s in ("o", "u")])


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def started(tip, now=None):
    """Whether a game has started. A past-odds call for a time still to come would save today's prices
    as that game's."""
    return tip <= (now or datetime.now(timezone.utc))


def pick_markets(league, asked):
    """The MARKETS setting as a list, or every Prop Ladder market when it is blank."""
    every = oddsapi.markets(league)
    want = [m.strip() for m in (asked or "").split(",") if m.strip()]
    bad = [m for m in want if m not in every]
    if bad:
        sys.exit(f"MARKETS not known for {league}: {', '.join(bad)}")
    return want or every


def rows(ev, snap):
    """Wide rows: one per market, player and line; each book's over/yes and under/no price."""
    out = {}
    for bk in ev.get("bookmakers", []):
        book = oddsapi.BOOKS.get(bk.get("key"))
        if not book:
            continue
        for m in bk.get("markets", []):
            for o in m.get("outcomes", []):
                name = (o.get("name") or "").lower()
                side = "o" if name in ("over", "yes") else "u" if name in ("under", "no") else None
                if side is None:
                    continue
                pt = o.get("point")
                key = (m["key"], o.get("description") or "", "" if pt is None else pt)
                r = out.setdefault(key, {"event_id": ev["id"], "commence": ev["commence_time"], "snapshot": snap,
                                         "home": ev["home_team"], "away": ev["away_team"], "market": m["key"],
                                         "player": key[1], "line": key[2]})
                r[f"{book}_{side}"] = o.get("price")
    return list(out.values())


def main():
    if not oddsapi.KEY:
        sys.exit("ODDS_API_KEY is not set")
    league = os.environ.get("LEAGUE", "NFL")
    sport = oddsapi.LEAGUES[league][0]
    cap = int(os.environ["MAX_CREDITS"])
    mk = ",".join(pick_markets(league, os.environ.get("MARKETS")))
    books = ",".join(BOOK_KEYS)
    os.makedirs(OUT, exist_ok=True)
    for season in os.environ.get("SEASONS", ",".join(SEASONS[league])).split(","):
        path = os.path.join(OUT, f"{league}_{season}{TAG}.csv.gz")
        done = set()
        if os.path.exists(path):
            with gzip.open(path, "rt", newline="") as f:
                done = {r["event_id"] for r in csv.DictReader(f)}
        new = not os.path.exists(path)
        a, b = (date.fromisoformat(x) for x in SEASONS[league][season])
        n_games = 0
        with gzip.open(path, "at", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if new:
                w.writeheader()
            d = a
            while d <= b:
                d0 = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
                d += timedelta(days=1)
                if not started(d0 + timedelta(hours=15)):
                    print(f"stopping at {d0:%Y-%m-%d}: that day has not been played yet")
                    break
                if oddsapi.Usage.used + 500 > cap:
                    print(f"stopping: {oddsapi.Usage.used} credits used, cap {cap}")
                    return
                evs = oddsapi.odds_api(f"/historical/sports/{sport}/events", {"date": iso(d0 + timedelta(hours=15))})
                for e in sorted((evs or {}).get("data", []) or [], key=lambda e: e["id"]):
                    tip = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
                    if not (d0 + timedelta(hours=15) <= tip < d0 + timedelta(hours=39)) or e["id"] in done or not started(tip):
                        continue
                    snap = tip - timedelta(minutes=SNAP_MIN)
                    body = oddsapi.odds_api(f"/historical/sports/{sport}/events/{e['id']}/odds",
                                            {"markets": mk, "bookmakers": books, "oddsFormat": "american",
                                             "date": iso(snap)})
                    if not isinstance(body, dict) or "data" not in body:
                        print("  failed", league, e["commence_time"], e.get("home_team"), (body or {}).get("error"))
                        continue
                    rs = rows(body["data"] or {}, body.get("timestamp") or iso(snap))
                    for r in rs or [{"event_id": e["id"], "commence": e["commence_time"]}]:
                        w.writerow(r)
                    done.add(e["id"])
                    n_games += 1
                    f.flush()
        print(f"{league} {season}: {n_games} new games; credits used so far {oddsapi.Usage.used}, "
              f"remaining {oddsapi.Usage.remaining}")


if __name__ == "__main__":
    main()
    print("total credits used:", oddsapi.Usage.used, "remaining:", oddsapi.Usage.remaining)
