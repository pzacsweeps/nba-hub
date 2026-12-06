"""Depth chart data from Basketball Reference: each player's listed position (PG/SG/SF/PF/C) from the
team roster, his share of minutes at each position (play-by-play position estimates), and the starting five of each of the team's last 10 games from the starting-lineups page.
Matched to the hub's ESPN player ids by name. Writes data/depth.json. 2 pages per team, one request
every ~3.5 s to stay well inside Sports Reference's rate limit (under 20 a minute).
    python3 scripts/update_depth.py              (run from GitHub Actions)"""
import json, os, re, sys, time, unicodedata, urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
hub = json.load(open(os.path.join(ROOT, "data", "hub.json")))
YEAR = int(hub["season"][:4]) + 1                          # "2026-27" -> 2027
BR = {"BKN": "BRK", "CHA": "CHO", "GS": "GSW", "NO": "NOP", "NY": "NYK", "PHX": "PHO", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
last = [0.0]


def get(url):
    for i in range(3):
        wait = 3.6 - (time.time() - last[0])
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read().decode("utf-8", "replace")
        except Exception as e:
            print("  retry", url, e); time.sleep(20 * (i + 1))
    return ""


def norm(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n.replace("-", " "))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def table(html, tid):
    i = html.find(f'id="{tid}"')
    if i < 0:
        return []
    j = html.find("</table>", i)
    return re.findall(r"<tr[^>]*>(.*?)</tr>", html[i:j], re.S)


out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "Basketball Reference", "teams": {}}
for code in sorted(hub["teams"]):
    br = BR.get(code, code)
    mine = {norm(p["name"]): p["id"] for p in hub["players"] if p["team"] == code}
    every = {norm(p["name"]): p["id"] for p in hub["players"]}
    roster = get(f"https://www.basketball-reference.com/teams/{br}/{YEAR}.html")
    pos, idmap, miss = {}, {}, []
    for r in table(roster, "roster"):
        m = re.search(r'data-stat="player"[^>]*>.*?<a href=["\x27]/players/\w/(\w+)\.html["\x27]>([^<]+)</a>', r, re.S)
        p = re.search(r'data-stat="pos"[^>]*>([^<]*)<', r)
        if not m or not p:
            continue
        hid = mine.get(norm(m.group(2))) or every.get(norm(m.group(2)))
        if not hid:
            miss.append(m.group(2)); continue
        idmap[m.group(1)] = hid
        pos[hid] = p.group(1).strip()
    # position estimates (share of minutes at PG/SG/SF/PF/C) from the play-by-play table on the same page
    est = {}
    for r in table(roster, "pbp_stats"):
        m = re.search(r'href=["\x27]/players/\w/(\w+)\.html', r)
        v = [re.search(rf'data-stat="pct_{k}"[^>]*csk="([0-9.]+)"', r) for k in range(1, 6)]
        if m and all(v) and m.group(1) in idmap:
            est[idmap[m.group(1)]] = [round(float(x.group(1)), 2) for x in v]
    starts = get(f"https://www.basketball-reference.com/teams/{br}/{YEAR}_start.html")
    lineups = []
    for r in table(starts, "starting_lineups_po0"):
        d = re.search(r'data-stat="date_game"[^>]*>(?:<a[^>]*>)?([0-9-]+|[A-Z][a-z]{2}[^<]*)<', r)
        ids = re.findall(r'href=["\x27]/players/\w/(\w+)\.html["\x27]', r)
        if d and len(ids) >= 5:
            lineups.append([d.group(1), [idmap.get(x) for x in ids[:5]]])
    out["teams"][code] = {"pos": pos, "est": est, "lineups": lineups[-10:]}
    print(f"{code}: {len(pos)} positions, {len(est)} position splits, {len(lineups)} lineups" + (f" | not matched: {', '.join(miss)}" if miss else ""))
if sum(len(t["pos"]) for t in out["teams"].values()) < 200:
    sys.exit("too little data, keeping the old file")
json.dump(out, open(os.path.join(ROOT, "data", "depth.json"), "w"), separators=(",", ":"))
