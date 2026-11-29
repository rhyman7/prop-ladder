"""Version 2 of claude/plan-prop-ladder-margin-fix-test-2026-11-29.md: each book's extra margin on one-sided
alternate rungs, measured from prices (no outcomes). Pass 1 collects pairs on the tuning seasons and fits
one ratio k_alt/k per book and sport; pass 2 rebuilds every rung's true probability with it.
Usage: python pl_margin2.py LEAGUE"""
import sys, json, math, statistics as st
from collections import defaultdict
import pandas as pd
import pl_backtest as BT
import build

TUNE = {"NFL": ["2023", "2024"], "NBA": ["2024", "2025"], "NCAAF": ["2023", "2024"], "NCAAB": ["2024", "2025"]}
ALL = {"NFL": ["2023", "2024", "2025"], "NBA": ["2024", "2025", "2026"], "NCAAF": ["2023", "2024", "2025"], "NCAAB": ["2024", "2025", "2026"]}
imp, power_k = build.imp, build.power_k


def book_quotes(o, u):
    ob, ub = o.get("byBookmaker") or {}, u.get("byBookmaker") or {}
    oq = {b: build.monotone(build.quotes(q), "o") for b, q in ob.items() if b in build.FREE_BOOKS}
    uq = {b: build.monotone(build.quotes(q), "u") for b, q in ub.items() if b in build.FREE_BOOKS}
    return oq, uq


def book_k(oq, uq):
    ks = {}
    for b in set(oq) | set(uq):
        two = [(ln, imp(oq[b][ln]), imp(uq[b][ln])) for ln in oq.get(b, {}) if ln in uq.get(b, {})]
        if two:
            ln, po, pu = min(two, key=lambda t: abs(t[1] / (t[1] + t[2]) - 0.5))
            if po + pu > 1:
                ks[b] = power_k(po, pu)
    return ks


def two_sided_fair(oq, uq):
    """{line: {book: fair p_over}} on lines a book posts both sides of, de-vigged on that line itself."""
    out = defaultdict(dict)
    for b in oq:
        for ln, odds in oq[b].items():
            if ln in uq.get(b, {}):
                po, pu = imp(odds), imp(uq[b][ln])
                if po + pu > 1:
                    out[ln][b] = po ** power_k(po, pu)
    return out


def props(league, season):
    path = f"{BT.HIST}/{league}_{season}.csv.gz"
    for ev in BT.events_from(path):
        for e, players, o, u in BT.props_of(league, ev):
            yield e, players, o, u


def fit(league):
    pairs = defaultdict(list)
    for s in TUNE[league]:
        for ev, players, o, u in props(league, s):
            if o.get("statID") in build.ONE_SIDED_STATS:
                continue
            oq, uq = book_quotes(o, u)
            ks = book_k(oq, uq)
            two = two_sided_fair(oq, uq)
            for b, lines in oq.items():
                if b not in ks:
                    continue
                for ln, odds in lines.items():
                    if ln in uq.get(b, {}):
                        continue
                    others = [p for c, p in two.get(ln, {}).items() if c != b]
                    if not others:
                        continue
                    pt, pi = st.median(others), imp(odds)
                    if 0.02 < pt < 0.98 and 0.02 < pi < 0.99:
                        pairs[b].append(math.log(pt) / math.log(pi) / ks[b])
    ratios = {b: round(st.median(v), 4) for b, v in pairs.items() if len(v) >= 200}
    return ratios, {b: len(v) for b, v in pairs.items()}


def rebuild(league, ratios):
    rows = []
    for s in ALL[league]:
        for ev, players, o, u in props(league, s):
            if o.get("statID") in build.ONE_SIDED_STATS:
                continue
            oq, uq = book_quotes(o, u)
            if not any(oq.get(b) or uq.get(b) for b in build.BOOKS):
                continue
            ks = book_k(oq, uq)
            if not ks:
                continue
            kd = st.median(ks.values())
            fair = defaultdict(dict)
            for b in set(oq) | set(uq):
                k = ks.get(b, kd)
                vals = defaultdict(list)
                for ln, odds in oq.get(b, {}).items():
                    kk = k if ln in uq.get(b, {}) else k * ratios.get(b, 1.0)
                    vals[ln].append(imp(odds) ** kk)
                for ln, odds in uq.get(b, {}).items():
                    vals[ln].append(1 - imp(odds) ** k)
                for ln, v in vals.items():
                    fair[ln][b] = st.mean(v)
            name = (players.get(o["playerID"]) or {}).get("name")
            for ln, pb in fair.items():
                rows.append((ev["id"], name, o["statID"], float(ln), min(max(st.median(pb.values()), 0.001), 0.999)))
        print(league, s, len(rows), flush=True)
    return pd.DataFrame(rows, columns=["event", "player", "stat", "line", "po2"])


if __name__ == "__main__":
    lg = sys.argv[1]
    ratios, counts = fit(lg)
    print("ratios", ratios, "pairs", counts, flush=True)
    d = rebuild(lg, ratios)
    d.drop_duplicates(["event", "player", "stat", "line"]).to_parquet(f"{BT.OUT}/{lg}_po2.parquet")
    json.dump({"ratios": ratios, "pairs": counts}, open(f"{BT.OUT}/{lg}_margin_ratios.json", "w"), indent=1)
