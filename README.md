# NBA Hub

Schedule, team matchups, defence vs position, injuries and every player's game log for the NBA season. Data from ESPN's public feed. Unofficial fan site.

## Tabs
- **Schedule**: one day's slate at a time (US date, times in your time zone), or one team's full season (tap a team chip). Tap a game to open its matchup.
- **Matchup**: Game prop check (handicap cover and over/under rates per team), team stat comparison with ranks out of 30, defence vs position (what each side allows to Guards, Forwards and Centers), and each player's PTS / REB / AST / 3PM next to the opponent's rank against his position. Injured players are flagged.
- **Player Stats**: Hit rate ranking (who went over a prop line most often, by team / position / last 5 or 10) and every player's game log. Tap a name for his card.
- **Injuries**: ESPN's injury report (status, injury, estimated return) for all 30 teams, with each player's season averages.

## Updates (GitHub Actions)
- **Morning update** (`morning.yml`, 08:34 UTC daily): loads last night's box scores, refreshes injuries on game days and saves today's first tip-off.
- **Update injuries** (`update-injuries.yml`): every afternoon/evening a quick check pulls the injury report again in the 100 minutes before the first tip-off. Also runnable by hand.
- **Update NBA data** (`update-data.yml`): manual full refresh of schedule and stats.

Game days are US Eastern dates (`scripts/auto.py`). After changing `style.css` or `app.js`, run `scripts/bump_version.sh` so browsers fetch the new files.

## Closing lines
Past meetings judge every game by its own closing spread and total. Sources: kyleskom/NBA-Machine-Learning-Sports-Betting (2007-08 to Jan 2026), gaps from TK-Problem/Interesting_Sport_Stats (OddsPortal), then ESPN (`scripts/update_lines.py`, also run with the daily stats). No lines before 2007-08.
