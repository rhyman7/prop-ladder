"""Final player stats for grading, from ESPN's free public API (no key; from Nov 29, 2026,
replacing SportsGameOdds' `score`).

For each game in data/games_index.json (written by build.py: league, kickoff, ESPN team
ids and names, player names by player id), find the ESPN event on that day's scoreboard,
read its box score, and return each player's number for every stat the pages price.

Limits:
- Football box scores list only players who recorded a stat. A player in no category is
  treated as not having played (void at DraftKings/FanDuel; NO on Kalshi). A receiver who
  played but caught nothing is therefore voided rather than graded a loss.
- ESPN has no longest completion in football box scores: those props are voided.
- Anytime TD = rushing + receiving + kick and punt return + interception return TDs.
"""
import json
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from oddsapi import LEAGUES, espn, norm  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
ET = timezone(timedelta(hours=-5))
SCOREBOARD_EXTRA = {"NCAAF": "&groups=80&limit=400", "NCAAB": "&groups=50&limit=500"}
VOID_STATES = {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_FORFEIT", "STATUS_SUSPENDED"}


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def _made(v, i=0):
    """'30/53' or '10-19' -> 30 or 10 (i=1 -> the second number)."""
    try:
        return float(str(v).replace("-", "/").split("/")[i])
    except Exception:
        return None


def football_stats(c):
    """c: {category name: {key: value}} for one player -> {statID: number}."""
    g = lambda cat, key: _num((c.get(cat) or {}).get(key))
    out = {}
    p = c.get("passing") or {}
    if p:
        ca = p.get("completions/passingAttempts")
        out.update({"passing_yards": g("passing", "passingYards"), "passing_touchdowns": g("passing", "passingTouchdowns"),
                    "passing_interceptions": g("passing", "interceptions"),
                    "passing_completions": _made(ca, 0), "passing_attempts": _made(ca, 1)})
    rush = {"rushing_yards": g("rushing", "rushingYards") or 0.0, "rushing_attempts": g("rushing", "rushingAttempts") or 0.0,
            "rushing_longestRush": g("rushing", "longRushing") or 0.0}
    rec = {"receiving_yards": g("receiving", "receivingYards") or 0.0, "receiving_receptions": g("receiving", "receptions") or 0.0,
           "receiving_longestReception": g("receiving", "longReception") or 0.0}
    out.update(rush)
    out.update(rec)
    out["rushing+receiving_yards"] = rush["rushing_yards"] + rec["receiving_yards"]
    out["passing+rushing_yards"] = (out.get("passing_yards") or 0.0) + rush["rushing_yards"]
    if not p:
        for k in ("passing_yards", "passing_touchdowns", "passing_interceptions", "passing_completions", "passing_attempts"):
            out[k] = 0.0
    out["touchdowns"] = sum(g(cat, key) or 0.0 for cat, key in (
        ("rushing", "rushingTouchdowns"), ("receiving", "receivingTouchdowns"), ("kickReturns", "kickReturnTouchdowns"),
        ("puntReturns", "puntReturnTouchdowns"), ("interceptions", "interceptionTouchdowns")))
    tot, solo = g("defensive", "totalTackles") or 0.0, g("defensive", "soloTackles") or 0.0
    out.update({"defense_combinedTackles": tot, "defense_soloTackles": solo, "defense_assistedTackles": max(tot - solo, 0.0),
                "defense_sacks": g("defensive", "sacks") or 0.0, "defense_interceptions": g("interceptions", "interceptions") or 0.0})
    k = c.get("kicking") or {}
    out.update({"fieldGoals_made": _made(k.get("fieldGoalsMade/fieldGoalAttempts"), 0) or 0.0,
                "extraPoints_kicksMade": _made(k.get("extraPointsMade/extraPointAttempts"), 0) or 0.0,
                "kicking_totalPoints": _num(k.get("totalKickingPoints")) or 0.0})
    return out


def basketball_stats(s):
    """s: {key: value} for one player -> {statID: number}."""
    g = lambda key: _num(s.get(key)) or 0.0
    pts, reb, ast, stl, blk = g("points"), g("rebounds"), g("assists"), g("steals"), g("blocks")
    return {"points": pts, "rebounds": reb, "assists": ast, "steals": stl, "blocks": blk, "turnovers": g("turnovers"),
            "threePointersMade": _made(s.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"), 0) or 0.0,
            "points+rebounds": pts + reb, "points+assists": pts + ast, "rebounds+assists": reb + ast,
            "points+rebounds+assists": pts + reb + ast, "blocks+steals": blk + stl}


def read_box(summary, league):
    """{"state": final|wait|void, "stats": {norm name: {statID: n}}}"""
    try:
        st = summary["header"]["competitions"][0]["status"]["type"]
    except Exception:
        return {"state": "wait", "stats": {}}
    if st.get("name") in VOID_STATES:
        return {"state": "void", "stats": {}}
    if not st.get("completed"):
        return {"state": "wait", "stats": {}}
    football = league in ("NFL", "NCAAF")
    per = {}
    for team in (summary.get("boxscore") or {}).get("players") or []:
        for cat in team.get("statistics") or []:
            keys = cat.get("keys") or []
            for a in cat.get("athletes") or []:
                name = norm((a.get("athlete") or {}).get("displayName"))
                if not name:
                    continue
                if not football and (a.get("didNotPlay") or not a.get("stats")):
                    continue
                vals = dict(zip(keys, a.get("stats") or []))
                if football:
                    per.setdefault(name, {})[cat.get("name")] = vals
                else:
                    per[name] = vals
    stats = {n: (football_stats(c) if football else basketball_stats(c)) for n, c in per.items()}
    return {"state": "final", "stats": stats}


def find_event(league, g):
    """ESPN event id for a games_index row: same day's scoreboard, matched on team ids
    (or names when an id is missing)."""
    path = LEAGUES[league][1]
    start = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
    for day in sorted({start.astimezone(ET).date(), start.astimezone(timezone.utc).date()}):
        sb = espn(f"{path}/scoreboard?dates={day.strftime('%Y%m%d')}{SCOREBOARD_EXTRA.get(league, '')}")
        for ev in sb.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            side = {c.get("homeAway"): c.get("team") or {} for c in comp.get("competitors") or []}
            h, a = side.get("home", {}), side.get("away", {})
            ids = {str(h.get("id")), str(a.get("id"))}
            names = {norm(h.get("displayName")), norm(a.get("displayName"))}
            if g.get("home") and g.get("away") and {g["home"], g["away"]} == ids:
                return ev["id"]
            if (g.get("home") in ids or norm(g.get("homeName")) in names) and \
                    (g.get("away") in ids or norm(g.get("awayName")) in names):
                return ev["id"]
    return None


def fetch_boxes(game_ids, index):
    """{game id: read_box(...)} for the games we can find."""
    out = {}
    for gid in game_ids:
        g = index.get(gid)
        if not g:
            continue
        eid = g.get("espn") or find_event(g["league"], g)
        if not eid:
            continue
        g["espn"] = eid
        s = espn(f"{LEAGUES[g['league']][1]}/summary?event={urllib.parse.quote(str(eid))}")
        out[gid] = read_box(s, g["league"])
    return out


def final_score(box, name, stat):
    """('final'|'void'|'dnp'|'wait', score) for one player's stat, like the old SGO version."""
    if box["state"] != "final":
        return box["state"], None
    nn = norm(name)
    s = box["stats"].get(nn)
    if s is None and nn:
        # nicknames ("Bam" Knight / Zonovan Knight): a last name only one player in the box has
        same = [v for k, v in box["stats"].items() if k.split()[-1:] == nn.split()[-1:]]
        s = same[0] if len(same) == 1 else None
    if s is None:
        return "dnp", None
    v = s.get(stat)
    if v is None:
        return "void", None   # a stat ESPN doesn't report (longest completion) or a QB stat for a non-passer
    return "final", float(v)


if __name__ == "__main__":
    # quick check against saved samples: python scripts/espn_grade.py coverage/espn/nba.json NBA
    d = json.load(open(sys.argv[1]))
    b = read_box(d["summary"], sys.argv[2])
    print(b["state"], len(b["stats"]), list(b["stats"].items())[:2])
