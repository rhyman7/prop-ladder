"""Build docs/fixed/data.json: the "Fixed" test version of the Prop Ladder (Nov 29, 2026).

Why: the backtest (Project docs claude/prop-ladder-margin-fix-results-2026-11-29.md and
claude/plan-prop-ladder-per-sport-fix-2026-11-29.md) found the 9-book true probability reads
rungs 2-7 points high, mostly because books charge more margin on one-sided alternate rungs
than on the main line the page de-vigs with. Ryan asked for each sport's best fix as a
SEPARATE version to watch and compare before it replaces the main pages.

Shown, per sport (settings frozen in data/fix_params.json, fitted on 2023-25 only):
  NFL, CFB  step-corrected ("v1b"): the 9-book number re-read by a non-decreasing step map in
            five groups by distance from the main line, held flat past the fitted range, and
            never more than 1 point above the 9-book number (RAISE_CAP).
  NBA       built from the main line ("v3"): logit p(L) = logit p_main - beta * (L - main) / sqrt(main).
  NCAAB     unchanged (no fix passed).
Logged, not shown (each rung's "palt"): NFL Fix 1 (logistic re-read), NBA margin measured
from prices ("p2", computed in build.py). Each rung also keeps today's number as "praw".
Kalshi, DK/FD prices and everything else are carried over unchanged. Also writes
docs/fixed/data_alt.json (po = the hidden version) for the head-to-head log in track.py.
"""
import copy
import json
import math
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
KEY = {"NFL": "NFL", "CFB": "NCAAF", "NBA": "NBA", "NCAAB": "NCAAB"}
RAISE_CAP = 0.01   # step-corrected number may sit at most 1 point above the 9-book one
LABEL = {"NFL": "step-corrected", "CFB": "step-corrected", "NBA": "built from the main line", "NCAAB": "unchanged"}
# Version of how the Fixed number is made (review item I6, Dec 19, 2026). Stamped on every new
# Fixed play (track.py, field "fv") so the Feb 16, 2027 forward read can cut at a method change.
# Bump it in the same PR as ANY change to this file's maths, data/fix_params.json, or how
# build.py makes the 9-book number underneath. "2026-11-29" = the settings frozen that day.
FIXED_VERSION = "2026-11-29"


def imp(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def clamp(p):
    return min(max(p, 0.001), 0.999)


def logit(p):
    p = clamp(p)
    return math.log(p / (1 - p))


def american(p):
    p = clamp(p)
    return round(-100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def interp(x, xs, ys):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    t = (x - xs[lo]) / (xs[hi] - xs[lo]) if xs[hi] != xs[lo] else 0
    return ys[lo] + t * (ys[hi] - ys[lo])


def main_line(prop):
    """As in the backtest: a rung DK or FD posts both sides of, de-vigged nearest 50%; else the
    9-book number nearest 50%."""
    best = None
    for r in prop["rungs"]:
        pb = [imp(r[b + "o"]) / (imp(r[b + "o"]) + imp(r[b + "u"])) for b in ("dk", "fd")
              if r.get(b + "o") is not None and r.get(b + "u") is not None]
        two = bool(pb)
        p = sum(pb) / len(pb) if pb else r["po"]
        gap = abs(p - 0.5) + (0 if two else 1)
        if best is None or gap < best[0]:
            best = (gap, r["l"], r["po"])
    return best[1], best[2]


def dist_of(line, main):
    return max(-1.0, min(1.0, line / main - 1)) if main else 0.0


def v1b(P, p, d):
    bins = P["v1b_bins"]
    b = sum(d > e for e in bins[1:-1])
    m = P["v1b_maps"].get(str(b))
    return clamp(interp(p, m["x"], m["y"])) if m else p


def fix1(P, stat, p, d, one_sided):
    w = P["fix1_coefs"].get(stat) or P["fix1_coefs"]["_rest"]
    z = w[0] + w[1] * logit(p) + w[2] * d + w[3] * d * d + w[4] * one_sided
    return clamp(1 / (1 + math.exp(-z)))


def v3(P, stat, p_main, line, main):
    bt = P["v3_beta"]
    beta = bt["by_stat"].get(stat, bt["sport_beta"])
    x = (line - main) / math.sqrt(max(abs(main), 1))
    return clamp(1 / (1 + math.exp(-(logit(p_main) - beta * x))))


def main():
    params = json.load(open(os.path.join(ROOT, "data", "fix_params.json")))
    data = json.load(open(os.path.join(ROOT, "docs", "data.json")))
    out = copy.deepcopy(data)
    out["source"] = "fixed"
    out["version"] = FIXED_VERSION
    out["method"] = ("Fixed (test): 9-book ladder, then per sport: NFL and CFB step-corrected, NBA built from the "
                     "main line, NCAAB unchanged")
    alt = {"pulledAt": data["pulledAt"], "source": "fixed-alt", "games": data["games"], "props": []}
    counts = {}
    for prop in out["props"]:
        sp = prop.get("sport")
        P = params.get(KEY.get(sp, ""), {})
        prop["method"] = LABEL.get(sp, "unchanged")
        if sp not in ("NFL", "CFB", "NBA") or not prop["rungs"]:
            continue
        main, p_main = main_line(prop)
        alt_rungs = []
        for r in prop["rungs"]:
            raw = r["po"]
            d = dist_of(r["l"], main)
            one = 0.0 if any(r.get(b + "o") is not None and r.get(b + "u") is not None for b in ("dk", "fd")) else 1.0
            if sp in ("NFL", "CFB"):
                # Raise at most 1 point: the step map's thin top steps sent a few NFL pass
                # attempts / completions rungs from ~83% to 99.9%. Rescored on the backtest
                # Nov 29: the cap is better on every measure in NFL and CFB.
                new = min(v1b(P, raw, d), raw + RAISE_CAP)
            else:
                new = v3(P, prop["stat"], p_main, r["l"], main)
            palt = fix1(P, prop["stat"], raw, d, one) if sp == "NFL" else r.get("p2") if sp == "NBA" else None
            r["praw"] = raw
            r["po"], r["pu"] = round(new, 4), round(1 - new, 4)
            if palt is not None:
                r["palt"] = round(palt, 4)
                ar = dict(r)
                ar["po"], ar["pu"] = round(palt, 4), round(1 - palt, 4)
                alt_rungs.append(ar)
        a = next((r for r in prop["rungs"] if r["l"] == prop["anchor"]["l"]), None)
        if a and not prop["anchor"].get("pooled"):
            prop["anchor"]["p"], prop["anchor"]["fair"] = a["po"], american(a["po"])
        if alt_rungs:
            ap = dict(prop)
            ap["rungs"] = alt_rungs
            alt["props"].append(ap)
        counts[sp] = counts.get(sp, 0) + 1
    os.makedirs(os.path.join(ROOT, "docs", "fixed"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "fixed", "data.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    with open(os.path.join(ROOT, "docs", "fixed", "data_alt.json"), "w") as f:
        json.dump(alt, f, separators=(",", ":"))
    print("fixed version:", counts, "props re-priced;", len(alt["props"]), "with a hidden comparison")


if __name__ == "__main__":
    main()
