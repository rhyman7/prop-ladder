"""Prop Ladder backtest (T6 of claude/plan-5m-backfill-tests-2026-11-29.md).

Rebuilds the pages' true probability from the past-ladder history (prop-ladder data/history/*.csv.gz)
with the live code itself (scripts/oddsapi.convert, scripts/build.build_prop, pool_vig, merge_yes_no),
grades every rung on final box scores and writes:
  out/<LEAGUE>_rungs.parquet  one row per rung: true prob (9 books, n), DK/FD prices, Pinnacle de-vig, result
Usage: python pl_backtest.py NFL 2023,2024,2025
"""
import gzip, csv, sys, os, re, math, statistics as st
from collections import defaultdict
from datetime import datetime, timezone
import pandas as pd

PL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, PL)
import oddsapi, build  # noqa

HIST = os.environ.get("HIST", os.path.join(PL, "..", "data", "history"))
GR = os.environ.get("GRADE_DIR", "grade")
OUT = os.environ.get("OUT_DIR", "backtest_out")
os.makedirs(OUT, exist_ok=True)
BOOKCOLS = list(oddsapi.BOOKS.values())
API_KEY = {v: k for k, v in oddsapi.BOOKS.items()}


class NoRost:
    def players(self, *a):
        return {}


def _event(eid, rows):
    r0 = rows[0]
    books = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for b in BOOKCOLS:
            for s, name in (("o", "Over"), ("u", "Under")):
                v = r.get(f"{b}_{s}")
                if v not in (None, ""):
                    oc = {"name": name, "description": r["player"], "price": float(v)}
                    if r["line"] != "":
                        oc["point"] = float(r["line"])
                    if r["market"] == "player_anytime_td":
                        oc["name"] = "Yes" if s == "o" else "No"
                    books[b][r["market"]].append(oc)
    return {"id": eid, "commence_time": r0["commence"], "home_team": r0["home"], "away_team": r0["away"],
            "bookmakers": [{"key": API_KEY[b], "markets": [{"key": m, "outcomes": oc} for m, oc in mk.items()]}
                           for b, mk in books.items()]}


def events_from(path):
    """Streams events (rows are written game by game)."""
    cur, rows = None, []
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if not r.get("market"):
                continue
            if r["event_id"] != cur and rows:
                yield _event(cur, rows)
                rows = []
            cur = r["event_id"]
            rows.append(r)
    if rows:
        yield _event(cur, rows)


def props_of(league, ev):
    e, _ = oddsapi.convert(league, ev, None, None, NoRost(), datetime.now(timezone.utc))
    odds = e["odds"]
    build.merge_yes_no(odds)
    for oid, o in odds.items():
        if o.get("sideID") != "over":
            continue
        u = odds.get(o.get("opposingOddID") or "") or {}
        yield (ev, e["players"], o, u)


def pinnacle_fair(o, u):
    """{line: Pinnacle's de-vigged P(over)}: its vig (power k) from its own two-sided line nearest 50%."""
    oq = build.quotes((o.get("byBookmaker") or {}).get("pinnacle") or {})
    uq = build.quotes((u.get("byBookmaker") or {}).get("pinnacle") or {})
    two = [(ln, build.imp(oq[ln]), build.imp(uq[ln])) for ln in oq if ln in uq]
    if not two:
        return {}
    ln, po, pu = min(two, key=lambda t: abs(t[1] / (t[1] + t[2]) - 0.5))
    if po + pu <= 1:
        return {}
    k = build.power_k(po, pu)
    out = {l: build.imp(v) ** k for l, v in oq.items()}
    for l, v in uq.items():
        out.setdefault(l, 1 - build.imp(v) ** k)
    return out


def stat_value(league, stat, row):
    g = row.get
    if league == "NCAAF":
        f = lambda k: float(g(k) or 0)
        m = {"passing_yards": f("pass_yds"), "passing_touchdowns": f("pass_td"), "passing_completions": f("completions"),
             "passing_attempts": f("pass_att"), "passing_interceptions": f("ints"), "rushing_yards": f("rush_yds"),
             "rushing_attempts": f("carries"), "receiving_receptions": f("receptions"), "receiving_yards": f("rec_yds"),
             "rushing+receiving_yards": f("rush_yds") + f("rec_yds"), "passing+rushing_yards": f("pass_yds") + f("rush_yds"),
             "defense_sacks": f("sacks_made"), "defense_combinedTackles": f("tackles"),
             "touchdowns": f("rush_td") + f("rec_td")}
        return m.get(stat)
    if league in ("NBA", "NCAAB"):
        m = {"points": g("points"), "rebounds": g("rebounds"), "assists": g("assists"),
             "threePointersMade": g("three_point_field_goals_made"), "blocks": g("blocks"), "steals": g("steals"),
             "turnovers": g("turnovers")}
        if stat in m:
            return m[stat]
        parts = stat.split("+")
        if all(p in m for p in parts):
            return sum(m[p] for p in parts)
        return None
    f = lambda k: float(g(k) or 0)
    m = {"passing_yards": f("passing_yards"), "passing_touchdowns": f("passing_tds"), "passing_completions": f("completions"),
         "passing_attempts": f("attempts"), "passing_interceptions": f("passing_interceptions"),
         "rushing_yards": f("rushing_yards"), "rushing_attempts": f("carries"), "receiving_receptions": f("receptions"),
         "receiving_yards": f("receiving_yards"), "rushing+receiving_yards": f("rushing_yards") + f("receiving_yards"),
         "passing+rushing_yards": f("passing_yards") + f("rushing_yards"), "defense_sacks": f("def_sacks"),
         "defense_soloTackles": f("def_tackles_solo"), "defense_combinedTackles": f("def_tackles_solo") + f("def_tackle_assists"),
         "defense_assistedTackles": f("def_tackle_assists"), "defense_interceptions": f("def_interceptions"),
         "kicking_totalPoints": 3 * f("fg_made") + f("pat_made"), "fieldGoals_made": f("fg_made"), "extraPoints_kicksMade": f("pat_made"),
         "touchdowns": f("rushing_tds") + f("receiving_tds") + f("special_teams_tds") + f("def_tds")}
    return m.get(stat)


def results(league, seasons):
    """{(ET date, normalized name): stats row}"""
    res = {}
    if league == "NCAAF":
        FB = os.environ.get("FB_CFB_CACHE", "fb-value-board/data/cfb/cache")
        for s in seasons:
            g = pd.read_csv(f"{FB}/games_{s}.csv", usecols=["game_id", "kickoff"])
            g["d"] = pd.to_datetime(g.kickoff, utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
            gd = dict(zip(g.game_id, g.d))
            info = pd.read_csv(f"{FB}/player_info_{s}.csv").drop_duplicates("player_id").set_index("player_id")["name"]
            pg = pd.read_csv(f"{FB}/player_games_{s}.csv")
            pg["name"] = pg.player_id.map(info)
            for r in pg.to_dict("records"):
                d = gd.get(r["game_id"])
                if d and isinstance(r["name"], str):
                    res[(d, oddsapi.norm(r["name"].strip()))] = r
        return res
    if league in ("NBA", "NCAAB"):
        pre = "nba" if league == "NBA" else "cbb"
        for s in seasons:
            d = pd.read_parquet(f"{GR}/{pre}_box_{s}.parquet")
            d = d[(d["did_not_play"] != True) & (pd.to_numeric(d["minutes"], errors="coerce").fillna(0) > 0)]
            for r in d.to_dict("records"):
                res[(str(r["game_date"])[:10], oddsapi.norm(r["athlete_display_name"]))] = r
        return res
    sched = pd.read_csv(f"{GR}/nfl_games.csv")
    sched = sched[sched.season.isin([int(s) for s in seasons])]
    gdate = dict(zip(sched.game_id, sched.gameday))
    for s in seasons:
        d = pd.read_csv(f"{GR}/nfl_{s}.csv.gz", low_memory=False)
        for r in d.to_dict("records"):
            dt = gdate.get(r["game_id"])
            if dt is None:
                continue
            for nm in {r.get("player_display_name"), r.get("player_name")}:
                if isinstance(nm, str):
                    res[(dt, oddsapi.norm(nm))] = r
    return res


def et_date(iso):
    t = pd.Timestamp(iso).tz_convert("America/New_York")
    return t.strftime("%Y-%m-%d")


def run(league, seasons):
    res = results(league, seasons)
    rows = []
    for s in seasons:
        path = f"{HIST}/{league}_{s}.csv.gz"
        if not os.path.exists(path):
            print("missing", path)
            continue
        def weeks():
            wk, items = None, []
            for ev in events_from(path):
                w = pd.Timestamp(ev["commence_time"]).tz_convert("America/New_York").strftime("%G-%V")
                if w != wk and items:
                    yield items
                    items = []
                wk = w
                items += list(props_of(league, ev))
            if items:
                yield items
        for items in weeks():
            build.POOLED_K.clear()
            build.pool_vig([(o, u) for _, _, o, u in items if o.get("statID") in build.ONE_SIDED_STATS])
            for ev, players, o, u in items:
                stat = o.get("statID")
                if stat and ("longest" in stat.lower()):
                    continue
                p9 = build.build_prop(o, u)
                if not p9:
                    continue
                pin_r = pinnacle_fair(o, u)
                name = (players.get(o["playerID"]) or {}).get("name")
                d = et_date(ev["commence_time"])
                sr = res.get((d, oddsapi.norm(re.sub(r"\s*\([^)]*\)\s*$", "", name or ""))))
                val = stat_value(league, stat, sr) if sr is not None else None
                for r in p9["rungs"]:
                    pr = pin_r.get(r["l"])
                    rows.append((league, s, ev["id"], d, name, stat, r["l"], r["po"], r["n"], r["a"], pr,
                                 r.get("dko"), r.get("dku"), r.get("fdo"), r.get("fdu"), val))
        print(league, s, "rungs so far", len(rows), flush=True)
    df = pd.DataFrame(rows, columns=["league", "season", "event", "date", "player", "stat", "line", "po", "n", "anchor",
                                     "pin_po", "dko", "dku", "fdo", "fdu", "actual"])
    df.to_parquet(f"{OUT}/{league}_rungs_{'-'.join(seasons)}.parquet")
    print("matched share", df["actual"].notna().mean().round(3), "rows", len(df))
    return df


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2].split(","))
