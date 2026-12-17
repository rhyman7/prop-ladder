"""Who played in an NFL game, from nflverse's snap counts (free, no key; Pro-Football-Reference
data published on GitHub, usually a few days after the game).

Why (Dec 1, 2026): ESPN's football box score lists only players who recorded a stat, so a
player missing from it either sat out or played and recorded nothing. The two settle
differently:
- played, recorded nothing: graded on the stat as 0 at every book (Over loses, Under wins);
- never played: void at DraftKings and FanDuel; Kalshi settles at its own pregame fair price,
  which the log doesn't have, so it is counted as void too (the difference is cents).
A player with any offensive, defensive or special-teams snap played.

played(start_iso, team, name) -> True (played), False (sat out), None (that game's snap counts
aren't published yet, or the game can't be matched).
"""
import csv
import io
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from oddsapi import norm  # noqa: E402

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
TEAM = {"LAR": "LA", "WSH": "WAS"}   # ESPN abbreviations -> nflverse
ET = timezone(timedelta(hours=-5))


def _csv(url):
    req = urllib.request.Request(url, headers={"User-Agent": "prop-ladder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


class Snaps:
    def __init__(self, seasons, fetch=_csv):
        self.games = {}     # (gameday, team) -> game_id
        self.days = {}      # gameday -> set of game_ids
        self.loaded = set()  # game_ids with snap counts
        self.players = {}   # (game_id, team) -> {norm name}
        sched = fetch(f"{BASE}/schedules/games.csv")
        for g in sched:
            if int(g["season"]) not in seasons:
                continue
            for t in (g["home_team"], g["away_team"]):
                self.games[(g["gameday"], t)] = g["game_id"]
            self.days.setdefault(g["gameday"], set()).add(g["game_id"])
        for s in seasons:
            try:
                rows = fetch(f"{BASE}/snap_counts/snap_counts_{s}.csv")
            except Exception as e:   # noqa: BLE001  (a season not published yet)
                print(f"snap counts {s}: {e}")
                continue
            for r in rows:
                self.loaded.add(r["game_id"])
                snaps = sum(float(r.get(k) or 0) for k in ("offense_snaps", "defense_snaps", "st_snaps"))
                if snaps > 0:
                    self.players.setdefault((r["game_id"], r["team"]), set()).add(norm(r["player"]))

    def played(self, start_iso, team, name):
        day = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(ET).date().isoformat()
        nn = norm(name)
        t = TEAM.get(team, team) if team and team != "—" else None
        if t:
            gid = self.games.get((day, t))
            if gid is None or gid not in self.loaded:
                return None
            names = self.players.get((gid, t), set())
            if nn in names:
                return True
            # nicknames: a last name only one player on that team has that day, with the same first
            # initial (fix G5, Dec 16, 2026: the Barnes pattern, a different player with the same
            # last name, must not count as played)
            same = [n for n in names if n.split()[-1:] == nn.split()[-1:] and n[:1] == nn[:1]]
            return len(same) == 1
        # team unknown: every game that day must be published, then look across them all
        gids = self.days.get(day)
        if not gids or not gids <= self.loaded:
            return None
        return any(nn in v for (g, _), v in self.players.items() if g in gids)


def load(seasons):
    try:
        return Snaps(set(seasons))
    except Exception as e:   # noqa: BLE001  network trouble: grade as before, try again next run
        print(f"nflverse snap counts unavailable: {e}")
        return None
