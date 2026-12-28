"""
NBA Hub data pipeline (ESPN public feed).

Stage 1 (fetch): pulls the season schedule (regular season + playoffs, by month)
and every finished game's box score from ESPN, stored compactly in data/raw.json.
Box scores already stored are not downloaded again.

Stage 2 (build): turns raw.json into data/hub.json, which the site reads:
schedule, team season stats with ranks, per-player averages, defence vs
position (what each team allows to Guards / Forwards / Centers) and the full
player game log.

Game days follow US Eastern dates (a 7:30pm ET tip-off is "that day" even though
it is after midnight UTC). In hub.json each game's "round" is the game-day number
of the season and "day" is its Eastern date.

Usage:
    python scripts/update_data.py            # fetch + build
    python scripts/update_data.py --build    # build only from existing raw.json
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

SEASON_START = int(os.environ.get("NBA_SEASON", "2026"))      # 2026 = the 2026-27 season
API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw.json")
OUT = os.path.join(ROOT, "data", "hub.json")
ET = ZoneInfo("America/New_York")
GAME_MIN = 48

# Player row layout in raw.json (same as the EuroLeague hub; "pir" holds +/-)
P_FIELDS = ["id", "name", "pos", "sec", "pts", "reb", "ast", "fg3m", "fg3a",
            "start", "oreb", "dreb", "stl", "blk", "tov", "fgm", "fga",
            "ftm", "fta", "pir", "pf"]
# Team total row layout
T_FIELDS = ["pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "fgm",
            "fga", "fg3m", "fg3a", "ftm", "fta", "pf", "sec"]


def get(path, tries=4):
    url = API + path
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"  retry {url}: {e}")
            time.sleep(3 * (i + 1))


def pos_of(abbr):
    a = (abbr or "").upper()
    if a.startswith("C") or a in ("F-C",):
        return "C"
    if a.startswith("G") or a in ("PG", "SG"):
        return "G"
    return "F"


def et_day(utc):
    t = datetime.strptime(utc[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
    return t.astimezone(ET).date().isoformat()


def num(x):
    try:
        return int(str(x).replace("+", ""))
    except ValueError:
        return 0


def compact_box(summary, team_ids):
    """team_ids: {espn team id: 'home'|'away'} -> {"home": {...}, "away": {...}}"""
    out = {}
    for tp in summary["boxscore"]["players"]:
        side = team_ids.get(tp["team"]["id"])
        if not side or not tp.get("statistics"):
            continue
        st = tp["statistics"][0]
        K = {k: i for i, k in enumerate(st["keys"])}

        def v(stats, key, part=None):
            x = stats[K[key]] if key in K and K[key] < len(stats) else "0"
            if part is not None:
                x = x.split("-")[part] if "-" in x else "0"
            return num(x)
        players, tot = [], [0] * len(T_FIELDS)
        for a in st["athletes"]:
            stats = a.get("stats") or []
            if a.get("didNotPlay") or not stats:
                continue
            mins = v(stats, "minutes")
            if mins <= 0 and v(stats, "points") == 0:
                continue
            fg = "fieldGoalsMade-fieldGoalsAttempted"
            tp3 = "threePointFieldGoalsMade-threePointFieldGoalsAttempted"
            ft = "freeThrowsMade-freeThrowsAttempted"
            row = [a["athlete"]["id"], a["athlete"]["displayName"], pos_of((a["athlete"].get("position") or {}).get("abbreviation")),
                   mins * 60, v(stats, "points"), v(stats, "rebounds"), v(stats, "assists"),
                   v(stats, tp3, 0), v(stats, tp3, 1), 1 if a.get("starter") else 0,
                   v(stats, "offensiveRebounds"), v(stats, "defensiveRebounds"), v(stats, "steals"),
                   v(stats, "blocks"), v(stats, "turnovers"), v(stats, fg, 0), v(stats, fg, 1),
                   v(stats, ft, 0), v(stats, ft, 1), v(stats, "plusMinus"), v(stats, "fouls")]
            players.append(row)
            T = dict(pts=4, reb=5, oreb=10, dreb=11, ast=6, stl=12, blk=13, tov=14, fgm=15, fga=16,
                     fg3m=7, fg3a=8, ftm=17, fta=18)
            for k, i in T.items():
                tot[T_FIELDS.index(k)] += row[i]
            tot[T_FIELDS.index("pf")] += v(stats, "fouls")
            tot[T_FIELDS.index("sec")] += row[3]
        tot[T_FIELDS.index("sec")] = round(tot[T_FIELDS.index("sec")] / 5)  # game length
        out[side] = {"players": players, "total": tot}
    # points per quarter (+ overtimes) from the header's line scores
    q = {}
    for c in summary.get("header", {}).get("competitions", [{}])[0].get("competitors", []):
        side = team_ids.get(c.get("id") or c.get("team", {}).get("id"))
        ls = [num(x.get("displayValue", x.get("value", 0))) for x in c.get("linescores", [])]
        if side and ls:
            q[side] = ls
    if len(q) == 2:
        out["q"] = q
    return out


def fetch():
    raw = {"season": f"{SEASON_START}-{(SEASON_START + 1) % 100:02d}", "games": [], "teams": {}, "box": {}}
    if os.path.exists(RAW):
        with open(RAW) as f:
            old = json.load(f)
        if old.get("season") == raw["season"]:
            raw["box"] = old.get("box", {})

    tj = get("/teams")
    ids = {}
    for t in tj["sports"][0]["leagues"][0]["teams"]:
        t = t["team"]
        ids[t["id"]] = t["abbreviation"]
        raw["teams"][t["abbreviation"]] = {"name": t["displayName"], "short": t.get("shortDisplayName") or t["name"],
                                           "crest": (t.get("logos") or [{}])[0].get("href"), "color": t.get("color")}

    seen = {}
    months = [(SEASON_START, m) for m in (10, 11, 12)] + [(SEASON_START + 1, m) for m in range(1, 7)]
    for y, m in months:
        d = get(f"/scoreboard?dates={y}{m:02d}&limit=1000")
        for e in d.get("events", []):
            stype = (e.get("season") or {}).get("type")
            if stype not in (2, 3):          # skip preseason / all-star
                continue
            c = e["competitions"][0]
            comp = {x["homeAway"]: x for x in c["competitors"]}
            if "home" not in comp or comp["home"]["team"]["id"] not in ids or comp["away"]["team"]["id"] not in ids:
                continue
            st = c["status"]["type"]
            note = (c.get("notes") or [{}])[0].get("headline") or ""
            seen[e["id"]] = {
                "code": int(e["id"]), "utc": e["date"][:16] + ":00Z", "day": et_day(e["date"]),
                "phase": "PO" if stype == 3 else "RS", "note": note,
                "home": ids[comp["home"]["team"]["id"]], "away": ids[comp["away"]["team"]["id"]],
                "hid": comp["home"]["team"]["id"], "aid": comp["away"]["team"]["id"],
                "hs": num(comp["home"].get("score")), "as": num(comp["away"].get("score")),
                "played": bool(st.get("completed")) and st.get("name") == "STATUS_FINAL",
                "venue": (c.get("venue") or {}).get("fullName"),
            }
    days = sorted({g["day"] for g in seen.values()})
    dn = {d: i + 1 for i, d in enumerate(days)}
    for g in seen.values():
        g["round"] = dn[g["day"]]
    raw["games"] = sorted(seen.values(), key=lambda g: g["utc"])

    # (re)fetch boxes not stored yet, or stored before a field was added to the player rows
    box_ok = lambda b: "q" in b and all(len(row) == len(P_FIELDS) for side in ("home", "away") for row in b[side]["players"])
    todo = [g for g in raw["games"] if g["played"] and (str(g["code"]) not in raw["box"] or not box_ok(raw["box"][str(g["code"])]))]
    print(f"{len(raw['games'])} games in schedule, {sum(g['played'] for g in raw['games'])} played, {len(todo)} new box scores to fetch")
    for i, g in enumerate(todo):
        s = get(f"/summary?event={g['code']}")
        b = compact_box(s, {g["hid"]: "home", g["aid"]: "away"})
        if "home" in b and "away" in b:
            raw["box"][str(g["code"])] = b
        if i % 50 == 49:
            print(f"  {i + 1}/{len(todo)}")
        time.sleep(0.2)

    for g in raw["games"]:                      # quarter scores on the game itself, for the box score header
        b = raw["box"].get(str(g["code"]))
        if b and "q" in b:
            g["q"] = b["q"]
    raw["fetched"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(RAW, "w") as f:
        json.dump(raw, f, separators=(",", ":"))
    return raw


def rank(values, higher_is_better=True):
    """values: dict team->value. Returns dict team->rank (1 = best)."""
    order = sorted(values, key=lambda k: values[k], reverse=higher_is_better)
    return {t: i + 1 for i, t in enumerate(order)}


def build(raw):
    games = sorted(raw["games"], key=lambda g: (g["round"], g["utc"] or ""))
    box = raw["box"]
    P = {f: i for i, f in enumerate(P_FIELDS)}
    T = {f: i for i, f in enumerate(T_FIELDS)}

    team_games = defaultdict(list)       # team -> list of (own total, opp total, won, gameCode)
    allowed = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))  # team -> pos -> stat sums
    allowed_games = defaultdict(int)
    players = {}
    log = []

    for g in games:
        b = box.get(str(g["code"]))
        if not g["played"] or not b:
            continue
        for side, opp_side, team, opp in (("home", "away", g["home"], g["away"]),
                                          ("away", "home", g["away"], g["home"])):
            own, other = b[side], b[opp_side]
            won = own["total"][T["pts"]] > other["total"][T["pts"]]
            team_games[team].append((own["total"], other["total"], won, g["code"]))
            # what `team` allowed = opponent players' production, by position
            allowed_games[team] += 1
            for row in other["players"]:
                pos = row[P["pos"]]
                a = allowed[team][pos]
                for k in ("pts", "reb", "ast", "fg3m"):
                    a[k] += row[P[k]]
            for row in own["players"]:
                pid = row[P["id"]]
                pl = players.setdefault(pid, {"id": pid, "name": row[P["name"]], "pos": row[P["pos"]],
                                              "team": team, "gp": 0, "min": 0, "pts": 0, "reb": 0,
                                              "ast": 0, "fg3m": 0, "fg3a": 0, "last": 0})
                pl["team"] = team  # latest team (handles mid-season moves)
                pl["gp"] += 1
                pl["min"] += row[P["sec"]] / 60
                for k in ("pts", "reb", "ast", "fg3m", "fg3a"):
                    pl[k] += row[P[k]]
                pl["last"] = g["round"]
                log.append([g["round"], g["code"], g["utc"], team, opp, "H" if side == "home" else "A",
                            "W" if won else "L", pid, row[P["name"]], row[P["pos"]],
                            round(row[P["sec"]] / 60, 1), row[P["pts"]], row[P["reb"]], row[P["ast"]],
                            row[P["fg3m"]], row[P["fg3a"]], row[P["start"]], row[P["stl"]],
                            row[P["blk"]], row[P["tov"]], row[P["pir"]],
                            row[P["fgm"]], row[P["fga"]], row[P["ftm"]], row[P["fta"]], row[P["pf"]], row[P["oreb"]]])

    # ---- team season stats ----
    teams = {}
    for t, rows in team_games.items():
        n = len(rows)
        s = lambda i, which=0: sum(r[which][i] for r in rows)
        pts, opp = s(T["pts"]), s(T["pts"], 1)
        # possessions estimate: FGA - OREB + TOV + 0.44*FTA, averaged with the opponent's
        poss_own = s(T["fga"]) - s(T["oreb"]) + s(T["tov"]) + 0.44 * s(T["fta"])
        poss_opp = s(T["fga"], 1) - s(T["oreb"], 1) + s(T["tov"], 1) + 0.44 * s(T["fta"], 1)
        poss = (poss_own + poss_opp) / 2
        mins = s(T["sec"]) / 60 or GAME_MIN * n   # game length incl. overtime
        last5 = [("W" if r[2] else "L") for r in rows[-5:]]
        teams[t] = {
            "gp": n, "w": sum(1 for r in rows if r[2]), "l": sum(1 for r in rows if not r[2]),
            "ppg": pts / n, "oppg": opp / n, "diff": (pts - opp) / n,
            "pace": poss / mins * GAME_MIN, "ortg": pts / poss * 100, "drtg": opp / poss * 100,
            "rpg": s(T["reb"]) / n, "orpg": s(T["oreb"]) / n, "apg": s(T["ast"]) / n,
            "spg": s(T["stl"]) / n, "bpg": s(T["blk"]) / n, "tpg": s(T["tov"]) / n,
            "fgp": 100 * s(T["fgm"]) / max(1, s(T["fga"])),
            "tpp": 100 * s(T["fg3m"]) / max(1, s(T["fg3a"])),
            "tpm": s(T["fg3m"]) / n,
            "ftp": 100 * s(T["ftm"]) / max(1, s(T["fta"])),
            "opp_tpp": 100 * s(T["fg3m"], 1) / max(1, s(T["fg3a"], 1)),
            "opp_rpg": s(T["reb"], 1) / n,
            "form": last5,
            "own": [round(s(i)) for i in range(len(T_FIELDS))], "opp": [round(s(i, 1)) for i in range(len(T_FIELDS))],   # season totals, for the team page
        }
    lower_better = {"oppg", "drtg", "tpg", "opp_tpp", "opp_rpg"}
    for k in ("ppg", "oppg", "diff", "pace", "ortg", "drtg", "rpg", "orpg", "apg", "spg", "bpg",
              "tpg", "fgp", "tpp", "tpm", "ftp", "opp_tpp", "opp_rpg"):
        r = rank({t: v[k] for t, v in teams.items()}, higher_is_better=k not in lower_better)
        for t in teams:
            teams[t].setdefault("rank", {})[k] = r[t]
    for t, info in raw["teams"].items():
        teams.setdefault(t, {"gp": 0, "w": 0, "l": 0, "form": [], "rank": {}})
        teams[t].update(info)

    # ---- defence vs position ----
    dvp = {}
    for t in teams:
        n = allowed_games.get(t, 0)
        dvp[t] = {pos: {k: (allowed[t][pos][k] / n if n else 0) for k in ("pts", "reb", "ast", "fg3m")}
                  for pos in ("G", "F", "C")}
    # rank 1 = allows the MOST (best matchup for the player), 20 = toughest
    for pos in ("G", "F", "C"):
        for k in ("pts", "reb", "ast", "fg3m"):
            r = rank({t: dvp[t][pos][k] for t in dvp if allowed_games.get(t)}, higher_is_better=True)
            for t in dvp:
                dvp[t][pos].setdefault("rank", {})[k] = r.get(t)
    # league average per position (per team-game) for colouring
    lg = {pos: {k: (sum(dvp[t][pos][k] for t in dvp if allowed_games.get(t)) /
                     max(1, sum(1 for t in dvp if allowed_games.get(t))))
                for k in ("pts", "reb", "ast", "fg3m")} for pos in ("G", "F", "C")}

    # ---- player averages ----
    plist = []
    for pl in players.values():
        n = pl["gp"]
        plist.append({"id": pl["id"], "name": pl["name"], "pos": pl["pos"], "team": pl["team"], "gp": n,
                      "min": round(pl["min"] / n, 1), "pts": round(pl["pts"] / n, 1),
                      "reb": round(pl["reb"] / n, 1), "ast": round(pl["ast"] / n, 1),
                      "fg3m": round(pl["fg3m"] / n, 1),
                      "tpp": round(100 * pl["fg3m"] / pl["fg3a"], 1) if pl["fg3a"] else None})
    plist.sort(key=lambda p: -p["min"])

    def r1(x):
        return round(x, 1) if isinstance(x, float) else x
    for t in teams.values():
        for k, v in list(t.items()):
            t[k] = r1(v)
    for t in dvp.values():
        for pos in t.values():
            for k in ("pts", "reb", "ast", "fg3m"):
                pos[k] = round(pos[k], 1)
    for pos in lg.values():
        for k in pos:
            pos[k] = round(pos[k], 1)

    played_rounds = sorted({g["round"] for g in games if g["played"]})
    hub = {
        "season": raw["season"],
        "updated": raw.get("fetched"),
        "lastRound": played_rounds[-1] if played_rounds else 0,
        "rounds": sorted({g["round"] for g in games}),
        "days": {g["round"]: g["day"] for g in games},
        "teams": teams,
        "games": games,
        "dvp": dvp,
        "dvpLeague": lg,
        "players": plist,
        "logFields": ["round", "game", "utc", "team", "opp", "ha", "res", "id", "name", "pos", "min",
                      "pts", "reb", "ast", "fg3m", "fg3a", "start", "stl", "blk", "tov", "pir",
                      "fgm", "fga", "ftm", "fta", "pf", "oreb"],
        "log": log,
        "box": {str(g["code"]): [[round(x) for x in box[str(g["code"])][sd]["total"]] for sd in ("home", "away")] for g in games if g["played"] and str(g["code"]) in box},
    }
    with open(OUT, "w") as f:
        json.dump(hub, f, separators=(",", ":"))
    print(f"hub.json: {len(teams)} teams, {len(games)} games, {len(plist)} players, {len(log)} log rows, "
          f"{os.path.getsize(OUT)//1024} KB")


if __name__ == "__main__":
    if "--build" in sys.argv:
        with open(RAW) as f:
            build(json.load(f))
    else:
        build(fetch())
