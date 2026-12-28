"""Past seasons of every player (regular season totals, ESPN) -> data/career.json, and the head coaches -> data/coaches.json.
Past seasons do not change, so only players who are not in the file yet are looked up.
    python3 scripts/update_career.py [--all]     (run from GitHub Actions)"""
import json, os, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
hub = json.load(open(os.path.join(ROOT, "data", "hub.json"))); NOW = int(hub["season"][:4]) + 1       # "2026-27" -> 2027
F = ["year", "team", "gp", "gs", "min", "pts", "reb", "oreb", "ast", "stl", "blk", "tov", "pf", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta"]
OUT = os.path.join(ROOT, "data", "career.json"); CO = os.path.join(ROOT, "data", "coaches.json")


def get(url):
    for i in range(3):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"}), timeout=30).read())
        except Exception as e:
            if getattr(e, "code", 0) == 404: return {}
            err = e; time.sleep(3 * (i + 1))
    print("  failed", url, err); return None


num = lambda x: float(str(x).replace(",", "") or 0) if str(x).replace(",", "").replace(".", "").replace("-", "").isdigit() else 0.0
def seasons(d, show=False):
    """one row per season and team"""
    cat = {c["name"]: c for c in d.get("categories", [])}; rows = {}
    if show: print({k: (c.get("names"), c.get("statistics", [])[:2]) for k, c in cat.items()})
    for name in ("averages", "totals"):
        c = cat.get(name)
        for s in (c or {}).get("statistics", []):
            v = {}
            for k, x in zip(c["names"], s["stats"]):
                if "-" in k:
                    a, b = k.split("-"); m, _, n = str(x).partition("-"); v[a], v[b] = num(m), num(n)
                else: v[k] = num(x)
            rows.setdefault((s["season"]["year"], s.get("teamSlug") or "", str(s.get("teamId") or "")), {})[name] = v
    out = []
    for (y, slug, tid), r in sorted(rows.items()):
        a, t = r.get("averages"), r.get("totals")
        if not a or not t or y >= NOW or not a.get("gamesPlayed"): continue
        g = a["gamesPlayed"]
        out.append([y, TEAM.get(tid) or slug, int(g), int(a.get("gamesStarted", 0)), round(a["avgMinutes"] * g)] + [int(t[k]) for k in
                   ("points", "totalRebounds", "offensiveRebounds", "assists", "steals", "blocks", "turnovers", "fouls", "fieldGoalsMade", "fieldGoalsAttempted", "threePointFieldGoalsMade", "threePointFieldGoalsAttempted", "freeThrowsMade", "freeThrowsAttempted")])
    return out


B = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams"
TEAM, coach = {}, {}
for x in get(B + "?limit=40")["sports"][0]["leagues"][0]["teams"]: TEAM[str(x["team"]["id"])] = x["team"]["abbreviation"]
for tid, ab in TEAM.items():
    c = (get(f"{B}/{tid}/roster") or {}).get("coach") or []
    if c and ab in hub["teams"]: coach[ab] = (c[0].get("firstName", "") + " " + c[0].get("lastName", "")).strip()
print(len(coach), "coaches", coach)
if len(coach) > 24: json.dump(coach, open(CO, "w"), ensure_ascii=False, indent=0)

old = json.load(open(OUT)) if os.path.exists(OUT) and "--all" not in sys.argv else {}
P = old.get("players", {}) if old.get("before") == NOW else {}
todo = sorted({p["id"] for p in hub["players"]} - set(P)); print(len(todo), "players to look up")
for i, pid in enumerate(todo):
    d = get(f"https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{pid}/stats?seasontype=2")
    if d is None: continue
    P[pid] = seasons(d, i == 0); time.sleep(.15)
if todo: json.dump({"before": NOW, "f": F, "players": P}, open(OUT, "w"), separators=(",", ":"))
print(len(P), "players", sum(map(len, P.values())), "seasons", os.path.getsize(OUT) // 1024 if os.path.exists(OUT) else 0, "KB")
