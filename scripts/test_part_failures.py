"""Part of a refresh fails (second review F18, Dec 23, 2026). No network. Run: python scripts/test_part_failures.py"""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_keep_last_prices as K  # noqa: E402
import track  # noqa: E402

NEW, OLD = "2026-12-22T14:00:00+00:00", "2026-12-22T13:00:00+00:00"
PROP = {"game": "g", "pid": "p", "stat": "points", "sport": "NBA", "start": "2026-12-23T18:00:00Z", "asOf": NEW,
        "player": "P", "statLabel": "Points",
        "rungs": [{"l": 20.5, "po": 0.6, "pu": 0.4, "n": 5, "a": True, "dko": 150, "kao": 140, "sf": 1}]}


def books(log):
    return sorted(k.split("|")[-1] for k in log)


def old_kalshi_is_not_logged():
    data = {"pulledAt": NEW, "props": [PROP]}
    for at, want in ((NEW, ["dk", "ka"]), (OLD, ["dk"]), (None, ["dk", "ka"])):   # None: no quote record (tests, old files)
        log = {}
        track.log_plays(log, data, kalshi_at={"g": at} if at else {})
        assert books(log) == want, (at, books(log))
    # a game a NEAR run didn't pull keeps both times: nothing changes for it
    far = {"pulledAt": NEW, "props": [dict(PROP, asOf=OLD)]}
    log = {}
    track.log_plays(log, far, kalshi_at={"g": OLD})
    assert books(log) == ["dk", "ka"]
    # a play already logged keeps its own last Kalshi price; its chance still moves
    log = {}
    track.log_plays(log, {"pulledAt": OLD, "props": [dict(PROP, asOf=OLD)]}, kalshi_at={"g": OLD})
    row = next(r for k, r in log.items() if k.endswith("ka"))
    p = copy.deepcopy(PROP)
    p["rungs"][0].update(kao=999, po=0.7)
    track.log_plays(log, {"pulledAt": NEW, "props": [p]}, kalshi_at={"g": OLD})
    assert row["last_odds"] == 140 and row["last_true"] == 0.7 and row["first_odds"] == 140


def refused_kalshi_call():
    """build.py on a made-up feed: every Kalshi call refused, then one of them."""
    child = K.CHILD
    for mode, flag in (("all", "kalshi=failed"), ("one", "")):
        test = "True" if mode == "all" else "gid == 'americanfootball_nfl_near'"
        K.CHILD = child
        root, _ = K.fresh()
        K.CHILD = child.replace('        return {"bookmakers": []}', '        return {"error": "HTTP 500"} if %s else {"bookmakers": []}' % test)
        assert K.CHILD != child
        was = json.load(open(os.path.join(root, "data/kalshi_quotes.json")))["games"]
        d, out = K.build(root, "ok", 14, True)
        now = json.load(open(os.path.join(root, "data/kalshi_quotes.json")))["games"]
        old = {g for g in now if now[g]["at"] == was[g]["at"]}
        assert out == flag and len(d["props"]) == 4 and len(old) == (4 if mode == "all" else 1), (mode, out, old)
        assert all(track.kalshi_is_old(p, {g: v["at"] for g, v in now.items()}) == (p["game"] in old) for p in d["props"])
    K.CHILD = child


def stale_copy_is_not_compared():
    src = open(os.path.join(HERE, "track.py")).read()
    assert 'd[other].get("pulledAt") != d["9-book"].get("pulledAt")' in src


def step(name):
    """The `run:` script of a refresh.yml step, and its whole block."""
    wf = open(os.path.join(K.ROOT, ".github", "workflows", "refresh.yml")).read()
    block = re.search(r"      - name: " + re.escape(name) + r".*?(?=\n      - name: |\n  next:)", wf, re.S).group(0)
    return re.sub(r"(?m)^ {10}", "", block.split("run: |\n", 1)[1]), block


def broken_step_ends_red():
    for name, script in (("Fixed version", "fixed.py"), ("Pinnacle version", "pinnacle.py"), ("Add Kalshi prices", "kalshi.py")):
        code, block = step(name)
        assert "continue-on-error: true" in block and "id: " + script[:-3] in block
        for body, bad in (("raise SystemExit('forced error')", True), ("print('ok')", False)):
            root = tempfile.mkdtemp()
            os.makedirs(os.path.join(root, "scripts"))
            open(os.path.join(root, "scripts", script), "w").write(body)
            r = subprocess.run(["bash", "-e", "-c", code], cwd=root, capture_output=True, text=True,
                               env=dict(os.environ, GITHUB_STEP_SUMMARY=os.path.join(root, "s")))
            assert (r.returncode != 0) == bad, (script, body, r.returncode)
            shutil.rmtree(root)
        assert f"steps.{script[:-3]}.outcome == 'failure'" in step("Fail the run if the Kalshi")[1]
    code, _ = step("Fail the run if the Kalshi")
    r = subprocess.run(["bash", "-e", "-c", code], capture_output=True, text=True, env=dict(os.environ, KALSHI_CALLS="", KALSHI="success", PINNACLE="success", FIXED="failure"))
    assert r.returncode == 1 and "Fixed step failed" in r.stdout and "Pinnacle step" not in r.stdout


if __name__ == "__main__":
    old_kalshi_is_not_logged()
    refused_kalshi_call()
    stale_copy_is_not_compared()
    broken_step_ends_red()
    print("part failures: all checks pass")
