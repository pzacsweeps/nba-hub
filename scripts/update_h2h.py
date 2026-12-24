"""Head-to-head history for the Matchup page: every NBA game (regular season + playoffs) from
2003-04 up to last season, from ESPN's team schedules. Franchises are matched by ESPN team id, so
moves and renames (Seattle -> OKC, New Jersey -> Brooklyn, ...) count as today's team.
Writes data/h2h/<CODE>.json per team: [date, season, phase, homeCode, awayCode, hs, as, neutral].
The current season is left out: the hub's own results cover it.
    python3 scripts/update_h2h.py [first_end_year]       (run from GitHub Actions; ESPN only)"""
import json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/schedule?season={y}&seasontype={st}"
hub = json.load(open(os.path.join(ROOT, "data", "hub.json")))
CODE = {}
for g in hub["games"]:
    CODE[str(g["hid"])] = g["home"]; CODE[str(g["aid"])] = g["away"]
CUR_END = int(hub["season"].split("-")[0]) + 1          # "2026-27" -> 2027
FIRST = int(sys.argv[1]) if len(sys.argv) > 1 else 2004


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if i == tries - 1:
                print("  gave up", url, e); return {}
            time.sleep(2 * (i + 1))


def score(c):
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("value", s.get("displayValue"))
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def job(a):
    tid, y, st = a
    d = get(API.format(tid=tid, y=y, st=st))
    out = []
    for ev in d.get("events", []):
        comp = (ev.get("competitions") or [{}])[0]
        if not ((comp.get("status") or {}).get("type") or {}).get("completed"):
            continue
        cs = comp.get("competitors") or []
        h = next((c for c in cs if c.get("homeAway") == "home"), None)
        w = next((c for c in cs if c.get("homeAway") == "away"), None)
        if not h or not w:
            continue
        hc, ac = CODE.get(str(h.get("id") or h.get("team", {}).get("id"))), CODE.get(str(w.get("id") or w.get("team", {}).get("id")))
        hs, as_ = score(h), score(w)
        if not hc or not ac or hs is None or as_ is None:
            continue
        out.append((ev["id"], [ev["date"][:10], f"{y-1}-{str(y)[2:]}", "PO" if st == 3 else "RS", hc, ac, hs, as_,
                               1 if comp.get("neutralSite") else 0]))
    return out


jobs = [(tid, y, st) for y in range(FIRST, CUR_END) for tid in CODE for st in (2, 3)]
print(f"{len(jobs)} schedule requests, seasons {FIRST-1}-{str(FIRST)[2:]} to {CUR_END-2}-{str(CUR_END-1)[2:]}")
games = {}
with ThreadPoolExecutor(8) as ex:
    for res in ex.map(job, jobs):
        for gid, row in res:
            games[gid] = row
rows = sorted(games.values())
os.makedirs(os.path.join(ROOT, "data", "h2h"), exist_ok=True)
for code in set(CODE.values()):
    mine = [r for r in rows if code in (r[3], r[4])]
    json.dump({"from": f"{FIRST-1}-{str(FIRST)[2:]}", "through": f"{CUR_END-2}-{str(CUR_END-1)[2:]}", "source": "ESPN",
               "fields": ["date", "season", "phase", "home", "away", "hs", "as", "neutral"], "games": mine},
              open(os.path.join(ROOT, "data", "h2h", f"{code}.json"), "w"), separators=(",", ":"))
print(f"{len(rows)} games; per team ~{len(rows)*2//max(1,len(set(CODE.values())))}")
import lines          # closing lines go back in as two extra columns
lines.fold(); lines.put()
