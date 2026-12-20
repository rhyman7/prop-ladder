"""Check espn_grade.fallback_name on made-up boxes (review item B17, Dec 19, 2026): no network.
Run by hand: python scripts/test_fallback_name.py"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import espn_grade as E


def box(players):
    return {"stats": {n: {"x": 1} for n, _ in players}, "teams": dict(players)}


def main():
    b = box([("jordan smith", "OPP"), ("cameron ward", "HOME"), ("aj brown", "HOME")])
    cases = [
        # (feed name, play's team, expected box name)
        ("jaylen smith", None, None),           # teamless: opponent namesake, different first name -> not taken
        ("jaylen smith", "HOME", None),         # team known: opponent excluded, as before
        ("jordan smith", None, "jordan smith"), # exact names never reach the fallback; same first name is fine
        ("cam ward", None, "cameron ward"),     # teamless short form still matches
        ("cam ward", "HOME", "cameron ward"),   # team known: unchanged
    ]
    bad = [(n, t, want, E.fallback_name(b, n, t)) for n, t, want in cases if E.fallback_name(b, n, t) != want]
    for x in bad:
        print("FAIL", x)
    print("ok" if not bad else f"{len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
