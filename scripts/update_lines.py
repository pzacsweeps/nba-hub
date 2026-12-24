"""Closing spread and total of every NBA game, from ESPN's odds feed.
    python3 scripts/update_lines.py             this season's finished games that have no line yet
    python3 scripts/update_lines.py 2024 2026   also fill the gaps of finished seasons (by end year)
Lines are from the home team's side (-5.5 = home favoured by 5.5)."""
import json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
import lines as L

ODDS = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{i}/competitions/{i}/odds?limit=50"
SCHED = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{t}/schedule?season={y}&seasontype={st}"
hub = json.load(open(os.path.join(L.ROOT, "data", "hub.json")))


def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"}), timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            err = e
    print("  gave up", url, err); return {}


def num(x):
    m = re.search(r"[-+]?\d+(\.\d+)?", str(x if x is not None else ""))
    return 0.0 if str(x).upper() in ("EVEN", "PK") else float(m[0]) if m else None


def line(i):
    """the first bookmaker with both numbers; the closing one where ESPN keeps it, else its last pre-game line"""
    best = [None, None]
    for o in get(ODDS.format(i=i)).get("items", []):
        if "live" in ((o.get("provider") or {}).get("name") or "").lower():
            continue
        c = ((o.get("homeTeamOdds") or {}).get("close") or {}).get("pointSpread") or {}
        s = num(c.get("american", c.get("alternateDisplayValue")))
        t = num(((o.get("close") or {}).get("total") or {}).get("american"))
        v = L.ok(s if s is not None else o.get("spread"), t or o.get("overUnder"), 160, 280)
        best = [best[0] if best[0] is not None else v[0], best[1] or v[1]]
        if None not in v:
            return v
    return best


def fetch(ids):
    with ThreadPoolExecutor(8) as ex:
        return dict(zip(ids, ex.map(line, ids)))


DAY = lambda g: g["utc"][:10]
now = L.current(hub["games"], DAY)
todo = {str(g["code"]): g for g in hub["games"] if g.get("played") and None in now.get(str(g["code"]), [None])[:2]}
got = fetch(list(todo))
for i, v in got.items():
    g = todo[i]
    if v != [None, None]:
        now[i] = v + [DAY(g), g["home"], g["away"]]
L.save(L.NOW, now)
print(f"this season: {len(todo)} looked up, {sum(v != [None, None] for v in got.values())} found, {len(now)} stored")

if len(sys.argv) > 1:
    CODE = {str(g[a]): g[b] for g in hub["games"] for a, b in (("hid", "home"), ("aid", "away"))}
    past, ev = L.load(L.PAST), {}
    jobs = [SCHED.format(t=t, y=y, st=st) for y in range(int(sys.argv[1]), int(sys.argv[2]) + 1) for t in CODE for st in (2, 3)]
    with ThreadPoolExecutor(8) as ex:
        for d in ex.map(get, jobs):
            for e in d.get("events", []):
                cs = {c.get("homeAway"): CODE.get(str(c.get("id") or c.get("team", {}).get("id"))) for c in (e.get("competitions") or [{}])[0].get("competitors", [])}
                if cs.get("home") and cs.get("away"):
                    ev[e["id"]] = f"{e['date'][:10]}|{cs['home']}|{cs['away']}"
    gaps = [i for i, k in ev.items() if None in past.get(k, [None])]
    known = [i for i, k in ev.items() if None not in past.get(k, [None])][::25]       # a sample to compare with
    got = fetch(gaps + known)
    a = [(got[i], past[ev[i]]) for i in known if None not in got[i]]
    if a:
        print(f"check on {len(a)} known games: spread within 1.5 {sum(abs(x[0]-y[0]) <= 1.5 for x, y in a)}, total within 3 {sum(abs(x[1]-y[1]) <= 3 for x, y in a)}")
    for i in gaps:
        o = past.get(ev[i], [None, None]); v = [o[0] if o[0] is not None else got[i][0], o[1] or got[i][1]]
        if v != [None, None]:
            past[ev[i]] = v
    L.save(L.PAST, past)
    print(f"finished seasons: {len(gaps)} gaps, {sum(got[i] != [None, None] for i in gaps)} filled")
    L.put()
