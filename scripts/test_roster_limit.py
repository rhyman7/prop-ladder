"""Check that oddsapi.Rosters reads a whole college football roster, not ESPN's default first 100
names, and re-reads one cached before the limit was sent. No network, writes nothing.
Run by hand: python scripts/test_roster_limit.py"""
import os, sys
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
sys.path.insert(0, os.path.dirname(__file__))
import oddsapi as O

# 110 made-up names that sort ahead, then Oklahoma's two unmatched players of Jan 1, 2027
NAMES = [f"Player A{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(110)] + ["Elijah Thomas", "Jack Van Dorselaer"]
CALLS = []


def fake_espn(path):
    CALLS.append(path)
    n = int(parse_qs(urlparse(path).query).get("limit", ["100"])[0])   # ESPN's default is 100
    return {"athletes": [{"position": "offense", "items": [{"displayName": x} for x in NAMES[:n]]}]}


def main():
    O.espn = fake_espn
    now = datetime(2027, 1, 1, 22, tzinfo=timezone.utc)
    r = O.Rosters("NCAAF")
    cut = {O.norm(x): x for x in NAMES[:100]}
    r.data = {"201": {"at": (now - timedelta(hours=1)).isoformat(), "players": cut}}   # an hour old, cut at 100
    bad = []
    hp = r.players("201", now)
    if len(hp) != len(NAMES):
        bad.append(f"roster has {len(hp)} names, want {len(NAMES)}")
    home, away = {"id": "201"}, {"id": "275"}
    for n in ("Elijah Thomas", "Jack Van Dorselaer"):
        if O.match_team(n, home, cut, away, {}) is not None:
            bad.append(f"{n}: matched on the cut roster, so this test proves nothing")
        if O.match_team(n, home, hp, away, {}) != "201":
            bad.append(f"{n}: not matched to his team")
    r.players("201", now + timedelta(hours=1))
    if len(CALLS) != 1:
        bad.append(f"{len(CALLS)} roster calls, want 1: a fresh full roster is not read again")
    print("\n".join(bad) if bad else "roster limit: OK")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
