"""Advanced numbers of the season from Basketball Reference (five league pages, one request every 4 s) -> data/advanced.json.
Matched to the hub's player ids by name.      python3 scripts/update_advanced.py   (run from GitHub Actions)"""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import html as H, unicodedata, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); hub = json.load(open(os.path.join(ROOT, "data", "hub.json"))); Y = int(hub["season"][:4]) + 1
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def norm(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower(); n = re.sub(r"[^a-z ]", "", n.replace("-", " "))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def ranked(ids, cats, quals):
    """cats = [name, format, better when high 1 / low -1 / neither 0, value(id)[, extra condition]] -> {id: [[value, rank, out of], ...]}; only the players in quals get a rank"""
    val = {i: [f[3](i) for f in cats] for i in ids}; out = {i: [] for i in ids}
    for k, f in enumerate(cats):
        cond = f[4] if len(f) > 4 else lambda i: True
        pool = [(val[i][k]) for i in ids if i in quals and val[i][k] is not None and cond(i)]
        for i in ids:
            v = val[i][k]; ok = i in quals and v is not None and cond(i)
            out[i].append([None if v is None else round(v, 3), 1 + sum((x - v) * (f[2] or 1) > 1e-9 for x in pool) if ok else None, len(pool) if ok else None])
    return out


def page(name):
    """first row of every player (the combined one for players with two teams): {name: {column: text}}"""
    for i in range(3):
        try: t = urllib.request.urlopen(urllib.request.Request(f"https://www.basketball-reference.com/leagues/NBA_{Y}_{name}.html", headers=UA), timeout=60).read().decode("utf-8", "replace"); break
        except Exception as e: print("  retry", name, e); time.sleep(25 * (i + 1)); t = ""
    out = {}
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
        c = {k: H.unescape(re.sub(r"<[^>]+>", "", v)).strip() for k, v in re.findall(r'<t[dh][^>]*data-stat="([^"]+)"[^>]*>(.*?)</t[dh]>', r, re.S)}
        n = c.get("name_display") or c.get("player")
        if n and n not in ("Player", "League Average") and n not in out: out[n] = c
    print(name, len(out)); time.sleep(4); return out


def build(A):
    """A = {hub id: {page: {column: text}}}"""
    x = lambda i, pg, c, m=1: (lambda v: float(v) * m if v not in (None, "") else None)(A[i].get(pg, {}).get(c))
    a = lambda c, m=1: lambda i: x(i, "advanced", c, m); sh = lambda c, m=100: lambda i: x(i, "shooting", c, m); aj = lambda c, m=1: lambda i: x(i, "adj_shooting", c, m); pb = lambda c, m=1: lambda i: x(i, "play-by-play", c, m)
    g = {i: x(i, "advanced", "games") or 0 for i in A}; mp = {i: x(i, "advanced", "mp") or 0 for i in A}; top = max(g.values()); fga = {}
    for i in A:
        fga[i] = SH[i][0] if i in SH else 0
    quals = {i for i in A if mp[i] >= 12 * top}                           # about 12 minutes per team game
    many = lambda share, need: lambda i: fga[i] * (x(i, "shooting", share) or 0) >= need * top
    ADV = [("Player efficiency rating (PER)", "1", 1, a("per")), ("True shooting %", "%", 1, a("ts_pct", 100)), ("Usage %", "%", 1, a("usg_pct")), ("Offensive rating", "0", 1, lambda i: x(i, "per_poss", "off_rtg")), ("Defensive rating", "0", -1, lambda i: x(i, "per_poss", "def_rtg")),
        ("Team net rating with him on", "+1", 1, pb("plus_minus_on")), ("On/off difference", "+1", 1, pb("plus_minus_net")), ("Box plus/minus (BPM)", "+1", 1, a("bpm")), ("Offensive BPM", "+1", 1, a("obpm")), ("Defensive BPM", "+1", 1, a("dbpm")), ("Value over replacement (VORP)", "1", 1, a("vorp")),
        ("Win shares", "1", 1, a("ws")), ("Win shares per 48 minutes", "3", 1, a("ws_per_48")), ("Assist %", "%", 1, a("ast_pct")), ("Turnover %", "%", -1, a("tov_pct")), ("Rebound %", "%", 1, a("trb_pct")), ("Offensive rebound %", "%", 1, a("orb_pct")), ("Defensive rebound %", "%", 1, a("drb_pct")), ("Steal %", "%", 1, a("stl_pct")), ("Block %", "%", 1, a("blk_pct"))]
    SHO = [("Effective field goal %", "%", 1, aj("efg_pct", 100)), ("True shooting %", "%", 1, aj("ts_pct", 100)), ("True shooting, league average 100", "0", 1, aj("adj_ts_pct")), ("Points added by his shooting", "+1", 1, aj("ts_pts_added")), ("Average shot distance, feet", "1", 0, sh("avg_dist", 1)), ("3 pointers, share of shots", "%", 0, sh("pct_fga_fg3a")),
        ("Free throws per 100 shots", "1", 1, a("fta_per_fga_pct", 100)), ("2 pointers assisted %", "%", 0, sh("pct_ast_fg2")), ("3 pointers assisted %", "%", 0, sh("pct_ast_fg3")), ("Dunks made", "0", 1, sh("fg_dunk", 1)), ("Baskets with a foul", "0", 1, pb("and1s")), ("Own shots blocked", "0", -1, pb("own_shots_blk"))]
    Z = [("At the rim, 0-3 ft", "pct_fga_00_03", "fg_pct_00_03", 1), ("3-10 ft", "pct_fga_03_10", "fg_pct_03_10", .7), ("10-16 ft", "pct_fga_10_16", "fg_pct_10_16", .7), ("16 ft to the 3 point line", "pct_fga_16_xx", "fg_pct_16_xx", .5), ("All 3 pointers", "pct_fga_fg3a", "fg_pct_fg3a", 2)]
    corner = lambda i: (x(i, "shooting", "pct_fga_fg3a", 100) or 0) * (x(i, "shooting", "pct_fg3a_corner3") or 0)
    r1, r2 = ranked(A, ADV, quals), ranked(A, SHO, quals); zs = [(n, "%", 1, sh(f), many(s_, need)) for n, s_, f, need in Z] + [("Corner 3 pointers", "%", 1, sh("fg_pct_corner3"), lambda i: fga[i] * corner(i) / 100 >= .5 * top)]
    rz = ranked(A, zs, quals); share = [sh(s_) for _, s_, _, _ in Z] + [corner]
    out = {i: {"adv": r1[i], "shoot": r2[i], "zones": [[None if share[k](i) is None else round(share[k](i), 1), *rz[i][k]] for k in range(len(zs))]} for i in A}
    d = {"cats": {"adv": [c[:3] for c in ADV], "shoot": [c[:3] for c in SHO], "zones": [c[0] for c in zs]}, "players": out}
    f = os.path.join(ROOT, "data", "advanced.json"); json.dump(d, open(f, "w"), separators=(",", ":")); print("advanced:", len(out), "players", len(quals), "ranked", os.path.getsize(f) // 1024, "KB")


SH = {}                                                                    # shots of the season from the hub's own game log
F = {k: n for n, k in enumerate(hub["logFields"])}
for r in hub["log"]: SH.setdefault(r[F["id"]], [0])[0] += r[F["fga"]]
if len(sys.argv) > 1: build(json.load(open(sys.argv[1]))); sys.exit()
P = {n: page(n) for n in ("advanced", "per_poss", "shooting", "adj_shooting", "play-by-play")}
ids = {}
for p in hub["players"]: ids.setdefault(norm(p["name"]), p["id"])
if "ronald holland" in ids: ids["ron holland"] = ids["ronald holland"]
if min(map(len, P.values())) < 200: sys.exit("pages incomplete, keeping the old file")
A = {ids[norm(n)]: {k: P[k].get(n, {}) for k in P} for n in P["advanced"] if norm(n) in ids}
print("not matched:", [n for n in P["advanced"] if norm(n) not in ids]); build(A)
