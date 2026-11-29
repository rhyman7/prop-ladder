"""Stat-selection test, rule in Project doc claude/plan-prop-ladder-stat-selection-test-2026-11-29.md."""
import glob, json
import numpy as np, pandas as pd
from pl_summary import plays, cluster_roi
import pl_fix_test as F

out = {}
for lg in ("NFL", "NBA", "NCAAF", "NCAAB"):
    r = F.load(lg); r["league"] = lg; r = r.reset_index(drop=True)
    r["today"] = r.po; r["fix1"], _ = F.fix1(r)
    tune, hold = r[r.season.isin(F.TUNE[lg])], r[r.season.isin(F.HOLD[lg])]
    def sweet(x, col):
        p = F.plays(x, col); p["stat"] = np.repeat(None, len(p))
        return p
    # attach stat to plays
    def sw(x, col):
        rows = []
        for side in ("o", "u"):
            for bk in ("dk", "fd"):
                c = bk + side
                y = x[x[c].notna() & (x.n >= 2)]
                pr = y[c].astype(float).to_numpy()
                pt = y[col].to_numpy() if side == "o" else 1 - y[col].to_numpy()
                win = (y.hit.to_numpy() == 1) if side == "o" else (y.hit.to_numpy() == 0)
                from pl_summary import imp, payout
                rows.append(pd.DataFrame({"event": y.event.to_numpy(), "stat": y.stat.to_numpy(), "price": pr,
                                          "edge": pt - imp(pr), "ret": np.where(win, payout(pr), -1.0)}))
        p = pd.concat(rows, ignore_index=True)
        return p[p.edge > 0]
    def spot(p):
        return p[(p.edge >= .03) & (p.edge < .05) & (p.price <= -100) & (p.price >= -499)]
    pt = spot(sw(tune, "today"))
    by = pt.groupby("stat").ret.agg(["mean", "count"])
    A = sorted(by[(by["count"] >= 50) & (by["mean"] > 0)].index)
    hi = tune[tune.po >= 0.6]
    cal = hi.groupby("stat").agg(n=("hit", "size"), gap=("hit", "mean"), said=("po", "mean"))
    cal["gap"] = cal.gap - cal.said
    cal = cal[cal.n >= 1000]
    B = sorted(cal[cal.gap >= cal.gap.median()].index)
    sel = {"A_made_money_on_tuning": A, "B_better_calibrated_half": B}
    if lg == "NFL":
        sel["C_receptions_receiving_yards_reported_only"] = ["receiving_receptions", "receiving_yards"]
    res = {"all_stats": {}}
    for col in ("today", "fix1"):
        ph = sw(hold, col); sh = spot(ph)
        res["all_stats"][col] = {"sweet": cluster_roi(sh), "all_ev": cluster_roi(ph)}
        for k, stats in sel.items():
            res.setdefault(k, {"stats": stats})[col] = {"sweet": cluster_roi(sh[sh.stat.isin(stats)]), "all_ev": cluster_roi(ph[ph.stat.isin(stats)])}
    for k in sel:
        s = res[k]["today"]["sweet"]
        if k.startswith("C"):
            v = "reported only"
        elif s.get("n", 0) >= 100 and s["roi"] > 0 and s["roi"] >= 2 * s["se"]:
            v = "betting signal"
        elif s.get("n", 0) and s.get("roi", -1) > 0:
            v = "not shown"
        else:
            v = "does not hold"
        res[k]["verdict"] = v
    out[lg] = res
    print("=====", lg)
    print(" all stats:", res["all_stats"]["today"]["sweet"])
    for k in sel:
        print(f" {k}: {res[k]['stats']}\n    today sweet {res[k]['today']['sweet']} | fix1 sweet {res[k]['fix1']['sweet']} | verdict {res[k]['verdict']}")
json.dump(out, open("out/stat_selection_test.json", "w"), indent=1, default=str)
