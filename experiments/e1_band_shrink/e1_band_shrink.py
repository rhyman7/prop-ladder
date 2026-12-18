"""Fix E1 (Model Fix Tracker, Dec 3, 2026): shrink Prop Ladder's model chance by each band's measured gap.

Pre-set test. Plan written before any run: Project doc claude/plan-prop-ladder-band-shrink-2026-12-03.md.

Rule (from the plan):
- Current = first_true from data/plays_log.json (9-book model chance for the play's side at first sighting).
- A: over plays p' = p - max(0, g_sport(band)), g from data/backtest/<sport>_summary.json (all rungs,
  over side, stated - cleared). Unders unchanged (the over-side table implies unders run low).
- B: p' = p - max(0, g(band)), g measured on live tuning plays (play side), per sport where the band
  has 300+ tuning plays, else the all-sport band gap.
- Tuning window: kickoff < 2026-12-02 00:00 UTC. Holdout: kickoff >= then (seen in aggregate by the
  Dec 3 review: a pass is weak). Forward check (clean): kickoff 2026-12-04 05:00 UTC to 2026-12-17.
- 5 measures per window: Brier (version - Current, paired, game-clustered); bad bands (200+ plays,
  cleared more than 2 SE from stated; fewer is better, strictly); ROI of flagged plays at DK, FD, Kalshi
  (version - Current, game-cluster bootstrap 2,000, seed 20261203).
- Kept only if better on all 10, each holdout gain >= 1 SE (bad bands strictly fewer). A version goes
  to the holdout only if better than Current on all 5 tuning measures; if both, lower tuning Brier.
- Nothing on the pages changes. No Odds API credits.

Usage: python experiments/e1_band_shrink/e1_band_shrink.py [--window forward]
"""
import json, os, sys, math, hashlib, random
from collections import defaultdict

# ---- settings -------------------------------------------------------------------------------
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LOG = os.path.join(ROOT, "data", "plays_log.json")
BT = os.path.join(ROOT, "data", "backtest")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e1_results.json")
CUT = "2026-12-02T00:00:00Z"
FWD = ("2026-12-04T05:00:00Z", "2026-12-17T23:59:59Z")
BT_FILE = {"NBA": "NBA", "NFL": "NFL", "NCAAB": "NCAAB", "NCAAF": "NCAAF", "CFB": "NCAAF"}
MIN_B = 300
MIN_BAND = 200
NBOOT = 2000
SEED = 20261203
BOOKS = ("dk", "fd", "ka")
SWEET = (0.03, 0.05, -499, -100)


def imp(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def band(p):
    return min(9, max(0, int(p * 10)))


def ghash(g):
    return int(hashlib.md5(g.encode()).hexdigest(), 16) % 2


# ---- data -----------------------------------------------------------------------------------
def load():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import track   # data/plays_log is a folder of weekly files since Dec 18, 2026 (B1)
    log = track.load(LOG, {})
    acct = defaultdict(int)
    rows = []
    for r in log.values():
        acct["plays"] += 1
        acct["status_" + r["status"]] += 1
        if r["status"] != "graded":
            continue
        if r["result"] not in ("win", "loss"):
            acct["push_out"] += 1
            continue
        rows.append({
            "game": r["game"], "start": r["start"], "sport": r["sport"], "book": r["book"], "side": r["side"],
            "p": r["first_true"], "odds": r["first_odds"], "imp": imp(r["first_odds"]),
            "y": 1 if r["result"] == "win" else 0, "profit": r["profit"],
        })
    acct["usable"] = len(rows)
    return rows, dict(acct)


def bt_gaps():
    out = {}
    for sp, f in BT_FILE.items():
        d = json.load(open(os.path.join(BT, f + "_summary.json")))
        out[sp] = [0.0] * 10
        for i, b in enumerate(d["calibration"]):
            out[sp][i] = b["stated"] - b["cleared"]
    return out


def fit_B(rows):
    """Live play-side gaps per sport/band (300+ plays) else pooled band gap."""
    s = defaultdict(lambda: [0, 0.0, 0])  # n, sum p, sum y
    pooled = defaultdict(lambda: [0, 0.0, 0])
    for r in rows:
        k = (r["sport"], band(r["p"]))
        for acc in (s[k], pooled[band(r["p"])]):
            acc[0] += 1; acc[1] += r["p"]; acc[2] += r["y"]
    gaps, used = {}, defaultdict(int)
    for sp in sorted({r["sport"] for r in rows} | set(BT_FILE)):
        gaps[sp] = []
        for b in range(10):
            n, sp_, sy = s[(sp, b)]
            if n >= MIN_B:
                gaps[sp].append((sp_ - sy) / n); used["own"] += 1
            else:
                pn, pp, py = pooled[b]
                gaps[sp].append((pp - py) / pn if pn else 0.0); used["pooled"] += 1
    return gaps


def apply_A(r, G):
    if r["side"] != "o":
        return r["p"]
    return r["p"] - max(0.0, G[r["sport"]][band(r["p"])])


def apply_B(r, G):
    g = G.get(r["sport"]) or [0.0] * 10
    return r["p"] - max(0.0, g[band(r["p"])])


# ---- measures -------------------------------------------------------------------------------
def clustered_mean(vals, games):
    """Mean and game-clustered SE of a per-row quantity."""
    n = len(vals)
    if n == 0:
        return None, None
    m = sum(vals) / n
    by = defaultdict(float)
    for v, g in zip(vals, games):
        by[g] += v - m
    G = len(by)
    se = math.sqrt(sum(x * x for x in by.values()) * G / max(G - 1, 1)) / n
    return m, se


def bad_bands(rows, pk):
    cnt, tab = 0, []
    for b in range(10):
        sel = [r for r in rows if band(r[pk]) == b]
        if len(sel) < MIN_BAND:
            tab.append({"band": f"{b*10}-{b*10+9}", "n": len(sel)})
            continue
        resid = [r["y"] - r[pk] for r in sel]
        m, se = clustered_mean(resid, [r["game"] for r in sel])
        bad = abs(m) > 2 * se
        cnt += bad
        tab.append({"band": f"{b*10}-{b*10+9}", "n": len(sel), "stated": round(sum(r[pk] for r in sel) / len(sel), 4),
                    "cleared": round(sum(r["y"] for r in sel) / len(sel), 4), "se": round(se, 4), "off": bool(bad)})
    return cnt, tab


def murphy(rows, pk):
    n = len(rows)
    ybar = sum(r["y"] for r in rows) / n
    bins = defaultdict(list)
    for r in rows:
        bins[band(r[pk])].append(r)
    rel = sum(len(v) * (sum(x[pk] for x in v) / len(v) - sum(x["y"] for x in v) / len(v)) ** 2 for v in bins.values()) / n
    res = sum(len(v) * (sum(x["y"] for x in v) / len(v) - ybar) ** 2 for v in bins.values()) / n
    return {"reliability": round(rel, 6), "resolution": round(res, 6), "uncertainty": round(ybar * (1 - ybar), 6)}


def roi(rows):
    if not rows:
        return None
    return sum(r["profit"] for r in rows) / (10 * len(rows))


def flagged(rows, pk):
    return [r for r in rows if r[pk] - r["imp"] > 0]


def roi_gap_boot(rows, pk, book, rng_seed):
    """ROI(version flagged) - ROI(current flagged) at one book, game-cluster bootstrap."""
    rb = [r for r in rows if r["book"] == book]
    cur, ver = rb, flagged(rb, pk)
    rc, rv = roi(cur), roi(ver)
    if rv is None:
        return {"cur": rc, "ver": None, "n_cur": len(cur), "n_ver": 0, "gap": None, "se": None}
    games = sorted({r["game"] for r in rb})
    byg = defaultdict(list)
    for r in rb:
        byg[r["game"]].append(r)
    rng = random.Random(rng_seed)
    gaps = []
    for _ in range(NBOOT):
        pc = nc = pv = nv = 0
        for g in (games[rng.randrange(len(games))] for _ in games):
            for r in byg[g]:
                pc += r["profit"]; nc += 1
                if r[pk] - r["imp"] > 0:
                    pv += r["profit"]; nv += 1
        if nv:
            gaps.append(pv / (10 * nv) - pc / (10 * nc))
    m = sum(gaps) / len(gaps)
    se = math.sqrt(sum((x - m) ** 2 for x in gaps) / (len(gaps) - 1))
    return {"cur": round(rc, 4), "ver": round(rv, 4), "n_cur": len(cur), "n_ver": len(ver),
            "gap": round(rv - rc, 4), "se": round(se, 4)}


def sweet(rows, pk):
    s = [r for r in rows if SWEET[0] <= r[pk] - r["imp"] <= SWEET[1] and SWEET[2] <= r["odds"] <= SWEET[3]]
    if not s:
        return {"n": 0}
    m, se = clustered_mean([r["profit"] / 10 for r in s], [r["game"] for r in s])
    return {"n": len(s), "roi": round(m, 4), "se": round(se, 4)}


def score(rows, pk, seed):
    """The 5 judged measures for version column pk against 'p'."""
    d = [(r[pk] - r["y"]) ** 2 - (r["p"] - r["y"]) ** 2 for r in rows]
    bm, bse = clustered_mean(d, [r["game"] for r in rows])
    bk = [(r["imp"] - r["y"]) ** 2 - (r["p"] - r["y"]) ** 2 for r in rows]
    bkm, bkse = clustered_mean(bk, [r["game"] for r in rows])
    vb = [(r[pk] - r["y"]) ** 2 - (r["imp"] - r["y"]) ** 2 for r in rows]
    vbm, vbse = clustered_mean(vb, [r["game"] for r in rows])
    ll = [-(r["y"] * math.log(max(r[pk], 1e-6)) + (1 - r["y"]) * math.log(max(1 - r[pk], 1e-6)))
          + (r["y"] * math.log(max(r["p"], 1e-6)) + (1 - r["y"]) * math.log(max(1 - r["p"], 1e-6))) for r in rows]
    llm, llse = clustered_mean(ll, [r["game"] for r in rows])
    bc, tc = bad_bands(rows, "p")
    bv, tv = bad_bands(rows, pk)
    out = {
        "n": len(rows), "games": len({r["game"] for r in rows}),
        "brier_gap": round(bm, 6), "brier_se": round(bse, 6),
        "book_minus_current": round(bkm, 6), "book_minus_current_se": round(bkse, 6),
        "version_minus_book": round(vbm, 6), "version_minus_book_se": round(vbse, 6),
        "logloss_gap": round(llm, 6), "logloss_se": round(llse, 6),
        "bad_bands_cur": bc, "bad_bands_ver": bv, "bands_cur": tc, "bands_ver": tv,
        "murphy_cur": murphy(rows, "p"), "murphy_ver": murphy(rows, pk),
        "roi": {b: roi_gap_boot(rows, pk, b, seed + i) for i, b in enumerate(BOOKS)},
        "sweet_cur": sweet(rows, "p"), "sweet_ver": sweet(rows, pk),
        "dropped": sum(1 for r in rows if r[pk] - r["imp"] <= 0),
    }
    out["better"] = {
        "brier": bm < 0,
        "bad_bands": bv < bc,
        **{f"roi_{b}": (out["roi"][b]["gap"] is not None and out["roi"][b]["gap"] > 0) for b in BOOKS},
    }
    out["better_1se"] = {
        "brier": bm < 0 and -bm >= bse,
        "bad_bands": bv < bc,
        **{f"roi_{b}": (out["roi"][b]["gap"] is not None and out["roi"][b]["gap"] >= out["roi"][b]["se"] and out["roi"][b]["gap"] > 0)
           for b in BOOKS},
    }
    out["by_sport"] = {}
    for sp in sorted({r["sport"] for r in rows}):
        s = [r for r in rows if r["sport"] == sp]
        m, se = clustered_mean([(r[pk] - r["y"]) ** 2 - (r["p"] - r["y"]) ** 2 for r in s], [r["game"] for r in s])
        f = flagged(s, pk)
        out["by_sport"][sp] = {"n": len(s), "brier_gap": round(m, 6), "brier_se": round(se, 6),
                               "roi_cur": round(roi(s), 4), "n_ver": len(f), "roi_ver": round(roi(f), 4) if f else None}
    return out


def main():
    rows, acct = load()
    fwd = "--window" in sys.argv and sys.argv[sys.argv.index("--window") + 1] == "forward"
    tune = [r for r in rows if r["start"] < CUT]
    hold = [r for r in rows if r["start"] >= CUT]
    fwd_rows = [r for r in rows if FWD[0] <= r["start"] <= FWD[1]]
    GA = bt_gaps()
    acct["unmatched_sport_A"] = sum(1 for r in rows if r["sport"] not in GA)
    GB = fit_B(tune)
    # B's out-of-fit tuning scores: two folds by game
    folds = {0: fit_B([r for r in tune if ghash(r["game"]) == 1]), 1: fit_B([r for r in tune if ghash(r["game"]) == 0])}
    for r in rows:
        r["pA"] = apply_A(r, GA)
        r["pB"] = apply_B(r, GB)
    for r in tune:
        r["pBcv"] = apply_B(r, folds[ghash(r["game"])])

    def windows_acct(ws):
        return {k: {"n": len(v), "games": len({r["game"] for r in v}),
                    "by_sport_book": {f"{s}|{b}": sum(1 for r in v if r["sport"] == s and r["book"] == b)
                                      for s in sorted({r["sport"] for r in v}) for b in BOOKS}} for k, v in ws.items()}

    res = {"settings": {"cut": CUT, "forward": FWD, "min_B": MIN_B, "min_band": MIN_BAND, "nboot": NBOOT, "seed": SEED},
           "accounting": acct,
           "windows": windows_acct({"tuning": tune, "holdout": hold, "forward": fwd_rows}),
           "gaps_A": {k: [round(x, 4) for x in v] for k, v in GA.items()},
           "gaps_B": {k: [round(x, 4) for x in v] for k, v in GB.items()}}
    if fwd:
        res["forward_A"] = score(fwd_rows, "pA", SEED) if fwd_rows else None
        res["forward_B"] = score(fwd_rows, "pB", SEED) if fwd_rows else None
    else:
        tA = score(tune, "pA", SEED)
        tB = score(tune, "pBcv", SEED)
        res["tuning"] = {"A": tA, "B": tB}
        passing = [(v, s) for v, s in (("A", tA), ("B", tB)) if all(s["better"].values())]
        if passing:
            chosen = min(passing, key=lambda x: x[1]["brier_gap"])[0]
            res["chosen"] = chosen
            h = score(hold, "p" + chosen, SEED)
            res["holdout"] = {chosen: h}
            keep = all(tA["better"].values() if chosen == "A" else tB["better"].values()) and all(h["better_1se"].values())
            res["verdict"] = "kept (weak, pending the forward check)" if keep else "not kept or trade-off"
        else:
            res["chosen"] = None
            res["verdict"] = "nothing passed tuning; holdout not read"
    json.dump(res, open(OUT, "w"), indent=1, sort_keys=True)
    print(json.dumps({k: res.get(k) for k in ("chosen", "verdict")}))


if __name__ == "__main__":
    main()
