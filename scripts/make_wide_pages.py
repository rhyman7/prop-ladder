"""Regenerate docs/wide/, docs/pinnacle/ and docs/fixed/ {index,plays}.html from the 9-book
pages. Run after any change to docs/index.html or docs/plays.html."""
import os
ROOT = os.path.join(os.path.dirname(__file__), "..", "docs")
SUB = {
    "wide": ("Wide", "Ended Nov 29, 2026 with the SportsGameOdds trial: these prices are frozen at its last pull and are not updated. Trial version: 9 books plus sharper books and exchanges."),
    "pinnacle": ("Pinnacle", "Pinnacle version: Pinnacle's vig-free line sets the true probability, and the market's ladder is shifted to match it at every rung."),
    "fixed": ("Fixed", "Test version (from Nov 29, 2026): the 9-book true probability corrected for the extra margin books charge on alternate rungs. NFL and college football: step-corrected; NBA: built from the main line; college basketball: unchanged. Being compared with the main pages before it replaces them."),
}
for folder, (label, sub) in SUB.items():
    for f in ("index.html", "plays.html"):
        s = open(os.path.join(ROOT, f)).read()
        w = s.replace('href="style.css"', 'href="../style.css"').replace('src="common.js"', 'src="../common.js"')
        tag = f' <span class="tag dark" style="font-size:14px;vertical-align:middle">{label}</span>'
        if f == "index.html":
            w = w.replace("<title>Prop Ladder · Weekly Gridiron Board</title>", f"<title>Prop Ladder ({label}) · Weekly Gridiron Board</title>").replace("<h1>Prop Ladder</h1>", "<h1>Prop Ladder" + tag + "</h1>")
            w = w.replace('<p class="sub">True probability for every rung, from the whole market with the vig removed, against DraftKings, FanDuel and Kalshi.</p>', f'<p class="sub">{sub}</p>')
        else:
            w = w.replace("<title>All +EV plays · Prop Ladder · Weekly Gridiron Board</title>", f"<title>All +EV plays · Prop Ladder ({label}) · Weekly Gridiron Board</title>").replace("<h1>All +EV plays</h1>", "<h1>All +EV plays" + tag + "</h1>")
        if folder == "fixed":   # the footnote describes the 9-book method; say what this version does
            w = w.replace("True prob = median of the books posting that rung, each with its own vig removed. Untested so far: logging results will show how well it holds.",
                          "True prob = the 9-book number corrected for the extra margin on alternate rungs (NFL and college football: step-corrected; NBA: built from the main line; college basketball: unchanged). Test version: compare it on Results before it replaces the main pages.")
        os.makedirs(os.path.join(ROOT, folder), exist_ok=True)
        open(os.path.join(ROOT, folder, f), "w").write(w)
print("wide, pinnacle and fixed pages written")
