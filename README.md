# BYU WBB Analytics

Shot zones, shooter tags and best lineups for BYU women's basketball and every Big 12 opponent, rebuilt from ESPN play-by-play.

- **Site:** https://calvertem.github.io/byu-dashboard/
- **Updates:** automatically every morning. To update right after a game: Actions tab → Update stats → Run workflow.

## Files

| File | What it does |
|---|---|
| `index.html` | Shot zones page |
| `lineups.html` | Best lineups page |
| `big12.html` | Big 12 page: one circle per school, opening that school's shot zones and lineups |
| `config.json` | Season and team settings, including each player's court position (1 = point guard … 5 = center) |
| `scripts/update.py` | Downloads new games from ESPN for every school in `config.json` and rebuilds `data/<school>.json` and `data/teams.json` |
| `data/<school>.json` | The stats the pages show, for the whole season and the last 5 games (written by the update) |
| `data/teams.json` | The list of schools for the Big 12 page |
| `data/games/<school>/` | A small summary of each game, so each update only downloads new games |
| `.github/workflows/update.yml` | The daily update |

## Changing a player's position

In `config.json`, under `positions`, list the spots a player can play, most likely first. For example `"Prasayus Notoa": [4, 5]` puts her at the 4 when possible and the 5 otherwise. Players not listed are placed from ESPN's guard/forward label.

## Next season

In `config.json`, change `label` (for example `"2027–28"`) and `espn_season` (ESPN names a season by the year it ends, so 2027–28 is `2028`).

## Adding a team later

Add another entry to `teams` in `config.json` with its ESPN team id, a short `slug` and its name. Its stats are saved to `data/<slug>.json`, and its pages open with `?team=<slug>` at the end of the address.

## Shooter tags

Each player gets a suggested tag for the scouting assistant, worked out from the games shown (season or last 5). 3-point frequency = 3-point attempts ÷ all shots.

| Tag | Rule |
|---|---|
| Green = Shooter | 20+ 3PA for the season (10+ for the last 5) and either 3P% of 35%+ or more threes than twos. *Watch percentage = under 30% |
| Yellow = Driver | Everyone who isn't green, red or gray: takes enough threes to respect, but scores mostly inside the arc |
| Red = Non-shooter | Fewer than 10 3PA, or under 30% of her shots are threes and she makes under 30% |
| Gray = Needs more info | Fewer than 20 shots in the games shown (checked first) |

To change the cutoffs, edit `shooterTag` in `index.html`. "Last 5 games" is set by `recent_games` in `config.json`.
