# BYU WBB Analytics

Shot zones and best lineups for BYU women's basketball, rebuilt from ESPN play-by-play.

- **Site:** https://calvertem.github.io/byu-dashboard/
- **Updates:** automatically every morning. To update right after a game: Actions tab → Update stats → Run workflow.

## Files

| File | What it does |
|---|---|
| `index.html` | Shot zones page |
| `lineups.html` | Best lineups page |
| `config.json` | Season and team settings, including each player's court position (1 = point guard … 5 = center) |
| `scripts/update.py` | Downloads new games from ESPN and rebuilds `data/byu.json` |
| `data/byu.json` | The stats the pages show (written by the update) |
| `data/games/byu/` | A small summary of each game, so each update only downloads new games |
| `.github/workflows/update.yml` | The daily update |

## Changing a player's position

In `config.json`, under `positions`, list the spots a player can play, most likely first. For example `"Prasayus Notoa": [4, 5]` puts her at the 4 when possible and the 5 otherwise. Players not listed are placed from ESPN's guard/forward label.

## Next season

In `config.json`, change `label` (for example `"2027–28"`) and `espn_season` (ESPN names a season by the year it ends, so 2027–28 is `2028`).

## Adding a team later

Add another entry to `teams` in `config.json` with its ESPN team id, a short `slug` and its name. Its stats are saved to `data/<slug>.json`, and its pages open with `?team=<slug>` at the end of the address.
