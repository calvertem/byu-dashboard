"""Pull a team's games from ESPN and rebuild the dashboard data.

Run from the repository root:   python scripts/update.py
Reads config.json, writes data/<team>.json, and keeps a small summary of every game in
data/games/<team>/ so each run only downloads games it hasn't seen yet.
"""
import json, math, os, sys, time, itertools, urllib.request
from datetime import datetime, timezone, timedelta

BASE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAT_FIELDS = ['secs', 'pts', 'fga', 'fgm', 'fg3a', 'fg3m', 'fta', 'ftm', 'oreb', 'dreb', 'tov', 'ast', 'stl', 'blk', 'pf']
ZONES = ['rim', 'paint', 'mid', 'c3L', 'w3L', 't3', 'w3R', 'c3R']


# ---------------------------------------------------------------- downloads
def get_json(url):
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (team stats dashboard)'})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode('utf-8'))
            time.sleep(0.15)
            return data
        except Exception as e:  # network hiccup: wait and retry
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'Could not download {url}: {last}')


# ---------------------------------------------------------------- one game
def clock_secs(s):
    s = str(s)
    if ':' in s:
        m, x = s.split(':')
        return int(m) * 60 + float(x)
    return float(s)


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def blank():
    return {f: 0 for f in STAT_FIELDS}


def athlete_ids(p):
    return [x['athlete']['id'] for x in (p.get('participants') or []) if (x.get('athlete') or {}).get('id')]


def shot_value(p):
    sv = p.get('scoreValue')
    if sv in (2, 3):
        return sv
    return 3 if 'three point' in (p.get('text') or '').lower() else 2


def zone(sv, x, y):
    """ESPN court coordinates are in feet with the basket near (25, 1.5)."""
    dx, dy = x - 25, y - 1.5
    d = math.hypot(dx, dy)
    ang = math.degrees(math.atan2(dx, max(dy, 0.01)))
    if sv == 2:
        if d < 5:
            return 'rim'
        if abs(dx) <= 6 and dy <= 13.75:
            return 'paint'
        return 'mid'
    if y <= 7:
        return 'c3L' if dx < 0 else 'c3R'
    if abs(ang) <= 25:
        return 't3'
    return 'w3L' if dx < 0 else 'w3R'


def rebuild_lineups(summary, team_id):
    """Credit every play and every second of game clock to the five players on the floor."""
    plays = summary.get('plays', [])
    box = next(t for t in summary['boxscore']['players'] if t['team']['id'] == team_id)
    athletes = box['statistics'][0]['athletes']
    starters = [a['athlete']['id'] for a in athletes if a.get('starter')]
    rows, on_secs = {}, {}
    bad_periods, bad_secs = 0, 0.0
    prev_end = list(starters)
    for per in sorted({p['period']['number'] for p in plays}):
        pp = [p for p in plays if p['period']['number'] == per]
        first = {}
        for p in pp:
            if (p.get('team') or {}).get('id') != team_id:
                continue
            is_sub = p['type']['text'] == 'Substitution'
            sub_in = is_sub and 'subbing in' in p.get('text', '')
            for i in athlete_ids(p):
                if i not in first:
                    first[i] = ('in' if sub_in else 'out') if is_sub else 'ev'
        if per == 1:
            on = dict.fromkeys(starters)
        else:
            on = dict.fromkeys(i for i in first if first[i] != 'in')
            for i in prev_end:
                if len(on) >= 5:
                    break
                if i not in first:
                    on[i] = None
            if len(on) > 5:
                # ESPN missed a substitution. Drop players who weren't on the floor at the end of the last
                # period, starting with anyone whose "subbing in" shows up later, then the latest to appear.
                order = {}
                for n, p in enumerate(pp):
                    if (p.get('team') or {}).get('id') == team_id:
                        for i in athlete_ids(p):
                            order.setdefault(i, n)
                subs_in_later = {athlete_ids(p)[0] for p in pp if p['type']['text'] == 'Substitution'
                                 and (p.get('team') or {}).get('id') == team_id and 'subbing in' in p.get('text', '') and athlete_ids(p)}
                extras = sorted((i for i in on if i not in prev_end), key=lambda i: (i not in subs_in_later, -order.get(i, 0)))
                for i in extras:
                    if len(on) <= 5:
                        break
                    on.pop(i)
        if len(on) != 5:
            bad_periods += 1
        last = 600 if per <= 4 else 300
        for p in pp:
            t = clock_secs(p['clock']['displayValue'])
            elapsed = max(0.0, last - t)
            last = t
            key = '-'.join(sorted(on)) if len(on) == 5 else 'BAD'
            R = rows.setdefault(key, {'B': blank(), 'O': blank()})
            R['B']['secs'] += elapsed
            if key == 'BAD':
                bad_secs += elapsed
            else:
                for i in on:
                    on_secs[i] = on_secs.get(i, 0) + elapsed
            tm = (p.get('team') or {}).get('id')
            side = 'B' if tm == team_id else ('O' if tm else None)
            ids = athlete_ids(p)
            ty = p['type']['text']
            if ty == 'Substitution' and tm == team_id:
                if ids:
                    if 'subbing in' in p.get('text', ''):
                        on[ids[0]] = None
                    else:
                        on.pop(ids[0], None)
                continue
            if not side:
                continue
            S = R[side]
            if p.get('shootingPlay'):
                sv = p.get('scoreValue', 0)
                if sv == 1 or ty == 'MadeFreeThrow':
                    S['fta'] += 1
                    if p.get('scoringPlay'):
                        S['ftm'] += 1
                else:
                    S['fga'] += 1
                    if sv == 3:
                        S['fg3a'] += 1
                    if p.get('scoringPlay'):
                        S['fgm'] += 1
                        if sv == 3:
                            S['fg3m'] += 1
                        if len(ids) > 1:
                            S['ast'] += 1
                if p.get('scoringPlay'):
                    S['pts'] += sv
            elif ty == 'Offensive Rebound':
                S['oreb'] += 1
            elif ty == 'Defensive Rebound':
                S['dreb'] += 1
            elif 'Turnover' in ty:
                S['tov'] += 1
            elif ty == 'Steal':
                S['stl'] += 1
            elif ty == 'Block Shot':
                S['blk'] += 1
            elif 'Foul' in ty:
                S['pf'] += 1
        prev_end = list(on)
    return rows, on_secs, bad_periods, bad_secs


def summarize_game(summary, team_id):
    """Everything the dashboard needs from one game, in a small file."""
    comp = summary['header']['competitions'][0]
    us = next(c for c in comp['competitors'] if c['team']['id'] == team_id)
    them = next(c for c in comp['competitors'] if c['team']['id'] != team_id)
    box = next(t for t in summary['boxscore']['players'] if t['team']['id'] == team_id)['statistics'][0]
    players = {}
    for a in box['athletes']:
        ath = a['athlete']
        players[ath['id']] = dict(name=ath['displayName'], no=ath.get('jersey') or '', pos=(ath.get('position') or {}).get('abbreviation', ''),
                                  photo=(ath.get('headshot') or {}).get('href'), mins=to_float((a.get('stats') or ['0'])[0]))
    rows, on_secs, bad_periods, bad_secs = rebuild_lineups(summary, team_id)
    shots = []
    for p in summary.get('plays', []):
        if (p.get('team') or {}).get('id') != team_id or not p.get('shootingPlay'):
            continue
        if p.get('scoreValue') == 1 or p['type']['text'] == 'MadeFreeThrow':
            continue
        ids = athlete_ids(p)
        c = p.get('coordinate') or {}
        x, y = c.get('x'), c.get('y')
        ok = x is not None and y is not None and 0 <= x <= 50 and -10 <= y <= 60
        shots.append([ids[0] if ids else None, shot_value(p), 1 if p.get('scoringPlay') else 0, x if ok else None, y if ok else None])
    pts_b = sum(r['B']['pts'] for r in rows.values())
    pts_o = sum(r['O']['pts'] for r in rows.values())
    final = (int(to_float(us.get('score'))), int(to_float(them.get('score'))))
    diffs = [abs(players[i]['mins'] - on_secs.get(i, 0) / 60) for i in players]
    return dict(
        id=summary['header']['id'], date=comp.get('date', '')[:10], opponent=them['team']['displayName'],
        site='Neutral' if comp.get('neutralSite') else ('Home' if us.get('homeAway') == 'home' else 'Away'),
        score=list(final), players=players, shots=shots,
        stints={k: [R['B'][f] for f in STAT_FIELDS] + [R['O'][f] for f in STAT_FIELDS] for k, R in rows.items()},
        check=dict(score_matches=(pts_b, pts_o) == final, periods_without_5=bad_periods, secs_without_5=round(bad_secs, 1),
                   max_minutes_gap=round(max(diffs), 2) if diffs else 0))


# ---------------------------------------------------------------- season totals
def possessions(s):
    return s['fga'] + 0.44 * s['fta'] - s['oreb'] + s['tov']


def rate(B, O):
    pB, pO = possessions(B), possessions(O)
    poss = (pB + pO) / 2
    if poss <= 0:          # a lineup that was only on the floor for free throws or a timeout
        return None
    return dict(poss=poss, mins=B['secs'] / 60, pts=B['pts'], opp_pts=O['pts'],
                ortg=100 * B['pts'] / poss, drtg=100 * O['pts'] / poss,
                efg=(B['fgm'] + .5 * B['fg3m']) / B['fga'] if B['fga'] else 0,
                opp_efg=(O['fgm'] + .5 * O['fg3m']) / O['fga'] if O['fga'] else 0,
                tov=B['tov'] / pB if pB else 0, opp_tov=O['tov'] / pO if pO else 0,
                oreb=B['oreb'] / max(1, B['oreb'] + O['dreb']), dreb=B['dreb'] / max(1, B['dreb'] + O['oreb']),
                reb=(B['oreb'] + B['dreb']) / max(1, B['oreb'] + B['dreb'] + O['oreb'] + O['dreb']),
                ftr=B['fta'] / B['fga'] if B['fga'] else 0, opp_ftr=O['fta'] / O['fga'] if O['fga'] else 0)


def assign_spots(names, prefs):
    """Put five players on spots 1-5 so each is as close to her preferred spots as possible."""
    best, best_cost = None, None
    for perm in itertools.permutations(range(1, 6)):
        cost = 0
        for n, spot in zip(names, perm):
            pl = prefs[n]
            cost += pl.index(spot) if spot in pl else 10 + min(abs(spot - s) for s in pl)
        if best_cost is None or cost < best_cost:
            best, best_cost = perm, cost
    return dict(zip(names, best))


def default_prefs(info):
    pos = (info.get('pos') or '').upper()
    if pos == 'C':
        return [5, 4]
    if pos == 'F':
        return [4, 5, 3]
    return [2, 3, 1]


LOW = {'drtg', 'opp_efg', 'tov', 'opp_ftr'}
CATS = {'offense': ('ortg', ['efg', 'tov', 'oreb', 'ftr']),
        'defense': ('drtg', ['opp_efg', 'opp_tov', 'dreb', 'opp_ftr']),
        'rebounding': ('reb', ['oreb', 'dreb'])}


def build_window(games, top, info, team, season_cfg):
    """Shot zones and best lineups for one set of games (the whole season, or the last 5)."""
    games = sorted(games, key=lambda g: g['date'])
    # ---- shot zones
    team_z = {z: [0, 0] for z in ZONES}
    pz, tot, wmins, gp = {}, {}, {}, {}
    for g in games:
        for pid, p in g['players'].items():
            wmins[pid] = wmins.get(pid, 0) + p['mins']
            gp[pid] = gp.get(pid, 0) + (1 if p['mins'] > 0 else 0)
        for pid, sv, made, x, y in g['shots']:
            t = tot.setdefault(pid, dict(fga=0, fgm=0, fg3a=0, fg3m=0))
            t['fga'] += 1; t['fgm'] += made
            if sv == 3:
                t['fg3a'] += 1; t['fg3m'] += made
            if x is None:
                continue
            z = zone(sv, x, y)
            team_z[z][0] += 1; team_z[z][1] += made
            pz.setdefault(pid, {zz: [0, 0] for zz in ZONES})
            pz[pid][z][0] += 1; pz[pid][z][1] += made
    shot_players = []
    for pid in top:
        i, t = info[pid], tot.get(pid, dict(fga=0, fgm=0, fg3a=0, fg3m=0))
        shot_players.append(dict(name=i['name'], mins=round(wmins.get(pid, 0)), games=gp.get(pid, 0),
                                 fga=t['fga'], fgm=t['fgm'], fg3a=t['fg3a'], fg3m=t['fg3m'],
                                 fg2a=t['fga'] - t['fg3a'], fg2m=t['fgm'] - t['fg3m'],
                                 z=[pz.get(pid, {}).get(z, [0, 0]) for z in ZONES], no=i.get('no', ''), pos=i.get('pos', ''),
                                 photo=i.get('photo')))
    # ---- lineups
    agg = {}
    team_B, team_O = blank(), blank()
    n = len(STAT_FIELDS)
    for g in games:
        for key, vals in g['stints'].items():
            if key == 'BAD':
                continue
            A = agg.setdefault(key, {'B': blank(), 'O': blank(), 'games': set()})
            A['games'].add(g['id'])
            for j, f in enumerate(STAT_FIELDS):
                A['B'][f] += vals[j]; A['O'][f] += vals[j + n]
                team_B[f] += vals[j]; team_O[f] += vals[j + n]
    team_r = rate(team_B, team_O)
    lo, hi, share = season_cfg.get('min_poss_start', 25), season_cfg.get('min_poss_full', 60), season_cfg.get('min_poss_share', 0.022)
    min_poss = int(min(hi, max(lo, round(share * team_r['poss'])))) if team_r else lo
    L = []
    for key, A in agg.items():
        r = rate(A['B'], A['O'])
        if r and r['poss'] >= min_poss:
            r['key'] = key; r['games'] = len(A['games']); L.append(r)
    overrides = team.get('positions', {})
    cats = {}
    for cat, (k, sup) in CATS.items():
        if not L:
            break
        srt = sorted(L, key=lambda r: r[k], reverse=k not in LOW)
        best = srt[0]
        pids = best['key'].split('-')
        names = [info[pid]['name'] for pid in pids]
        pinfo = {info[pid]['name']: info[pid] for pid in pids}
        prefs = {nm: overrides.get(nm) or default_prefs(pinfo[nm]) for nm in names}
        spots = assign_spots(names, prefs)

        def rank(key):
            vals = sorted((l[key] for l in L), reverse=key not in LOW)
            return vals.index(best[key]) + 1
        cats[cat] = dict(key=k, value=best[k], team=team_r[k], rank_of=len(L), poss=round(best['poss']), mins=round(best['mins']),
                         games=best['games'], pts=best['pts'], opp_pts=best['opp_pts'], net=best['ortg'] - best['drtg'],
                         players=sorted([dict(name=nm, spot=spots[nm], no=pinfo[nm].get('no', ''), pos=pinfo[nm].get('pos', ''),
                                              photo=pinfo[nm].get('photo')) for nm in names], key=lambda p: p['spot']),
                         second=(dict(names=[info[p]['name'].split()[-1] for p in srt[1]['key'].split('-')], value=srt[1][k]) if len(srt) > 1 else None),
                         support=[dict(k=s_, v=best[s_], team=team_r[s_], rank=rank(s_)) for s_ in sup])
    wins = sum(1 for g in games if g['score'][0] > g['score'][1])
    return dict(games=len(games), record=f'{wins}-{len(games) - wins}', no_pbp=sum(1 for g in games if not g['stints']),
                first_game=games[0]['date'] if games else None, last_game=games[-1]['date'] if games else None,
                opponents=[g['opponent'] for g in games],
                shots=dict(zones=ZONES, team=[team_z[z] for z in ZONES], total=sum(t['fga'] for t in tot.values()),
                           located=sum(v[0] for v in team_z.values()), players=shot_players),
                lineups=dict(cats=cats, qualified=len(L), min_poss=min_poss, total_lineups=len(agg),
                             team_poss=round(team_r['poss']) if team_r else 0))


def build_team(team, season_cfg, games, team_info=None):
    games = sorted(games, key=lambda g: g['date'])
    # latest info for each player (number, photo) and season minutes
    info, mins, shot_takers = {}, {}, set()
    for g in games:
        for pid, p in g['players'].items():
            info[pid] = {**info.get(pid, {}), **{k: v for k, v in p.items() if v not in (None, '')}}
            mins[pid] = mins.get(pid, 0) + p['mins']
        shot_takers.update(s[0] for s in g['shots'])
    top = [pid for pid, _ in sorted(mins.items(), key=lambda kv: -kv[1]) if pid in shot_takers][:team.get('shot_players', 8)]
    windows = {'season': build_window(games, top, info, team, season_cfg)}
    last_n = season_cfg.get('recent_games', 5)
    charted = [g for g in games if g['stints']]           # games ESPN has play-by-play for
    windows['last5'] = build_window(charted[-last_n:], top, info, team, season_cfg)
    ti = team_info or {}
    season_w = windows['season']
    return dict(
        team=dict(id=team['id'], name=team['name'], slug=team['slug'], full=ti.get('full', team['name']),
                  abbr=ti.get('abbr', team['name'][:4].upper()), color=ti.get('color', '0062b8'), alt=ti.get('alt', 'ffffff')),
        season=season_cfg['label'], recent_games=last_n,
        updated=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        games=season_w['games'], record=season_w['record'], last_game=season_w['last_game'],
        windows=windows,
        checks=[dict(date=g['date'], opponent=g['opponent'], no_pbp=not g['stints'], **g['check']) for g in games])


# ---------------------------------------------------------------- run
def update_team(team, season_cfg, fetch=get_json, refetch_days=3):
    tid, slug = team['id'], team['slug']
    try:
        t = fetch(f"{BASE}/teams/{tid}").get('team', {})
        team_info = dict(full=t.get('displayName'), abbr=t.get('abbreviation'), color=t.get('color'), alt=t.get('alternateColor'))
        team_info = {k: v for k, v in team_info.items() if v}
    except Exception:
        team_info = None
    gdir = os.path.join(ROOT, 'data', 'games', slug)
    os.makedirs(gdir, exist_ok=True)
    events = []
    for st in (2, 3):
        sched = fetch(f"{BASE}/teams/{tid}/schedule?season={season_cfg['espn_season']}&seasontype={st}")
        for e in sched.get('events', []):
            if (e['competitions'][0].get('status') or {}).get('type', {}).get('completed'):
                events.append(e)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=refetch_days)).strftime('%Y-%m-%d')
    games, new = [], 0
    for e in events:
        path = os.path.join(gdir, f"{e['id']}.json")
        recent = e.get('date', '')[:10] >= cutoff      # ESPN sometimes fixes a game a day or two later
        if os.path.exists(path) and not recent:
            with open(path) as f:
                games.append(json.load(f))
            continue
        try:
            g = summarize_game(fetch(f"{BASE}/summary?event={e['id']}"), tid)
        except Exception as err:   # ESPN sometimes has no play-by-play for a game
            print(f"  skipped game {e['id']} ({e.get('date', '')[:10]}): {err}")
            continue
        with open(path, 'w') as f:
            json.dump(g, f, separators=(',', ':'))
        games.append(g)
        new += 1
    out = build_team(team, season_cfg, games, team_info)
    with open(os.path.join(ROOT, 'data', f'{slug}.json'), 'w') as f:
        json.dump(out, f, separators=(',', ':'))
    bad = [c for c in out['checks'] if not c['score_matches'] and not c['no_pbp']]
    no_pbp = [c for c in out['checks'] if c['no_pbp']]
    w = out['windows']['season']
    print(f"{team['name']}: {len(games)} games ({new} downloaded), record {out['record']}, "
          f"{w['shots']['total']} shots, {w['lineups']['qualified']} lineups with {w['lineups']['min_poss']}+ possessions"
          + (f", {len(bad)} game(s) whose rebuilt score doesn't match" if bad else '')
          + (f", {len(no_pbp)} game(s) with no play-by-play on ESPN" if no_pbp else ''))
    return out


def main():
    with open(os.path.join(ROOT, 'config.json')) as f:
        cfg = json.load(f)
    failed = []
    for team in cfg['teams']:
        try:
            update_team(team, cfg['season'])
        except Exception as e:  # one school's problem shouldn't stop the others
            failed.append(team['name'])
            print(f"WARNING: {team['name']} wasn't updated this time: {e}")
    write_team_list(cfg)
    if len(failed) == len(cfg['teams']):
        sys.exit('No team could be updated.')


def write_team_list(cfg):
    """data/teams.json: one line per school for the conference page."""
    rows = []
    for team in cfg['teams']:
        path = os.path.join(ROOT, 'data', f"{team['slug']}.json")
        if not os.path.exists(path):
            continue
        with open(path) as f:
            d = json.load(f)
        rows.append(dict(slug=team['slug'], **{k: d['team'].get(k) for k in ('name', 'full', 'abbr', 'color', 'alt')},
                         record=d['record'], games=d['games'], last_game=d['last_game'], updated=d['updated']))
    with open(os.path.join(ROOT, 'data', 'teams.json'), 'w') as f:
        json.dump(dict(conference=cfg.get('conference', ''), season=cfg['season']['label'], home=cfg.get('home', 'byu'), teams=rows), f, separators=(',', ':'))


if __name__ == '__main__':
    main()
