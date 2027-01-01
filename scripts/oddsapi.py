"""The Odds API source for the Prop Ladder (from Nov 29, 2026; replaced SportsGameOdds).

pull(league, ...) returns events in the shape build.py has always read (SportsGameOdds'
shape: teams, status.startsAt, players {pid: {name, teamID}}, odds {oddID: {statID,
playerID, sideID, opposingOddID, byBookmaker {book: {odds, overUnder, available,
altLines}}}}), so the ladder maths is unchanged.

- Odds: GET /v4/sports/{sport}/events (free), then /events/{id}/odds for each game with
  every Prop Ladder market and the ten books in BOOKS named in one call. Ten named books
  count as ONE region, so a call costs (markets returned) credits; a game with no props
  costs nothing. Pinnacle is one of the ten: its prices feed the Pinnacle version
  (scripts/pinnacle.py, via data/pinnacle_quotes.json) and are kept out of the consensus.
- Teams and players: The Odds API names players but not their team. ESPN's free public
  API (no key) gives each league's teams and each team's roster; rosters are cached in
  data/rosters/<league>.json and refreshed once a day per team.
- Key: ODDS_API_KEY (repository secret). Never printed or written to a file.
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.join(os.path.dirname(__file__), "..")
BASE = "https://api.the-odds-api.com/v4"
ESPN = "https://site.api.espn.com/apis/site/v2/sports"
KEY = os.environ.get("ODDS_API_KEY", "")

# league -> (Odds API sport key, ESPN path)
LEAGUES = {
    "NFL": ("americanfootball_nfl", "football/nfl"),
    "NCAAF": ("americanfootball_ncaaf", "football/college-football"),
    "NBA": ("basketball_nba", "basketball/nba"),
    "NCAAB": ("basketball_ncaab", "basketball/mens-college-basketball"),
}
# Odds API bookmaker key -> the book id the build uses. Exactly ten = one region per call.
BOOKS = {"draftkings": "draftkings", "fanduel": "fanduel", "williamhill_us": "caesars", "betmgm": "betmgm",
         "bovada": "bovada", "espnbet": "espnbet", "betrivers": "betrivers", "fanatics": "fanatics",
         "betonlineag": "betonline", "pinnacle": "pinnacle"}

# Odds API market (without "player_" and "_alternate") -> statID the pages use
FOOTBALL = {
    "pass_yds": "passing_yards", "pass_tds": "passing_touchdowns", "pass_completions": "passing_completions",
    "pass_attempts": "passing_attempts", "pass_interceptions": "passing_interceptions",
    "pass_longest_completion": "passing_longestCompletion", "rush_yds": "rushing_yards",
    "rush_attempts": "rushing_attempts", "rush_longest": "rushing_longestRush", "receptions": "receiving_receptions",
    "reception_yds": "receiving_yards", "reception_longest": "receiving_longestReception",
    "rush_reception_yds": "rushing+receiving_yards", "pass_rush_yds": "passing+rushing_yards",
    "sacks": "defense_sacks", "solo_tackles": "defense_soloTackles", "tackles_assists": "defense_combinedTackles",
    "assists": "defense_assistedTackles", "defensive_interceptions": "defense_interceptions",
    "kicking_points": "kicking_totalPoints", "field_goals": "fieldGoals_made", "pats": "extraPoints_kicksMade",
    "anytime_td": "touchdowns", "tds_over": "touchdowns",
}
BASKETBALL = {
    "points": "points", "rebounds": "rebounds", "assists": "assists", "threes": "threePointersMade",
    "blocks": "blocks", "steals": "steals", "blocks_steals": "blocks+steals", "turnovers": "turnovers",
    "points_rebounds_assists": "points+rebounds+assists", "points_rebounds": "points+rebounds",
    "points_assists": "points+assists", "rebounds_assists": "rebounds+assists",
}
NO_ALT = {"anytime_td", "tds_over", "defensive_interceptions", "blocks_steals"}   # no _alternate market


def markets(league):
    m = FOOTBALL if league in ("NFL", "NCAAF") else BASKETBALL
    return [f"player_{k}" for k in m] + [f"player_{k}_alternate" for k in m if k not in NO_ALT]


def stat_of(league, market_key):
    base = market_key.replace("player_", "", 1).replace("_alternate", "")
    return (FOOTBALL if league in ("NFL", "NCAAF") else BASKETBALL).get(base), base


def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", " ", s.replace("-", " ").replace("'", ""))
    words = [w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v")]
    # leading initials written with dots or spaces ("B.J.", "C J") become one word, as "BJ" is
    lead = 0
    while lead < len(words) - 1 and len(words[lead]) == 1:
        lead += 1
    out = (["".join(words[:lead])] if lead > 1 else words[:lead]) + words[lead:]
    return " ".join(out)


def pid_of(name, league):
    return re.sub(r"[^A-Z]+", "_", norm(name).upper()).strip("_") + "_" + league


# ---------------------------------------------------------------- HTTP
class Usage:
    used = 0
    remaining = None
    calls = 0


# Review item B7 (Dec 18, 2026): one row per script run that called the Odds API, so the account's
# credits can be split by source (fb-value-board's scripts/credit_use.py has the account total).
# Each workflow writes its own monthly file, so two workflows never edit the same file. Only in
# GitHub Actions (local runs have no key and nothing commits them).
USAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "api_usage")


def _log_run():
    if not Usage.calls or not os.environ.get("GITHUB_ACTIONS"):
        return
    try:
        now = datetime.now(timezone.utc)
        wf = re.sub(r"[^a-z0-9]+", "-", os.environ.get("GITHUB_WORKFLOW", "local").lower()).strip("-") or "local"
        os.makedirs(USAGE_DIR, exist_ok=True)
        path = os.path.join(USAGE_DIR, f"{wf}_{now:%Y-%m}.csv")
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            if new:
                f.write("time,workflow,run_id,script,calls,credits,remaining\n")
            f.write(",".join(str(x) for x in (
                now.strftime("%Y-%m-%d %H:%M:%S"), wf, os.environ.get("GITHUB_RUN_ID", ""),
                os.path.basename(sys.argv[0] or "python"), Usage.calls, Usage.used,
                "" if Usage.remaining is None else Usage.remaining)) + "\n")
    except Exception as e:          # a log must never break a refresh
        print("credit log not written:", type(e).__name__)


import atexit  # noqa: E402
atexit.register(_log_run)


def _open(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), r.headers
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(4 * (attempt + 1))
                continue
            return {"error": f"HTTP {e.code}"}, {}
        except Exception as e:
            if attempt < 2:
                time.sleep(3)
                continue
            return {"error": type(e).__name__}, {}


def odds_api(path, params):
    q = dict(params, apiKey=KEY)
    body, h = _open(f"{BASE}{path}?{urllib.parse.urlencode(q)}")
    Usage.calls += 1
    try:
        Usage.used += int(float(h.get("x-requests-last", 0) or 0))
        if h.get("x-requests-remaining") is not None:
            Usage.remaining = int(float(h["x-requests-remaining"]))
    except Exception:
        pass
    return body


def espn(path):
    body, _ = _open(f"{ESPN}/{path}")
    return body


# ---------------------------------------------------------------- ESPN teams and rosters
_TEAMS = {}


def espn_teams(league):
    """{normalized display name: {"id", "name", "abbr"}} for every team ESPN lists."""
    if league not in _TEAMS:
        d = espn(f"{LEAGUES[league][1]}/teams?limit=1000")
        out, short = {}, []
        try:
            for t in d["sports"][0]["leagues"][0]["teams"]:
                t = t["team"]
                info = {"id": str(t["id"]), "name": t.get("displayName"), "abbr": t.get("abbreviation") or t.get("shortDisplayName")}
                # also ESPN's short school name + nickname ("SE Missouri St Redhawks"), the form the
                # Odds API often uses for small schools (review item B13, Dec 19, 2026)
                for n in (t.get("displayName"), f'{t.get("location", "")} {t.get("name", "")}'):
                    if n:
                        out[norm(n)] = info
                if t.get("shortDisplayName") and t.get("name"):
                    short.append((norm(f'{t["shortDisplayName"]} {t["name"]}'), info))
        except Exception:
            print(f"ESPN teams for {league}: {d.get('error') if isinstance(d, dict) else 'unreadable'}", file=sys.stderr)
        # a short name never displaces a display name, and one two teams share is not used at all
        ids = {}
        for n, info in short:
            ids.setdefault(n, set()).add(info["id"])
        for n, info in short:
            if len(ids[n]) == 1:
                out.setdefault(n, info)
        _TEAMS[league] = out
    return _TEAMS[league]


# Odds API team name -> ESPN's display name, for schools whose names differ beyond the nickname
# rule below (review item B13, Dec 19, 2026). Unmatched, their games were never graded and their
# plays were voided after 10 days. Both sides are written as the sites show them; matching uses
# norm(). If ESPN renames a school, the alias stops resolving and team_for prints a warning to the
# run log, and the game is listed "(team not matched)" as before. Add a pair when a refresh log
# or data/games_index.json shows a team with no id.
TEAM_ALIASES = {
    "Appalachian St Mountaineers": "App State Mountaineers",
    "Appalachian State Mountaineers": "App State Mountaineers",
    "Arkansas-Little Rock Trojans": "Little Rock Trojans",
    "CSU Bakersfield Roadrunners": "Cal State Bakersfield Roadrunners",
    "CSU Fullerton Titans": "Cal State Fullerton Titans",
    "Cal Baptist Lancers": "California Baptist Lancers",
    "Grand Canyon Antelopes": "Grand Canyon Lopes",
    "IUPUI Jaguars": "IU Indianapolis Jaguars",
    "Miss Valley St Delta Devils": "Mississippi Valley State Delta Devils",
    "Mt. St. Mary's Mountaineers": "Mount St. Mary's Mountaineers",
    "N Colorado Bears": "Northern Colorado Bears",
    "SE Missouri St Redhawks": "Southeast Missouri State Redhawks",
    "Tenn-Martin Skyhawks": "UT Martin Skyhawks",
    "UMKC Kangaroos": "Kansas City Roos",
}
_ALIAS = {norm(k): norm(v) for k, v in TEAM_ALIASES.items()}
_WARNED = set()


def team_for(league, odds_name):
    """ESPN team for an Odds API team name; None if not found."""
    teams = espn_teams(league)
    n = norm(odds_name)
    if n in teams:
        return teams[n]
    if n in _ALIAS:
        if _ALIAS[n] in teams:
            return teams[_ALIAS[n]]
        if teams and (league, n) not in _WARNED:   # ESPN list read, but the alias's name isn't on it
            _WARNED.add((league, n))
            print(f"team alias for {odds_name!r} ({league}) not found on ESPN's team list", file=sys.stderr)
    # small differences in the city ("Los Angeles Clippers" / "LA Clippers", "St" / "State"):
    # the nickname (last word) must match; among those, the most shared leading words
    words = n.split()
    same_nick = [(tn, info) for tn, info in teams.items() if tn.split()[-1] == words[-1]]
    if len({i["id"] for _, i in same_nick}) == 1:
        return same_nick[0][1]
    best, best_k = None, 0
    for tn, info in same_nick:
        tw = tn.split()
        k = 0
        while k < min(len(words), len(tw)) and words[k] == tw[k]:
            k += 1
        if k > best_k:
            best, best_k = info, k
    return best


# ESPN's roster call returns only the first 100 names (alphabetical by last name) unless asked for
# more. College football teams carry more than that, so until Jan 1, 2027 their players from about "S"
# on were listed "(team not matched)". No NFL or basketball roster reaches 100.
ROSTER_LIMIT = 300


class Rosters:
    """{team id: {"at": iso, "limit": ROSTER_LIMIT, "players": {normalized name: display name}}} per
    league, cached in data/rosters/<league>.json and refreshed when older than 20 hours, or when it was
    read with another limit (so a cut-off roster is never kept)."""

    def __init__(self, league):
        self.league = league
        self.path = os.path.join(ROOT, "data", "rosters", f"{league}.json")
        try:
            with open(self.path) as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}
        self.fetched = 0

    def players(self, team_id, now):
        c = self.data.get(team_id)
        fresh = c and c.get("limit") == ROSTER_LIMIT and (now - datetime.fromisoformat(c["at"])).total_seconds() < 20 * 3600
        if not fresh:
            d = espn(f"{LEAGUES[self.league][1]}/teams/{team_id}/roster?limit={ROSTER_LIMIT}")
            self.fetched += 1
            names = {}
            for grp in d.get("athletes") or []:
                for a in (grp.get("items") if isinstance(grp, dict) and "items" in grp else [grp]):
                    if isinstance(a, dict) and a.get("displayName"):
                        names[norm(a["displayName"])] = a["displayName"]
            if len(names) >= ROSTER_LIMIT:
                print(f"{self.league} team {team_id}: roster reached the limit of {ROSTER_LIMIT}, names may be missing", file=sys.stderr)
            if names or not c:
                c = self.data[team_id] = {"at": now.isoformat(timespec="seconds"), "limit": ROSTER_LIMIT, "players": names}
        return c["players"]

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as f:
            json.dump(self.data, f, separators=(",", ":"))


def _short(n):
    w = n.split()
    return (w[0][:1] + " " + " ".join(w[1:])) if len(w) > 1 else n


def roster_name(name, hp, ap):
    """The roster's spelling when a feed writes a two-word name back to front ("James Jordan"
    for the 49ers' Jordan James, Nov 29, 2026): only if the name as given is on neither roster
    and the swapped one is on exactly one. Otherwise the name is returned unchanged."""
    nn = norm(name)
    w = nn.split()
    if len(w) != 2 or nn in hp or nn in ap:
        return name
    sw = w[1] + " " + w[0]
    hits = [r[sw] for r in (hp, ap) if sw in r]
    return hits[0] if len(hits) == 1 else name


def match_team(name, home, hp, away, ap):
    """ESPN team id for a player: exact normalized name on one roster; else first initial +
    last name on exactly one of the two rosters; else a last name only one player on the two
    rosters has (nicknames: "Bam" Knight, "Chop" Robinson, "Dru" Phillips); else None."""
    nn = norm(name)
    if home and nn in hp:
        return home["id"]
    if away and nn in ap:
        return away["id"]
    sn = _short(nn)
    hits = [t["id"] for t, roster in ((home, hp), (away, ap)) if t and any(_short(x) == sn for x in roster)]
    if len(hits) == 1:
        return hits[0]
    last = nn.split()[-1] if nn else ""
    hits = [t["id"] for t, roster in ((home, hp), (away, ap)) if t for x in roster if x.split()[-1:] == [last]]
    return hits[0] if len(hits) == 1 else None


def is_team_entity(name, ev):
    """Team props ("Ravens D/ST", "Baltimore Ravens Defense", a team's own name): not player props."""
    n = (name or "").lower()
    return n.endswith(" d/st") or n.endswith(" defense") or n.endswith(" dst") or \
        norm(name) in (norm(ev.get("home_team")), norm(ev.get("away_team")))


# ---------------------------------------------------------------- odds -> build.py's event shape
def convert(league, ev, home, away, rost, now):
    """One Odds API event-odds response -> (event in build.py's shape, Pinnacle quotes)."""
    # keyed by norm() of the display name every run, so a change to norm() needs no cache reset
    hp = {norm(v): v for v in (rost.players(home["id"], now) if home else {}).values()}
    ap = {norm(v): v for v in (rost.players(away["id"], now) if away else {}).values()}
    players, odds, pin = {}, {}, []
    for bk in ev.get("bookmakers") or []:
        book = BOOKS.get(bk.get("key"))
        if not book:
            continue
        for m in bk.get("markets") or []:
            stat, base = stat_of(league, m.get("key", ""))
            if not stat:
                continue
            alt = m["key"].endswith("_alternate")
            for oc in m.get("outcomes") or []:
                name = oc.get("description")
                side = {"over": "over", "under": "under", "yes": "over", "no": "under"}.get((oc.get("name") or "").lower())
                line = oc.get("point")
                if base == "anytime_td":
                    line = 0.5
                if not name or not side or line is None or oc.get("price") is None or is_team_entity(name, ev):
                    continue
                name = roster_name(name, hp or {}, ap or {})
                pid = pid_of(name, league)
                if pid not in players:
                    players[pid] = {"name": name, "teamID": match_team(name, home, hp, away, ap)}
                oid = f"{stat}-{pid}-game-ou-{side}"
                o = odds.setdefault(oid, {
                    "oddID": oid, "opposingOddID": f"{stat}-{pid}-game-ou-{'under' if side == 'over' else 'over'}",
                    "statID": stat, "statEntityID": pid, "playerID": pid, "periodID": "game", "betTypeID": "ou",
                    "sideID": side, "byBookmaker": {}})
                q = {"odds": str(int(oc["price"])), "overUnder": str(float(line)), "available": True}
                cur = o["byBookmaker"].get(book)
                if cur is None:
                    o["byBookmaker"][book] = dict(q, altLines=[])
                elif not alt and not cur.get("_main"):
                    # the standard market is the book's main line; alternates go in altLines
                    cur["altLines"].append({k: cur[k] for k in ("odds", "overUnder", "available")})
                    cur.update(q)
                else:
                    cur["altLines"].append(q)
                if not alt:
                    o["byBookmaker"][book]["_main"] = True
                if book == "pinnacle" and not alt and base != "anytime_td":
                    pin.append((stat, name, side, float(line), int(oc["price"])))
    for o in odds.values():
        for q in o["byBookmaker"].values():
            q.pop("_main", None)
    out = {"eventID": ev.get("id"),
           "teams": {s: {"teamID": t["id"], "names": {"long": t["name"], "short": t["abbr"]}} if t else
                     {"teamID": None, "names": {"long": n, "short": n[:3].upper()}}
                     for s, t, n in (("home", home, ev.get("home_team", "")), ("away", away, ev.get("away_team", "")))},
           "status": {"startsAt": ev.get("commence_time")}, "players": players, "odds": odds}
    return out, pin


# Kalshi's player-prop ladders through The Odds API (from Dec 10, 2026; Project doc
# claude/plan-prop-ladder-kalshi-via-oddsapi-2026-12-10.md). Their own call per game: adding Kalshi to the
# 10-book call would make it 11 books, two regions, doubling that call's cost. The price is Kalshi's ask
# (checked Dec 10: within 1 cent of Kalshi's own API on 98.6% of 1,838 sides). Kalshi has player props only
# for the NFL and NBA. pull() appends (event id, league, commence_time, player name, statID, line,
# "over"/"under", American price) to KALSHI_ROWS and {event id: commence_time} to KALSHI_GAMES (games whose
# Kalshi call worked); build.py writes data/kalshi_quotes.json. KALSHI_FAILED: games whose call was refused.
KALSHI_LEAGUES = {"NFL", "NBA"}
KALSHI_ROWS = []
KALSHI_GAMES = {}
KALSHI_FAILED = set()


def kalshi_odds(league, sport, event):
    body = odds_api(f"/sports/{sport}/events/{event['id']}/odds",
                    {"markets": ",".join(markets(league)), "bookmakers": "kalshi", "oddsFormat": "american", "dateFormat": "iso"})
    if not isinstance(body, dict) or body.get("error"):
        print(f"{league} {event['id']}: Kalshi {body.get('error') if isinstance(body, dict) else 'bad response'}", file=sys.stderr)
        KALSHI_FAILED.add(event["id"])
        return False
    for bk in body.get("bookmakers") or []:
        for m in bk.get("markets", []):
            stat, _ = stat_of(league, m["key"])
            if not stat:
                continue
            for o in m.get("outcomes", []):
                side = {"over": "over", "under": "under", "yes": "over", "no": "under"}.get(str(o.get("name")).lower())
                line = o.get("point")
                if line is None and stat == "touchdowns":
                    line = 0.5
                if side and line is not None and o.get("price") is not None and o.get("description"):
                    KALSHI_ROWS.append((event["id"], league, event["commence_time"], o["description"], stat, float(line), side, o["price"]))
    KALSHI_GAMES[event["id"]] = event["commence_time"]
    return True


# What a run could not read (Dec 22, 2026; plan-silent-failure-alerts): an error, never an empty answer.
# FAILED_LEAGUES: the events list failed, or every game asked for did. FAILED_GAMES: that game's odds failed.
# build.py keeps the last prices for both, so a refused key can't blank the page.
FAILED_LEAGUES, FAILED_GAMES = set(), set()


def pull(league, cap, days, now, hours=None, budget=None):
    """(events in build.py's shape, Pinnacle quotes [(sport label, stat, name, ET date, line, p_over)],
    games index rows). Stops before `budget` credits."""
    sport = LEAGUES[league][0]
    horizon = now + (timedelta(hours=hours) if hours else timedelta(days=days))
    evs = odds_api(f"/sports/{sport}/events", {"dateFormat": "iso"})
    if not isinstance(evs, list):
        print(f"{league}: events {evs.get('error') if isinstance(evs, dict) else 'bad response'}", file=sys.stderr)
        FAILED_LEAGUES.add(league)
        return [], [], []
    evs = sorted((e for e in evs if now < datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) <= horizon),
                 key=lambda e: e["commence_time"])[:cap]
    rost = Rosters(league)
    out, pins, index = [], [], []
    mk = ",".join(markets(league))
    for e in evs:
        if budget is not None and Usage.used >= budget:
            print(f"{league}: stopped at the run's credit budget ({budget})", file=sys.stderr)
            break
        body = odds_api(f"/sports/{sport}/events/{e['id']}/odds",
                        {"markets": mk, "bookmakers": ",".join(BOOKS), "oddsFormat": "american", "dateFormat": "iso"})
        if not isinstance(body, dict) or body.get("error"):
            print(f"{league} {e['id']}: {body.get('error') if isinstance(body, dict) else 'bad response'}", file=sys.stderr)
            FAILED_GAMES.add(e["id"])
            continue
        home, away = team_for(league, e["home_team"]), team_for(league, e["away_team"])
        ev, pin = convert(league, body, home, away, rost, now)
        out.append(ev)
        pins += [(e["commence_time"], ev["eventID"]) + x for x in pin]
        if league in KALSHI_LEAGUES and not (budget is not None and Usage.used >= budget):
            kalshi_odds(league, sport, e)
        index.append({"id": e["id"], "league": league, "start": e["commence_time"],
                      "home": home["id"] if home else None, "away": away["id"] if away else None,
                      "homeName": e["home_team"], "awayName": e["away_team"]})
    rost.save()
    if not out and any(e["id"] in FAILED_GAMES for e in evs):   # the events list is free, so a spent balance fails here
        FAILED_LEAGUES.add(league)
    known = sum(1 for ev in out for p in ev["players"].values() if p["teamID"])
    total = sum(len(ev["players"]) for ev in out)
    print(f"{league}: {len(out)} games, players with a team {known}/{total}, rosters fetched {rost.fetched}")
    return out, pins, index
