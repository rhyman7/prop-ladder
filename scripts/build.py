"""Build docs/data.json for the Prop Ladder pages.

1. Pull upcoming events from The Odds API for NFL, NCAAF, NBA, NCAAB, with
   alternate lines (scripts/oddsapi.py; SportsGameOdds until Nov 29, 2026). About
   15-45 credits per game with props; caps per league below.
2. For each player over/under prop, find the TRUE probability at an anchor line:
   the line the most books quote on both sides, each book's vig removed, median.
3. Every rung: each book's vig (measured on its own two-sided line) is removed
   from each rung it posts, power method; true probability = median across the
   books posting that rung ("n" on each rung). The negative-binomial curve code
   below is kept for reference but not used: on Nov 24 it fit yardage badly.
4. Write the DK/FD price for every rung and side. The pages do the edge, EV and
   boost math in the browser.

Key: ODDS_API_KEY. Writes docs/data.json, data/pinnacle_quotes.json (for
scripts/pinnacle.py), data/games_index.json (for grading in track.py) and
coverage/meta_sample.json.
"""
import json
import math
import os
import statistics as st
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
import oddsapi  # noqa: E402

KEY = oddsapi.KEY
ROOT = os.path.join(os.path.dirname(__file__), "..")
try:   # hidden comparison for the Fixed version (scripts/fixed.py): NBA alternate-margin ratios
    with open(os.path.join(ROOT, "data", "fix_params.json")) as _f:
        ALT_RATIOS = {"NBA": json.load(_f)["NBA"]["v2_ratios"]}
except (OSError, KeyError, ValueError):
    ALT_RATIOS = {}
SOURCE = "consensus"  # "pinnacle" once a paid key carries it

# (max events per run, days ahead). Credits: (markets returned) per game.
# FULL run: the whole betting week (days ahead). NEAR run: only games in the
# next NEAR_HOURS; games outside that window are kept from the last full run.
# A run is FULL when the last full one is FULL_EVERY_H or more hours old.
CAPS = {
    "NFL": (int(os.environ.get("CAP_NFL", 20)), 7),
    "NCAAF": (int(os.environ.get("CAP_NCAAF", 90)), 5),
    "NBA": (int(os.environ.get("CAP_NBA", 30)), 2),
    "NCAAB": (int(os.environ.get("CAP_NCAAB", 80)), 2),
}
NEAR_HOURS = float(os.environ.get("NEAR_HOURS", 30))
FULL_EVERY_H = float(os.environ.get("FULL_EVERY_H", 6))
MAX_CREDITS = int(os.environ.get("MAX_CREDITS", 6000))   # most Odds API credits one run may spend
# PRE-GAME run (Ryan, Dec 27, 2026; refresh-pregame.yml, every 15 minutes): only games starting in the next
# PREGAME_HOURS are pulled, and only when the last file has such a game and is PREGAME_MIN_AGE_MIN or more
# minutes old. Never a FULL run, and it leaves the FULL clock (`lastFull`) alone. Every other game keeps its
# last prices and its own `asOf`. The workflow runs no track.py after it: nothing is logged or graded from it.
PREGAME = os.environ.get("PREGAME") == "1"
PREGAME_MIN_AGE_MIN = float(os.environ.get("PREGAME_MIN_AGE_MIN", 10))
if PREGAME:
    NEAR_HOURS = float(os.environ.get("PREGAME_HOURS", 3))
SPORT_LABEL = {"NFL": "NFL", "NCAAF": "CFB", "NBA": "NBA", "NCAAB": "NCAAB"}
BOOKS = {"draftkings": "dk", "fanduel": "fd"}
# The consensus: the nine US books pulled from The Odds API (from Nov 29, 2026;
# before that, SportsGameOdds' free-plan nine with PointsBet, Unibet and William
# Hill in place of BetRivers, Fanatics and BetOnline). Pinnacle is pulled in the
# same call but kept OUT of the consensus: it feeds the separate Pinnacle version.
# (The name FREE_BOOKS is kept from the SportsGameOdds days.)
FREE_BOOKS = {"draftkings", "fanduel", "caesars", "betmgm", "bovada", "espnbet",
              "betrivers", "fanatics", "betonline"}
# WIDE version (Rookie trial, from Nov 24, 2026): the 9 books plus sharper,
# lower-vig books and exchanges. Where 2+ SHARP books post a rung (and their
# median is within 15 points of the all-book median), its true probability =
# the sharp books' median; otherwise the median of all WIDE books. Pick'em apps (underdog, sleeper, prizepicks) excluded.
SHARP_BOOKS = {"bookmakereu", "betonline", "lowvig", "novig", "prophetexchange",
               "kalshi", "polymarket", "matchbook", "betfairexchange"}
WIDE_BOOKS = FREE_BOOKS | SHARP_BOOKS
# Exchanges / prediction markets post one-sided resting orders that can be
# stale or junk. Their price is used only at lines where they show BOTH sides
# and the two implied probabilities add to 0.98-1.15.
EXCHANGES = {"novig", "prophetexchange", "kalshi", "polymarket", "matchbook", "betfairexchange"}
# Low-vig two-sided references for calibrating one-sided (anytime TD) vig in pool_vig().
# Since the move to The Odds API there are no exchanges in the pull; Pinnacle takes their place.
REFERENCE_BOOKS = EXCHANGES | {"pinnacle"}
TEAM_ENTITIES = {"home", "away", "all"}

# Assumed coefficient of variation (sd / mean) per stat. STARTING VALUES, NOT
# FITTED OR TESTED: rungs far from the anchor depend on them. None = Poisson.
CURVES = {
    # basketball
    "points": 0.30, "rebounds": 0.42, "assists": 0.48, "threePointersMade": None,
    "points+rebounds": 0.27, "points+assists": 0.27, "rebounds+assists": 0.36,
    "points+rebounds+assists": 0.24, "steals": None, "blocks": None, "blocks+steals": None,
    "turnovers": None,
    # football
    "passing_yards": 0.27, "rushing_yards": 0.50, "receiving_yards": 0.62,
    "rushing+receiving_yards": 0.45, "passing+rushing_yards": 0.26,
    "receiving_receptions": 0.45, "rushing_attempts": 0.33, "passing_attempts": 0.18,
    "passing_completions": 0.20, "passing_touchdowns": None, "passing_interceptions": None,
    "touchdowns": None, "defense_sacks": None, "defense_combinedTackles": 0.45,
    "defense_soloTackles": 0.50, "fieldGoals_made": None,
}
STAT_LABEL = {
    "points": "Points", "rebounds": "Rebounds", "assists": "Assists", "threePointersMade": "Threes made",
    "points+rebounds": "Points + Rebounds", "points+assists": "Points + Assists",
    "rebounds+assists": "Rebounds + Assists", "points+rebounds+assists": "Pts + Reb + Ast",
    "steals": "Steals", "blocks": "Blocks", "blocks+steals": "Blocks + Steals", "turnovers": "Turnovers",
    "passing_yards": "Passing yards", "rushing_yards": "Rushing yards", "receiving_yards": "Receiving yards",
    "rushing+receiving_yards": "Rush + Rec yards", "passing+rushing_yards": "Pass + Rush yards",
    "receiving_receptions": "Receptions", "rushing_attempts": "Rushing attempts",
    "passing_attempts": "Pass attempts", "passing_completions": "Completions",
    "passing_touchdowns": "Passing TDs", "passing_interceptions": "Interceptions thrown",
    "touchdowns": "Touchdowns (anytime TD)", "defense_sacks": "Sacks", "defense_combinedTackles": "Tackles + assists",
    "defense_soloTackles": "Solo tackles", "fieldGoals_made": "Field goals made",
    "receiving_longestReception": "Longest reception", "rushing_longestRush": "Longest rush",
    "passing_longestCompletion": "Longest completion", "defense_interceptions": "Interceptions (defense)",
    "kicking_totalPoints": "Kicking points", "extraPoints_kicksMade": "Extra points made",
}


# ---------------------------------------------------------------- odds math
def imp(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def american(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    v = -100 * p / (1 - p) if p >= 0.5 else 100 * (1 - p) / p
    return round(v)


def pmf_list(mean, cv, kmax):
    """P(X=k), k=0..kmax, for a negative binomial with this mean and CV
    (Poisson when cv is None or the CV is below the Poisson floor)."""
    if cv is None or cv * cv <= 1.0 / mean + 1e-9:
        out, p = [], math.exp(-mean)
        for k in range(kmax + 1):
            out.append(p)
            p *= mean / (k + 1)
        return out
    r = 1.0 / (cv * cv - 1.0 / mean)
    q = r / (r + mean)
    out = [math.exp(r * math.log(q))]
    for k in range(1, kmax + 1):
        out.append(out[-1] * (k - 1 + r) / k * (1 - q))
    return out


def tail_over(pm, line):
    """P(X > line), P(X == line)."""
    k0 = math.floor(line) + 1
    over = 1.0 - sum(pm[:k0])
    push = pm[int(line)] if float(line).is_integer() and int(line) < len(pm) else 0.0
    return max(over, 0.0), push


def fit_mean(anchor_line, p_over, cv, iters=70):
    """Mean whose curve gives P(X > anchor_line) = p_over (bisection)."""
    lo, hi = 1e-3, max(5.0, anchor_line * 4 + 10)
    for _ in range(iters):
        m = (lo + hi) / 2
        pm = pmf_list(m, cv, int(m * 4 + 40 + anchor_line))
        if tail_over(pm, anchor_line)[0] < p_over:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


# ---------------------------------------------------------------- book quotes
def quotes(q):
    """{line: odds} for a byBookmaker entry, main line + alts, open only."""
    out = {}
    if q.get("overUnder") is not None and q.get("odds") and q.get("available"):
        out[float(q["overUnder"])] = int(float(q["odds"]))
    for a in q.get("altLines") or []:
        if a.get("overUnder") is not None and a.get("odds") and a.get("available"):
            out.setdefault(float(a["overUnder"]), int(float(a["odds"])))
    return out


def monotone(q, side):
    """Drop quotes that break the book's own ladder order: P(over) must fall as
    the line rises (P(under) must rise), within 2 points. Guards against stale or
    junk exchange quotes (Nov 24: Novig LaMelo Ball PRA 44.5 +900 but 49.5 -223)."""
    keep, last = {}, None
    for ln in sorted(q):
        p = imp(q[ln])
        if last is not None and ((side == "o" and p > last + 0.02) or (side == "u" and p < last - 0.02)):
            continue
        keep[ln] = q[ln]
        last = p
    return keep


def merge_yes_no(odds):
    """Anytime TD: books price it as a Yes/No bet ("touchdowns-<player>-game-yn-
    yes/no"); fold those prices into the Over/Under 0.5 of the same player's
    touchdowns ladder (creating it if missing), so anytime TD = the "1+" rung
    next to 2+ and 3+ TDs."""
    for oid, y in list(odds.items()):
        if y.get("statID") != "touchdowns" or y.get("betTypeID") != "yn" or y.get("sideID") != "yes" \
                or y.get("periodID") != "game" or not y.get("playerID"):
            continue
        n = odds.get(y.get("opposingOddID") or "") or {}
        base = f'touchdowns-{y["playerID"]}-game-ou-'
        for side, src in (("over", y), ("under", n)):
            tgt = odds.setdefault(base + side, {
                "oddID": base + side, "opposingOddID": base + ("under" if side == "over" else "over"),
                "statID": "touchdowns", "statEntityID": y.get("statEntityID"), "playerID": y["playerID"],
                "periodID": "game", "betTypeID": "ou", "sideID": side, "byBookmaker": {}})
            bb = tgt.setdefault("byBookmaker", {})
            for bk, q in (src.get("byBookmaker") or {}).items():
                if not q.get("odds"):
                    continue
                entry = {"odds": q["odds"], "overUnder": "0.5", "available": q.get("available", True)}
                cur = bb.get(bk)
                if cur is None:
                    bb[bk] = entry
                elif float(cur.get("overUnder") or -1) != 0.5 and not any(
                        float(a.get("overUnder") or -1) == 0.5 for a in cur.get("altLines") or []):
                    cur.setdefault("altLines", []).append(entry)


def team_info(t):
    n = t.get("names") or {}
    return {"id": t.get("teamID"), "name": n.get("long") or n.get("medium") or t.get("teamID"),
            "abbr": n.get("short") or n.get("medium") or (t.get("teamID") or "")[:3]}


def anchor(o, oq_all, uq_all):
    """(line, p_over, n_books, how): the line the most books quote on BOTH sides
    (ties: the one nearest 50%), each book's simple vig removal, median.
    SGO's own fairOdds is not used: when books' main lines differ it can be far
    off (e.g. 33.6% at 275.5 pass yds with DK at 50% on 270.5)."""
    lines = {}
    for b in oq_all:
        for ln in oq_all[b]:
            if ln in uq_all.get(b, {}):
                po, pu = imp(oq_all[b][ln]), imp(uq_all[b][ln])
                lines.setdefault(ln, []).append(po / (po + pu))
    if not lines:
        return None
    ln, ps = max(lines.items(), key=lambda kv: (len(kv[1]), -abs(st.median(kv[1]) - 0.5)))
    return ln, st.median(ps), len(ps), "consensus" if len(ps) >= 2 else "one book"


def two_sided_points(o, u):
    """(anchor_line, p_anchor, [(line, consensus p_over)]) at non-anchor lines
    where 2+ books quote both sides; used to fit each stat's spread."""
    oq_all = {b: quotes(q) for b, q in (o.get("byBookmaker") or {}).items()}
    uq_all = {b: quotes(q) for b, q in (u.get("byBookmaker") or {}).items()}
    a = anchor(o, oq_all, uq_all)
    if not a or not (0.02 < a[1] < 0.98):
        return None
    pts = {}
    for b in oq_all:
        for ln, oo in oq_all[b].items():
            if ln != a[0] and ln in uq_all.get(b, {}):
                po, pu = imp(oo), imp(uq_all[b][ln])
                pts.setdefault(ln, []).append(po / (po + pu))
    pts = [(ln, st.median(v)) for ln, v in pts.items() if len(v) >= 2 and not float(ln).is_integer()]
    return (a[0], a[1], pts) if pts else None


def fit_cv(samples, default):
    """Pick the CV (or Poisson) that best matches the two-sided consensus rungs."""
    grid = [None] + [round(0.12 + 0.03 * i, 2) for i in range(40)]
    best, best_err = default, None
    for cv in grid:
        err = 0.0
        for aline, ap, pts in samples:
            m = fit_mean(aline, ap, cv, iters=40)
            pm = pmf_list(m, cv, int(m * 5 + 60 + max(l for l, _ in pts) * 1.5))
            for ln, p in pts:
                err += (tail_over(pm, ln)[0] - p) ** 2
        if best_err is None or err < best_err:
            best, best_err = cv, err
    n = sum(len(s[2]) for s in samples)
    return best, round(math.sqrt(best_err / n) * 100, 2) if n else None


def power_k(po, pu):
    """Exponent k with po**k + pu**k = 1 (power vig removal)."""
    lo, hi = 0.5, 5.0
    for _ in range(60):
        k = (lo + hi) / 2
        if po ** k + pu ** k > 1:
            lo = k
        else:
            hi = k
    return (lo + hi) / 2


# Anytime TD is posted Yes-only by most books, so a book's vig can't be measured
# on that player's prop. POOLED_K[stat][book] = the book's median power-k over
# every two-sided quote of that stat in this pull (filled by main()); books with
# none use the median of the others. Used only when a prop has no two-sided line.
POOLED_K = {}
ONE_SIDED_STATS = {"touchdowns"}
# Fallback anytime-TD vig per book: the exchange-calibrated values from the last
# SportsGameOdds run (Nov 29, 2026, 04:44 UTC; the pull then had Kalshi, Novig,
# Polymarket and ProphetX to calibrate against). Used for any book with fewer than 8
# props calibrated against Pinnacle in the current pull. Fanatics was not in that pull:
# it gets the median.
FALLBACK_K = {"touchdowns": {"betonline": 1.077, "fanduel": 1.029, "draftkings": 1.035, "bovada": 1.04,
                             "caesars": 1.071, "espnbet": 1.047, "betmgm": 1.07, "betrivers": 1.102,
                             "_default": 1.074}}


def pool_vig(raw_pairs):
    """raw_pairs: [(o, u)] for ONE_SIDED_STATS. Fills POOLED_K[stat][book].

    Each book's vig is calibrated against the exchanges: for every prop where an
    exchange (Kalshi, Novig, Polymarket...) quotes both sides at a line, its
    vig-free probability p is the reference; a book's Yes price there, implied
    q, gives k = ln(p) / ln(q) (power method: p = q**k). The book's POOLED_K is
    the median over 8+ such props; with fewer, its own two-sided quotes if any;
    otherwise the median of the calibrated books, or 1.25 when nothing is known.
    (Nov 28, 2026: exchange-only two-sided quotes made soft books look nearly
    vig-free and produced fake 10%+ anytime-TD edges.)"""
    cal, own = {}, {}
    for o, u in raw_pairs:
        stat = o.get("statID")
        oq = {b: quotes(q) for b, q in (o.get("byBookmaker") or {}).items()}
        uq = {b: quotes(q) for b, q in (u.get("byBookmaker") or {}).items()}
        ref = {}
        for b in REFERENCE_BOOKS & set(oq):
            for ln, oo in oq[b].items():
                if ln in uq.get(b, {}):
                    po, pu = imp(oo), imp(uq[b][ln])
                    if 0.98 <= po + pu <= 1.15:
                        ref.setdefault(ln, []).append(po / (po + pu))
        for b in oq:
            if b in REFERENCE_BOOKS:
                continue
            for ln, oo in oq[b].items():
                if ln in uq.get(b, {}):
                    po, pu = imp(oo), imp(uq[b][ln])
                    if 1.0 < po + pu < 1.4:
                        own.setdefault(stat, {}).setdefault(b, []).append(power_k(po, pu))
                if ln in ref:
                    p, q = st.median(ref[ln]), imp(oo)
                    if 0.02 < p < 0.98 and 0.02 < q < 0.98:
                        cal.setdefault(stat, {}).setdefault(b, []).append(math.log(p) / math.log(q))
    for stat in set(cal) | set(own) | set(FALLBACK_K):
        ks = {b: st.median(v) for b, v in cal.get(stat, {}).items() if len(v) >= 8}
        for b, v in FALLBACK_K.get(stat, {}).items():
            if b != "_default":
                ks.setdefault(b, v)
        for b, v in own.get(stat, {}).items():
            ks.setdefault(b, st.median(v))
        if ks:
            ks["_default"] = st.median(ks.values())
        POOLED_K[stat] = ks


def build_prop(o, u, books=None, sharp=None, alt_ratio=None):
    """Market ladder: each book's vig, measured on its own two-sided line(s), is
    removed from every rung it posts (power method); a rung's true probability
    is the median across the books posting it."""
    ob, ub = o.get("byBookmaker") or {}, u.get("byBookmaker") or {}
    books = books or FREE_BOOKS
    oq_all = {b: monotone(quotes(q), "o") for b, q in ob.items() if b in books}
    uq_all = {b: monotone(quotes(q), "u") for b, q in ub.items() if b in books}
    for b in EXCHANGES & set(oq_all) | EXCHANGES & set(uq_all):
        oq, uq = oq_all.get(b, {}), uq_all.get(b, {})
        ok = {ln for ln in oq if ln in uq and 0.98 <= imp(oq[ln]) + imp(uq[ln]) <= 1.15}
        oq_all[b] = {ln: v for ln, v in oq.items() if ln in ok}
        uq_all[b] = {ln: v for ln, v in uq.items() if ln in ok}
    if not any(oq_all.get(b) or uq_all.get(b) for b in BOOKS):
        return None
    a = anchor(o, oq_all, uq_all)
    pooled = None
    if not a and o.get("statID") in ONE_SIDED_STATS:
        pooled = POOLED_K.get(o["statID"]) or {"_default": 1.25}
    elif not a:
        return None
    if a:
        aline, ap, an, how = a
    else:   # one-sided: anchor = the line most books post, filled in from the rungs below
        cnt = {}
        for b in oq_all:
            for ln in oq_all[b]:
                cnt[ln] = cnt.get(ln, 0) + 1
        if not cnt:
            return None
        aline, ap, an, how = max(cnt, key=cnt.get), None, 0, "pooled"
    # each book's vig exponent from its two-sided line nearest 50%
    ks = {}
    for b in set(oq_all) | set(uq_all):
        two = [(ln, imp(oq_all[b][ln]), imp(uq_all[b][ln])) for ln in oq_all.get(b, {}) if ln in uq_all.get(b, {})]
        if two:
            ln, po, pu = min(two, key=lambda t: abs(t[1] / (t[1] + t[2]) - 0.5))
            if po + pu > 1:
                ks[b] = power_k(po, pu)
    if pooled:
        # one-sided prop: each book's pooled vig for this stat (median of the others if unknown)
        kd = pooled.get("_default", 1.25)
        ks = {b: pooled.get(b, kd) for b in set(oq_all) | set(uq_all)}
    if not ks:
        return None
    k_default = st.median(ks.values())
    fair = {}   # line -> [fair p_over from each book]
    for b in set(oq_all) | set(uq_all):
        k = ks.get(b, k_default)
        for ln, odds in oq_all.get(b, {}).items():
            fair.setdefault(ln, {}).setdefault(b, []).append(imp(odds) ** k)
        for ln, odds in uq_all.get(b, {}).items():
            fair.setdefault(ln, {}).setdefault(b, []).append(1 - imp(odds) ** k)
    # Fixed version's hidden comparison (Nov 29, 2026): the same ladder with each book's
    # one-sided rungs de-vigged at k x its alternate-margin ratio (data/fix_params.json,
    # NBA v2_ratios). Stored as "p2"; the 9-book pages ignore it; scripts/fixed.py logs it.
    fair2 = {}
    if alt_ratio:
        for b in set(oq_all) | set(uq_all):
            k = ks.get(b, k_default)
            for ln, odds in oq_all.get(b, {}).items():
                kk = k if ln in uq_all.get(b, {}) else k * alt_ratio.get(b, 1.0)
                fair2.setdefault(ln, {}).setdefault(b, []).append(imp(odds) ** kk)
            for ln, odds in uq_all.get(b, {}).items():
                fair2.setdefault(ln, {}).setdefault(b, []).append(1 - imp(odds) ** k)
    rungs = []
    for ln in sorted(fair):
        per_book = {b: st.mean(v) for b, v in fair[ln].items()}
        sharp_p = [v for b, v in per_book.items() if sharp and b in sharp]
        all_med = st.median(per_book.values())
        po = all_med
        # sharp-first only when 2+ sharp books post the rung and they are within
        # 15 points of the all-book median (else one bad quote can set it)
        if len(sharp_p) >= 2 and abs(st.median(sharp_p) - all_med) <= 0.15:
            po = st.median(sharp_p)
        po = min(max(po, 0.001), 0.999)
        r = {"l": ln, "po": round(po, 4), "pu": round(1 - po, 4), "n": len(per_book), "a": ln == aline}
        if ln in fair2:
            r["p2"] = round(min(max(st.median([st.mean(v) for v in fair2[ln].values()]), 0.001), 0.999), 4)
        if sharp:
            r["ns"] = len(sharp_p)
            r["sf"] = int(po != min(max(all_med, 0.001), 0.999))
        for b, key in BOOKS.items():
            if ln in oq_all.get(b, {}):
                r[key + "o"] = oq_all[b][ln]
            if ln in uq_all.get(b, {}):
                r[key + "u"] = uq_all[b][ln]
        if any(x in r for x in ("dko", "dku", "fdo", "fdu")):
            rungs.append(r)
    if not rungs:
        return None
    if ap is None:
        ar = next((r for r in rungs if r["l"] == aline), None)
        if not ar:
            return None
        ap, an = ar["po"], ar["n"]
    stat = o.get("statID")
    return {"stat": stat, "statLabel": STAT_LABEL.get(stat, stat.replace("_", " ").replace("+", " + ")),
            "anchor": {"l": aline, "p": round(ap, 4), "fair": american(ap), "n": an, **({"pooled": True} if how == "pooled" else {})},
            "books": len(ks), "rungs": rungs}


def write_kalshi_quotes(now):
    """data/kalshi_quotes.json: Kalshi's ask per player-prop rung from The Odds API (oddsapi.kalshi_odds; from
    Dec 10, 2026), keyed by Odds API event id. A game pulled this run is replaced (an empty list when Kalshi
    had nothing); a game not pulled (a NEAR run) keeps its last quotes and their pull time, as its DK/FD
    prices do; started games are dropped. scripts/kalshi.py attaches them to docs/data.json."""
    path = os.path.join(ROOT, "data", "kalshi_quotes.json")
    try:
        with open(path) as f:
            old = json.load(f).get("games") or {}
    except Exception:
        old = {}
    stamp = now.isoformat(timespec="seconds")
    games = {g: v for g, v in old.items() if g not in oddsapi.KALSHI_GAMES
             and datetime.fromisoformat(v["start"].replace("Z", "+00:00")) > now}
    for g, start in oddsapi.KALSHI_GAMES.items():
        games[g] = {"start": start, "at": stamp, "rows": []}
    for gid, league, start, name, stat, line, side, price in oddsapi.KALSHI_ROWS:
        if gid in games:
            games[gid]["league"] = league
            games[gid]["rows"].append([name, stat, line, side, price])
    with open(path, "w") as f:
        json.dump({"pulledAt": stamp, "source": "oddsapi", "games": games}, f, separators=(",", ":"))
    return sum(len(v["rows"]) for v in games.values())


def kept_ids(old_games, pulled, now, full, failed_sports, failed_games):
    """Games to carry over from the last file with their last prices: on a NEAR run, those past its window;
    on any run, upcoming games this run failed to read (Dec 22, 2026). Returns (all kept, kept after a failure)."""
    horizon, keep, fail = now + timedelta(hours=NEAR_HOURS), set(), set()
    for g in old_games:
        if g["id"] in pulled or not g.get("start"):
            continue
        start = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
        if start > now and (g.get("sport") in failed_sports or g["id"] in failed_games):
            fail.add(g["id"])
            keep.add(g["id"])
        elif not full and start > horizon:
            keep.add(g["id"])
    return keep, fail


def step_output(key, value):
    """A value for the workflow's later steps ($GITHUB_OUTPUT; nothing outside Actions)."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"{key}={value}\n")


def pregame_due(prev, now):
    """(due, why) for a PRE-GAME run, from the last docs/data.json alone (no request, no credits)."""
    if not prev or prev.get("feed") != "oddsapi" or not prev.get("lastFull") or not prev.get("pulledAt"):
        return False, "no Odds API price file yet"
    age = (now - datetime.fromisoformat(prev["pulledAt"])).total_seconds() / 60
    if age < PREGAME_MIN_AGE_MIN:
        return False, f"the prices are {age:.0f} minutes old"
    horizon = now + timedelta(hours=NEAR_HOURS)
    n = sum(1 for g in prev.get("games", []) if g.get("start") and now < datetime.fromisoformat(g["start"].replace("Z", "+00:00")) <= horizon)
    return (True, f"{n} games start in the next {NEAR_HOURS:g} hours") if n else (False, f"no game starts in the next {NEAR_HOURS:g} hours")


def write_side_files(now, pins, index, game_players, failed_sports=(), keep_keys=None):
    """data/pinnacle_quotes.json: Pinnacle's main line per prop, both sides, vig removed
    (power method), keyed the way scripts/pinnacle.py looks them up. data/games_index.json:
    every game pulled (ESPN team ids, for grading) and its players' names by player id,
    merged with the previous file and pruned after 10 days."""
    et = timezone(timedelta(hours=-5))
    sides = {}
    for sport, start, gid, stat, name, side, line, price in pins:
        sides.setdefault((sport, stat, oddsapi.norm(name), start, line), {})[side] = price
    quotes = []
    for (sport, stat, nn, start, line), s in sides.items():
        if "over" in s and "under" in s:
            po, pu = imp(s["over"]), imp(s["under"])
            if po + pu <= 1:
                continue
            k = power_k(po, pu)
            day = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(et).date().isoformat()
            quotes.append([sport, stat, nn, day, line, round(po ** k, 5)])
    if failed_sports or keep_keys:   # a sport that could not be read keeps its last Pinnacle lines, as its prices do
        try:
            with open(os.path.join(ROOT, "data", "pinnacle_quotes.json")) as f:
                last = json.load(f)["quotes"]
        except Exception:
            last = []
        today = now.astimezone(et).date().isoformat()
        # a PRE-GAME run (keep_keys: sport, player, ET day of every prop in a game it did not pull): those
        # players keep their last Pinnacle lines too, or the Pinnacle page would lose them for games more
        # than PREGAME_HOURS away until the next hourly run
        have = {tuple(q[:4]) for q in quotes}
        quotes += [q for q in last if q[3] >= today and tuple(q[:4]) not in have
                   and (q[0] in failed_sports or (q[0], q[2], q[3]) in (keep_keys or ()))]
    with open(os.path.join(ROOT, "data", "pinnacle_quotes.json"), "w") as f:
        json.dump({"pulledAt": now.isoformat(timespec="seconds"), "quotes": quotes}, f, separators=(",", ":"))
    path = os.path.join(ROOT, "data", "games_index.json")
    try:
        with open(path) as f:
            gi = json.load(f)
    except Exception:
        gi = {}
    for g in index:
        old = gi.get(g["id"], {})
        gi[g["id"]] = dict(g, players={**old.get("players", {}), **game_players.get(g["id"], {})})
    cut = (now - timedelta(days=10)).isoformat()
    gi = {k: v for k, v in gi.items() if v["start"] >= cut}
    with open(path, "w") as f:
        json.dump(gi, f, separators=(",", ":"))
    print(f"pinnacle quotes {len(quotes)}, games index {len(gi)}")


def main():
    if not KEY:
        sys.exit("ODDS_API_KEY is not set")
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    prev = {}
    for key, path in (("9", "docs/data.json"), ("wide", "docs/wide/data.json")):
        try:
            with open(os.path.join(ROOT, path)) as f:
                prev[key] = json.load(f)
        except Exception:
            prev[key] = None
    last_full = (prev.get("9") or {}).get("lastFull")
    if PREGAME:
        due, why = pregame_due(prev.get("9"), now)
        print(f"PRE-GAME run: {why}" + ("" if due else "; nothing pulled, no credits used"))
        step_output("pregame", "pull" if due else "idle")
        if not due:
            return
    # the first Odds API run is always full, so no SportsGameOdds props are carried over
    # no data/kalshi_quotes.json yet (the first run after the Kalshi source switch, Dec 10, 2026): a full run,
    # so every game gets its Kalshi quotes at once instead of only the next 30 hours' games
    full = not PREGAME and (os.environ.get("FORCE_FULL") == "1" or not last_full or (prev.get("9") or {}).get("feed") != "oddsapi" or \
        not os.path.exists(os.path.join(ROOT, "data", "kalshi_quotes.json")) or \
        (now - datetime.fromisoformat(last_full)).total_seconds() >= FULL_EVERY_H * 3600 - 600)
    out = {"pulledAt": stamp, "lastFull": stamp if full else last_full, "source": SOURCE, "feed": "oddsapi", "games": [], "props": [],
           "method": "market-ladder", "books": sorted(FREE_BOOKS)}
    meta_sample = None
    raw, pins, index, game_players = [], [], [], {}
    for lg, (cap, days) in CAPS.items():
        events, pin, idx = oddsapi.pull(lg, cap, days, now, None if full else NEAR_HOURS, budget=MAX_CREDITS)
        pins += [(SPORT_LABEL[lg],) + x for x in pin]
        index += idx
        for ev in events:
            teams = ev.get("teams") or {}
            home, away = team_info(teams.get("home") or {}), team_info(teams.get("away") or {})
            gid = ev.get("eventID")
            start = (ev.get("status") or {}).get("startsAt")
            out["games"].append({"id": gid, "sport": SPORT_LABEL[lg], "start": start, "home": home, "away": away, "asOf": stamp})
            players = ev.get("players") or {}
            game_players[gid] = {pid: pl.get("name") for pid, pl in players.items()}
            if meta_sample is None:
                meta_sample = {"teams": teams, "status": ev.get("status"),
                               "players_first3": dict(list(players.items())[:3])}
            odds = ev.get("odds") or {}
            merge_yes_no(odds)
            for oid, o in odds.items():
                if o.get("betTypeID") != "ou" or o.get("sideID") != "over" or o.get("periodID") != "game":
                    continue
                pid = o.get("playerID")
                if not pid or (o.get("statEntityID") or "") in TEAM_ENTITIES:
                    continue
                u = odds.get(o.get("opposingOddID") or "") or {}
                raw.append((lg, ev, home, away, gid, start, players, o, u))

    failed = {SPORT_LABEL[lg] for lg in oddsapi.FAILED_LEAGUES}
    if not out["games"] and (failed or oddsapi.FAILED_GAMES) and prev.get("9"):
        # nothing could be read: leave every price file as it is, with its own time, and let the workflow
        # grade, then end red. Without this a refused key published an empty ladder and ended green.
        print(f"PRICE PULL FAILED ({', '.join(sorted(failed))}): the last prices stay up, from {prev['9'].get('pulledAt')}")
        step_output("pull", "failed")
        return
    # when each sport was last read; the board Watchdogs push when one is over 3 hours old
    last_ok = (prev.get("9") or {}).get("sportOk") or {}
    last_at = (prev.get("9") or {}).get("pulledAt")
    out["sportOk"] = {s: (last_ok.get(s) or last_at or stamp) if s in failed else stamp for s in map(SPORT_LABEL.get, CAPS)}
    if PREGAME and last_ok:   # the Watchdogs' 3-hour alert keeps timing the hourly refresh, which also logs and grades
        out["sportOk"] = dict(last_ok)
    if failed:
        print(f"PRICE PULL FAILED for {', '.join(sorted(failed))}: its games keep their last prices")
        step_output("pull", "partial")

    wide = {"pulledAt": out["pulledAt"], "source": "wide", "games": out["games"], "props": [],
            "method": "market-ladder, sharp books first", "books": sorted(WIDE_BOOKS), "sharp": sorted(SHARP_BOOKS)}
    pool_vig([(o, u) for *_, o, u in raw if o.get("statID") in ONE_SIDED_STATS])
    print("pooled vig (power k) for one-sided stats:", {k: {b: round(x, 3) for b, x in v.items()} for k, v in POOLED_K.items()})
    for lg, ev, home, away, gid, start, players, o, u in raw:
        pid = o.get("playerID")
        for target, kw in ((out, {"alt_ratio": ALT_RATIOS.get(SPORT_LABEL[lg])}), (wide, {"books": WIDE_BOOKS, "sharp": SHARP_BOOKS})):
            prop = build_prop(o, u, **kw)
            if not prop:
                continue
            pl = players.get(pid) or {}
            tid = pl.get("teamID")
            if tid and tid == home["id"]:
                team = home
            elif tid and tid == away["id"]:
                team = away
            else:   # not on either ESPN roster: listed under the game rather than dropped
                team = {"id": None, "name": f'{away["name"]} at {home["name"]} (team not matched)', "abbr": "—"}
            opp = away if team is home else home if team is away else None
            prop.update({"sport": SPORT_LABEL[lg], "game": gid, "start": start, "asOf": stamp,
                         "player": pl.get("name") or (pl.get("firstName", "") + " " + pl.get("lastName", "")).strip() or pid,
                         "pid": pid, "team": team.get("abbr"), "teamName": team.get("name"),
                         "opp": opp.get("abbr") if opp else None})
            target["props"].append(prop)
    # near run: keep games outside the window (still upcoming) from the last file; any run: games it failed to read
    if not full or failed or oddsapi.FAILED_GAMES:
        pulled = {g["id"] for g in out["games"]}
        for key, target in (("9", out), ("wide", wide)):
            old = prev.get(key) or {}
            keep, fail = kept_ids(old.get("games", []), pulled, now, full, failed, oddsapi.FAILED_GAMES)
            if key == "9":
                out["games"] += [dict(g, asOf=g.get("asOf", old.get("pulledAt"))) for g in old.get("games", []) if g["id"] in keep]
            for p in old.get("props", []):
                if p["game"] in keep:   # `kept`: carried over a failed read; track.py logs nothing from it
                    q = {k: v for k, v in p.items() if k != "kept"}
                    target["props"].append(dict(q, asOf=p.get("asOf", old.get("pulledAt")), **({"kept": 1} if p["game"] in fail else {})))
    wide["lastFull"] = out["lastFull"]
    used = oddsapi.Usage.used
    out["creditsUsed"] = used
    out["creditsRemaining"] = oddsapi.Usage.remaining
    keep_keys = None
    if PREGAME:   # props carried over from the last file: their players keep their last Pinnacle lines
        et, got = timezone(timedelta(hours=-5)), {g["id"] for g in out["games"] if g.get("asOf") == stamp}
        keep_keys = {(p["sport"], oddsapi.norm(p["player"]), datetime.fromisoformat(p["start"].replace("Z", "+00:00")).astimezone(et).date().isoformat())
                     for p in out["props"] if p["game"] not in got}
    write_side_files(now, pins, index, game_players, failed, keep_keys)
    print(f"kalshi (Odds API): {len(oddsapi.KALSHI_GAMES)} games pulled this run, {write_kalshi_quotes(now)} sides kept in data/kalshi_quotes.json")
    if oddsapi.KALSHI_FAILED:   # second review F18: those games keep their last quotes; track.py logs none of them
        print(f"KALSHI PULL FAILED for {len(oddsapi.KALSHI_FAILED)} games: their last Kalshi prices stay up and are not logged")
        if not oddsapi.KALSHI_GAMES:
            step_output("kalshi", "failed")
    out["mode"] = wide["mode"] = "pregame" if PREGAME else "full" if full else "near"
    print(f"{'PRE-GAME' if PREGAME else 'FULL' if full else 'NEAR'} run")
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "data.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    if os.environ.get("BUILD_WIDE", "0") == "1":
        wide["creditsUsed"] = used
        os.makedirs(os.path.join(ROOT, "docs", "wide"), exist_ok=True)
        with open(os.path.join(ROOT, "docs", "wide", "data.json"), "w") as f:
            json.dump(wide, f, separators=(",", ":"))
        print(f"wide: {len(wide['props'])} props, "
              f"{sum(1 for p in wide['props'] for r in p['rungs'] if r.get('ns'))} rungs priced by sharp books")
    os.makedirs(os.path.join(ROOT, "coverage"), exist_ok=True)
    with open(os.path.join(ROOT, "coverage", "meta_sample.json"), "w") as f:
        json.dump(meta_sample, f, indent=1)
    print(f"{len(out['games'])} games, {len(out['props'])} props, "
          f"{sum(len(p['rungs']) for p in out['props'])} rungs, {used} Odds API credits"
          f" ({oddsapi.Usage.remaining} left this month)")


if __name__ == "__main__":
    main()
