"""Summaries for T6 (Prop Ladder backtest) from out/<LEAGUE>_rungs.parquet. Rules: claude/plan-5m-backfill-tests-2026-11-29.md."""
import sys, json
import numpy as np
import pandas as pd

import os
OUT = os.environ.get("OUT_DIR", "backtest_out")


def imp(a):
    a = np.asarray(a, float)
    return np.where(a > 0, 100 / (a + 100), -a / (-a + 100))


def payout(a):
    a = np.asarray(a, float)
    return np.where(a > 0, a / 100, 100 / -a)


def cluster_roi(df, y="ret"):
    """Return per $1 and its SE, clustered by game."""
    if len(df) == 0:
        return dict(n=0)
    g = df.groupby("event")[y].agg(["sum", "count"])
    N = g["count"].sum()
    roi = g["sum"].sum() / N
    k = len(g)
    se = np.sqrt(k / max(k - 1, 1) * ((g["sum"] - roi * g["count"]) ** 2).sum()) / N
    return dict(n=int(N), games=int(k), roi=round(float(roi), 4), se=round(float(se), 4),
                win=round(float((df[y] > 0).mean()), 4))


def plays(r):
    r = r[r["actual"].notna() & (r["n"] >= 2)].copy()
    out = []
    for side in ("o", "u"):
        for bk in ("dk", "fd"):
            col = bk + side
            x = r[r[col].notna()].copy()
            if x.empty:
                continue
            x["side"], x["book"], x["price"] = side, bk, x[col].astype(float)
            x["true"] = x["po"] if side == "o" else 1 - x["po"]
            x["edge"] = x["true"] - imp(x["price"])
            over = x["actual"] > x["line"]
            push = x["actual"] == x["line"]
            win = over if side == "o" else (x["actual"] < x["line"])
            x = x[~push]
            win = win[~push]
            x["ret"] = np.where(win, payout(x["price"]), -1.0)
            out.append(x)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def calib(r):
    r = r[r["actual"].notna()].copy()
    r = r[r["actual"] != r["line"]]
    r["hit"] = (r["actual"] > r["line"]).astype(float)
    r["band"] = (r["po"] * 10).clip(0, 9.999).astype(int)
    rows = []
    for b, x in r.groupby("band"):
        g = x.groupby("event").agg(h=("hit", "sum"), p=("po", "sum"), c=("hit", "count"))
        N = g.c.sum()
        diff = (g.h.sum() - g.p.sum()) / N
        k = len(g)
        se = np.sqrt(k / max(k - 1, 1) * (((g.h - g.p) - diff * g.c) ** 2).sum()) / N
        rows.append(dict(band=f"{b*10}-{b*10+9}", rungs=int(N), stated=round(float(x.po.mean()), 4),
                         cleared=round(float(x.hit.mean()), 4), gap=round(float(diff), 4), se=round(float(se), 4),
                         passes=bool(N < 500 or abs(diff) <= 2 * se)))
    # Brier against DraftKings' and FanDuel's own two-sided de-vig, on rungs where they quote both sides
    br = {}
    for bk in ("dk", "fd"):
        x = r[r[bk + "o"].notna() & r[bk + "u"].notna()]
        io, iu = imp(x[bk + "o"]), imp(x[bk + "u"])
        pb = io / (io + iu)
        d = (x["po"] - x["hit"]) ** 2 - (pb - x["hit"]) ** 2
        g = d.groupby(x["event"]).agg(["sum", "count"])
        m = g["sum"].sum() / g["count"].sum()
        se = np.sqrt(len(g) / (len(g) - 1) * ((g["sum"] - m * g["count"]) ** 2).sum()) / g["count"].sum()
        br[bk] = dict(rungs=int(len(x)), true_minus_book=round(float(m), 5), se=round(float(se), 5))
    x = r[r["pin_po"].notna()]
    d = (x["pin_po"] - x["hit"]) ** 2 - (x["po"] - x["hit"]) ** 2
    g = d.groupby(x["event"]).agg(["sum", "count"])
    if len(g) > 1:
        m = g["sum"].sum() / g["count"].sum()
        se = np.sqrt(len(g) / (len(g) - 1) * ((g["sum"] - m * g["count"]) ** 2).sum()) / g["count"].sum()
        br["pinnacle_minus_9book"] = dict(rungs=int(len(x)), diff=round(float(m), 5), se=round(float(se), 5))
    return rows, br


def summarize(league):
    import glob
    r = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{OUT}/{league}_rungs_*.parquet"))], ignore_index=True)
    res = {"league": league, "rungs": int(len(r)), "graded_share": round(float(r.actual.notna().mean()), 3)}
    res["calibration"], res["brier"] = calib(r)
    p = plays(r)
    pos = p[p.edge > 0]
    res["all_plus_ev"] = cluster_roi(pos)
    sweet = pos[(pos.edge >= 0.03) & (pos.edge < 0.05) & (pos.price <= -100) & (pos.price >= -499)]
    res["sweet_spot"] = cluster_roi(sweet)
    res["sweet_spot_by_season"] = {str(s): cluster_roi(x) for s, x in sweet.groupby("season")}
    res["sweet_spot_by_book"] = {b: cluster_roi(x) for b, x in sweet.groupby("book")}
    res["sweet_spot_by_side"] = {b: cluster_roi(x) for b, x in sweet.groupby("side")}
    res["sweet_spot_by_stat"] = {b: cluster_roi(x) for b, x in sweet.groupby("stat") if len(x) >= 100}
    eb = pd.cut(pos.edge, [0, .01, .02, .03, .05, 1], labels=["0-1%", "1-2%", "2-3%", "3-5%", "5%+"], right=False)
    res["by_edge"] = {str(k): cluster_roi(x) for k, x in pos.groupby(eb, observed=True)}
    pb = pd.cut(pos.price, [-100000, -1000, -500, -100, 100, 300, 100000],
                labels=["-1000 or shorter", "-999 to -500", "-499 to -100", "+100 to +299", "+300 to +999", "+1000 or longer"])
    res["by_price"] = {str(k): cluster_roi(x) for k, x in pos.groupby(pb, observed=True)}
    # Pinnacle version: Pinnacle's de-vig as the true probability, edge 3-5%, -100 to -499
    q = p[p.pin_po.notna()].copy()
    q["ptrue"] = np.where(q.side == "o", q.pin_po, 1 - q.pin_po)
    q["pedge"] = q.ptrue - imp(q.price)
    res["pinnacle_plus_ev"] = cluster_roi(q[q.pedge > 0])
    res["pinnacle_sweet_spot"] = cluster_roi(q[(q.pedge >= .03) & (q.pedge < .05) & (q.price <= -100) & (q.price >= -499)])
    s = res["sweet_spot"]
    seasons = res["sweet_spot_by_season"]
    if s.get("n", 0) == 0:
        verdict = "no plays"
    elif s["roi"] > 0 and s["roi"] >= 2 * s["se"] and all(v["roi"] > 0 for v in seasons.values() if v["n"] >= 100):
        verdict = "supported"
    elif s["roi"] > 0:
        verdict = "not shown"
    else:
        verdict = "does not hold"
    res["sweet_spot_verdict"] = verdict
    json.dump(res, open(f"{OUT}/{league}_summary.json", "w"), indent=1)
    return res


if __name__ == "__main__":
    print(json.dumps(summarize(sys.argv[1]), indent=1))
