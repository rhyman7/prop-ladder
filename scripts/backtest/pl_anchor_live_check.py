"""Live check of the Fixed page's NBA anchor shift (version A), scored from the log. Experiment only: reads the
logs, writes data/backtest/NBA_anchor_live_check.json, changes no page, log or setting, uses no Odds API credits.

Rule, fixed Dec 2, 2026 before any live rung was read (Project docs
claude/plan-prop-ladder-nba-anchor-shift-test-2026-12-02.md, "The check in a month", and
claude/january-recheck-additions-dec9-rung-reread-and-prop-ladder-anchor.md, Row 2):
  On every NBA rung in data/compare_fixed_log/ first recorded from Dec 2, 2026 and graded by Jan 2, 2027, the
  shifted number against the shown Fixed number (version 3): Brier, shifted minus shown, paired, SE clustered by
  game. STAYS only if better by at least 1 SE; worse by 1 SE COMES OFF; in between it stays PROVISIONAL to the
  season's end. Sweet-spot plays under each number are reported with counts, not judged. No refit.

Shifted number: logit(new) = logit(shown Fixed number) - delta for the rung's stat (sport_delta where the stat has
none), delta frozen Dec 2 in data/backtest/NBA_anchor_test.json params.A. Probabilities clipped to [0.001, 0.999],
as in the Dec 2 backtest.

Choices made before the scoring was read:
- "Shown Fixed number" = the last pre-tip number in the log (`w`; `c` is the 9-book one). That is the closest to
  the backtest's 60-minutes-before-tip snapshot. The first-sighting number (`w1`) is reported beside it, not judged.
- "First recorded from Dec 2" = not in the log as it stood at the last refresh before midnight ET on Dec 2
  (commit CUT_COMMIT, 2026-12-02 04:37 UTC). The rows carry no first-seen time, so the old file is read from git.
- Graded = result 0 or 1. "v" (void: did not play, or no result) and pending rows are counted, not scored.
- Sweet spot (as scripts/report.py): DraftKings or FanDuel, first edge 3% to under 5%, first price -100 to -499,
  graded Fixed-log plays first seen from Dec 2. Under the shifted number the edge is recomputed from the play's
  logged first chance. A play whose shown edge was 0 or less was never logged, so shifted-only plays that need a
  move of 3+ points can't appear (only possible for blocks+steals and turnovers near 50%).

Usage (from the prop-ladder clone): python scripts/backtest/pl_anchor_live_check.py
"""
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)
import track  # noqa: E402

CUT_COMMIT = "3bb4b96952e507f505b1b4ace0bde96281ca9892"   # last Refresh before 2026-12-02 05:00 UTC
CUT_UTC = "2026-12-02T05:00:00+00:00"                      # midnight ET, Dec 2
EPS = 0.001
OUT = os.path.join(ROOT, "data", "backtest", "NBA_anchor_live_check.json")


def lg(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def sig(z):
    return 1 / (1 + np.exp(-z))


def paired(a, b, y, g):
    """Brier(a) - Brier(b), negative = a better; SE clustered by game (as pl_fix_test.paired)."""
    d = pd.Series((a - y) ** 2 - (b - y) ** 2)
    s = d.groupby(np.asarray(g)).agg(["sum", "count"])
    m = s["sum"].sum() / s["count"].sum()
    k = len(s)
    se = np.sqrt(k / (k - 1) * ((s["sum"] - m * s["count"]) ** 2).sum()) / s["count"].sum() if k > 1 else float("nan")
    return round(float(m), 6), round(float(se), 6)


def logloss(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def murphy(p, y):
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


def bands(p, y, g):
    out = []
    b = np.minimum((p * 10).astype(int), 9)
    for k in range(10):
        m = b == k
        if not m.any():
            continue
        d = pd.Series(y[m] - p[m]).groupby(np.asarray(g)[m]).agg(["sum", "count"])
        n = int(m.sum())
        mu = d["sum"].sum() / n
        G = len(d)
        se = np.sqrt(G / (G - 1) * ((d["sum"] - mu * d["count"]) ** 2).sum()) / n if G > 1 else float("nan")
        out.append({"band": f"{k * 10}-{k * 10 + 9}", "n": n, "said": round(float(p[m].mean()), 4),
                    "cleared": round(float(y[m].mean()), 4), "gap_se": round(float(mu / se), 2) if se and se > 0 else None})
    return out


def roi(rows):
    if not rows:
        return {"n": 0}
    pr = pd.Series([r["profit"] / 10 for r in rows])
    g = np.array([r["game"] for r in rows])
    s = pr.groupby(g).agg(["sum", "count"])
    n = len(rows)
    mu = s["sum"].sum() / n
    G = len(s)
    se = np.sqrt(G / (G - 1) * ((s["sum"] - mu * s["count"]) ** 2).sum()) / n if G > 1 else float("nan")
    w = sum(r["result"] == "win" for r in rows)
    return {"n": n, "games": G, "wins": w, "losses": n - w - sum(r["result"] == "push" for r in rows),
            "units_10": round(float(pr.sum()) , 2), "roi": round(float(mu), 4), "se": round(float(se), 4)}


def version_check():
    log = subprocess.run(["git", "log", "--since=2026-12-02", "--format=%h %cI %s", "--", "scripts/fixed.py",
                          "data/fix_params.json"], capture_output=True, text=True, cwd=ROOT).stdout.strip().splitlines()
    math_changed = []
    for line in log:
        h = line.split()[0]
        diff = subprocess.run(["git", "show", h, "--format=", "-U0", "--", "scripts/fixed.py", "data/fix_params.json"],
                              capture_output=True, text=True, cwd=ROOT).stdout
        changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
        # lines that are only the version stamp, its comment, or its write into data.json
        other = [ln for ln in changed if not (ln[1:].strip().startswith("#") or "FIXED_VERSION" in ln or ln[1:].strip() == "")]
        if other:
            math_changed.append({"commit": line, "lines": other})
    return {"commits": log, "commits_changing_anything_but_the_version_stamp": math_changed}


def main():
    A = json.load(open(os.path.join(ROOT, "data", "backtest", "NBA_anchor_test.json")))["params"]["A"]
    dstat, dsport = A["delta_by_stat"], A["sport_delta"]

    log = track.load("data/compare_fixed_log.json", {})
    old = json.loads(subprocess.run(["git", "show", f"{CUT_COMMIT}:data/compare_fixed_log.json"],
                                    capture_output=True, text=True, cwd=ROOT, check=True).stdout)
    nba = {k: c for k, c in log.items() if c.get("sp") == "NBA"}
    acct = {"nba_rungs_in_log": len(nba), "recorded_before_dec2_dropped": sum(k in old for k in nba)}
    win = {k: c for k, c in nba.items() if k not in old}
    acct["recorded_from_dec2"] = len(win)
    acct["not_counted_dup_or_bowl_dropped"] = sum(not track.counted(c) for c in win.values())
    win = {k: c for k, c in win.items() if track.counted(c)}
    acct["void_dnp_or_no_result"] = sum(c.get("r") == "v" for c in win.values())
    acct["ungraded_pending_or_await"] = sum(c.get("r") in (None, "await") for c in win.values())
    acct["graded_scored"] = sum(c.get("r") in (0, 1) for c in win.values())
    acct["old_rungs_still_in_dec2_file_but_not_now"] = sum(k not in log for k in old if old[k].get("sp") == "NBA")

    rows = [(k, c) for k, c in sorted(win.items()) if c.get("r") in (0, 1)]
    df = pd.DataFrame({"key": [k for k, _ in rows], "event": [k.split("|")[0] for k, _ in rows],
                       "stat": [k.split("|")[2] for k, _ in rows], "start": [c["s"] for _, c in rows],
                       "y": [float(c["r"]) for _, c in rows], "shown": [c["w"] for _, c in rows],
                       "shown1": [c["w1"] for _, c in rows], "nine": [c["c"] for _, c in rows]})
    df["delta"] = df.stat.map(dstat).fillna(dsport)
    df["shown"] = np.clip(df.shown.astype(float), EPS, 1 - EPS)
    df["shown1"] = np.clip(df.shown1.astype(float), EPS, 1 - EPS)
    df["nine"] = np.clip(df.nine.astype(float), EPS, 1 - EPS)
    df["shift"] = np.clip(sig(lg(df.shown.to_numpy()) - df.delta.to_numpy()), EPS, 1 - EPS)
    df["shift1"] = np.clip(sig(lg(df.shown1.to_numpy()) - df.delta.to_numpy()), EPS, 1 - EPS)
    y, g = df.y.to_numpy(), df.event.to_numpy()
    acct.update(games=int(df.event.nunique()), props=int(df.key.str.rsplit("|", n=1).str[0].nunique()),
                first_game=min(df.start), last_game=max(df.start))

    main_m, main_se = paired(df["shift"].to_numpy(), df.shown.to_numpy(), y, g)
    verdict = ("STAYS (better by at least 1 SE); provisional to the season's end" if main_m <= -main_se else
               "COMES OFF (worse by at least 1 SE)" if main_m >= main_se else
               "IN BETWEEN: stays provisional to the season's end")
    res = {"written": "2027-01-02", "rule": "Brier shifted minus shown, paired, SE clustered by game; stays if <= -1 SE, "
           "off if >= +1 SE, else provisional to season end", "version_check": version_check(),
           "params_A": A, "accounting": acct,
           "main": {"brier_shifted_minus_shown": main_m, "se": main_se, "in_se": round(main_m / main_se, 2),
                    "brier_shown": round(float(np.mean((df.shown - y) ** 2)), 6),
                    "brier_shifted": round(float(np.mean((df["shift"] - y) ** 2)), 6),
                    "brier_nine_book": round(float(np.mean((df.nine - y) ** 2)), 6)},
           "verdict": verdict}
    rep = {"logloss_shifted_minus_shown": round(logloss(df["shift"].to_numpy(), y) - logloss(df.shown.to_numpy(), y), 6),
           "first_sighting_numbers_brier_shifted_minus_shown": paired(df.shift1.to_numpy(), df.shown1.to_numpy(), y, g),
           "shown_minus_nine_book_brier": paired(df.shown.to_numpy(), df.nine.to_numpy(), y, g),
           "shifted_minus_nine_book_brier": paired(df["shift"].to_numpy(), df.nine.to_numpy(), y, g),
           "mean_said": {"nine_book": round(float(df.nine.mean()), 4), "shown": round(float(df.shown.mean()), 4),
                         "shifted": round(float(df["shift"].mean()), 4), "cleared": round(float(y.mean()), 4)},
           "by_stat": {}, "bands": {"shown": bands(df.shown.to_numpy(), y, g), "shifted": bands(df["shift"].to_numpy(), y, g),
                                    "nine_book": bands(df.nine.to_numpy(), y, g)},
           "murphy": {v: murphy(df[c].to_numpy(), y) for v, c in (("nine_book", "nine"), ("shown", "shown"), ("shifted", "shift"))}}
    for s, q in df.groupby("stat"):
        rep["by_stat"][s] = {"rungs": int(len(q)), "games": int(q.event.nunique()), "delta": float(q.delta.iloc[0]),
                             "said_shown": round(float(q.shown.mean()), 4), "said_shifted": round(float(q["shift"].mean()), 4),
                             "cleared": round(float(q.y.mean()), 4),
                             "brier": paired(q["shift"].to_numpy(), q.shown.to_numpy(), q.y.to_numpy(), q.event.to_numpy())}

    # sweet spot under each number, not judged
    fx = track.load("data/fixed_plays_log.json", {})
    plays = [r for r in fx.values() if r["sport"] == "NBA" and track.counted(r) and r["book"] in ("dk", "fd")
             and track.parse(r["first_seen"]) >= track.parse(CUT_UTC)]
    fv = sorted({str(r.get("fv")) for r in plays})
    graded = [r for r in plays if r["status"] == "graded"]

    def shifted_edge(r):
        d = dstat.get(r["stat"], dsport)
        p = float(r["first_true"])
        po = p if r["side"] == "o" else 1 - p
        pn = float(np.clip(sig(lg(np.array([po]))[0] - d), EPS, 1 - EPS))
        return (pn if r["side"] == "o" else 1 - pn) - track.imp(r["first_odds"])

    def fits(e, a):
        return 0.03 <= e < 0.05 and -500 < a <= -100

    sw_shown = [r for r in graded if fits(r["first_edge"], r["first_odds"])]
    sw_shift = [r for r in graded if fits(shifted_edge(r), r["first_odds"])]
    rep["sweet_spot_not_judged"] = {
        "plays_dk_fd_from_dec2": len(plays), "graded": len(graded), "void": sum(r["status"] == "void" for r in plays),
        "pending": sum(r["status"] == "pending" for r in plays), "fixed_versions_on_plays": fv,
        "shown": roi(sw_shown), "shifted": roi(sw_shift),
        "shown_by_side": {s: roi([r for r in sw_shown if r["side"] == s]) for s in ("o", "u")},
        "shifted_by_side": {s: roi([r for r in sw_shift if r["side"] == s]) for s in ("o", "u")},
        "in_both": len({r["key"] for r in sw_shown} & {r["key"] for r in sw_shift})}
    res["reported"] = rep
    json.dump(res, open(OUT, "w"), indent=1, sort_keys=True, default=str)
    print(json.dumps(res, indent=1, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
