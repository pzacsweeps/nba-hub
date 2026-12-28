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
    print(name, len(out), list(next(iter(out.values()), {}).items())); time.sleep(4); return out


P = {n: page(n) for n in ("advanced", "per_poss", "shooting", "adj_shooting", "play-by-play")}
ids = {}
for p in hub["players"]: ids.setdefault(norm(p["name"]), p["id"])
if min(map(len, P.values())) < 200: sys.exit("pages incomplete, keeping the old file")
out, miss = {}, []
for n in P["advanced"]:
    i = ids.get(norm(n))
    if not i: miss.append(n); continue
    out[i] = {k: P[k].get(n, {}) for k in P}
print(len(out), "matched, not matched:", miss)
json.dump(out, open(os.path.join(ROOT, "data", "advanced_all.json"), "w"))
