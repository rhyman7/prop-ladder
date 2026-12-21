"""Checks for review item I14 (Dec 21, 2026): the ladder pages paint a price green, or name it as the
ladder's biggest model edge, only when its edge clears the fixed 2.5-point bar (PL.BAR in docs/common.js).
Needs node. No network. Run: python scripts/test_edge_bar.py"""
import json
import os
import re
import subprocess

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")
common = open(os.path.join(DOCS, "common.js")).read()

# 1. The bar and the helper, evaluated in node
js = common + """
const out = { bar: PL.BAR, at: PL.clears(0.025), above: PL.clears(0.0251), small: PL.clears(0.01), neg: PL.clears(-0.05),
  // a -110 price on a 53% model chance: edge about 0.6 points, positive EV, under the bar
  e: PL.price(-110, 0.53, 0.47, 0).edge, ev: PL.price(-110, 0.53, 0.47, 0).ev };
console.log(JSON.stringify(out));"""
r = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
assert r["bar"] == 0.025, r
assert r["at"] is False and r["above"] is True and r["small"] is False and r["neg"] is False, r
assert 0 < r["e"] < 0.025 and r["ev"] > 0, r

# 2. Every ladder page (9-book and its three generated copies) uses the bar, not a bare edge > 0
for sub in ("", "pinnacle", "fixed", "wide"):
    page = open(os.path.join(DOCS, sub, "index.html")).read()
    name = (sub or "9-book") + " index.html"
    assert "edge > 0 ? 'plus'" not in page, name + ": a table cell still goes green on any positive edge"
    assert "const good = PL.clears(q.edge)" in page, name + ": chart dots don't use the bar"
    assert len(re.findall(r"PL\.clears\(x\.edge\) && \(!best", page)) == 2, name + ": the headline rung doesn't use the bar"
    assert "PL.clears(b.edge) && (!bb" in page, name + ": the curve look's headline doesn't use the bar"
    assert "No rung clears the" in page and "inside the model chance" in page, name + ": none-clear wording missing"
    assert "more than 2.5 points" in page, name + ": legend doesn't say what green means"
print("edge bar checks pass")
