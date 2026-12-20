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
- Names (Dec 7, 2026): an exact name first. A basketball player ESPN lists as did-not-play is
  "dnp" by exact name. The last-name fallback (nicknames: "Herb" Jones = Herbert Jones) only
  takes a player on the play's own team with the same first initial, or a pair in NICKNAMES.
  Before this, it took any one player in the box with that last name, either team, so a
  player who sat out could be graded on someone else's line (Scottie Barnes on Harrison
  Barnes, Dec 2; Robert Williams on Cody Williams, Dec 1).
"""
import json
import re
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from oddsapi import LEAGUES, espn, norm  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
ET = timezone(timedelta(hours=-5))
SCOREBOARD_EXTRA = {"NCAAF": "&groups=80&limit=400", "NCAAB": "&groups=50&limit=500"}
# Nicknames whose first letter differs from the name the odds feed uses: feed name -> ESPN box name.
NICKNAMES = {"zonovan knight": "bam knight"}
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
    # Anytime TD counts every touchdown the player scores. The defensive table's TD column
    # (defensiveTouchdowns) holds fumble-return TDs, which were missed before fix G7 (Dec 16, 2026).
    # ESPN may also count interception-return TDs there, so the larger of the two is used rather than
    # their sum, so that no TD is counted twice. An offensive player recovering a fumble in the end
    # zone has no column in ESPN's box and is still missed (rare; the NFL board's own log has it).
    ret = max(g("interceptions", "interceptionTouchdowns") or 0.0, g("defensive", "defensiveTouchdowns") or 0.0)
    out["touchdowns"] = ret + sum(g(cat, key) or 0.0 for cat, key in (
        ("rushing", "rushingTouchdowns"), ("receiving", "receivingTouchdowns"), ("kickReturns", "kickReturnTouchdowns"),
        ("puntReturns", "puntReturnTouchdowns")))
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
    """{"state": final|wait|void, "stats": {norm name: {statID: n}}, "teams": {norm name: team
    abbreviation}, "dnp": {norm names listed as did-not-play (basketball)}}"""
    try:
        st = summary["header"]["competitions"][0]["status"]["type"]
    except Exception:
        return {"state": "wait", "stats": {}}
    if st.get("name") in VOID_STATES:
        return {"state": "void", "stats": {}}
    if not st.get("completed"):
        return {"state": "wait", "stats": {}}
    football = league in ("NFL", "NCAAF")
    per, teams, dnp = {}, {}, set()
    for team in (summary.get("boxscore") or {}).get("players") or []:
        abbr = (team.get("team") or {}).get("abbreviation")
        for cat in team.get("statistics") or []:
            keys = cat.get("keys") or []
            for a in cat.get("athletes") or []:
                name = norm((a.get("athlete") or {}).get("displayName"))
                if not name:
                    continue
                teams.setdefault(name, abbr)
                if not football and (a.get("didNotPlay") or not a.get("stats")):
                    dnp.add(name)
                    continue
                vals = dict(zip(keys, a.get("stats") or []))
                if football:
                    per.setdefault(name, {})[cat.get("name")] = vals
                else:
                    per[name] = vals
    stats = {n: (football_stats(c) if football else basketball_stats(c)) for n, c in per.items()}
    out = {"state": "final", "stats": stats, "teams": teams, "dnp": dnp - set(stats)}
    if league == "NCAAF":
        out["texts"] = play_texts(summary)
    return out


def play_texts(summary):
    """Every play's text in an ESPN football summary, lower case (fix G5, Dec 16, 2026)."""
    dr = summary.get("drives") or {}
    drives = list(dr.get("previous") or []) + ([dr["current"]] if isinstance(dr.get("current"), dict) else [])
    return [str(p.get("text") or "").lower() for d in drives for p in (d.get("plays") or []) if p.get("text")]


_SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}


def in_plays(name, texts):
    """True when a player is named in the play-by-play: "I.Mizell" (first initial, last name, as
    ESPN writes college plays) or the full "Isaiah Mizell". Targeted, holding a kick, flagged
    for a penalty: any mention means he was on the field (fix G5)."""
    raw = [w for w in re.sub(r"[.,'\u2019]", " ", (name or "").lower()).split() if w not in _SUFFIX]
    if len(raw) < 2 or not texts:
        return False
    first, last = raw[0], raw[-1]
    rx = re.compile(r"(?<![a-z])(?:" + re.escape(first) + r"\s+(?:[a-z]+\s+)?" + re.escape(last)
                    + r"|" + re.escape(first[0]) + r"\s*\.\s*" + re.escape(last) + r")(?![a-z])")
    return any(rx.search(t) for t in texts)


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


def fallback_name(box, nn, team=None):
    """The box-score name a feed name stands for when it isn't in the box exactly: one player
    with the same last name, on the play's team when it is known, and with the same first
    initial unless the pair is in NICKNAMES. None when there is no such single player."""
    alias = NICKNAMES.get(nn)
    if alias in box["stats"]:
        return alias
    teams = box.get("teams") or {}
    known = team and team not in ("\u2014", "-")
    same = [k for k in box["stats"] if k.split()[-1:] == nn.split()[-1:] and k[:1] == nn[:1]
            and (not known or teams.get(k) in (None, team)) and (known or same_first(k, nn))]
    return same[0] if len(same) == 1 else None


def same_first(a, b):
    """With the play's team unknown (about 660 college plays, and every head-to-head rung), a
    same-initial namesake on the other team could be taken (review item B17, Dec 19, 2026), so the
    first names must also agree: the same first three letters, or one a prefix of the other
    (Cam / Cameron). A nickname with different letters (Mike / Michael) then grades as dnp unless
    the pair is in NICKNAMES."""
    fa, fb = (a.split() or [""])[0], (b.split() or [""])[0]
    return fa[:3] == fb[:3] or fa.startswith(fb) or fb.startswith(fa)


def final_score(box, name, stat, team=None):
    """('final'|'void'|'dnp'|'wait', score) for one player's stat, like the old SGO version.
    team: the play's team abbreviation (ESPN's), when known."""
    if box["state"] != "final":
        return box["state"], None
    nn = norm(name)
    s = box["stats"].get(nn)
    if s is None and nn in (box.get("dnp") or ()):
        return "dnp", None
    if s is None and nn:
        k = fallback_name(box, nn, team)
        s = box["stats"].get(k) if k else None
    if s is None:
        # college (fix G5, Dec 16, 2026): ESPN's football box lists only players with a stat. One
        # named in the play-by-play (a target, a hold, a penalty) played and recorded 0.
        if box.get("texts") and in_plays(name, box["texts"]):
            return "final", 0.0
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
