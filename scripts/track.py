"""Log the All +EV plays, keep their last pre-kickoff price, grade them, and
write docs/results.json for the Results page.

Run after build.py (same workflow). Uses docs/data.json as the current market.
- Logged: every rung + side + book (DK/FD) with edge > 0 and 2+ books behind
  the true probability, for a game not yet started. First sighting is kept
  (first_*); every later refresh before kickoff updates last_* (that book's
  price if still posted, and the market's true probability).
- Graded: when the game is final, from ESPN's box score (scripts/espn_grade.py; free,
  no key; SportsGameOdds' `score` until Nov 29, 2026). $10 flat at the first price, no
  boost. Games are found through data/games_index.json (written by build.py).
- A player not in the box score (from Dec 1, 2026): NBA and college = did not play = void
  at every book, Kalshi included (Kalshi settles a non-participant at its own pregame fair
  price, which isn't logged; void is within cents of it). NFL box scores leave out players
  who played and recorded nothing, so the play waits (status "await", up to SNAP_WAIT_DAYS)
  for nflverse's snap counts (scripts/nfl_snaps.py): played = graded on the stat as 0 at
  every book; sat out = void. Before Dec 1 Kalshi DNPs were graded as NO and NFL zero-stat
  players were voided at DK/FD; regrade_dnp() fixed the existing logs once.
- Re-check (fix B7, Dec 3, 2026): graded and void plays, and head-to-head rungs, are settled
  again from a fresh box score at 28 and 52 hours after kickoff, to catch stat corrections; a
  changed result is re-settled and noted on the row (run_recheck()).
- The SportsGameOdds-era logs (data/sgo/, moved there by archive_sgo.py) log nothing
  new; their plays still pending are graded the same way through data/sgo/games_index.json.
Log: data/plays_log/ (not served), two files per game date (second review F2, Dec 23, 2026; weekly files
from Dec 18, a single data/plays_log.json before that): read it only with load(). Summary: docs/results.json, plus
docs/results_plays.json (one short row per graded play, for the page's filters).
"""
import csv
import hashlib
import io
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import espn_grade  # noqa: E402
import nfl_snaps  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
LOG = os.path.join(ROOT, "data", "plays_log.json")   # read with load(): it is a folder, two files per game date (F2)
OUT = os.path.join(ROOT, "docs", "results.json")
MIN_BOOKS = 2
MAX_GRADE = int(os.environ.get("MAX_GRADE", 40))   # finished games fetched per run
GRADE_AFTER_H = 4                                   # hours after kickoff before trying


def imp(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def profit10(a):
    return a / 10 if a > 0 else 1000 / -a


def parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def kalshi_times():
    """{game id: when its Kalshi quotes were last read}, from build.py's data/kalshi_quotes.json."""
    return {g: v.get("at") for g, v in (load("data/kalshi_quotes.json", {}).get("games") or {}).items()}


def kalshi_is_old(p, kalshi_at):
    """The game's other prices are newer than its Kalshi quotes: the Kalshi request was refused, or not made
    (second review F18, Dec 23, 2026). The page keeps the last Kalshi price; nothing is logged from it."""
    at, ko = kalshi_at.get(p["game"]), p.get("asOf")
    return bool(at and ko and parse(at) < parse(ko))


def log_plays(log, data, only=None, stamp=None, kalshi_at=None):
    now = parse(data["pulledAt"])
    added = updated = 0
    for p in data["props"]:
        if not p.get("start") or parse(p["start"]) <= now or p.get("kept"):   # kept: last prices after a failed read
            continue
        if only == "pin" and not p.get("pin"):
            continue   # Pinnacle log: only props Pinnacle actually prices
        old_ka = kalshi_is_old(p, kalshi_at or {})
        for r in p["rungs"]:
            for side in ("o", "u"):
                pw = r["po"] if side == "o" else r["pu"]
                for bk in ("dk", "fd", "ka"):
                    key = f'{p["game"]}|{p["pid"]}|{p["stat"]}|{r["l"]}|{side}|{bk}'
                    odds = None if bk == "ka" and old_ka else r.get(bk + side)
                    row = log.get(key)
                    if row and row["status"] == "pending":
                        # refresh the "last before kickoff" view, flagged or not,
                        # but only from a newer pull than the one already recorded
                        if p.get("asOf", data["pulledAt"]) <= row["last_seen"]:
                            continue
                        row["last_true"] = pw
                        row["last_books"] = r["n"]
                        row["last_seen"] = p.get("asOf", data["pulledAt"])
                        if odds is not None:
                            row["last_odds"] = odds
                        updated += 1
                        continue
                    if row or odds is None or r["n"] < MIN_BOOKS:
                        continue
                    edge = pw - imp(odds)
                    if edge <= 0:
                        continue
                    log[key] = {
                        "key": key, "status": "pending", "sport": p["sport"], "game": p["game"], "start": p["start"],
                        "player": p["player"], "pid": p["pid"], "team": p.get("team"), "stat": p["stat"],
                        "statLabel": p["statLabel"], "line": r["l"], "side": side, "book": bk, "anchor": r["a"],
                        "first_seen": p.get("asOf", data["pulledAt"]), "first_odds": odds, "first_true": round(pw, 4),
                        "first_edge": round(edge, 4), "first_books": r["n"],
                        "last_seen": p.get("asOf", data["pulledAt"]), "last_odds": odds, "last_true": round(pw, 4), "last_books": r["n"],
                    }
                    if stamp:
                        log[key].update(stamp)
                    added += 1
    return added, updated


def due_games(logs, compare, now):
    cut = now - timedelta(hours=GRADE_AFTER_H)
    games = {row["game"] for log in logs for row in log.values()
             if row["status"] == "pending" and parse(row["start"]) < cut}
    games |= {k.split("|")[0] for k, c in compare.items() if c.get("r") is None and parse(c["s"]) < cut}
    return sorted(games)[:MAX_GRADE]


GIVE_UP_DAYS = 4   # a pending play whose game can't be found or finished by then is voided


def final_score(box, row_name, stat, team=None):
    return espn_grade.final_score(box, row_name, stat, team)


SNAP_WAIT_DAYS = 7   # an NFL player missing from the box score waits this long for snap counts
FOOTBALL_STATS = set(espn_grade.football_stats({}))   # stats ESPN's football box score gives


class LazySnaps:
    """nflverse snap counts, downloaded only if a run needs them (None if unavailable)."""
    def __init__(self):
        self.s, self.tried = None, False

    def played(self, start, team, name):
        if not self.tried:
            self.tried = True
            yr = datetime.now(timezone.utc).year
            self.s = nfl_snaps.load({yr - 1, yr})
        return self.s.played(start, team, name) if self.s else None


SNAPS = LazySnaps()


def dnp_outcome(sport, start, team, name, now):
    """A player missing from a final box score: 'zero' (played, no stats: grade as 0),
    'void' (did not play), or 'await' (NFL, snap counts not out yet)."""
    if sport != "NFL":
        return "void"
    p = SNAPS.played(start, team, name)
    if p is None:
        return "await" if now - parse(start) < timedelta(days=SNAP_WAIT_DAYS) else "void"
    return "zero" if p else "void"


def settle(row, score, now):
    ln = float(row["line"])
    res = "push" if score == ln else "win" if (score > ln) == (row["side"] == "o") else "loss"
    pr = profit10(row["first_odds"])
    row.update(status="graded", result=res, actual=score, graded_at=now.isoformat(timespec="seconds"),
               profit=round(pr if res == "win" else -10.0 if res == "loss" else 0.0, 2))


def void(row, now):
    row.update(status="void", result="void", actual=None, graded_at=now.isoformat(timespec="seconds"))
    row.pop("profit", None)


def grade(log, evs, now):
    graded = 0
    for row in log.values():
        if row["status"] != "pending" or row["game"] not in evs:
            continue
        state, score = final_score(evs[row["game"]], row["player"], row["stat"], row.get("team"))
        if state == "wait":
            if now - parse(row["start"]) < timedelta(days=GIVE_UP_DAYS):
                continue
            state = "void"
        if state == "dnp":
            out = dnp_outcome(row["sport"], row["start"], row.get("team"), row["player"], now)
            if out == "await":
                row["status"] = "await"
                continue
            state, score = ("final", 0.0) if out == "zero" and row["stat"] in FOOTBALL_STATS else ("void", None)
        if state == "void":
            void(row, now)
        else:
            settle(row, score, now)
        graded += 1
    return graded


def resolve_await(log, now):
    """NFL plays waiting on snap counts: grade as 0 if the player played, else void."""
    n = 0
    for row in log.values():
        if row["status"] != "await":
            continue
        out = dnp_outcome(row["sport"], row["start"], row.get("team"), row["player"], now)
        if out == "await":
            continue
        if out == "zero" and row["stat"] in FOOTBALL_STATS:
            settle(row, 0.0, now)
        else:
            void(row, now)
        n += 1
    return n


# Re-check after stat corrections (fix B7, Dec 3, 2026). ESPN's box score is read once, about
# 4 hours after kickoff, and stats are sometimes corrected later (the Dec 3 review found about
# 19 flipped results). Each graded or void play, and each head-to-head rung, is settled again
# from a fresh box score at RECHECK_H hours after kickoff (one pass per entry), with the same
# rules as the first settlement. A changed result is re-settled and noted on the row.
RECHECK_H = (28, 52)      # hours after kickoff: about 1 and 2 days after the first grading
RECHECK_MIN_GAP_H = 12    # never re-check a play graded less than this long ago
MAX_RECHECK = int(os.environ.get("MAX_RECHECK", 40))   # games re-read per run (ESPN is free)
RECHECK_STOP_DAYS = 9     # games_index.json keeps 10 days; a game ESPN can't serve is dropped after this


def recheck_due(start, graded_at, done, now):
    """True when the entry's next re-check pass is due (done = passes already run)."""
    age = now - parse(start)
    if done >= len(RECHECK_H) or age < timedelta(hours=RECHECK_H[done]) or age > timedelta(days=RECHECK_STOP_DAYS):
        return False
    return graded_at is None or now - parse(graded_at) >= timedelta(hours=RECHECK_MIN_GAP_H)


def recheck_games(logs, comps, index, now):
    games = {r["game"] for log in logs for r in log.values() if r["status"] in ("graded", "void")
             and r.get("graded_at") and recheck_due(r["start"], r["graded_at"], r.get("rechk", 0), now)}
    games |= {k.split("|")[0] for comp in comps for k, c in comp.items()
              if c.get("r") in (0, 1, "v") and recheck_due(c["s"], None, c.get("rk", 0), now)}
    return sorted((g for g in games if g in index), key=lambda g: index[g].get("start") or "")[:MAX_RECHECK]


def resettle(row, box, now):
    """Settle one graded/void play again from a fresh box score. Returns the change note, or
    None when the result stands. 'skip' when the box can't say yet (try the pass again)."""
    state, score = final_score(box, row["player"], row["stat"], row.get("team"))
    if state == "wait":
        return "skip"
    if state == "dnp":
        out = dnp_outcome(row["sport"], row["start"], row.get("team"), row["player"], now)
        if out == "await":
            return "skip"
        state, score = ("final", 0.0) if out == "zero" and row["stat"] in FOOTBALL_STATS else ("void", None)
    if state == "void":
        new = ("void", None)
    else:
        ln = float(row["line"])
        new = ("push" if score == ln else "win" if (score > ln) == (row["side"] == "o") else "loss", score)
    old = (row["result"], row.get("actual"), row.get("profit"))
    if new[0] == old[0]:
        if new[1] != old[1]:
            row["actual"] = new[1]   # corrected stat, same result: keep the stat, nothing to note
        return None
    if state == "void":
        void(row, now)
    else:
        settle(row, score, now)
    note = {"at": now.isoformat(timespec="seconds"), "from": old[0], "fromActual": old[1], "fromProfit": old[2],
            "to": row["result"], "toActual": row.get("actual")}
    row.setdefault("corrections", []).append(note)
    return note


def recheck_compare(key, c, box, now):
    game, pid, stat, line = key.split("|")
    name = c.get("nm") or ((c.get("_idx") or {}).get(pid))
    state, score = final_score(box, name, stat) if name else ("wait", None)
    if state == "wait":
        return "skip"
    if state == "dnp":
        out = dnp_outcome(c.get("sp"), c["s"], None, name, now)
        if out == "await":
            return "skip"
        state, score = ("final", 0.0) if out == "zero" and stat in FOOTBALL_STATS else ("void", None)
    r = "v" if state == "void" else (1 if score > float(line) else 0)
    if r == c["r"]:
        return None
    c.setdefault("rc", []).append([c["r"], now.isoformat(timespec="seconds")])
    c["r"] = r
    return r


def run_recheck(named_logs, comps, index, now):
    """One re-check pass for every entry that is due (fix B7). Returns {log name: [changes]}."""
    games = recheck_games([l for _, l in named_logs], comps, index, now)
    if not games:
        return {}
    boxes = espn_grade.fetch_boxes(games, index)
    changes = {}
    for name, log in named_logs:
        for row in log.values():
            if row["game"] not in boxes or row["status"] not in ("graded", "void") or not row.get("graded_at"):
                continue
            k = row.get("rechk", 0)
            if not recheck_due(row["start"], row["graded_at"], k, now):
                continue
            note = resettle(row, boxes[row["game"]], now)
            if note == "skip":
                continue
            row["rechk"] = k + 1
            if note:
                changes.setdefault(name, []).append((row, note))
    for comp in comps:
        for key, c in comp.items():
            game = key.split("|")[0]
            if game not in boxes or c.get("r") not in (0, 1, "v"):
                continue
            k = c.get("rk", 0)
            if not recheck_due(c["s"], None, k, now):
                continue
            c["_idx"] = (index.get(game) or {}).get("players") or {}
            ch = recheck_compare(key, c, boxes[game], now)
            c.pop("_idx", None)
            if ch == "skip":
                continue
            c["rk"] = k + 1
            if ch is not None:
                changes.setdefault("head-to-head", []).append((key, ch))
    print(f"re-check after stat corrections: {len(games)} games re-read, {len(boxes)} box scores")
    for name, ch in changes.items():
        print(f"  {name}: {len(ch)} result(s) changed")
        if name != "head-to-head":
            for row, n in ch[:50]:
                print(f"    {row['player']} {row['statLabel']} {row['line']} {row['side']} {row['book']}: "
                      f"{n['from']} ({n['fromActual']}) -> {n['to']} ({n['toActual']})")
    return changes


def regrade_dnp(log, now):
    """One-time fix (Dec 1, 2026) of plays graded under the old did-not-play rules:
    - Kalshi plays graded as NO for a player missing from the box score (actual None):
      void, unless an NFL player who played (snap counts), whose NO stays right.
    - NFL DraftKings/FanDuel plays voided for a player missing from the box score who did
      play: graded as 0. Only rows whose stat the box score gives and whose game has other
      graded plays (so the box score was read), so a void for a missing game or an
      unreported stat stays void.
    Returns (kalshi rows voided, dk/fd rows graded)."""
    read_games = {r["game"] for r in log.values() if r["status"] == "graded" and r.get("actual") is not None}
    kv = zg = 0
    for row in log.values():
        if row.get("actual") is not None or row["status"] not in ("graded", "void"):
            continue
        nfl = row["sport"] == "NFL"
        if row["book"] == "ka" and row["status"] == "graded":
            if nfl and SNAPS.played(row["start"], row.get("team"), row["player"]):
                row["actual"] = 0.0
                continue
            void(row, now)
            kv += 1
        elif row["book"] != "ka" and row["status"] == "void" and nfl and row["stat"] in FOOTBALL_STATS \
                and row["game"] in read_games and SNAPS.played(row["start"], row.get("team"), row["player"]):
            settle(row, 0.0, now)
            zg += 1
    return kv, zg


def log_compare(compare, cons, wide, use=lambda p, r: r.get("sf")):
    """Every rung both versions price where the other version differs (Wide: 2+
    sharp books; Pinnacle: Pinnacle prices the prop): first and last
    pre-kickoff P(over) from each (c = 9-book, w = the other version)."""
    now = parse(wide["pulledAt"])
    cmap = {}
    for p in cons["props"]:
        for r in p["rungs"]:
            cmap[f'{p["game"]}|{p["pid"]}|{p["stat"]}|{r["l"]}'] = r["po"]
    n = 0
    for p in wide["props"]:
        if not p.get("start") or parse(p["start"]) <= now or p.get("kept"):
            continue
        for r in p["rungs"]:
            if not use(p, r) or float(r["l"]).is_integer():
                continue
            key = f'{p["game"]}|{p["pid"]}|{p["stat"]}|{r["l"]}'
            if key not in cmap:
                continue
            c = compare.get(key)
            if c is None:
                compare[key] = {"s": p["start"], "sp": p["sport"], "c1": cmap[key], "w1": r["po"],
                                "c": cmap[key], "w": r["po"], "ns": r.get("ns"), "r": None}
            elif c.get("r") is None:
                c.update(c=cmap[key], w=r["po"], ns=r.get("ns"))
            n += 1
    return n


def grade_compare(compare, evs, index, now):
    n = 0
    for key, c in compare.items():
        if c.get("r") is not None:
            continue
        game, pid, stat, line = key.split("|")
        name = ((index.get(game) or {}).get("players") or {}).get(pid)
        if game not in evs or not name:
            continue
        state, score = final_score(evs[game], name, stat)
        if state == "wait":
            continue
        if state == "dnp":
            out = dnp_outcome(c.get("sp"), c["s"], None, name, now)
            if out == "await":
                c.update(r="await", nm=name)
                continue
            state, score = ("final", 0.0) if out == "zero" and stat in FOOTBALL_STATS else ("void", None)
        c["r"] = "v" if state == "void" else (1 if score > float(line) else 0)
        n += 1
    return n


def resolve_await_compare(compare, now):
    for key, c in compare.items():
        if c.get("r") != "await":
            continue
        out = dnp_outcome(c.get("sp"), c["s"], None, c["nm"], now)
        if out != "await":
            c["r"] = 0 if out == "zero" and key.split("|")[2] in FOOTBALL_STATS else "v"
            c.pop("nm", None)


def compare_summary(compare, now):
    compare = {k: c for k, c in compare.items() if counted(c)}
    rows = [(k, c) for k, c in compare.items() if c.get("r") in (0, 1)]

    def stats(sub, a, b):
        if not sub:
            return None
        bs = lambda p, y: (p - y) ** 2
        ll = lambda p, y: -math.log(min(max(p if y else 1 - p, 1e-4), 1))
        # each prop (game|player|stat) is one unit, its rungs averaged; the SE is clustered by
        # game (fix A2, Dec 3, 2026; by prop before): props in one game are not independent
        by = {}
        for k, c in sub:
            by.setdefault(k.rsplit("|", 1)[0], []).append(bs(c[b], c["r"]) - bs(c[a], c["r"]))
        d = {k: sum(v) / len(v) for k, v in by.items()}
        mu = sum(d.values()) / len(d)
        gs = {}
        for k, x in d.items():
            gs[k.split("|")[0]] = gs.get(k.split("|")[0], 0.0) + x - mu
        G = len(gs)
        se = (G / (G - 1) * sum(v * v for v in gs.values())) ** .5 / len(d) if G > 1 else None
        return {"rungs": len(sub), "props": len(by), "games": G,
                "brier9": round(sum(bs(c[a], c["r"]) for _, c in sub) / len(sub), 5),
                "brierWide": round(sum(bs(c[b], c["r"]) for _, c in sub) / len(sub), 5),
                "logloss9": round(sum(ll(c[a], c["r"]) for _, c in sub) / len(sub), 4),
                "loglossWide": round(sum(ll(c[b], c["r"]) for _, c in sub) / len(sub), 4),
                "diff": round(mu, 5), "diffSE": round(se, 5) if se else None,
                "meanGap": round(sum(abs(c[b] - c[a]) for _, c in sub) / len(sub), 4)}

    out = {"updatedAt": now.isoformat(timespec="seconds"),
           "tracked": len(compare), "pending": sum(c.get("r") in (None, "await") for c in compare.values()),
           "last": stats(rows, "c", "w"), "first": stats(rows, "c1", "w1"), "bySport": []}
    for sp in ("NFL", "CFB", "NBA", "NCAAB"):
        sub = [(k, c) for k, c in rows if c["sp"] == sp]
        if sub:
            out["bySport"].append({"sport": sp, **stats(sub, "c", "w")})
    return out


def bucket_edge(e):
    for lo, hi, lab in ((0, .01, "0–1%"), (.01, .02, "1–2%"), (.02, .03, "2–3%"), (.03, .05, "3–5%")):
        if lo <= e < hi:
            return lab
    return "5%+"


def bucket_price(a):
    if a <= -300:
        return "−300 or less"
    if a < -150:
        return "−299 to −151"
    if a < 100:
        return "−150 to −101"
    if a < 200:
        return "+100 to +199"
    return "+200 or more"


def pin_clv(r):
    """CLV against Pinnacle's close: Pinnacle's no-vig chance for this side at its last line
    before kickoff, minus the first price's implied chance. Only when the play's rung IS
    Pinnacle's line (Pinnacle posts one line per prop); else None. (Fix A2, Dec 3, 2026.)"""
    if r.get("pin_l") is None or float(r["pin_l"]) != float(r["line"]):
        return None
    p = r["pin_p"] if r["side"] == "o" else 1 - r["pin_p"]
    return p - imp(r["first_odds"])


def summarize(rows):
    n = len(rows)
    if not n:
        return None
    w = sum(r["result"] == "win" for r in rows)
    l = sum(r["result"] == "loss" for r in rows)
    pu = sum(r["result"] == "push" for r in rows)
    staked = 10.0 * (w + l)
    profit = sum(r["profit"] for r in rows)
    exp_w = sum(r["first_true"] for r in rows if r["result"] in ("win", "loss"))
    exp_profit = sum(r["first_true"] * profit10(r["first_odds"]) - (1 - r["first_true"]) * 10
                     for r in rows if r["result"] in ("win", "loss"))
    # "Model drift" (key clv, kept for old files): this page's own number at the last
    # refresh minus the first price's implied. Not closing line value.
    clv = [r["last_true"] - imp(r["first_odds"]) for r in rows]
    # SE of ROI clustered by game (fix A2, Dec 3, 2026; by prop before): every play in one
    # game rises and falls together, so treating them as independent overstates certainty.
    by = {}
    for r in rows:
        if r["result"] in ("win", "loss"):
            t = by.setdefault(r["game"], [0.0, 0.0])
            t[0] += r["profit"]
            t[1] += 10.0
    se = None
    if len(by) > 1 and staked:
        roi = profit / staked
        resid = [pf - roi * stk for pf, stk in by.values()]
        se = round((len(by) / (len(by) - 1) * sum(x * x for x in resid)) ** 0.5 / staked, 4)
    # CLV against Pinnacle's close, where the play has one; SE clustered by game
    pc = [(r["game"], x) for r in rows for x in [pin_clv(r)] if x is not None]
    pclv = pse = pbeat = None
    if pc:
        pclv = sum(x for _, x in pc) / len(pc)
        pbeat = round(sum(x > 0 for _, x in pc) / len(pc), 4)
        g = {}
        for k, x in pc:
            g[k] = g.get(k, 0.0) + x - pclv
        if len(g) > 1:
            pse = round((len(g) / (len(g) - 1) * sum(v * v for v in g.values())) ** 0.5 / len(pc), 4)
        pclv = round(pclv, 4)
    return {"n": n, "w": w, "l": l, "p": pu, "profit": round(profit, 2), "roi": round(profit / staked, 4) if staked else None, "roiSE": se,
            "winRate": round(w / (w + l), 4) if w + l else None, "expWinRate": round(exp_w / (w + l), 4) if w + l else None,
            "expProfit": round(exp_profit, 2), "clv": round(sum(clv) / n, 4),
            "beatClose": round(sum(c > 0 for c in clv) / n, 4),
            "pclv": pclv, "pclvSE": pse, "pclvN": len(pc), "pclvBeat": pbeat}


BOOK_NAMES = {"dk": "DraftKings", "fd": "FanDuel", "ka": "Kalshi"}
# The Results breakdowns, in page order: (name, play -> label, every label in order).
# The same list drives the filter buttons on the Results page (results_plays.json).
DIMS = [
    ("Edge when first flagged", lambda r: bucket_edge(r["first_edge"]), ["0–1%", "1–2%", "2–3%", "3–5%", "5%+"]),
    ("Books behind model chance", lambda r: str(r["first_books"]) if r["first_books"] < 4 else "4+", ["2", "3", "4+"]),
    ("Sport", lambda r: r["sport"], ["NFL", "CFB", "NBA", "NCAAB"]),
    ("Book", lambda r: BOOK_NAMES[r["book"]], ["DraftKings", "FanDuel", "Kalshi"]),
    ("Side", lambda r: "Over" if r["side"] == "o" else "Under", ["Over", "Under"]),
    ("Price", lambda r: bucket_price(r["first_odds"]), ["−300 or less", "−299 to −151", "−150 to −101", "+100 to +199", "+200 or more"]),
]


# The Price filter buttons on Results use the All +EV plays page's ranges
# (PRICES in docs/plays.html; keep the two the same). The Price table keeps
# bucket_price's five rows.
PRICE_FILTER = [("−700 or less", lambda a: a <= -700), ("−500 to −699", lambda a: -700 < a <= -500),
                ("−300 to −499", lambda a: -500 < a <= -300), ("−100 to −299", lambda a: -300 < a <= -100),
                ("+100", lambda a: a == 100), ("+101 to +299", lambda a: 100 < a < 300), ("+300 or more", lambda a: a >= 300)]


# Model chance buttons (Ryan, Nov 27; renamed from "True prob" Dec 16, 2026, fix A6): the model chance when first flagged, in
# tens, highest first. Buttons only; there is no True prob table.
TRUE_FILTER = ["90–100%", "80–89%", "70–79%", "60–69%", "50–59%", "40–49%", "30–39%", "20–29%", "10–19%", "0–9%"]


def true_filter_idx(p):
    return 9 - min(int(p * 10 + 1e-9), 9)


def price_filter_idx(a):
    return next(i for i, (_, f) in enumerate(PRICE_FILTER) if f(a))


def game_day(r):
    return parse(r["start"]).astimezone(timezone(timedelta(hours=-5))).date().isoformat()


def dim_idx(r):
    return [labels.index(fn(r)) for _, fn, labels in DIMS]


# College bowls are left out of every record (Ryan, Dec 20, 2026; Project doc
# claude/plan-bowls-out-of-record-2026-12-20.md). Bowl plays are still logged and graded, but carry
# `bowl: 1` and are left out of every Results figure, list and head-to-head summary. College Football
# Playoff games count. A postseason game is a Playoff game when its note names the Playoff ("College
# Football Playoff", "CFP" or "Semifinal": the 4-team era's semifinals carry bowl names); every other
# postseason game is a bowl. Conference championships are regular season.
# data/cfb_postseason.json maps each college game in games_index.json (Odds API id) to its ESPN id
# and kind ("reg", "bowl" or "cfp"), matched on the cfbfastR schedule by team and kickoff. The map is
# kept for good (games_index.json keeps only 10 days). No Odds API credits.
CFB_POST = "data/cfb_postseason.json"
CFB_SCHEDULE = "https://raw.githubusercontent.com/sportsdataverse/cfbfastR-cfb-raw/main/cfb/schedules/csv/cfb_schedule_{s}.csv"
PLAYOFF_WORDS = ("college football playoff", "cfp", "semifinal")


def playoff_note(note):
    n = (note or "").lower()
    return any(w in n for w in PLAYOFF_WORDS)


def cfb_season(start):
    d = parse(start)
    return d.year if d.month >= 8 else d.year - 1


def read_schedule(season):
    req = urllib.request.Request(CFB_SCHEDULE.format(s=season), headers={"User-Agent": "prop-ladder"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return list(csv.DictReader(io.TextIOWrapper(io.BytesIO(r.read()), encoding="utf-8")))


def match_game(g, sched):
    """The schedule row for a games_index row: same two teams (ESPN ids, else names), kickoff within 36 h."""
    start = parse(g["start"])
    ids = {str(g.get("home") or ""), str(g.get("away") or "")} - {""}
    names = {espn_grade.norm(g.get("homeName")), espn_grade.norm(g.get("awayName"))} - {"", None}
    for row in sched:
        try:
            when = parse(row["start_date"])
        except Exception:
            continue
        if abs((when - start).total_seconds()) > 36 * 3600:
            continue
        rid = {str(row.get("home_id") or ""), str(row.get("away_id") or "")}
        rnm = {espn_grade.norm(row.get("home_display_name")), espn_grade.norm(row.get("away_display_name"))}
        both = len(ids) == 2 and ids == rid
        mixed = all(t in rid for t in ids) and len(ids) == 1 and bool(names & rnm)
        if both or mixed or (len(names) == 2 and names == rnm):
            return row
    return None


def game_kind(row):
    if str(row.get("season_type")) != "3":
        return "reg"
    return "cfp" if playoff_note(row.get("notes_headline")) else "bowl"


def classify_cfb(index, posts, fetch=read_schedule):
    """Add every college game in the index that the map doesn't hold yet. A failed schedule
    download leaves those games for the next run; a game not found is printed and retried."""
    todo = {gid: g for gid, g in index.items() if g.get("league") == "NCAAF" and gid not in posts}
    scheds, added = {}, 0
    for gid, g in sorted(todo.items(), key=lambda kv: kv[1]["start"]):
        s = cfb_season(g["start"])
        if s not in scheds:
            try:
                scheds[s] = fetch(s)
            except Exception as exc:
                print(f"college postseason map: no cfbfastR schedule for {s} ({exc}); retry next run")
                scheds[s] = None
        if scheds[s] is None:
            continue
        row = match_game(g, scheds[s])
        if row is None:
            print(f"college postseason map: no schedule match for {g.get('awayName')} at {g.get('homeName')} {g['start']}")
            continue
        posts[gid] = {"espn": str(row["id"]), "kind": game_kind(row), "start": g["start"]}
        added += 1
    return added


def tag_bowls(logs, comps, posts):
    """Mark college bowl plays and head-to-head rungs `bowl: 1` (kept on the row for good)."""
    bowls = {gid for gid, p in posts.items() if p.get("kind") == "bowl"}
    n = 0
    for log in logs:
        for r in log.values():
            if r.get("sport") == "CFB" and r["game"] in bowls and not r.get("bowl"):
                r["bowl"] = 1
                n += 1
    for comp in comps:
        for k, c in comp.items():
            if c.get("sp") == "CFB" and k.split("|")[0] in bowls and not c.get("bowl"):
                c["bowl"] = 1
                n += 1
    return n


def counted(r):
    """False for a college bowl play or rung: it is left out of every Results figure."""
    return not r.get("bowl")


def build_results(log, now):
    log = {k: r for k, r in log.items() if counted(r)}
    rows = [r for r in log.values() if r["status"] == "graded"]
    out_groups = []
    for name, fn, labels in DIMS:
        by = {}
        for r in rows:
            by.setdefault(fn(r), []).append(r)
        out_groups.append({"name": name, "rows": [{"label": k, **summarize(by[k])} for k in labels if k in by]})
    daily = {}
    for r in sorted(rows, key=lambda r: r["start"]):
        d = game_day(r)
        daily[d] = daily.get(d, 0) + r["profit"]
    run, curve = 0.0, []
    for d, pf in daily.items():
        run += pf
        curve.append({"date": d, "profit": round(run, 2)})
    recent = sorted([r for r in log.values() if r["status"] in ("graded", "void")],
                    key=lambda r: r["start"], reverse=True)[:400]
    keep = ("sport", "player", "team", "statLabel", "line", "side", "book", "first_odds", "first_true", "first_edge",
            "first_books", "last_odds", "last_true", "result", "actual", "profit", "start", "first_seen")
    return {"updatedAt": now.isoformat(timespec="seconds"), "since": min((r["first_seen"] for r in log.values()), default=None),
            "pending": sum(r["status"] in ("pending", "await") for r in log.values()),
            "voids": sum(r["status"] == "void" for r in log.values()),
            "overall": summarize(rows), "groups": out_groups, "curve": curve,
            "recent": [{**{k: r.get(k) for k in keep}, "b": dim_idx(r)} for r in recent]}


def build_plays(log, now):
    """Every graded or void play, one short row each, so the Results page can
    redo its numbers and its list of plays for any combination of the filter
    buttons. Row: the six DIMS label indexes, first price, first true prob x
    1e4, last true prob x 1e6, result (0 loss, 1 win, 2 push, 3 void), game-day
    index, prop index (game|player|stat),
    then for the list: player, team and stat indexes, line, first edge x 1e4,
    first books, last price, actual, kickoff index, Price-button index,
    True-prob-button index, game index (the clustered standard errors, fix A2),
    CLV against Pinnacle's close x 1e6 (null when the play has none).
    `filters` lists the button groups: name, labels and the row column each
    reads (the tables' own columns, except Price). `updatedAt` must equal
    results.json's: the page ignores this file when they differ."""
    rows = sorted((r for r in log.values() if r["status"] in ("graded", "void") and counted(r)),
                  key=lambda r: r["start"])
    days, props, players, teams, stats, starts, games, out = {}, {}, {}, {}, {}, {}, {}, []
    ix = lambda table, v: table.setdefault(v, len(table))
    for r in rows:
        out.append(dim_idx(r) + [
            r["first_odds"], round(r["first_true"] * 1e4), round(r["last_true"] * 1e6),
            {"loss": 0, "win": 1, "push": 2, "void": 3}[r["result"]], ix(days, game_day(r)),
            ix(props, (r["game"], r["pid"], r["stat"])),
            ix(players, r["player"]), ix(teams, r.get("team") or ""), ix(stats, r["statLabel"]), r["line"],
            round(r["first_edge"] * 1e4), r["first_books"], r.get("last_odds"), r.get("actual"), ix(starts, r["start"]),
            price_filter_idx(r["first_odds"]), true_filter_idx(r["first_true"]),
            ix(games, r["game"]), None if pin_clv(r) is None else round(pin_clv(r) * 1e6)])
    filters = [{"name": n, "labels": l, "col": i} for i, (n, _, l) in enumerate(DIMS)]
    filters[-1] = {"name": "Price", "labels": [l for l, _ in PRICE_FILTER], "col": 21}
    filters.append({"name": "Model chance when first flagged", "labels": TRUE_FILTER, "col": 22})
    return {"updatedAt": now.isoformat(timespec="seconds"), "dims": [{"name": n, "labels": l} for n, _, l in DIMS],
            "filters": filters, "days": list(days), "players": list(players), "teams": list(teams), "stats": list(stats), "starts": list(starts),
            "rows": out}


VERSIONS = [   # The Odds API (from Nov 29, 2026)
    ("9-book", "docs/data.json", "data/plays_log.json", "docs/results.json"),
    ("pinnacle", "docs/pinnacle/data.json", "data/pin_plays_log.json", "docs/pinnacle/results.json"),
    ("fixed", "docs/fixed/data.json", "data/fixed_plays_log.json", "docs/fixed/results.json"),   # test version, Nov 29, 2026
]
COMPARES = [  # (other version, log, summary, which rungs)
    ("pinnacle", "data/compare_pin_log.json", "docs/compare_pin.json", lambda p, r: p.get("pin")),
    # Fixed (test) against the 9-book number on every rung it re-prices, and its hidden second
    # version (NFL Fix 1, NBA margin from prices) against the same 9-book number, for January.
    ("fixed", "data/compare_fixed_log.json", "docs/compare_fixed.json", lambda p, r: "praw" in r),
    ("fixed_alt", "data/compare_fixed_alt_log.json", "docs/compare_fixed_alt.json", lambda p, r: True),
]
EXTRA_DATA = {"fixed_alt": "docs/fixed/data_alt.json"}   # compared, never shown or logged as plays
# SportsGameOdds era (to Nov 29, 2026): nothing new is logged; pending plays are still graded.
ARCHIVE_INDEX = "data/sgo/games_index.json"
ARCHIVE_VERSIONS = [
    ("sgo 9-book", "data/sgo/plays_log.json", "docs/sgo/results.json"),
    ("sgo wide", "data/sgo/wide_plays_log.json", "docs/sgo/wide/results.json"),
    ("sgo pinnacle", "data/sgo/pin_plays_log.json", "docs/sgo/pinnacle/results.json"),
]
ARCHIVE_COMPARES = [("data/sgo/compare_log.json", "docs/sgo/compare.json"),
                    ("data/sgo/compare_pin_log.json", "docs/sgo/compare_pin.json")]


# Log files by game date, in two parts (second review F2, option B, Ryan, Dec 23, 2026; weekly files from
# Dec 18 until then, B1). GitHub refuses a pushed file over 100 MB, and every hourly push adds what changed to
# the repo's history (6 GB by Dec 23). Each of these logs is a folder with, per date of the GAME's start
# (US Eastern, from the row's `start`, or `s` for the head-to-head logs):
#   2026-12-25.json       each row as it was first logged, plus its grade: written once, then rarely changed
#   2026-12-25.last.json  only the fields that move every hour (LAST_FIELDS), one list per row in the same order:
#                         {"fields": [...], "keys": <fingerprint of the first part's keys>, "rows": [[...], ...]}
# A row's start is set when it is first logged and never changes, so a row never moves between files. Callers
# still pass the old name ("data/plays_log.json"): load() puts the two parts of every row back together into one
# dict, save() splits it again. Never open one of these files on its own: the first part has no last prices.
# EVERY save reads the files back and compares every row with the log before anything is committed; if one
# differs the run stops, so nothing is pushed. Older files (weekly, or the single file) are read as they are and
# deleted by the first save after the change, only once that check has passed.
SPLIT_LOGS = {"data/plays_log", "data/fixed_plays_log", "data/pin_plays_log",
              "data/compare_fixed_log", "data/compare_fixed_alt_log", "data/compare_pin_log"}
LAST_FIELDS = {"plays": ["last_seen", "last_odds", "last_true", "last_books", "pin_at", "pin_l", "pin_p", "pin_rat", "pin_rp"],
               "compare": ["c", "w", "ns"]}
ABSENT = "-"        # a field the row does not have (None is a value); trailing ones are left off
LAST = ".last.json"
SIZE_WARN_MB = 80   # GitHub refuses files over 100 MB


def _abs(path):
    return os.path.join(ROOT, path) if not os.path.isabs(path) else path


def _split_name(path):
    """The folder for a split log ("data/plays_log.json" -> abs "data/plays_log"), else None."""
    rel = os.path.relpath(_abs(path), ROOT).replace(os.sep, "/")
    base = rel[:-5] if rel.endswith(".json") else rel
    return _abs(base) if base in SPLIT_LOGS else None


def log_day(row):
    """The US Eastern date ("2026-12-25") of a log row's game start, as game_day()."""
    return game_day({"start": row.get("start") or row["s"]})


def _fingerprint(rows):
    """The rows' keys in order, as a short hash: ties a .last.json file to its first part."""
    return hashlib.sha1("\n".join(rows).encode()).hexdigest()[:16]


def _is_day(name):
    """A first-part file of the current layout ("2026-12-25.json"); weekly files are "2026-W52.json"."""
    return len(name) == 15 and name.endswith(".json") and name[:10].replace("-", "").isdigit()


def _load_split(folder, only_days=False):
    out = {}
    names = sorted(os.listdir(folder))
    for name in names:
        if name.endswith(LAST) or not name.endswith(".json") or (only_days and not _is_day(name)):
            continue
        with open(os.path.join(folder, name)) as f:
            rows = json.load(f)
        if _is_day(name):
            last = name[:-5] + LAST
            if last not in names:
                raise SystemExit(f"{folder}/{name} has no {last}: its last prices are missing")
            with open(os.path.join(folder, last)) as f:
                part = json.load(f)
            if part["keys"] != _fingerprint(rows) or len(part["rows"]) != len(rows):
                raise SystemExit(f"{folder}/{last} does not belong to {name}: the rows differ")
            for row, vals in zip(rows.values(), part["rows"]):
                row.update((fd, v) for fd, v in zip(part["fields"], vals) if v != ABSENT)
        out.update(rows)
    return out


def load(path, default):
    folder = _split_name(path)
    if folder and os.path.isdir(folder):
        return _load_split(folder)
    path = _abs(folder + ".json" if folder else path)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default


def _only_time_changed(path, obj):
    """The frozen SportsGameOdds summaries (docs/sgo/): True when only `updatedAt` would change (F2)."""
    if not os.path.relpath(path, ROOT).replace(os.sep, "/").startswith("docs/sgo/") or not os.path.exists(path):
        return False
    with open(path) as f:
        old = json.load(f)
    new = json.loads(json.dumps(obj))
    return isinstance(old, dict) and {**old, "updatedAt": 0} == {**new, "updatedAt": 0}


def save(path, obj):
    folder = _split_name(path)
    if folder:
        return _save_split(folder, obj)
    path = _abs(path)
    if _only_time_changed(path, obj):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def _last_part(row, fields):
    vals = [row.get(fd, ABSENT) for fd in fields]
    while vals and vals[-1] == ABSENT:
        vals.pop()
    return vals


def _save_split(folder, obj):
    fields = LAST_FIELDS["compare" if os.path.basename(folder).startswith("compare_") else "plays"]
    days = {}
    for k, v in obj.items():
        days.setdefault(log_day(v), {})[k] = v
    os.makedirs(folder, exist_ok=True)
    keep = set()
    for day, rows in days.items():
        first = {k: {fd: x for fd, x in v.items() if fd not in fields} for k, v in rows.items()}
        last = {"fields": fields, "keys": _fingerprint(rows), "rows": [_last_part(v, fields) for v in rows.values()]}
        for name, part in ((day + ".json", first), (day + LAST, last)):
            with open(os.path.join(folder, name), "w") as f:
                json.dump(part, f, separators=(",", ":"))
            keep.add(name)
    back = _load_split(folder, only_days=True) if days else {}
    if back != json.loads(json.dumps(obj)):
        raise SystemExit(f"{os.path.relpath(folder, ROOT)}: the files don't match the log ({len(back)} vs {len(obj)} rows); "
                         "stopped before anything was deleted or committed")
    gone = [n for n in os.listdir(folder) if n.endswith(".json") and n not in keep]
    for name in gone:                 # the weekly files, once (a date with no rows left should not happen: rows never move)
        os.remove(os.path.join(folder, name))
    old = folder + ".json"
    if os.path.exists(old):
        os.remove(old)
        gone.append(os.path.basename(old))
    if gone:
        print(f"{os.path.relpath(folder, ROOT)}: {len(obj)} rows now in {len(days)} game dates, checked; removed {', '.join(sorted(gone))}")
    big = max(((os.path.getsize(os.path.join(folder, n)), n) for n in keep), default=(0, ""))
    if big[0] > SIZE_WARN_MB * 1e6:
        print(f"WARNING: {os.path.relpath(folder, ROOT)}/{big[1]} is {big[0] / 1e6:.1f} MB "
              f"(GitHub refuses files over 100 MB): split the logs more finely")


def run_grading(logs, comps, index, now):
    """Grade pending plays (and head-to-head rungs) whose games finished, from ESPN."""
    games = due_games(logs, {k: v for c in comps for k, v in c.items()}, now)
    boxes = espn_grade.fetch_boxes(games, index) if games else {}
    for log in logs:
        grade(log, boxes, now)
    for comp in comps:
        grade_compare(comp, boxes, index, now)
    if any(r["status"] == "await" for log in logs for r in log.values()) or \
            any(c.get("r") == "await" for comp in comps for c in comp.values()):
        for log in logs:
            resolve_await(log, now)
        for comp in comps:
            resolve_await_compare(comp, now)
    # plays whose game was never found in the index: void after GIVE_UP_DAYS
    for log in logs:
        for row in log.values():
            if row["status"] == "pending" and row["game"] not in index and \
                    now - parse(row["start"]) > timedelta(days=GIVE_UP_DAYS):
                row.update(status="void", result="void", actual=None, graded_at=now.isoformat(timespec="seconds"))
    return len(games), len(boxes)


REGRADE_MARK = "data/regrade_dnp.json"

# One-time fix (Dec 7, 2026): plays graded on another player's box-score line by the old
# last-name fallback (espn_grade.fallback_name). Each (game, pid) sat out: every play is void
# (did not play = void at every book) and every head-to-head rung is "v". Found by checking
# every ESPN-era basketball play against hoopR box scores; no football case found.
NAME_FIX = [("f25c768a00d5a173b1e5e22a7176427c", "SCOTTIE_BARNES_NBA"),   # Dec 2 TOR at SA: Harrison Barnes's line
            ("88fb69b40d4a7179985fb13ef4952d2e", "ROBERT_WILLIAMS_NBA")]  # Dec 1 MIN at POR: Cody Williams's line
NAME_FIX_MARK = "data/regrade_name_fix.json"


def run_name_fix_once(named_logs, comps, now):
    """Void the NAME_FIX plays and head-to-head rungs once. Returns the record main() writes
    to NAME_FIX_MARK at the end (None when already done)."""
    if load(NAME_FIX_MARK, None):
        return None
    bad = set(NAME_FIX)
    mark = {"ranAt": now.isoformat(timespec="seconds"), "players": [list(p) for p in NAME_FIX], "logs": {}, "compare": {}}
    for name, log in named_logs:
        n, prof = 0, 0.0
        for row in log.values():
            if (row["game"], row["pid"]) in bad and row["status"] in ("graded", "await"):
                old = (row.get("result"), row.get("actual"), row.get("profit"))
                prof += row.get("profit") or 0.0
                void(row, now)
                row.setdefault("corrections", []).append({"at": now.isoformat(timespec="seconds"), "from": old[0],
                                                          "fromActual": old[1], "fromProfit": old[2], "to": "void",
                                                          "toActual": None, "why": "graded on another player's line"})
                n += 1
        mark["logs"][name] = {"voided": n, "profitRemoved": round(prof, 2)}
        print(f"name fix {name}: {n} plays voided ({prof:+.2f} profit removed)")
    for other, comp in comps:
        n = 0
        for key, c in comp.items():
            if tuple(key.split("|")[:2]) in bad and c.get("r") not in (None, "v"):
                c.setdefault("rc", []).append([c["r"], now.isoformat(timespec="seconds")])
                c["r"] = "v"
                n += 1
        mark["compare"][other] = n
        print(f"name fix compare {other}: {n} rungs voided")
    return mark


# One-time fix (fix G5, Dec 16, 2026): college players missing from ESPN's box score were voided,
# but ESPN's football box lists only players with a stat. These player-games are named in the
# game's play-by-play (targeted, holding a kick, a penalty), so they played and recorded 0:
# every void play is graded as 0 and every void head-to-head rung settles at 0. Found from the
# play text (cfbfastR's copy of ESPN's), with espn_grade.in_plays, the rule grading uses from now on.
CFB_DNP_FIX = [
    ("10779f897a0eba5e7c3d5805ba179cdf", "ELYISS_WILLIAMS_NCAAF"),   # Elyiss Williams,
    ("10779f897a0eba5e7c3d5805ba179cdf", "MICHAEL_MASUNAS_NCAAF"),   # Michael Masunas,
    ("12e7bc89aa0d4e8b7670d859e27b4aa2", "KYLE_KOCH_NCAAF"),   # Kyle Koch,
    ("12e7bc89aa0d4e8b7670d859e27b4aa2", "TJ_WEST_NCAAF"),   # TJ West,
    ("30ee5ae0bc59c273c7af14e8d87d3e05", "DJ_DARLING_NCAAF"),   # DJ Darling,
    ("7343d0c535f8836e761813fdfa88c9f1", "STEELE_PIZZELLA_NCAAF"),   # Steele Pizzella,
    ("8530fca72fafd8feddc42d15f3300f63", "JAYLEN_ANDREWS_NCAAF"),   # Jaylen Andrews,
    ("948338a4774b4264af4f2c4b4d603099", "JP_MIKHAEL_NCAAF"),   # JP Mikhael,
    ("948338a4774b4264af4f2c4b4d603099", "TAYLOR_BRADSHAW_NCAAF"),   # Taylor Bradshaw,
    ("95fd102b4a525d900e4ef4991a705bba", "JAIVIAN_THOMAS_NCAAF"),   # Jaivian Thomas,
    ("95fd102b4a525d900e4ef4991a705bba", "JOSH_PHIFER_NCAAF"),   # Josh Phifer,
    ("95fd102b4a525d900e4ef4991a705bba", "NOAH_FOX_FLORES_NCAAF"),   # Noah Fox-Flores,
    ("a91ec7ebf1a48ebc073c185bcc4feff5", "CAMERON_BATES_NCAAF"),   # Cameron Bates,
    ("a91ec7ebf1a48ebc073c185bcc4feff5", "JUELZ_GOFF_NCAAF"),   # Juelz Goff,
    ("a91ec7ebf1a48ebc073c185bcc4feff5", "TERRIOUS_FAVORS_NCAAF"),   # Terrious Favors,
    ("b068208fbe9e48086225135cd7490938", "DWAYNE_EARLY_NCAAF"),   # Dwayne Early Jr.,
    ("b068208fbe9e48086225135cd7490938", "SAM_LEE_NCAAF"),   # Sam Lee,
    ("b1917ee07022b77bfd3b3d8be9123f28", "CALEB_RYAN_NCAAF"),   # Caleb Ryan,
    ("b1917ee07022b77bfd3b3d8be9123f28", "RONNEL_JOHNSON_NCAAF"),   # Ronnel Johnson,
    ("b1917ee07022b77bfd3b3d8be9123f28", "ZEKE_WIMBUSH_NCAAF"),   # Zeke Wimbush,
]
CFB_DNP_FIX_MARK = "data/regrade_cfb_dnp.json"


def run_cfb_dnp_fix_once(named_logs, comps, now):
    """Grade the CFB_DNP_FIX voids as 0 once. Returns the record main() writes to
    CFB_DNP_FIX_MARK at the end (None when already done)."""
    if load(CFB_DNP_FIX_MARK, None):
        return None
    played = set(CFB_DNP_FIX)
    mark = {"ranAt": now.isoformat(timespec="seconds"), "playerGames": len(played), "logs": {}, "compare": {}}
    for name, log in named_logs:
        n, prof = 0, 0.0
        for row in log.values():
            if (row["game"], row.get("pid")) in played and row["status"] == "void":
                settle(row, 0.0, now)
                prof += row["profit"]
                row.setdefault("corrections", []).append({"at": now.isoformat(timespec="seconds"), "from": "void",
                                                          "fromActual": None, "fromProfit": None, "to": row["result"],
                                                          "toActual": 0.0, "why": "named in the play-by-play: played, recorded 0"})
                n += 1
        mark["logs"][name] = {"graded": n, "profitAdded": round(prof, 2)}
        print(f"college dnp fix {name}: {n} plays graded as 0 ({prof:+.2f})")
    for other, comp in comps:
        n = 0
        for key, c in comp.items():
            game, pid, stat, line = key.split("|")
            if (game, pid) in played and c.get("r") == "v":
                c.setdefault("rc", []).append([c["r"], now.isoformat(timespec="seconds")])
                c["r"] = 1 if 0.0 > float(line) else 0
                n += 1
        mark["compare"][other] = n
        print(f"college dnp fix compare {other}: {n} rungs settled at 0")
    return mark


PIN_BACKFILL = "data/pin_close_backfill.json"   # one-time, from git history (fix A2, Dec 3, 2026)


def pin_closes(pin_data):
    """Pinnacle's line and no-vig P(over) per prop in this pull, for games not yet started:
    'game|pid|stat' -> [asOf, line, p]."""
    out = {}
    if not pin_data:
        return out
    for p in pin_data.get("props", []):
        pin, at = p.get("pin"), p.get("asOf", pin_data.get("pulledAt"))
        if pin and p.get("start") and at and parse(at) < parse(p["start"]):
            out[f'{p["game"]}|{p["pid"]}|{p["stat"]}'] = [at, pin["l"], pin["p"]]
    return out


def record_pin_close(log, closes):
    """Keep on each play Pinnacle's latest pre-kickoff line and no-vig P(over) for its prop
    (pin_l, pin_p, pin_at): the close for the Pinnacle CLV on Results. Records only."""
    n = 0
    for row in log.values():
        c = closes.get(f'{row["game"]}|{row["pid"]}|{row["stat"]}')
        if not c or parse(c[0]) >= parse(row["start"]):
            continue
        if row.get("pin_at") is None or parse(c[0]) > parse(row["pin_at"]):
            row["pin_at"], row["pin_l"], row["pin_p"] = c
            n += 1
    return n


def run_regrade_once(named_logs, now, mark=None):
    """Run regrade_dnp() once over every log (Dec 1, 2026). Needs the snap counts: if they
    can't be downloaded it does nothing and tries again next run. Returns the record main()
    writes to REGRADE_MARK at the end (None when already done or not possible)."""
    if mark is None and load(REGRADE_MARK, None):
        return None
    if mark is None:
        SNAPS.played("2026-01-01T00:00:00Z", None, "")   # load the snap counts now
        if SNAPS.s is None:
            print("did-not-play regrade: snap counts unavailable, will retry next run")
            return None
        mark = {"ranAt": now.isoformat(timespec="seconds"), "logs": {}}
    for name, log in named_logs:
        kv, zg = regrade_dnp(log, now)
        mark["logs"][name] = {"kalshiVoided": kv, "dkfdGradedZero": zg}
        print(f"did-not-play regrade {name}: {kv} Kalshi plays voided, {zg} DK/FD plays graded as 0")
    return mark


def fixed_stamp(data):
    """Version stamp for new Fixed plays (review item I6, Dec 19, 2026): the method version
    fixed.py wrote into the Fixed data file, and the commit this refresh ran on."""
    if not data or not data.get("version"):
        return None
    return {"fv": data["version"], "sha": os.environ.get("GITHUB_SHA", "")[:7]}


def _lg(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def record_pin_rung(log, fixed_data, closes):
    """Pinnacle's close carried to each Fixed play's own rung (review item I6, Dec 19, 2026):
    logit(pin_rp) = logit(Fixed P(over) at the play's rung)
                    + logit(Pinnacle no-vig P(over) at its line) - logit(Fixed P(over) at that line),
    from the same pull. Set only when Pinnacle's line is a rung on the prop's Fixed ladder; kept
    as of the latest pull before kickoff (pin_rat). Reported for the Feb 16 forward read, never
    judged and never shown. The rung-to-rung shape is the Fixed number's own."""
    if not fixed_data:
        return 0
    n = 0
    props = {}
    for p in fixed_data.get("props", []):
        props[f'{p["game"]}|{p["pid"]}|{p["stat"]}'] = p
    for row in log.values():
        if row.get("status") not in ("pending", "await"):
            continue
        k = f'{row["game"]}|{row["pid"]}|{row["stat"]}'
        p, c = props.get(k), closes.get(k)
        if not p or not c:
            continue
        at = p.get("asOf", fixed_data.get("pulledAt"))
        if not at or parse(at) >= parse(row["start"]):
            continue
        if row.get("pin_rat") and parse(at) <= parse(row["pin_rat"]):
            continue
        rungs = {float(r["l"]): r["po"] for r in p.get("rungs", [])}
        f_pin, f_play = rungs.get(float(c[1])), rungs.get(float(row["line"]))
        if f_pin is None or f_play is None:
            continue
        rp = 1 / (1 + math.exp(-(_lg(f_play) + _lg(c[2]) - _lg(f_pin))))
        row["pin_rp"], row["pin_rl"], row["pin_rat"] = round(rp, 4), c[1], at
        n += 1
    return n


def pin_rung_clv(r):
    """Close value at the play's own rung from pin_rp (I6): the side's chance minus the first
    price's implied chance. None where no pin_rp was recorded."""
    if r.get("pin_rp") is None:
        return None
    p = r["pin_rp"] if r["side"] == "o" else 1 - r["pin_rp"]
    return p - imp(r["first_odds"])


def main():
    now = datetime.now(timezone.utc)
    vers = []
    ka_at = kalshi_times()
    for name, data_p, log_p, out_p in VERSIONS:
        data = load(data_p, None)
        if data is None:
            continue
        log = load(log_p, {})
        added, updated = log_plays(log, data, only="pin" if name == "pinnacle" else None,
                                   stamp=fixed_stamp(data) if name == "fixed" else None, kalshi_at=ka_at)
        vers.append((name, data, log, log_p, out_p))
        print(f"{name}: logged {added} new plays, updated {updated}")
    d = {v[0]: v[1] for v in vers}
    # Pinnacle's close for every play (fix A2): the one-time backfill, then this pull
    closes = load(PIN_BACKFILL, {}).get("closes", {})
    closes.update(pin_closes(d.get("pinnacle")))
    for name, _, log, _, _ in vers:
        print(f"{name}: Pinnacle close recorded on {record_pin_close(log, closes)} plays")
        if name == "fixed":
            print(f"fixed: Pinnacle close carried to the play's rung on {record_pin_rung(log, d.get('fixed'), closes)} plays")
    for name, path in EXTRA_DATA.items():
        x = load(path, None)
        if x is not None:
            d[name] = x
    comps = []
    for other, log_p, out_p, use in COMPARES:
        comp = load(log_p, {})
        if "9-book" in d and other in d and d[other].get("pulledAt") != d["9-book"].get("pulledAt"):
            # its step failed this run (F18): never pair new 9-book numbers with the last run's
            print(f"compare {other}: skipped, its file is from {d[other].get('pulledAt')}")
        elif "9-book" in d and other in d:
            print(f"compare {other}: {log_compare(comp, d['9-book'], d[other], use)} rungs updated, {len(comp)} tracked")
        comps.append((other, comp, log_p, out_p))
    index = load("data/games_index.json", {})
    posts = load(CFB_POST, {})
    print(f"college postseason map: {classify_cfb(index, posts)} games added, {len(posts)} held")
    print(f"college bowls: {tag_bowls([v[2] for v in vers], [c[1] for c in comps], posts)} plays and rungs tagged")
    due, found = run_grading([v[2] for v in vers], [c[1] for c in comps], index, now)
    print(f"grading: {due} games due, {found} box scores read from ESPN")
    run_recheck([(v[0], v[2]) for v in vers], [c[1] for c in comps], index, now)
    redo = run_regrade_once([(v[0], v[2]) for v in vers], now)
    namefix = run_name_fix_once([(v[0], v[2]) for v in vers], [(c[0], c[1]) for c in comps], now)
    cfbfix = run_cfb_dnp_fix_once([(v[0], v[2]) for v in vers], [(c[0], c[1]) for c in comps], now)
    save(CFB_POST, posts)
    for name, data, log, log_p, out_p in vers:
        save(log_p, log)
        save(out_p, build_results(log, now))
        save(out_p.replace("results.json", "results_plays.json"), build_plays(log, now))
    for other, comp, log_p, out_p in comps:
        save(log_p, comp)
        save(out_p, compare_summary(comp, now))
    # the SportsGameOdds-era logs: grade what is still pending, rewrite their summaries
    alogs = [(n, load(lp, None), lp, op) for n, lp, op in ARCHIVE_VERSIONS]
    alogs = [x for x in alogs if x[1] is not None]
    acomps = [(load(lp, None), lp, op) for lp, op in ARCHIVE_COMPARES]
    acomps = [x for x in acomps if x[0] is not None]
    pend = sum(r["status"] in ("pending", "await") for _, log, _, _ in alogs for r in log.values()) + \
        sum(c.get("r") in (None, "await") for comp, _, _ in acomps for c in comp.values())
    if alogs and redo is not None:
        run_regrade_once([(n, log) for n, log, _, _ in alogs], now, mark=redo)
    if pend or (redo is not None and alogs):
        due, found = run_grading([x[1] for x in alogs], [x[0] for x in acomps], load(ARCHIVE_INDEX, {}), now)
        print(f"archive grading: {pend} pending, {due} games due, {found} box scores")
        for n, log, lp, op in alogs:
            save(lp, log)
            save(op, build_results(log, now))
            save(op.replace("results.json", "results_plays.json"), build_plays(log, now))
        for comp, lp, op in acomps:
            save(lp, comp)
            save(op, compare_summary(comp, now))
    if redo is not None:
        save(REGRADE_MARK, redo)   # written last, so a run that fails part way redoes it
    if namefix is not None:
        save(NAME_FIX_MARK, namefix)   # written last, like REGRADE_MARK
    if cfbfix is not None:
        save(CFB_DNP_FIX_MARK, cfbfix)   # written last, like REGRADE_MARK


if __name__ == "__main__":
    main()
