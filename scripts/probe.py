import re, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = urllib.request.urlopen(urllib.request.Request("https://www.basketball-reference.com/teams/DET/2027.html", headers=UA), timeout=30).read().decode("utf-8", "replace")
i = s.find('id="pbp_stats"'); j = s.find("</table>", i); t = s[i:j]
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S); print(len(rows))
print(sorted(set(re.findall(r'data-stat="([^"]+)"', t))))
for r in rows[2:5]: print(re.sub(r"\s+"," ",r)[:900])
i = s.find('id="roster"'); j = s.find("</table>", i)
for r in re.findall(r"<tr[^>]*>(.*?)</tr>", s[i:j], re.S)[1:20]:
    m = re.search(r'>([^<]+)</a></td><td[^>]*data-stat="pos"[^>]*>([^<]*)<', r); print(m.groups() if m else '')
