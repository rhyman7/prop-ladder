"""One-time close of the SportsGameOdds archive (second review F50; Ryan's option A, Dec 30, 2026).

Seven FanDuel plays from LA Clippers at Golden State (Nov 29, 2026) were still pending in the 9-book
and Wide logs: that feed says "Los Angeles Clippers", ESPN says "LA Clippers", so the game was never
matched. It was played, and the current log graded it from ESPN (game 077041bb...). Each play is
settled on that log's stat, with the usual settle() and a `corrections` note, and the two summaries
are rebuilt. The archive's 578 unsettled head-to-head rungs (12 games whose game or player name is
missing from the old index) stay as they are.

Run once, by hand, for the pull request; a second run changes nothing. No network.
  python scripts/close_sgo_archive.py
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import track  # noqa: E402

GAME = "RnsO6Wr8fScPJOo8yWNa"
ACTUAL = {("YAXEL_LENDEBORG_1_NBA", "points"): 26.0, ("YAXEL_LENDEBORG_1_NBA", "points+assists"): 32.0,
          ("YAXEL_LENDEBORG_1_NBA", "points+rebounds+assists"): 40.0, ("DARIUS_GARLAND_1_NBA", "points"): 10.0,
          ("BRANDIN_PODZIEMSKI_1_NBA", "points"): 24.0, ("DEANTHONY_MELTON_1_NBA", "points"): 3.0,
          ("DEANTHONY_MELTON_1_NBA", "threePointersMade"): 1.0}
LOGS = [("sgo 9-book", "data/sgo/plays_log.json", "docs/sgo/results.json"),
        ("sgo wide", "data/sgo/wide_plays_log.json", "docs/sgo/wide/results.json")]
MARK = "data/regrade_sgo_close.json"
WHY = "never matched to ESPN (Los Angeles Clippers / LA Clippers); settled from the current log's ESPN stats"


def settle_last(log, now):
    """Settle the pending plays of GAME. Returns the plays settled."""
    done = []
    for row in log.values():
        if row["game"] != GAME or row["status"] != "pending":
            continue
        track.settle(row, ACTUAL[(row["pid"], row["stat"])], now)
        row.setdefault("corrections", []).append({"at": now.isoformat(timespec="seconds"), "from": "pending", "fromActual": None,
                                                  "fromProfit": None, "to": row["result"], "toActual": row["actual"], "why": WHY})
        done.append(row)
    return done


def main():
    if track.load(MARK, None):
        print("already done")
        return
    now = datetime.now(timezone.utc)
    mark = {"ranAt": now.isoformat(timespec="seconds"), "decision": "second review F50, option A (Ryan, Dec 30, 2026)", "game": GAME, "logs": {}}
    for name, log_p, out_p in LOGS:
        log = track.load(log_p, {})
        done = settle_last(log, now)
        track.save(log_p, log)
        track.save(out_p, track.build_results(log, now))
        track.save(out_p.replace("results.json", "results_plays.json"), track.build_plays(log, now))
        mark["logs"][name] = {"settled": len(done), "wins": sum(r["result"] == "win" for r in done),
                              "losses": sum(r["result"] == "loss" for r in done), "profit": round(sum(r["profit"] for r in done), 2)}
        print(name, mark["logs"][name])
    track.save(MARK, mark)


if __name__ == "__main__":
    main()
