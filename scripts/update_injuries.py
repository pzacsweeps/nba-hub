"""
NBA Hub injury report (ESPN public feed).

Writes data/injuries.json in the same shape as the EuroLeague hub: per team, each
listed player's position, status, short reason (injury type), expected return
and his season averages. Only structured fields are used (no written notes).

Usage:
    python scripts/update_injuries.py                  # fetch from ESPN
    python scripts/update_injuries.py --file inj.json  # parse a saved copy
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

SOURCE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
PAGE = "https://www.espn.com/nba/injuries"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUB = os.path.join(ROOT, "data", "hub.json")
OUT = os.path.join(ROOT, "data", "injuries.json")
STATUS_ORDER = ["Out", "Doubtful", "Questionable", "Day-To-Day", "Probable"]


def fetch():
    last = None
    for w in (0, 20, 60, 120):
        if w:
            print(f"  ESPN refused ({last}); retrying in {w}s")
            time.sleep(w)
        try:
            req = urllib.request.Request(SOURCE, headers={"User-Agent": "Mozilla/5.0 nba-hub"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e
    sys.exit(f"ESPN injuries could not be reached ({last}); keeping the previous report.")


def pos_of(abbr):
    a = (abbr or "").upper()
    if a.startswith("C") or a == "F-C":
        return "C"
    if a.startswith("G") or a in ("PG", "SG"):
        return "G"
    return "F"


def reason_of(det, typ):
    t = (det.get("type") or "").strip()
    d = (det.get("detail") or "").strip()
    if t.lower() in ("", "not specified", "other"):
        t = ""
    if t and d and d.lower() not in ("not specified", t.lower()):
        return f"{t} ({d.lower()})"
    if t:
        return t
    if d and d.lower() != "not specified":
        return d
    if typ and typ.lower() not in ("out", "day-to-day", "questionable", "doubtful", "probable"):
        return typ.capitalize()
    return ""


def back_of(det, status):
    rd = det.get("returnDate")
    if not rd:
        return ""
    try:
        d = datetime.strptime(rd[:10], "%Y-%m-%d")
    except ValueError:
        return ""
    return d.strftime("%-d %b")


def main():
    if "--file" in sys.argv:
        with open(sys.argv[sys.argv.index("--file") + 1]) as f:
            data = json.load(f)
    else:
        data = fetch()

    hub = {}
    if os.path.exists(HUB):
        with open(HUB) as f:
            hub = json.load(f)
    players = {p["id"]: p for p in hub.get("players", [])}
    # ESPN team id -> abbreviation, from the schedule
    tid = {}
    for g in hub.get("games", []):
        tid[g.get("hid")] = g["home"]
        tid[g.get("aid")] = g["away"]

    teams, unknown, matched, total = {}, set(), 0, 0
    for t in data.get("injuries", []):
        code = tid.get(str(t.get("id")))
        if not code:
            unknown.add(t.get("displayName"))
            continue
        for i in t.get("injuries", []):
            a = i.get("athlete") or {}
            pid = None
            for l in a.get("links") or []:
                m = re.search(r"/id/(\d+)", l.get("href", ""))
                if m:
                    pid = m.group(1)
                    break
            det = i.get("details") or {}
            status = i.get("status") or (det.get("fantasyStatus") or {}).get("description", "").title() or "Out"
            e = {"pos": pos_of((a.get("position") or {}).get("abbreviation")), "name": a.get("displayName") or "",
                 "status": status, "round": "", "reason": reason_of(det, (i.get("type") or {}).get("description")),
                 "back": back_of(det, status), "date": (i.get("date") or "")[:10]}
            p = players.get(pid)
            if p:
                e.update(pid=pid, gp=p["gp"], min=p["min"], pts=p["pts"])
                matched += 1
            total += 1
            teams.setdefault(code, []).append(e)
    rank = {s: k for k, s in enumerate(STATUS_ORDER)}
    for lst in teams.values():
        lst.sort(key=lambda e: (rank.get(e["status"], 9), -(e.get("min") or 0), e["name"]))
    if not teams:
        sys.exit("No injury rows parsed: the ESPN feed may have changed.")

    out = {"source": PAGE, "sourceName": "ESPN", "published": None,
           "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "teams": teams}
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"injuries.json: {total} players across {len(teams)} teams, {matched} matched to hub stats")
    if unknown:
        print("WARNING unmapped teams:", ", ".join(sorted(unknown)))


if __name__ == "__main__":
    main()
