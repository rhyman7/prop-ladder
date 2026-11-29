"""B3: two fixes for Prop Ladder's true probability (Project doc claude/plan-prop-ladder-fix-test-2026-11-29.md,
rule written before this ran). Reads the T6 rung tables (out/<LEAGUE>_rungs_*.parquet)."""
import glob, json
import numpy as np
import pandas as pd
from pl_summary import imp, payout

import os
OUT = os.environ.get("OUT_DIR", "backtest_out")
TUNE = {"NFL": ["2023", "2024"], "NBA": ["2024", "2025"], "NCAAF": ["2023", "2024"], "NCAAB": ["2024", "2025"]}
HOLD = {"NFL": ["2025"], "NBA": ["2026"], "NCAAF": ["2025"], "NCAAB": ["2026"]}
EPS = 1e-4


def lg(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def load(league):
    r = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{OUT}/{league}_rungs_*.parquet"))], ignore_index=True)
    r["season"] = r["season"].astype(str)
    r = r[r.actual.notna() & (r.actual != r.line)].copy()
    r["hit"] = (r.actual > r.line).astype(float)
    # main line per prop: a rung DK or FD posts both sides of, de-vigged nearest 50%; else today's nearest 50%
    two = []
    for b in ("dk", "fd"):
        io, iu = imp(r[b + "o"].fillna(-110)), imp(r[b + "u"].fillna(-110))
        two.append(np.where(r[b + "o"].notna() & r[b + "u"].notna(), io / (io + iu), np.nan))
    pb = np.nanmean(np.vstack(two), axis=0) if True else None
    r["two_sided"] = ~np.isnan(pb)
    r["pmain"] = np.where(r.two_sided, pb, r.po)
    r["key"] = r.event + "|" + r.player.fillna("") + "|" + r.stat
    r["gap"] = (r.pmain - 0.5).abs() + np.where(r.two_sided, 0, 1)      # prefer two-sided rungs
    main = r.sort_values("gap").groupby("key").line.first()
    r["main"] = r.key.map(main)
    r["dist"] = np.clip(r.line / r.main.replace(0, np.nan) - 1, -1, 1).fillna(0)
    r["one_sided"] = (~r.two_sided).astype(float)
    return r


def design(x):
    z = lg(x.po.to_numpy())
    return np.column_stack([np.ones(len(x)), z, x.dist, x.dist ** 2, x.one_sided])


def fit_logit(X, y, iters=50):
    w = np.zeros(X.shape[1]); w[1] = 1.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (y - p)
        H = (X * (p * (1 - p))[:, None]).T @ X + 1e-6 * np.eye(X.shape[1])
        step = np.linalg.solve(H, g)
        w += step
        if np.abs(step).max() < 1e-8:
            break
    return w


def fix1(r):
    tune = r[r.season.isin(TUNE[r.league.iloc[0]])]
    counts = tune.stat.value_counts()
    fams = [s for s, n in counts.items() if n >= 20000]
    r["fam"] = np.where(r.stat.isin(fams), r.stat, "_rest")
    coefs = {}
    p = np.empty(len(r))
    for fam, idx in r.groupby("fam").groups.items():
        t = tune[tune.stat.isin(fams) & (tune.stat == fam)] if fam != "_rest" else tune[~tune.stat.isin(fams)]
        if len(t) < 2000:
            t = tune
        w = fit_logit(design(t), t.hit.to_numpy())
        coefs[fam] = [round(float(v), 4) for v in w]
        xi = r.loc[idx]
        p[r.index.get_indexer(idx)] = 1 / (1 + np.exp(-design(xi) @ w))
    return p, coefs


def paired(a, b, y, g):
    """Brier(a) - Brier(b): negative = a better; SE clustered by game."""
    d = pd.Series((a - y) ** 2 - (b - y) ** 2)
    s = d.groupby(g).agg(["sum", "count"])
    m = s["sum"].sum() / s["count"].sum()
    k = len(s)
    se = np.sqrt(k / (k - 1) * ((s["sum"] - m * s["count"]) ** 2).sum()) / s["count"].sum()
    return round(float(m), 6), round(float(se), 6)


def logloss(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def bad_bands(p, y, g):
    df = pd.DataFrame({"p": p, "y": y, "g": g, "b": (np.clip(p, 0, 0.9999) * 10).astype(int)})
    bad, rows = 0, []
    for b, x in df.groupby("b"):
        if len(x) < 500:
            continue
        s = x.groupby("g").agg(h=("y", "sum"), q=("p", "sum"), c=("y", "count"))
        diff = (s.h.sum() - s.q.sum()) / s.c.sum()
        k = len(s)
        se = np.sqrt(k / max(k - 1, 1) * (((s.h - s.q) - diff * s.c) ** 2).sum()) / s.c.sum()
        fail = abs(diff) > 2 * se
        bad += fail
        rows.append((f"{b*10}-{b*10+9}", len(x), round(float(x.p.mean()), 4), round(float(x.y.mean()), 4), bool(fail)))
    return int(bad), rows


def plays(x, pcol):
    out = []
    for side in ("o", "u"):
        for bk in ("dk", "fd"):
            c = bk + side
            y = x[x[c].notna() & (x.n >= 2)]
            pr = y[c].astype(float).to_numpy()
            pt = y[pcol].to_numpy() if side == "o" else 1 - y[pcol].to_numpy()
            win = (y.hit.to_numpy() == 1) if side == "o" else (y.hit.to_numpy() == 0)
            out.append(pd.DataFrame({"event": y.event.to_numpy(), "price": pr, "edge": pt - imp(pr),
                                     "ret": np.where(win, payout(pr), -1.0), "side": side}))
    return pd.concat(out, ignore_index=True)


def roi(d):
    if len(d) < 2:
        return {"n": int(len(d))}
    s = d.groupby("event").ret.agg(["sum", "count"])
    m = s["sum"].sum() / s["count"].sum()
    k = len(s)
    se = np.sqrt(k / max(k - 1, 1) * ((s["sum"] - m * s["count"]) ** 2).sum()) / s["count"].sum()
    return {"n": int(len(d)), "roi": round(float(m), 4), "se": round(float(se), 4)}


def money(x, pcol):
    p = plays(x, pcol)
    pos = p[p.edge > 0]
    sweet = pos[(pos.edge >= .03) & (pos.edge < .05) & (pos.price <= -100) & (pos.price >= -499)]
    bands = {}
    for lo, hi in ((0, .01), (.01, .02), (.02, .03), (.03, .05), (.05, 1)):
        bands[f"{int(lo*100)}-{int(hi*100)}%"] = roi(pos[(pos.edge >= lo) & (pos.edge < hi)])
    return {"sweet_spot": roi(sweet), "all_plus_ev": roi(pos), "by_edge": bands}


def run(league):
    r = load(league)
    r["league"] = league
    r = r.reset_index(drop=True)
    r["today"] = r.po
    r["fix1"], coefs = fix1(r)
    r["pin_po"] = pd.to_numeric(r.pin_po, errors="coerce")
    r["has_pin"] = r.pin_po.notna()
    r["fix2"] = np.where(r.has_pin, r.pin_po, r.today)
    r["both"] = np.where(r.has_pin, r.pin_po, r.fix1)
    res = {"league": league, "fix1_coefs": coefs, "rungs": int(len(r)),
           "pinnacle_coverage_rungs": round(float(r.has_pin.mean()), 4)}
    tune, hold = r[r.season.isin(TUNE[league])], r[r.season.isin(HOLD[league])]
    for v in ("fix1", "fix2", "both"):
        y_t, y_h = tune.hit.to_numpy(), hold.hit.to_numpy()
        m = {"1_brier_tune": paired(tune[v].to_numpy(), tune.today.to_numpy(), y_t, tune.event.to_numpy()),
             "2_brier_hold": paired(hold[v].to_numpy(), hold.today.to_numpy(), y_h, hold.event.to_numpy()),
             "3_logloss_hold": round(logloss(hold[v].to_numpy(), y_h) - logloss(hold.today.to_numpy(), y_h), 6)}
        bv, rows_v = bad_bands(hold[v].to_numpy(), y_h, hold.event.to_numpy())
        bt, rows_t = bad_bands(hold.today.to_numpy(), y_h, hold.event.to_numpy())
        m["4_bad_bands_hold"] = {"version": bv, "today": bt, "bands_version": rows_v, "bands_today": rows_t}
        mv, mt = money(hold, v), money(hold, "today")
        m["5_sweet_hold"] = {"version": mv["sweet_spot"], "today": mt["sweet_spot"]}
        m["6_allev_hold"] = {"version": mv["all_plus_ev"], "today": mt["all_plus_ev"]}
        m["by_edge_hold_version"] = mv["by_edge"]
        better = [m["1_brier_tune"][0] < 0, m["2_brier_hold"][0] < 0, m["3_logloss_hold"] < 0, bv < bt,
                  mv["sweet_spot"].get("roi", -9) > mt["sweet_spot"].get("roi", -9),
                  mv["all_plus_ev"].get("roi", -9) > mt["all_plus_ev"].get("roi", -9)]
        m["measures_better"] = int(sum(better))
        m["kept"] = bool(all(better) and m["2_brier_hold"][0] <= -m["2_brier_hold"][1])
        sigs = [b for b in [mv["sweet_spot"], *mv["by_edge"].values()] if b.get("n", 0) >= 100 and b["roi"] > 0 and b["roi"] >= 2 * b["se"]]
        m["betting_signal"] = bool(sigs)
        if v == "fix2":
            ph = hold[hold.has_pin]
            m["pinnacle_rungs_only_hold"] = {"rungs": int(len(ph)),
                                             "brier": paired(ph.fix2.to_numpy(), ph.today.to_numpy(), ph.hit.to_numpy(), ph.event.to_numpy()),
                                             "money": money(ph, "fix2"), "money_today_same_rungs": money(ph, "today")}
        res[v] = m
    json.dump(res, open(f"{OUT}/{league}_fix_test.json", "w"), indent=1, default=str)
    return res


if __name__ == "__main__":
    import sys
    for lgname in sys.argv[1:]:
        res = run(lgname)
        print("=====", lgname, "rungs", res["rungs"], "pin coverage", res["pinnacle_coverage_rungs"])
        for v in ("fix1", "fix2", "both"):
            m = res[v]
            print(v, "better", m["measures_better"], "/6 kept", m["kept"], "signal", m["betting_signal"])
            print("   brier tune", m["1_brier_tune"], "hold", m["2_brier_hold"], "logloss", m["3_logloss_hold"])
            print("   bad bands", m["4_bad_bands_hold"]["version"], "vs", m["4_bad_bands_hold"]["today"])
            print("   sweet", m["5_sweet_hold"], "\n   all+ev", m["6_allev_hold"])
            print("   by edge", m["by_edge_hold_version"])
