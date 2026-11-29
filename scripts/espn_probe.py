"""Save ESPN public-API samples (scoreboard, team list, one roster, one finished
game's box score) for each sport to coverage/espn/, so the Odds API switch can be
written against real responses. Free, no key. Run by hand (Actions)."""
import json, os, urllib.request
from datetime import datetime, timedelta, timezone
ROOT = os.path.join(os.path.dirname(__file__), "..", "coverage", "espn")
B = "https://site.api.espn.com/apis/site/v2/sports"
SPORTS = {"nfl": "football/nfl", "cfb": "football/college-football", "nba": "basketball/nba", "cbb": "basketball/mens-college-basketball"}
def get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
            return json.load(r)
    except Exception as e:
        return {"error": repr(e), "url": url}
os.makedirs(ROOT, exist_ok=True)
now = datetime.now(timezone.utc)
for k, path in SPORTS.items():
    out = {}
    extra = "&groups=80&limit=300" if k == "cfb" else "&groups=50&limit=400" if k == "cbb" else ""
    days = [(now - timedelta(days=d)).strftime("%Y%m%d") for d in (1, 0)]
    out["scoreboard"] = {d: get(f"{B}/{path}/scoreboard?dates={d}{extra}") for d in days}
    out["teams"] = get(f"{B}/{path}/teams?limit=1000")
    tid = None
    try:
        tid = out["teams"]["sports"][0]["leagues"][0]["teams"][0]["team"]["id"]
    except Exception:
        pass
    if tid:
        out["roster"] = get(f"{B}/{path}/teams/{tid}/roster")
    fin = None
    for d in days:
        for ev in (out["scoreboard"][d].get("events") or []):
            if (ev.get("status") or {}).get("type", {}).get("completed"):
                fin = ev["id"]
                break
        if fin:
            break
    if fin:
        out["summary"] = get(f"{B}/{path}/summary?event={fin}")
    s = json.dumps(out)
    with open(os.path.join(ROOT, f"{k}.json"), "w") as f:
        f.write(s)
    print(k, "bytes", len(s), "roster" in out, "summary" in out)
