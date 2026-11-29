"""Evaluates versions 1b, 2 and 3 (and the morning's Fix 1) against Today, rule in
claude/plan-prop-ladder-margin-fix-test-2026-11-29.md. Usage: python pl_margin_test.py LEAGUE"""
import sys, json
import numpy as np, pandas as pd
from sklearn.isotonic import IsotonicRegression
import pl_fix_test as F

BINS = [-np.inf, -0.4, -0.2, -0.05, 0.05, np.inf]


def v1b(r, tune_mask):
    r["dbin"] = pd.cut(r.dist, BINS, labels=False)
    p = r.today.to_numpy().copy()
    for b in range(5):
        t = r[tune_mask & (r.dbin == b)]
        m = (r.dbin == b).to_numpy()
        if len(t) < 2000 or not m.any():
            continue
        iso = IsotonicRegression(y_min=0.001, y_max=0.999, out_of_bounds="clip").fit(t.today, t.hit)
        p[m] = iso.predict(r.loc[m, "today"])
    return np.clip(p, 0.001, 0.999)


def v3(r, tune_mask):
    key = r.event + "|" + r.player.fillna("") + "|" + r.stat
    mrow = r[r.line == r.main]
    pmain = mrow.groupby(key[mrow.index]).today.first()
    r["pmain"] = key.map(pmain)
    x = ((r.line - r.main) / np.sqrt(np.maximum(r.main.abs(), 1))).to_numpy()
    off = F.lg(r.pmain.fillna(r.today).to_numpy())
    y = r.hit.to_numpy()
    tm = tune_mask.to_numpy() & r.pmain.notna().to_numpy()
    def beta(mask):
        from scipy.optimize import minimize_scalar
        o, xx, yy = off[mask], x[mask], y[mask]
        def nll(b):
            z = o - b * xx
            return float(np.sum(np.logaddexp(0, z) - yy * z))
        return minimize_scalar(nll, bounds=(0.0, 20.0), method="bounded").x
    counts = r[tm].stat.value_counts()
    b_all = beta(tm)
    betas = {s: round(float(beta(tm & (r.stat == s).to_numpy())), 4) for s, n in counts.items() if n >= 5000}
    bb = r.stat.map(betas).fillna(b_all).to_numpy()
    p = 1 / (1 + np.exp(-(off - bb * x)))
    p = np.where(r.pmain.notna(), p, r.today)
    return np.clip(p, 0.001, 0.999), {"sport_beta": round(float(b_all), 4), "by_stat": betas}


def run(lg):
    r = F.load(lg); r["league"] = lg; r = r.reset_index(drop=True)
    r["today"] = r.po
    r["fix1"], _ = F.fix1(r)
    tune_mask = r.season.isin(F.TUNE[lg])
    r["v1b"] = v1b(r, tune_mask)
    p2 = pd.read_parquet(f"{F.OUT}/{lg}_po2.parquet")
    r = r.merge(p2, on=["event", "player", "stat", "line"], how="left")
    r["v2"] = r.po2.fillna(r.today)
    r["v3"], betas = v3(r, r.season.isin(F.TUNE[lg]))
    res = {"league": lg, "v2_coverage": round(float(r.po2.notna().mean()), 4), "v3_betas": betas}
    tune, hold = r[r.season.isin(F.TUNE[lg])], r[r.season.isin(F.HOLD[lg])]
    for v in ("fix1", "v1b", "v2", "v3"):
        y_t, y_h = tune.hit.to_numpy(), hold.hit.to_numpy()
        m = {"1_brier_tune": F.paired(tune[v].to_numpy(), tune.today.to_numpy(), y_t, tune.event.to_numpy()),
             "2_brier_hold": F.paired(hold[v].to_numpy(), hold.today.to_numpy(), y_h, hold.event.to_numpy()),
             "3_logloss_hold": round(F.logloss(hold[v].to_numpy(), y_h) - F.logloss(hold.today.to_numpy(), y_h), 6)}
        bv, rows_v = F.bad_bands(hold[v].to_numpy(), y_h, hold.event.to_numpy())
        bt, _ = F.bad_bands(hold.today.to_numpy(), y_h, hold.event.to_numpy())
        m["4_bad_bands_hold"] = {"version": bv, "today": bt, "bands": rows_v}
        mv, mt = F.money(hold, v), F.money(hold, "today")
        m["5_sweet_hold"] = {"version": mv["sweet_spot"], "today": mt["sweet_spot"]}
        m["6_allev_hold"] = {"version": mv["all_plus_ev"], "today": mt["all_plus_ev"]}
        m["by_edge_hold"] = mv["by_edge"]
        better = [m["1_brier_tune"][0] < 0, m["2_brier_hold"][0] < 0, m["3_logloss_hold"] < 0, bv < bt,
                  mv["sweet_spot"].get("roi", -9) > mt["sweet_spot"].get("roi", -9),
                  mv["all_plus_ev"].get("roi", -9) > mt["all_plus_ev"].get("roi", -9)]
        m["measures_better"] = int(sum(better))
        m["kept"] = bool(all(better) and m["2_brier_hold"][0] <= -m["2_brier_hold"][1])
        m["betting_signal"] = bool([b for b in [mv["sweet_spot"], *mv["by_edge"].values()]
                                    if b.get("n", 0) >= 100 and b["roi"] > 0 and b["roi"] >= 2 * b["se"]])
        res[v] = m
    json.dump(res, open(f"{F.OUT}/{lg}_margin_test.json", "w"), indent=1, default=str)
    print("=====", lg, "v2 coverage", res["v2_coverage"])
    for v in ("fix1", "v1b", "v2", "v3"):
        m = res[v]
        print(f"{v}: better {m['measures_better']}/6 kept {m['kept']} signal {m['betting_signal']} | brier hold {m['2_brier_hold']} "
              f"| bands {m['4_bad_bands_hold']['version']}/{m['4_bad_bands_hold']['today']} | sweet {m['5_sweet_hold']['version']} vs {m['5_sweet_hold']['today']} "
              f"| allEV {m['6_allev_hold']['version'].get('roi')} vs {m['6_allev_hold']['today'].get('roi')}")
    return res


if __name__ == "__main__":
    for lg in sys.argv[1:]:
        run(lg)
