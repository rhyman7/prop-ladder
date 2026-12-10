"""Screenshots for the Kalshi source switch (Dec 10, 2026; branch test only): the same props on the live page
(Kalshi's own API) and on the branch build (The Odds API). Picks an NFL receiving-yards prop and an NBA points
prop that have Kalshi in both, plus an NFL anytime-TD prop and an NBA PRA prop (Kalshi missing after).
    python scripts/kalshi_switch_shots.py OLD.json NEW.json OUTDIR"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

old, new = (json.load(open(p)) for p in sys.argv[1:3])
out = sys.argv[3]
os.makedirs(out, exist_ok=True)


def has_k(p):
    return sum(("kao" in r) + ("kau" in r) for r in p["rungs"])


newk = {(p["game"], p["pid"], p["stat"]): p for p in new["props"]}
picks = []
for sport, stat, need_after in (("NFL", "receiving_yards", True), ("NBA", "points", True),
                                ("NFL", "touchdowns", False), ("NBA", "points+rebounds+assists", False)):
    c = [p for p in old["props"] if p["sport"] == sport and p["stat"] == stat and has_k(p) >= 6
         and (p["game"], p["pid"], p["stat"]) in newk and (has_k(newk[(p["game"], p["pid"], p["stat"])]) > 0) == need_after]
    c.sort(key=lambda p: -has_k(p))
    if c:
        picks.append(c[0])
print("picked:", [(p["sport"], p["player"], p["stat"]) for p in picks])

site = tempfile.mkdtemp()
for tag, data in (("before", old), ("after", new)):
    d = os.path.join(site, tag)
    shutil.copytree("docs", d, dirs_exist_ok=True)
    json.dump(data, open(os.path.join(d, "data.json"), "w"))
srv = subprocess.Popen([sys.executable, "-m", "http.server", "8765", "-d", site], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 1700})
        for i, p in enumerate(picks, 1):
            h = urlencode({"sport": p["sport"], "team": p.get("teamName") or "", "pid": p["pid"], "stat": p["stat"], "side": "o", "boost": 0})
            for tag in ("before", "after"):
                pg.goto(f"http://localhost:8765/{tag}/index.html#{h}")
                pg.wait_for_timeout(1500)
                try:
                    pg.click("#egTbl", timeout=2000)
                    pg.wait_for_timeout(500)
                except Exception:
                    pass
                pg.screenshot(path=os.path.join(out, f"{i}-{p['sport']}-{p['stat'].replace('+', '_')}-{tag}.png"), full_page=True)
        b.close()
finally:
    srv.terminate()
