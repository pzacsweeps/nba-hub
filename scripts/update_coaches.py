"""Head coaches (ESPN) -> data/coaches.json.      python3 scripts/update_coaches.py   (run from GitHub Actions)"""
import json, os, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
hub = json.load(open(os.path.join(ROOT, "data", "hub.json")))
CO = os.path.join(ROOT, "data", "coaches.json")


def get(url):
    for i in range(3):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"}), timeout=30).read())
        except Exception as e:
            if getattr(e, "code", 0) == 404: return {}
            err = e; time.sleep(3 * (i + 1))
    print("  failed", url, err); return None


B = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams"
TEAM, coach = {}, {}
for x in get(B + "?limit=40")["sports"][0]["leagues"][0]["teams"]: TEAM[str(x["team"]["id"])] = x["team"]["abbreviation"]
for tid, ab in TEAM.items():
    c = (get(f"{B}/{tid}/roster") or {}).get("coach") or []
    if c and ab in hub["teams"]: coach[ab] = (c[0].get("firstName", "") + " " + c[0].get("lastName", "")).strip()
print(len(coach), "coaches", coach)
if len(coach) > 24: json.dump(coach, open(CO, "w"), ensure_ascii=False, indent=0)
