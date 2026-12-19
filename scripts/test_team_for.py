"""Check oddsapi.team_for's alias table and short-name matching (review item B13, Dec 19, 2026)
on a made-up ESPN team list: no network. Run by hand: python scripts/test_team_for.py"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import oddsapi as O


def team(i, display, location, name, short):
    return {"team": {"id": i, "displayName": display, "location": location, "name": name,
                     "shortDisplayName": short, "abbreviation": short[:4].upper()}}


FAKE = {"sports": [{"leagues": [{"teams": [
    team(2026, "App State Mountaineers", "App State", "Mountaineers", "App State"),
    team(277, "West Virginia Mountaineers", "West Virginia", "Mountaineers", "West Virginia"),
    team(2296, "Grand Canyon Lopes", "Grand Canyon", "Lopes", "Grand Canyon"),
    team(2400, "Mississippi Valley State Delta Devils", "Mississippi Valley State", "Delta Devils", "Miss Valley St"),
    team(2546, "Southeast Missouri State Redhawks", "Southeast Missouri State", "Redhawks", "SE Missouri St"),
    team(193, "Miami (OH) RedHawks", "Miami (OH)", "RedHawks", "Miami OH"),
    team(1, "Twin A Hawks", "Twin A", "Hawks", "Twin"),
    team(2, "Twin B Hawks", "Twin B", "Hawks", "Twin"),
]}]}]}


def main():
    O.espn = lambda path: FAKE
    O._TEAMS.clear()
    lg = "NCAAB"
    cases = {
        "Appalachian St Mountaineers": "2026",       # alias; nickname alone is ambiguous (WVU)
        "Appalachian State Mountaineers": "2026",
        "Grand Canyon Antelopes": "2296",            # alias; nickname differs
        "Miss Valley St Delta Devils": "2400",       # short name + nickname, and alias
        "SE Missouri St Redhawks": "2546",
        "West Virginia Mountaineers": "277",         # exact names unchanged
        "Miami (OH) RedHawks": "193",
    }
    bad = []
    for name, want in cases.items():
        got = (O.team_for(lg, name) or {}).get("id")
        if got != want:
            bad.append(f"{name}: got {got}, want {want}")
    if "twin hawks" in O.espn_teams(lg):            # a short name two teams share is not indexed
        bad.append("twin hawks: a shared short name was indexed")
    O.TEAM_ALIASES["Nowhere Owls"] = "Missing Owls"   # an alias whose target ESPN lacks: None, with a warning
    O._ALIAS[O.norm("Nowhere Owls")] = O.norm("Missing Owls")
    if O.team_for(lg, "Nowhere Owls") is not None:
        bad.append("Nowhere Owls: should not match")
    print("\n".join(bad) if bad else f"team_for: {len(cases) + 2} cases OK")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
