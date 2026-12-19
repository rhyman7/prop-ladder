"""Regenerate docs/wide/, docs/pinnacle/ and docs/fixed/ {index,plays}.html from the 9-book
pages. Run after any change to docs/index.html or docs/plays.html."""
import os
ROOT = os.path.join(os.path.dirname(__file__), "..", "docs")
SUB = {
    "wide": ("Wide", "Ended Nov 29, 2026 with the SportsGameOdds trial: these prices are frozen at its last pull and are not updated. Trial version: 9 books plus sharper books and exchanges."),
    "pinnacle": ("Pinnacle", "Pinnacle version: Pinnacle's vig-free line sets the model chance, and the market's ladder is shifted to match it at every rung."),
    "fixed": ("Fixed", "Test version (from Nov 29, 2026): the 9-book model chance corrected for the extra margin books charge on alternate rungs. NFL and college football: step-corrected; NBA: built from the main line; college basketball: unchanged. Being compared with the main pages before it replaces them."),
}
# Tested box (fix A1, Dec 3, 2026): the main pages' live line is replaced with each version's own.
# Figures from each play log, standard errors clustered by game, player and stat. Update them
# together with the box in docs/index.html and docs/plays.html.
LIVE_9 = "<p>Live, Nov 29 – Dec 19, 2026: <b>−7.2% ± 1.7%</b> per bet on 92,044 graded plays (DraftKings −8.8%, FanDuel −9.9%, Kalshi −2.6%). The model chance said 50.7%, the plays won 48.3%, and the books' own prices said 50.0%: it runs about 2.4 points high, in all 10 bands.</p>"
# The box's footer date is the 9-book line's (review item B8, Dec 19, 2026). The other versions keep
# their Dec 3 lines (the Fixed log's later plays fall in the Feb 16, 2027 forward read's window, so
# they aren't summarised here), so their footer says so.
FOOT_9 = "Figures as of Dec 19, 2026."
FOOT = {"wide": "This version's figures are from its trial.", "pinnacle": "This version's figures are as of Dec 3, 2026.",
        "fixed": "This version's figures are as of Dec 3, 2026."}
LIVE = {
    "wide": "<p>Live while it ran, Nov 25 – Dec 1, 2026: <b>−11.8% ± 2.2%</b> per bet on 26,654 graded plays. The model chance said 48.9% and the plays won 45.2%. (The 9-book number lost −9.9% ± 2.4% over the same days.)</p>",
    "pinnacle": "<p>Live, Nov 29 – Dec 3, 2026 (this version): <b>−4.7% ± 2.7%</b> per bet on 15,249 graded plays (DraftKings −9.6%, FanDuel −3.8%, Kalshi −0.1%). The model chance said 55.5%, the plays won 53.6%, and the books' own prices said 54.6%: high in 9 of 10 bands.</p>",
    "fixed": "<p>Live, Nov 29 – Dec 3, 2026 (this version): <b>−5.0% ± 2.4%</b> per bet on 12,776 graded plays (DraftKings −11.1%, FanDuel −5.0%, Kalshi −2.5%). The model chance said 50.4%, the plays won 47.7%, and the books' own prices said 49.5%: still high, in 10 of 10 bands.</p>",
}
for folder, (label, sub) in SUB.items():
    for f in ("index.html", "plays.html"):
        s = open(os.path.join(ROOT, f)).read()
        w = s.replace('href="style.css"', 'href="../style.css"').replace('src="common.js"', 'src="../common.js"')
        tag = f' <span class="tag dark" style="font-size:14px;vertical-align:middle">{label}</span>'
        if f == "index.html":
            w = w.replace("<title>Prop Ladder · +EDGE</title>", f"<title>Prop Ladder ({label}) · +EDGE</title>").replace("<h1>Prop Ladder</h1>", "<h1>Prop Ladder" + tag + "</h1>")
            w = w.replace('<p class="sub">Model chance for every rung, from the whole market with the vig removed, against DraftKings, FanDuel and Kalshi.</p>', f'<p class="sub">{sub}</p>')
        else:
            w = w.replace("<title>Model-edge plays · Prop Ladder · +EDGE</title>", f"<title>Model-edge plays · Prop Ladder ({label}) · +EDGE</title>").replace("<h1>Model-edge plays</h1>", "<h1>Model-edge plays" + tag + "</h1>")
        if folder == "fixed":   # the footnote describes the 9-book method; say what this version does
            w = w.replace("Model chance = median of the books posting that rung, each with its own vig removed. Tested: it runs high and its edges have lost (box above).",
                          "Model chance = the 9-book number corrected for the extra margin on alternate rungs (NFL and college football: step-corrected; NBA: built from the main line; college basketball: unchanged). Test version: compare it on Results before it replaces the main pages.")
        if folder in LIVE:   # the Tested box's live line: this version's own play log
            assert LIVE_9 in w, "Tested box live line not found in " + f
            w = w.replace(LIVE_9, LIVE[folder])
            assert FOOT_9 in w, "Tested box footer not found in " + f
            w = w.replace(FOOT_9, FOOT[folder])
        os.makedirs(os.path.join(ROOT, folder), exist_ok=True)
        open(os.path.join(ROOT, folder, f), "w").write(w)
print("wide, pinnacle and fixed pages written")
