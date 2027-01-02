"""What scripts/records_check.py checks in this repo: the play logs and head-to-head logs (Outstanding tracker
F34, Jan 2, 2027; layout in CONVENTIONS.md, "Log storage"). A new append-only log gets a line in RECORDS in the
same pull request, and a line in CHECKS if it is graded. Nothing here writes: it only reads commits."""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

from records_check import by_path

ET = ZoneInfo("America/New_York")
SETTLED = dt.timedelta(days=10)         # past the last re-check (RECHECK_STOP_DAYS in track.py is 9) and every wait
CHECK_DAYS = 14                         # CHECKS read each log's newest game dates; older ones are final in RECORDS

# set when a play is first logged and never touched again (track.log_plays)
FIRST = ("key", "sport", "game", "start", "player", "pid", "team", "stat", "statLabel", "line", "side", "book", "anchor",
         "first_seen", "first_odds", "first_true", "first_edge", "first_books", "fv", "sha")
FIRST_H2H = ("s", "sp", "c1", "w1")     # the head-to-head logs (track.log_compare)
ADDED_LATER = ("bowl",)                 # a tag put on a row after its game (track.tag_bowls)


def _old(start: str, now: dt.datetime) -> bool:
    return dt.datetime.fromisoformat(start.replace("Z", "+00:00")) + SETTLED < now


def _rows(first: tuple, start: str, done: str, graded):
    """Every row stays, with what it was first logged with. Its grade, once given, is final
    when both stat-correction re-checks have run (`done` = 2), or 10 days after the game. A play still waiting
    then may be settled late (three of Dec 15 were voided on Dec 26)."""
    def rule(d: dict, now: dt.datetime) -> dict:
        out = {}
        for k, r in d.items():
            out[k] = {f: r.get(f) for f in first}
            if graded(r) and (r.get(done, 0) >= 2 or _old(r[start], now)):
                out[f"grade of {k}"] = {f: v for f, v in r.items() if f not in ADDED_LATER}
        return out
    return rule


@by_path
def _last(d: dict, now: dt.datetime, path: str) -> dict:
    """The last price before kickoff (`.last.json`): final 10 days after the game date. Not sooner: a game that is
    put back keeps its first date here and its prices still move (Texas-Wake Forest, Jan 1 to Jan 2, 2027, stopped
    three refreshes), and this file alone can't say which plays have started. A play still waiting 10 days on is
    voided, so by then nothing moves."""
    day = re.search(r"(\d{4}-\d\d-\d\d)\.last\.json$", path)
    return {"last prices": d} if day and day[1] < (now.astimezone(ET) - SETTLED).date().isoformat() else {}


def whole(d, now) -> dict:
    return {"the file": d}


PLAYS = ("plays_log", "pin_plays_log", "fixed_plays_log")
H2H = ("compare_fixed_log", "compare_fixed_alt_log", "compare_pin_log")

# (glob, kind, rule): the first glob that matches decides.
RECORDS = [
    *[(f"data/{n}/*.last.json", "json", _last) for n in PLAYS + H2H],
    *[(f"data/{n}/*.json", "json", _rows(FIRST, "start", "rechk", lambda r: r["status"] in ("graded", "void"))) for n in PLAYS],
    *[(f"data/{n}/*.json", "json", _rows(FIRST_H2H, "s", "rk", lambda r: r.get("r") in (0, 1, "v"))) for n in H2H],
    ("data/sgo/*.json", "json", whole),                     # the closed SportsGameOdds logs (F50)
    ("data/regrade_*.json", "json", whole),                 # the one-time corrections' own records
    ("data/pin_close_backfill.json", "json", whole),
    ("data/corrections/*.json", "json", whole),
]


# ---- consistency --------------------------------------------------------------------------------

def _days(t, name: str) -> list[str]:
    return sorted(f for f in t.match(f"data/{name}/*.json") if not f.endswith(".last.json"))[-CHECK_DAYS:]


def _win10(odds: float) -> float:
    return odds / 10 if odds > 0 else 1000 / -odds


def plays(name: str):
    """Each play's grade follows from its line, side and the stat saved with it; $10 at the first price."""
    def check(t) -> list[str]:
        out = []
        for f in _days(t, name):
            for k, r in t.json(f).items():
                if k != f'{r["game"]}|{r["pid"]}|{r["stat"]}|{r["line"]}|{r["side"]}|{r["book"]}':
                    out.append(f"{f}: a play under another play's key {k}")
                st, res, y = r["status"], r.get("result"), r.get("actual")
                if st == "graded":
                    d = None if y is None else (float(y) - float(r["line"])) * (1 if r["side"] == "o" else -1)
                    want = None if d is None else "push" if d == 0 else "win" if d > 0 else "loss"
                    ok = res == want and abs(r["profit"] - {"win": _win10(r["first_odds"]), "loss": -10.0, "push": 0.0}[want]) < 0.0051
                elif st == "void":
                    ok = res == "void" and "profit" not in r
                else:
                    ok = st in ("pending", "await") and res is None
                if not ok:
                    out.append(f"{f}: grade doesn't fit the play {k} ({st}, {res}, stat {y}, profit {r.get('profit')})")
        return out
    return check


def h2h(name: str):
    def check(t) -> list[str]:
        return [f"{f}: unreadable result {k} ({c.get('r')})" for f in _days(t, name) for k, c in t.json(f).items()
                if c.get("r") not in (None, 0, 1, "v", "await")]
    return check


CHECKS = [("All +EV plays", plays("plays_log")), ("Pinnacle plays", plays("pin_plays_log")), ("Fixed plays", plays("fixed_plays_log")),
          ("Head-to-head, Fixed", h2h("compare_fixed_log")), ("Head-to-head, Fixed (not shown)", h2h("compare_fixed_alt_log")),
          ("Head-to-head, Pinnacle", h2h("compare_pin_log"))]
