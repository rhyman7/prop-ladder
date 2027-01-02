"""Sweet-spot report, as Markdown on stdout. Read-only: reads the play logs and
changes nothing. Run by Ryan's hourly Claude scheduled task "Prop Ladder
sweet-spot report", which sends the output to his phone and email.

Two sections (Ryan, Nov 30, 2026: "do Option 1 and Option 2"):
1. Sweet spot on the FIXED number (data/fixed_plays_log.json, the Fixed (test)
   pages): edge 3-5%, price -100 to -499 when first flagged, any sport, book,
   side and number of books. The 9-book number is shown beside it when the
   9-book log has the same play. (Nov 27 to Nov 30 the report used the 9-book
   log; its record is still printed on one line.)
2. DraftKings Unders, the live test (Project doc claude/plan-prop-ladder-next-
   three-2026-11-29.md part A): data/plays_log.json, book dk, side Under, first
   edge > 0, 2+ books. Unproven: listed so Ryan can watch it, not a bet list.
College bowls are in neither list nor record (L28, Jan 2, 2027; Ryan's Dec 20, 2026 rule); Playoff games stay.
Change either selection here and in the task's wording.

    python scripts/report.py [--new-min 60]
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

EDGE_LO, EDGE_HI = 0.03, 0.05          # first_edge, lo <= e < hi (the "3-5%" button)
PRICE_LO, PRICE_HI = -500, -100        # first_odds, lo < a <= hi (-300 to -499 and -100 to -299)
ET = ZoneInfo("America/New_York")
BOOK = {"dk": "DraftKings", "fd": "FanDuel", "ka": "Kalshi"}


def fits(r):
    return EDGE_LO <= r["first_edge"] < EDGE_HI and PRICE_LO < r["first_odds"] <= PRICE_HI


def dk_under(r):
    return r["book"] == "dk" and r["side"] == "u" and r["first_edge"] > 0 and (r.get("first_books") or 0) >= 2


def no_bowls(log):
    """Every row that counts: not a college bowl, not the second copy of a play logged twice (track.counted)."""
    return {k: r for k, r in log.items() if track.counted(r)}


def odds(a):
    return "—" if a is None else ("+" if a > 0 else "−") + str(abs(a))


def pct(x, signed=False):
    s = f"{abs(x) * 100:.1f}%"
    return (("+" if x > 0 else "−" if x < 0 else "") + s) if signed else s


def when(ts, fmt="%a %-I:%M %p"):
    return track.parse(ts).astimezone(ET).strftime(fmt)


def record(rows, label):
    done = track.summarize([r for r in rows if r["status"] == "graded"])
    if not done:
        return f"{label}: nothing graded yet."
    se = f" ± {done['roiSE'] * 100:.1f}%" if done["roiSE"] is not None else ""
    return (f"{label}: {done['w']}-{done['l']}{'-' + str(done['p']) if done['p'] else ''}, "
            f"{'+' if done['profit'] >= 0 else '−'}${abs(done['profit']):.2f} at $10 a play, ROI {pct(done['roi'], True)}{se} ({done['n']} graded)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-min", type=int, default=60, help="a play first flagged within this many minutes is NEW")
    a = ap.parse_args()
    now = datetime.now(timezone.utc)
    cut = now - timedelta(minutes=a.new_min)
    nine = no_bowls(track.load("data/plays_log.json", {}))
    fixed = no_bowls(track.load("data/fixed_plays_log.json", {}))
    data = track.load("docs/data.json", {})

    def upcoming(rows):
        return sorted((r for r in rows if r["status"] == "pending" and track.parse(r["start"]) > now),
                      key=lambda r: (r["start"], r["sport"], r["player"], r["statLabel"], r["line"], r["book"]))

    sweet = [r for r in fixed.values() if fits(r)]
    unders = [r for r in nine.values() if dk_under(r)]
    s_up, u_up = upcoming(sweet), upcoming(unders)
    s_new = [r for r in s_up if track.parse(r["first_seen"]) > cut]
    u_new = [r for r in u_up if track.parse(r["first_seen"]) > cut]

    pulled = data.get("pulledAt")
    out = [f"**Prop Ladder report: sweet spot (Fixed number) {len(s_up)} upcoming, {len(s_new)} new · "
           f"DK Unders {len(u_up)} upcoming, {len(u_new)} new**", ""]
    out.append(f"Board rebuilt {when(pulled, '%b %-d, %-I:%M %p') + ' ET' if pulled else 'unknown'}.")
    out.append("")

    def table(plays, title, other=None):
        out.append(f"#### {title} ({len(plays)})")
        if not plays:
            out.extend(["None.", ""])
            return
        head = "| Kickoff (ET) | Sport | Player | Bet | Book | First price | True prob | Edge | Books | Price now | Edge now |"
        sep = "|---|---|---|---|---|---|---|---|---|---|---|"
        if other is not None:
            head += " 9-book prob | 9-book edge |"
            sep += "---|---|"
        out.extend([head, sep])
        for r in plays:
            bet = f"{'Over' if r['side'] == 'o' else 'Under'} {r['line']} {r['statLabel'].lower()}"
            edge_now = r["last_true"] - track.imp(r["last_odds"]) if r.get("last_odds") is not None else None
            row = (f"| {when(r['start'])} | {r['sport']} | {r['player']} ({r.get('team') or ''}) | {bet} | {BOOK[r['book']]} | "
                   f"{odds(r['first_odds'])} | {pct(r['first_true'])} | {pct(r['first_edge'], True)} | {r['first_books']} | "
                   f"{odds(r.get('last_odds'))} | {pct(edge_now, True) if edge_now is not None else '—'} |")
            if other is not None:
                o = other.get(r["key"])
                row += (f" {pct(o['first_true'])} | {pct(o['first_edge'], True)} |" if o else " — | not +EV |")
            out.append(row)
        out.append("")

    out.append("### 1. Sweet spot on the Fixed number")
    out.append("Fixed (test) pages' true probability (NBA built from the main line; NFL and college football step-corrected; "
               "college basketball same as 9-book) · edge 3–5% and price −100 to −499 when first flagged · all sports, books and sides. "
               "Less inflated than the 9-book number in backtests, not proven to win.")
    out.append(record(sweet, "Fixed sweet spot so far"))
    out.append(record([r for r in nine.values() if fits(r)], "9-book sweet spot so far (the old report, for comparison)"))
    out.append("")
    table(s_new, f"New in the last {a.new_min} minutes", nine)
    table(s_up, "Every upcoming play that fits", nine)

    out.append("### 2. DraftKings Unders (live test, unproven)")
    out.append("9-book number · DraftKings · Under · any edge above 0 · 2+ books. Backtest +3.8% ± 2.6% on the latest seasons, "
               "found after the search, so this is the forward test (signal: above 0 by 2 SE on 100+ plays).")
    out.append(record([r for r in unders if track.parse(r["first_seen"]) >= track.parse("2026-11-29T00:00:00Z")],
                      "DK Unders since Nov 29"))
    out.append("")
    table(u_new, f"New in the last {a.new_min} minutes")
    table(u_up, "Every upcoming play that fits")

    out.append("Price now and Edge now are from the latest refresh before this report; a negative Edge now means the price or the market has moved "
               "and the play no longer clears. No boost applied. Kalshi: a player who never plays settles at Kalshi's pregame fair price "
               "(counted here as void); one who plays and records nothing settles on the stat.")
    print("\n".join(out))


if __name__ == "__main__":
    main()
