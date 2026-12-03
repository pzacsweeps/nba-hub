"""
Decides what the scheduled runs should update. Game days are US Eastern dates.

    python scripts/auto.py morning   -> once a day: reads yesterday's and today's
                                        ESPN scoreboards (2 small requests), saves
                                        today's first tip-off, says whether stats
                                        (last night's games) and injuries are due
    python scripts/auto.py pregame   -> afternoon/evening checks: is the first
                                        tip-off close? (no network call)
    python scripts/auto.py <injuries|stats> --mark <slot>

Inside GitHub Actions the decisions are written to $GITHUB_OUTPUT.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "data", "auto_state.json")
ET = ZoneInfo("America/New_York")

# GitHub runs scheduled checks late and sometimes only ~hourly, so the window is
# wide: any check in the 100 min before the first tip-off pulls the report, and a
# later check pulls it again if the last pull is 30+ min old.
PREGAME_FROM = timedelta(minutes=100)
PREGAME_REFRESH = timedelta(minutes=30)


def now():
    o = os.environ.get("AUTO_NOW")
    if o:
        return datetime.strptime(o, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            return json.load(f)
    return {}


def save_state(st):
    with open(STATE, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)


def slate(day):
    """Games of one Eastern date: list of (utc tip-off, completed)."""
    path = os.environ.get("AUTO_SCHEDULE")
    if path:
        with open(path) as f:
            data = json.load(f).get(day.isoformat(), [])
        return [(datetime.strptime(u, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc), c) for u, c in data]
    url = f"{API}?dates={day:%Y%m%d}&limit=100"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 nba-hub"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode("utf-8"))
    out = []
    for e in d.get("events", []):
        if (e.get("season") or {}).get("type") not in (2, 3):
            continue
        st = e["competitions"][0]["status"]["type"]
        out.append((datetime.strptime(e["date"][:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc),
                    bool(st.get("completed"))))
    return out


def emit(**kv):
    print(" ".join(f"{k}={v}" for k, v in kv.items()))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            for k, v in kv.items():
                f.write(f"{k}={str(v).lower() if isinstance(v, bool) else v}\n")


def save_today(st, today, games):
    tips = sorted(t for t, _ in games)
    st["today"] = {"date": today.isoformat(), "games": len(tips),
                   "firstTip": tips[0].strftime("%Y-%m-%dT%H:%M:%SZ") if tips else None}
    save_state(st)
    return st["today"]


def main():
    kind = sys.argv[1]
    st = load_state()
    t = now()
    today = t.astimezone(ET).date()

    if "--mark" in sys.argv:
        slot = sys.argv[sys.argv.index("--mark") + 1]
        for sl in slot.split(","):            # one pull can cover two slots, e.g. "pregame,evening"
            if kind == "injuries" and sl in ("morning", "pregame", "evening"):
                st.setdefault("injuries", {})[sl] = today.isoformat()
                if sl == "pregame":
                    st["injuries"]["pregameAt"] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        if kind == "stats" and slot.startswith("day-"):
            st.setdefault("stats", {})["day"] = slot[4:]
        st.setdefault("lastRun", {})[kind] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        save_state(st)
        print(f"marked {kind} {slot}")
        return

    if kind == "morning":
        yday = today - timedelta(days=1)
        last = slate(yday)
        tg = save_today(st, today, slate(today))
        have = st.get("stats", {}).get("day")
        if not last:
            s_due, why = False, f"no games on {yday}"
        elif have and have >= yday.isoformat():
            s_due, why = False, f"{yday} already loaded"
        elif not all(c for _, c in last):
            s_due, why = True, f"{yday}: {sum(c for _, c in last)}/{len(last)} games final (loading what is done)"
        else:
            s_due, why = True, f"{len(last)} games on {yday}"
        i_due = bool(tg["games"]) and st.get("injuries", {}).get("morning") != today.isoformat()
        print(f"stats: {why} | injuries: {str(tg['games']) + ' games today, first at ' + tg['firstTip'] if tg['games'] else 'no games today'}")
        emit(stats=s_due, day=f"day-{yday.isoformat()}", injuries=i_due)
        return

    if kind == "pregame":
        tg = st.get("today")
        if not tg or tg.get("date") != today.isoformat():
            tg = save_today(st, today, slate(today))   # morning run missed
        due, why = False, "no games today"
        if tg.get("firstTip"):
            first = datetime.strptime(tg["firstTip"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            last = st.get("injuries", {}).get("pregameAt")
            last = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if last else None
            if t >= first:
                why = f"first tip-off {first:%H:%M} UTC has passed"
            elif t < first - PREGAME_FROM:
                why = f"not yet (first tip-off {first:%H:%M} UTC)"
            elif last and first - last < PREGAME_FROM + PREGAME_REFRESH and t - last < PREGAME_REFRESH:
                why = f"pulled at {last:%H:%M} UTC, recent enough"
            else:
                due, why = True, f"first tip-off {first:%H:%M} UTC in {int((first - t).total_seconds() // 60)} min"
        # safety net: if the morning run was skipped, load last night's games here
        yday = (today - timedelta(days=1)).isoformat()
        have = st.get("stats", {}).get("day")
        s_due = not have or have < yday
        print(why + (f" | stats behind (last {have}), catching up" if s_due else ""))
        emit(due=due, stats=s_due, day=f"day-{yday}")
        return

    if kind == "tick":
        # Called every 15 min by an outside scheduler (cron-job.org). Decides everything:
        #  - morning (from 08:00 UTC): last night's stats, and injuries if there are games today
        #  - before EVERY tip-off: an injury pull 5-40 min before each distinct tip time,
        #    to catch game-time decisions (once per tip time)
        #  - evening (20:00-21:30 UK) on game days
        last_tips = slate(today)
        tips = sorted({k for k, done in last_tips if not done})
        yday = today - timedelta(days=1)
        have = st.get("stats", {}).get("day")
        stats_due, inj_due, slot, why = False, False, "none", []
        if t.hour >= 8:
            if not have or have < yday.isoformat():
                if slate(yday):
                    stats_due = True; why.append(f"stats for {yday}")
            if tips and st.get("injuries", {}).get("morning") != today.isoformat():
                inj_due, slot = True, "morning"; why.append("morning injuries")
        last = st.get("injuries", {}).get("pregameAt")
        last = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if last else None
        for k in tips:
            if k - timedelta(minutes=40) <= t < k - timedelta(minutes=5):
                if not last or last < k - timedelta(minutes=45):
                    inj_due, slot = True, "pregame"; why.append(f"pre-game for {k:%H:%M} UTC tip")
                else:
                    why.append(f"{k:%H:%M} UTC tip already covered at {last:%H:%M}")
                break
        # evening pull on game days: 20:00-21:30 UK, once (shares a pull with anything else due)
        uk = t.astimezone(ZoneInfo("Europe/London"))
        if tips and 20 * 60 <= uk.hour * 60 + uk.minute < 21 * 60 + 30 \
                and st.get("injuries", {}).get("evening") != today.isoformat():
            inj_due = True
            slot = "evening" if slot == "none" else slot + ",evening"
            why.append("evening injuries (20:00 UK)")
        nxt = [k for k in tips if k > t]
        print(" | ".join(why) or f"nothing due (next tip {nxt[0]:%H:%M} UTC)" if nxt or why else "nothing due")
        emit(stats=stats_due, day=f"day-{yday.isoformat()}", injuries=inj_due, slot=slot)
        return

    sys.exit(f"unknown command {kind}")


if __name__ == "__main__":
    main()
