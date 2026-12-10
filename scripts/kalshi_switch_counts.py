"""Before-and-after for the Kalshi source switch (Dec 10, 2026): Kalshi rungs per sport and stat on the
same games, old page (Kalshi's own API) vs the branch build (The Odds API). Usage:
    python scripts/kalshi_switch_counts.py OLD.json NEW.json"""
import json
import sys
from collections import Counter

old, new = (json.load(open(p)) for p in sys.argv[1:3])
games = {p["game"] for p in new["props"]} & {p["game"] for p in old["props"]}


def count(d):
    c, s = Counter(), Counter()
    for p in d["props"]:
        if p["game"] in games and p["sport"] in ("NFL", "NBA"):
            k = (p["sport"], p["stat"])
            c[k] += sum(("kao" in r) + ("kau" in r) for r in p["rungs"])
            s[k] += sum(1 for r in p["rungs"])
    return c, s


co, so = count(old)
cn, sn = count(new)
lines = ["## Kalshi prices per stat, same games: old page (Kalshi API) vs this build (The Odds API)", "",
         f"Games in both: {len(games)}. Old Kalshi at {old.get('kalshiAt')}; new at {new.get('kalshiAt')} ({new.get('kalshiSource')}).", "",
         "| Sport | Stat | Rungs on the page | Kalshi sides before | Kalshi sides after |", "|---|---|---|---|---|"]
for k in sorted(set(co) | set(cn)):
    if co[k] or cn[k]:
        lines.append(f"| {k[0]} | {k[1]} | {sn[k]} | {co[k]} | {cn[k]} |")
lines.append(f"| all | | {sum(sn.values())} | {sum(co.values())} | {sum(cn.values())} |")
lines.append("")
lines.append(f"Odds API credits this run: {new.get('creditsUsed')}")
text = "\n".join(lines)
print(text)
