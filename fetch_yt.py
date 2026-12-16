"""Datos diarios de Shorts del nicho para DisciplinePaysYOU.
Usa la YouTube Data API v3 (clave en la variable de entorno YT_API_KEY).
Guarda data/latest.json, data/latest.md y una copia con fecha.
Cuota aproximada: ~600 unidades/día (de 10.000 gratis)."""
import json, os, re, statistics, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

KEY = os.environ.get('YT_API_KEY', '')
API = 'https://www.googleapis.com/youtube/v3/'
CHANNELS = ['@mindframeanim', '@SimplyAnimatedVisuals',
            'UC7BEmuXZn_Y3GHzdfhVP_7Q', 'UCDXxB62FfQTeDA4hrpuwwtA', 'UChshpjY-lyC-vPUh--m_eRw',
            'UCBs0Ew-Fpnp3yxeJpWWrNYQ', 'UCJOUFHuf10Jrvz5FQo0qAcg', 'UC75B96sZtg0x7MMx8cgpqtA',
            'UCrRTtJDPHA46ysVIEWP1Cow', 'UClQ4IJEyszxIVYf9ISDUgSg']
QUERIES = ['stickman motivation vs discipline vs obsession', 'ego vs discipline stickman',
           'which one are you stickman discipline', 'who survives motivation discipline obsession',
           'mindset stickman animation who escapes']
MAX_SHORT = 180            # segundos (los Shorts pueden durar hasta 3 min)
EXTRA_CHANNELS = 25        # canales nuevos que salen en las búsquedas
NOW = datetime.now(timezone.utc)


def get(endpoint, **params):
    params['key'] = KEY
    url = API + endpoint + '?' + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def secs(iso):
    m = re.match(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', iso or '')
    if not m: return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def videos(ids):
    out = []
    for i in range(0, len(ids), 50):
        r = get('videos', part='snippet,statistics,contentDetails', id=','.join(ids[i:i + 50]), maxResults=50)
        for it in r.get('items', []):
            sn, st = it['snippet'], it.get('statistics', {})
            out.append({'id': it['id'], 'title': sn['title'], 'channel': sn['channelTitle'], 'channelId': sn['channelId'],
                        'published': sn['publishedAt'], 'views': int(st.get('viewCount', 0)),
                        'seconds': secs(it['contentDetails'].get('duration')),
                        'url': f"https://www.youtube.com/shorts/{it['id']}"})
    return out


def channel_info(ref):
    kw = {'forHandle': ref} if ref.startswith('@') else {'id': ref}
    r = get('channels', part='snippet,contentDetails,statistics', **kw)
    if not r.get('items'): return None
    it = r['items'][0]
    return {'id': it['id'], 'title': it['snippet']['title'], 'uploads': it['contentDetails']['relatedPlaylists']['uploads'],
            'subs': int(it['statistics'].get('subscriberCount', 0) or 0)}


def channel_shorts(ch):
    r = get('playlistItems', part='contentDetails', playlistId=ch['uploads'], maxResults=50)
    ids = [x['contentDetails']['videoId'] for x in r.get('items', [])]
    return [v for v in videos(ids) if 0 < v['seconds'] <= MAX_SHORT]


def main():
    if not KEY: sys.exit('Falta la variable YT_API_KEY')
    chans, shorts, errors = {}, {}, []
    for ref in CHANNELS:
        try:
            ch = channel_info(ref)
            if ch: chans[ch['id']] = ch; shorts[ch['id']] = channel_shorts(ch)
            else: errors.append(f'canal no encontrado: {ref}')
        except Exception as e:
            errors.append(f'{ref}: {e}')
    after = (NOW - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%SZ')
    found = []
    for q in QUERIES:
        try:
            r = get('search', part='snippet', q=q, type='video', videoDuration='short', order='viewCount',
                    publishedAfter=after, maxResults=25)
            found += [x['id']['videoId'] for x in r.get('items', [])]
        except Exception as e:
            errors.append(f'búsqueda "{q}": {e}')
    found_v = videos(sorted(set(found)))
    new = []
    for v in found_v:
        if v['channelId'] not in chans and v['channelId'] not in new: new.append(v['channelId'])
    for cid in new[:EXTRA_CHANNELS]:
        try:
            ch = channel_info(cid)
            if ch: chans[cid] = ch; shorts[cid] = channel_shorts(ch)
        except Exception as e:
            errors.append(f'{cid}: {e}')
    allv = {v['id']: v for lst in shorts.values() for v in lst}
    for v in found_v:
        if 0 < v['seconds'] <= MAX_SHORT: allv.setdefault(v['id'], v)
    med = {cid: (statistics.median([v['views'] for v in lst]) if len(lst) >= 4 else None) for cid, lst in shorts.items()}
    rows = []
    for v in allv.values():
        pub = datetime.fromisoformat(v['published'].replace('Z', '+00:00')); days = (NOW - pub).total_seconds() / 86400
        m = med.get(v['channelId']); v['days_old'] = round(days, 1)
        v['channel_median'] = int(m) if m else None
        v['multiple'] = round(v['views'] / m, 2) if m else None
        v['passes_filter'] = days <= 14 and ((v['multiple'] or 0) >= 2 or v['views'] >= 100000)
        if days <= 30: rows.append(v)
    rows.sort(key=lambda v: (v['multiple'] or 0, v['views']), reverse=True)
    out = {'generated_utc': NOW.strftime('%Y-%m-%d %H:%M'), 'errors': errors,
           'channels': [{'id': c['id'], 'title': c['title'], 'subs': c['subs'], 'shorts_counted': len(shorts.get(c['id'], [])),
                         'median_views': int(med[c['id']]) if med.get(c['id']) else None} for c in chans.values()],
           'shorts_last_30_days': rows}
    os.makedirs('data', exist_ok=True)
    day = NOW.strftime('%Y-%m-%d')
    for p in ('data/latest.json', f'data/{day}.json'):
        with open(p, 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, indent=1)
    md = [f"# Shorts del nicho — {out['generated_utc']} UTC", '',
          'Ordenados por múltiplo sobre la mediana de su propio canal (últimos 30 días). ✅ = pasa el filtro (≤14 días y ≥2× o ≥100.000 vistas).', '',
          '| ✅ | Múltiplo | Vistas | Días | Título | Canal | URL |', '|---|---|---|---|---|---|---|']
    for v in rows[:60]:
        md.append(f"| {'✅' if v['passes_filter'] else ''} | {v['multiple'] if v['multiple'] else '—'}× | {v['views']:,} | {v['days_old']} | "
                  f"{v['title'].replace('|', '/')} | {v['channel'].replace('|', '/')} | {v['url']} |")
    md += ['', '## Medianas por canal', '', '| Canal | Suscriptores | Shorts contados | Mediana |', '|---|---|---|---|']
    for c in out['channels']: md.append(f"| {c['title']} | {c['subs']:,} | {c['shorts_counted']} | {c['median_views'] or '—'} |")
    if errors: md += ['', '## Errores', ''] + [f'- {e}' for e in errors]
    with open('data/latest.md', 'w', encoding='utf-8') as f: f.write('\n'.join(md) + '\n')
    print(f'{len(rows)} Shorts guardados, {len(chans)} canales, {len(errors)} errores')


if __name__ == '__main__':
    main()
