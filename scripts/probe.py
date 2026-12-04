import re, time, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8", "replace")
B = "https://www.basketball-reference.com"
s = get(B + "/international/euroleague/2027.html")
links = sorted(set(re.findall(r'href="(/international/teams/[^"]+)"', s)))
print(len(links), links[:6])
time.sleep(4)
if links:
    t = get(B + links[0]); print("team page", links[0], len(t))
    print(re.findall(r'<table[^>]*id="([^"]+)"', t)[:12]); print(re.findall(r'data-stat="pos"[^>]*>([^<]*)<', t)[:12])
    print(re.findall(r'data-stat="player"[^>]*><a[^>]*>([^<]*)<', t)[:8])
time.sleep(4)
s = get(B + "/teams/BOS/2027_start.html"); i = s.index('id="starting_lineups_po0"'); t = s[i:i + 8000]
for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S)[1:4]:
    print(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '|', r))[:500])
