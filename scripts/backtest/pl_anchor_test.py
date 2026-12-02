"""Anchor shift for the Fixed page's NBA number. Rule written before the run:
Project doc claude/plan-prop-ladder-nba-anchor-shift-test-2026-12-02.md.

Current  = version 3 as on the Fixed page: logit p(L) = logit p_main - beta_s * x, x = (L - main) / sqrt(max(main, 1)),
           beta frozen Nov 29 in data/fix_params.json.
A        = the same with one shift per stat: logit p_main - delta_s - beta_s * x (beta unchanged).
B        = delta_s and beta_s both refitted.
Fitted on the tuning seasons (2023-24, 2024-25) only, by maximum likelihood; stats with under 5,000 tuning rungs share
a sport-wide value. The version with the lowest tuning Brier, if lower than Current's, is scored on 2025-26 (already
seen, so a pass is weak): passes only if better on all six measures with the 2025-26 Brier gain at least 1 paired SE.
If neither is better on tuning, 2025-26 is not read.

Usage: OUT_DIR=<dir with NBA_rungs_*.parquet> python pl_anchor_test.py
"""
import json
import os

import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar

import pl_fix_test as F

LG = "NBA"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
MIN_STAT = 5000


def sig(z):
    return 1 / (1 + np.exp(-z))


def nll(z, y):
    return float(np.sum(np.logaddexp(0, z) - y * z))


def murphy(p, y):
    """Brier = reliability - resolution + uncertainty, ten equal bands."""
    b = np.minimum((p * 10).astype(int), 9)
    base = y.mean()
    rel = res = 0.0
    for k in range(10):
        m = b == k
        if m.any():
            rel += m.sum() * (p[m].mean() - y[m].mean()) ** 2
            res += m.sum() * (y[m].mean() - base) ** 2
    n = len(y)
    return {"reliability": round(rel / n, 6), "resolution": round(res / n, 6), "uncertainty": round(float(base * (1 - base)), 6)}


def main():
    P = json.load(open(os.path.join(ROOT, "data", "fix_params.json")))["NBA"]["v3_beta"]
    r = F.load(LG)
    r["league"] = LG
    r = r.reset_index(drop=True)
    acct = {}
    key = r.event + "|" + r.player.fillna("") + "|" + r.stat
    mrow = r[r.line == r.main]
    r["pm"] = key.map(mrow.groupby(key[mrow.index]).po.first())
    for s in sorted(r.season.unique()):
        q = r[r.season == s]
        acct[s] = {"rungs_graded_no_push": int(len(q)), "rungs_with_main_line": int(q.pm.notna().sum()),
                   "games": int(q.event.nunique()), "props": int(q.key.nunique())}
    raw = pd.concat([pd.read_parquet(os.path.join(F.OUT, f)) for f in sorted(os.listdir(F.OUT)) if f.startswith("NBA_rungs_")])
    raw["season"] = raw.season.astype(str)
    for s, q in raw.groupby("season"):
        acct[s].update(rungs_built=int(len(q)), not_graded_no_box_score=int(q.actual.isna().sum()),
                       pushes_dropped=int((q.actual == q.line).sum()), graded_share=round(float(q.actual.notna().mean()), 4))
    r = r[r.pm.notna()].reset_index(drop=True)
    x = ((r.line - r.main) / np.sqrt(np.maximum(r.main.abs(), 1))).to_numpy()
    off = F.lg(r.pm.to_numpy())
    y = r.hit.to_numpy()
    stat = r.stat.to_numpy()
    b0 = r.stat.map(P["by_stat"]).fillna(P["sport_beta"]).to_numpy()
    tune = r.season.isin(F.TUNE[LG]).to_numpy()
    hold = r.season.isin(F.HOLD[LG]).to_numpy()
    r["cur"] = np.clip(sig(off - b0 * x), 0.001, 0.999)

    counts = pd.Series(stat[tune]).value_counts()
    big = [s for s, n in counts.items() if n >= MIN_STAT]

    def fit_a(m):
        z0 = off[m] - b0[m] * x[m]
        return float(minimize_scalar(lambda d: nll(z0 - d, y[m]), bounds=(-1, 1), method="bounded").x)

    def fit_b(m, start):
        f = lambda w: nll(off[m] - w[0] - w[1] * x[m], y[m])
        return [float(v) for v in minimize(f, start, method="Nelder-Mead", options={"xatol": 1e-5, "fatol": 1e-4, "maxiter": 2000}).x]

    dA_all = fit_a(tune)
    dA = {s: round(fit_a(tune & (stat == s)), 4) for s in big}
    wB_all = fit_b(tune, [dA_all, P["sport_beta"]])
    wB = {s: [round(v, 4) for v in fit_b(tune & (stat == s), [dA[s], P["by_stat"].get(s, P["sport_beta"])])] for s in big}
    da = r.stat.map(dA).fillna(dA_all).to_numpy()
    db = r.stat.map({s: w[0] for s, w in wB.items()}).fillna(wB_all[0]).to_numpy()
    bb = r.stat.map({s: w[1] for s, w in wB.items()}).fillna(wB_all[1]).to_numpy()
    r["A"] = np.clip(sig(off - da - b0 * x), 0.001, 0.999)
    r["B"] = np.clip(sig(off - db - bb * x), 0.001, 0.999)

    res = {"league": LG, "written": "2026-12-02", "accounting": acct,
           "params": {"A": {"sport_delta": round(dA_all, 4), "delta_by_stat": dA},
                      "B": {"sport": [round(v, 4) for v in wB_all], "delta_beta_by_stat": wB},
                      "current_beta": P}}
    T = r[tune]
    gate = {v: F.paired(T[v].to_numpy(), T.cur.to_numpy(), T.hit.to_numpy(), T.event.to_numpy()) for v in ("A", "B")}
    res["tuning_brier_vs_current"] = gate
    ok = [v for v in gate if gate[v][0] < 0]
    if not ok:
        res["chosen"] = None
        res["verdict"] = "Neither version beats Current on the tuning Brier; 2025-26 not read."
        out(res)
        return
    ch = min(ok, key=lambda v: gate[v][0])
    res["chosen"] = ch

    H = r[hold]
    yh, gh = H.hit.to_numpy(), H.event.to_numpy()
    m = {"1_brier_tune": gate[ch], "2_brier_hold": F.paired(H[ch].to_numpy(), H.cur.to_numpy(), yh, gh),
         "3_logloss_hold": round(F.logloss(H[ch].to_numpy(), yh) - F.logloss(H.cur.to_numpy(), yh), 6)}
    bv, rows_v = F.bad_bands(H[ch].to_numpy(), yh, gh)
    bc, rows_c = F.bad_bands(H.cur.to_numpy(), yh, gh)
    m["4_bad_bands_hold"] = {"version": bv, "current": bc, "bands_version": rows_v, "bands_current": rows_c}
    mv, mc, m9 = F.money(H, ch), F.money(H, "cur"), F.money(H, "po")
    m["5_sweet_hold"] = {"version": mv["sweet_spot"], "current": mc["sweet_spot"], "nine_book": m9["sweet_spot"]}
    m["6_allev_hold"] = {"version": mv["all_plus_ev"], "current": mc["all_plus_ev"], "nine_book": m9["all_plus_ev"]}
    m["by_edge_hold"] = {"version": mv["by_edge"], "current": mc["by_edge"]}
    better = [m["1_brier_tune"][0] < 0, m["2_brier_hold"][0] < 0, m["3_logloss_hold"] < 0, bv < bc,
              mv["sweet_spot"].get("roi", -9) > mc["sweet_spot"].get("roi", -9),
              mv["all_plus_ev"].get("roi", -9) > mc["all_plus_ev"].get("roi", -9)]
    m["better"] = [bool(b) for b in better]
    m["measures_better"] = int(sum(better))
    m["passes"] = bool(all(better) and m["2_brier_hold"][0] <= -m["2_brier_hold"][1])
    m["betting_signal"] = bool([b for b in [mv["sweet_spot"], *mv["by_edge"].values()]
                                if b.get("n", 0) >= 100 and b["roi"] > 0 and b["roi"] >= 2 * b["se"]])
    res["measures"] = m

    # reported, not judged
    rep = {"other_version_hold_brier_vs_current": {v: F.paired(H[v].to_numpy(), H.cur.to_numpy(), yh, gh) for v in ("A", "B") if v != ch},
           "vs_nine_book_hold_brier": {v: F.paired(H[v].to_numpy(), H.po.to_numpy(), yh, gh) for v in ("cur", ch)},
           "murphy_hold": {v: murphy(H[v].to_numpy(), yh) for v in ("po", "cur", ch)},
           "by_stat": {}, "by_distance_hold": {}, "main_line_rungs_hold": None}
    for s in big:
        ts, hs = T[T.stat == s], H[H.stat == s]
        rep["by_stat"][s] = {"tune_n": int(len(ts)), "hold_n": int(len(hs)),
                             "tune": F.paired(ts[ch].to_numpy(), ts.cur.to_numpy(), ts.hit.to_numpy(), ts.event.to_numpy()),
                             "hold": F.paired(hs[ch].to_numpy(), hs.cur.to_numpy(), hs.hit.to_numpy(), hs.event.to_numpy())}
    ml = H[H.line == H.main]
    rep["main_line_rungs_hold"] = {"n": int(len(ml)), "said_9book": round(float(ml.po.mean()), 4), "said_current": round(float(ml.cur.mean()), 4),
                                   "said_version": round(float(ml[ch].mean()), 4), "cleared": round(float(ml.hit.mean()), 4),
                                   "brier_vs_current": F.paired(ml[ch].to_numpy(), ml.cur.to_numpy(), ml.hit.to_numpy(), ml.event.to_numpy())}
    for lab, lo, hi in (("40%+ below main", -9, -0.4), ("20-40% below", -0.4, -0.2), ("5-20% below", -0.2, -0.05),
                        ("within 5%", -0.05, 0.05), ("above main", 0.05, 9)):
        d = H[(H.dist > lo) & (H.dist <= hi)]
        if len(d):
            rep["by_distance_hold"][lab] = {"n": int(len(d)), "said_current": round(float(d.cur.mean()), 4), "said_version": round(float(d[ch].mean()), 4),
                                            "cleared": round(float(d.hit.mean()), 4),
                                            "brier_vs_current": F.paired(d[ch].to_numpy(), d.cur.to_numpy(), d.hit.to_numpy(), d.event.to_numpy())}
    res["reported"] = rep
    res["verdict"] = ("PASSES (weak: 2025-26 was already seen)" if m["passes"] else f"Does not pass: {m['measures_better']} of 6 better")
    out(res)


def out(res):
    path = os.path.join(ROOT, "data", "backtest", "NBA_anchor_test.json")
    json.dump(res, open(path, "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k not in ("accounting",)}, indent=1, default=str)[:9000])
    print(json.dumps(res["accounting"], indent=1))


if __name__ == "__main__":
    main()
