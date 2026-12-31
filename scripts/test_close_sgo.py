"""Checks for the closed SportsGameOdds archive (second review F50, Dec 30, 2026).
No network. Run: python scripts/test_close_sgo.py"""
import inspect
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import close_sgo_archive as close  # noqa: E402
import track  # noqa: E402

now = datetime(2026, 12, 31, tzinfo=timezone.utc)

# 1. only the named game's pending plays are settled, on the listed stats, with a note
base = {"start": "2026-11-30T01:30:00.000Z", "side": "o", "first_odds": -400, "status": "pending", "stat": "points", "line": 14.5}
log = {"a": {**base, "game": close.GAME, "pid": "YAXEL_LENDEBORG_1_NBA"}, "b": {**base, "game": close.GAME, "pid": "DARIUS_GARLAND_1_NBA"},
       "c": {**base, "game": "other", "pid": "DARIUS_GARLAND_1_NBA"}, "d": {**base, "game": close.GAME, "pid": "DARIUS_GARLAND_1_NBA", "status": "void"}}
assert len(close.settle_last(log, now)) == 2
assert (log["a"]["result"], log["a"]["actual"], log["a"]["profit"]) == ("win", 26.0, 2.5)
assert (log["b"]["result"], log["b"]["profit"]) == ("loss", -10.0)
assert log["a"]["corrections"][0]["from"] == "pending" and "corrections" not in log["d"]
assert log["c"]["status"] == "pending" and log["d"]["status"] == "void"
assert close.settle_last(log, now) == []

# 2. the archive on file holds no pending play, and a refresh no longer reads or writes it
for _, path, _ in close.LOGS + [("pin", "data/sgo/pin_plays_log.json", None)]:
    assert not [1 for r in track.load(path, {}).values() if r["status"] in ("pending", "await")], path
assert "sgo" not in inspect.getsource(track.main) and not hasattr(track, "ARCHIVE_VERSIONS")
print("ok")
