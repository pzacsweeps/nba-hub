import re, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
s = urllib.request.urlopen(urllib.request.Request("https://www.basketball-reference.com/teams/BOS/2027.html", headers=UA), timeout=30).read().decode("utf-8", "replace")
i = s.find('id="roster"'); j = s.find("</table>", i); t = s[i:j]
rows = re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S); print(len(rows)); print(rows[1][:700] if len(rows) > 1 else t[:1500])
