"""The play logs' storage (track.load / track.save; second review F2, Dec 23, 2026).

    python scripts/test_log_storage.py
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import track  # noqa: E402

LOG, CMP = "data/plays_log.json", "data/compare_pin_log.json"


def row(start, **kw):
    return {"key": "k", "status": "pending", "start": start, "first_odds": 100, "last_seen": "2026-12-24T01:00:00+00:00",
            "last_odds": None, "last_true": 0.512345678901, "last_books": 5, **kw}


def sample():
    return {"a": row("2026-12-26T01:15:00+00:00", pin_at="t", pin_rp=None), "b": row("2026-12-26T06:30:00+00:00"),
            "\u00e9": row("2026-12-26T01:15:00+00:00", result="win", pin_l=2.5)}


def stops(fn):
    try:
        fn()
    except SystemExit as e:
        return str(e)
    raise AssertionError("should have stopped")


def main():
    track.ROOT = tmp = tempfile.mkdtemp()
    folder = os.path.join(tmp, "data", "plays_log")
    try:
        # the old weekly files are read, then replaced by the first save
        os.makedirs(folder)
        old = sample()
        with open(os.path.join(folder, "2026-W52.json"), "w") as f:
            json.dump(old, f)
        assert track.load(LOG, {}) == old
        track.save(LOG, track.load(LOG, {}))
        assert sorted(os.listdir(folder)) == ["2026-12-25.json", "2026-12-25.last.json", "2026-12-26.json", "2026-12-26.last.json"]
        back = track.load(LOG, {})                      # Eastern dates: 01:15 UTC on the 26th is Christmas night
        assert back == old and back["a"]["pin_rp"] is None and "pin_rp" not in back["b"]
        # only the .last file moves when only the last price moves
        first = os.path.join(folder, "2026-12-25.json")
        before = open(first).read()
        back["a"].update(last_odds=-110, last_seen="2026-12-24T02:00:00+00:00")
        track.save(LOG, back)
        assert open(first).read() == before and track.load(LOG, {})["a"]["last_odds"] == -110
        # a new row, a grade
        back["c"] = row("2026-12-27T18:00:00+00:00")
        back["b"].update(status="graded", profit=9.09)
        track.save(LOG, back)
        assert track.load(LOG, {}) == back
        # a head-to-head log
        comp = {"g|p|s|1.5": {"s": "2026-12-26T01:15:00+00:00", "sp": "NFL", "c1": .5, "w1": .4, "c": .51, "w": .41, "ns": None, "r": None}}
        track.save(CMP, comp)
        assert track.load(CMP, {}) == comp
        # parts that don't belong together, or a missing part, stop the run
        last = os.path.join(folder, "2026-12-25.last.json")
        good = open(last).read()
        shutil.copy(os.path.join(folder, "2026-12-26.last.json"), last)
        assert "does not belong" in stops(lambda: track.load(LOG, {}))
        os.remove(last)
        assert "missing" in stops(lambda: track.load(LOG, {}))
        with open(last, "w") as f:
            f.write(good)
        # a save that would not read back the same stops, and deletes nothing
        with open(os.path.join(folder, "2026-W52.json"), "w") as f:
            json.dump(old, f)
        real, track._last_part = track._last_part, lambda r, fields: [None]
        try:
            assert "don't match" in stops(lambda: track.save(LOG, back))
        finally:
            track._last_part = real
        assert os.path.exists(os.path.join(folder, "2026-W52.json"))
        # the frozen SportsGameOdds summaries keep their file when only the time would change
        track.save("docs/sgo/results.json", {"updatedAt": "1", "n": 1})
        track.save("docs/sgo/results.json", {"updatedAt": "2", "n": 1})
        assert track.load("docs/sgo/results.json", {})["updatedAt"] == "1"
        track.save("docs/sgo/results.json", {"updatedAt": "3", "n": 2})
        assert track.load("docs/sgo/results.json", {}) == {"updatedAt": "3", "n": 2}
        track.save("docs/results.json", {"updatedAt": "1"})
        track.save("docs/results.json", {"updatedAt": "2"})
        assert track.load("docs/results.json", {})["updatedAt"] == "2"
    finally:
        shutil.rmtree(tmp)
    print("log storage checks passed")


if __name__ == "__main__":
    main()
