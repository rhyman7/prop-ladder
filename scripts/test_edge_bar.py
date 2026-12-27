"""Checks for the ladder pages' green rule. Since Dec 27, 2026 (Ryan) any edge above 0 is green: PL.BAR in docs/common.js is 0. (Review item I14's 2.5-point bar, Dec 21, 2026, is withdrawn.)
Needs node. No network. Run: python scripts/test_edge_bar.py"""
import json
import os
import subprocess

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")
common = open(os.path.join(DOCS, "common.js")).read()

# 1. The bar and the helper, evaluated in node
js = common + """
const out = { bar: PL.BAR, at: PL.clears(0), above: PL.clears(0.0001), small: PL.clears(0.01), neg: PL.clears(-0.05),
  // a -110 price on a 53% model chance: edge about 0.6 points, positive EV: green
  e: PL.price(-110, 0.53, 0.47, 0).edge, ev: PL.price(-110, 0.53, 0.47, 0).ev };
console.log(JSON.stringify(out));"""
r = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
assert r["bar"] == 0, r
assert r["at"] is False and r["above"] is True and r["small"] is True and r["neg"] is False, r
assert 0 < r["e"] < 0.025 and r["ev"] > 0, r

# 2. Every ladder page (9-book and its three generated copies) colours through the one helper, PL.clears
for sub in ("", "pinnacle", "fixed", "wide"):
    page = open(os.path.join(DOCS, sub, "index.html")).read()
    name = (sub or "9-book") + " index.html"
    assert "PL.clears(e) ? 'plus'" in page, name + ": table cells don't use the helper"
    assert "const good = PL.clears(q.edge)" in page, name + ": chart dots don't use the helper"
    # No rung is singled out (Ryan, Dec 21, 2026): the "Biggest model edge" card is gone in both looks
    assert "Biggest model edge" not in page and 'id="egBest"' not in page, name + ": a best-rung card is still on the page"
    assert "egSel = R.findIndex((r) => r.a)" in page, name + ": the curve view doesn't open on the anchor rung"
    assert "2.5 points" not in page, name + ": a legend still describes the withdrawn 2.5-point bar"
    assert "Model edge at that book (not proven)" in page, name + ": legend doesn't say what green means"
print("edge colour checks pass")
