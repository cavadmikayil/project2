#!/usr/bin/env python3
"""YouTube playlist-lərini oxuyub assets/videos.js-ə yeni videoları əlavə edir.

İstifadə (repo kökündən):
    python3 _dev/videos_sync.py              # videos.js-i yeniləyir
    python3 _dev/videos_sync.py --dry-run    # yalnız nəyin dəyişəcəyini göstərir, fayla yazmır
    python3 _dev/videos_sync.py --only monitoring   # yalnız bir kurs (id və ya playlist ID)

Hər kurs üçün mənbə (ilk işləyən götürülür):
    1. YouTube Data API — YT_API_KEY mühit dəyişəni varsa (tam və dəqiq sıra, ən etibarlısı)
    2. Playlist səhifəsi — açarsız, sıra düzgün olur (ilk ~100 video)
    3. RSS — açarsız ehtiyat (YouTube yalnız 15 video qaytarır; sıra qarantiya olunmur)

Nə edir:
    * playlist-də olub videos.js-də olmayan videoları əlavə edir (mövcud adlara toxunmur);
    * mənbə sıranı dəqiq verirsə (API/səhifə), kursdakı sıranı playlist-ə uyğunlaşdırır;
    * videos.js-də olub playlist-də tapılmayan videoları SİLMİR — yalnız xəbərdarlıq edir;
    * _dev/video-sync.json-dakı "extra_playlists" və (API açarı + YT_CHANNEL_ID varsa) kanaldakı yeni
      playlist-lər üçün yeni kurs yaradır.
Ətraflı: _dev/VIDEO-SYNC.md
"""
import argparse
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
VIDEOS_JS = ROOT / 'assets' / 'videos.js'
CONFIG = pathlib.Path(__file__).resolve().parent / 'video-sync.json'

EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]')
UA = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36'
HIDDEN_TITLES = {'private video', 'deleted video'}

COURSE_RE = re.compile(
    r'(?P<head>    \{\n        id: (?P<id>"[^"\n]*"),\n(?:        [a-z]+: [^\n]*\n)*?'
    r'        playlist: "(?P<url>[^"\n]*)",\n(?:        [a-z]+: [^\n]*\n)*?)'
    r'        videos: \[\n(?P<body>.*?)        \]\n    \},\n', re.S)
VIDEO_RE = re.compile(r'\{ id: (?P<id>"[^"\n]*"), title: (?P<title>"(?:[^"\\\n]|\\.)*") \}')


def clean_title(s):
    return re.sub(r'\s+', ' ', EMOJI.sub('', s or '')).strip()


def playlist_id(url):
    m = re.search(r'[?&]list=([\w-]+)', url or '')
    return m.group(1) if m else None


def http_get(url, headers=None, timeout=30):
    h = {'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.9', 'Cookie': 'CONSENT=YES+1; SOCS=CAI'}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


# ---- videos.js oxunması ---------------------------------------------------------------------

def parse_courses(text):
    """videos.js-dəki kursları qaytarır: id, list (playlist ID), videos [(id, title)] və body-nin yeri."""
    out = []
    for m in COURSE_RE.finditer(text):
        vids = [(json.loads(v.group('id')), json.loads(v.group('title'))) for v in VIDEO_RE.finditer(m.group('body'))]
        out.append({'id': json.loads(m.group('id')), 'list': playlist_id(m.group('url')), 'videos': vids,
                    'span': (m.start('body'), m.end('body'))})
    return out


def render_videos(vids):
    j = lambda s: json.dumps(s, ensure_ascii=False)
    return ''.join(f'            {{ id: {j(v)}, title: {j(t)} }},\n' for v, t in vids)


def render_course(cid, title, desc, icon, list_id, lessons, vids):
    j = lambda s: json.dumps(s, ensure_ascii=False)
    return ('    {\n'
            f'        id: {j(cid)},\n        title: {j(title)},\n        desc: {j(desc)},\n        icon: {j(icon)},\n'
            f'        playlist: {j("https://www.youtube.com/playlist?list=" + list_id)},\n'
            f'        lessons: {j(lessons)},\n        videos: [\n{render_videos(vids)}        ]\n    }},\n')


# ---- Mənbələr ----------------------------------------------------------------------------------

def parse_rss(xml_text):
    """YouTube playlist RSS → (playlist adı, [(video_id, ad, published)])."""
    ns = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015'}
    root = ET.fromstring(xml_text)
    title = (root.findtext('a:title', default='', namespaces=ns) or '').strip()
    items = []
    for e in root.findall('a:entry', ns):
        vid = e.findtext('yt:videoId', default='', namespaces=ns)
        if vid:
            items.append((vid, clean_title(e.findtext('a:title', default='', namespaces=ns)),
                          e.findtext('a:published', default='', namespaces=ns)))
    return title, items


def _walk(node, key, found):
    if isinstance(node, dict):
        if key in node:
            found.append(node[key])
        for v in node.values():
            _walk(v, key, found)
    elif isinstance(node, list):
        for v in node:
            _walk(v, key, found)


def _text(obj):
    if not isinstance(obj, dict):
        return ''
    if 'simpleText' in obj:
        return obj['simpleText']
    return ''.join(r.get('text', '') for r in obj.get('runs', []))


def parse_playlist_page(html):
    """Playlist səhifəsindəki ytInitialData → (playlist adı, [(video_id, ad)]) playlist sırası ilə."""
    m = re.search(r'ytInitialData\s*=\s*', html)
    if not m:
        raise ValueError('ytInitialData tapılmadı (YouTube səhifə formatı dəyişib və ya razılıq səhifəsi gəlib)')
    data, _ = json.JSONDecoder().raw_decode(html, m.end())
    rows = []
    _walk(data, 'playlistVideoRenderer', rows)
    items = [(r['videoId'], clean_title(_text(r.get('title')))) for r in rows if r.get('videoId')]
    meta = []
    _walk(data, 'playlistMetadataRenderer', meta)
    return (meta[0].get('title', '') if meta else ''), items


def api_get(path, params, key):
    q = urllib.parse.urlencode(dict(params, key=key))
    return json.loads(http_get(f'https://www.googleapis.com/youtube/v3/{path}?{q}'))


def fetch_api(list_id, key):
    items, token, title = [], None, ''
    t = api_get('playlists', {'part': 'snippet', 'id': list_id}, key).get('items', [])
    if t:
        title = t[0]['snippet'].get('title', '')
    while True:
        p = {'part': 'snippet', 'maxResults': 50, 'playlistId': list_id}
        if token:
            p['pageToken'] = token
        d = api_get('playlistItems', p, key)
        for it in d.get('items', []):
            sn = it['snippet']
            vt = clean_title(sn.get('title', ''))
            if vt.lower() in HIDDEN_TITLES:
                continue
            items.append((sn['resourceId']['videoId'], vt))
        token = d.get('nextPageToken')
        if not token:
            return title, items


def discover_api(channel_id, key):
    """Kanaldakı bütün playlist-lər: [(playlist ID, ad)]."""
    out, token = [], None
    while True:
        p = {'part': 'snippet', 'maxResults': 50, 'channelId': channel_id}
        if token:
            p['pageToken'] = token
        d = api_get('playlists', p, key)
        out += [(i['id'], i['snippet'].get('title', '')) for i in d.get('items', [])]
        token = d.get('nextPageToken')
        if not token:
            return out


def fetch_playlist(list_id, key, log):
    """(playlist adı, [(id, ad)], sıra_dəqiqdir, mənbə). Mənbələr uğursuz olarsa SystemExit yox, ValueError."""
    errors = []
    if key:
        try:
            t, items = fetch_api(list_id, key)
            return t, items, True, 'API'
        except (OSError, ValueError, KeyError) as e:
            errors.append(f'API: {e}')
    try:
        t, items = parse_playlist_page(http_get(f'https://www.youtube.com/playlist?list={list_id}&hl=en'))
        if items:
            return t, items, True, 'səhifə'
        errors.append('səhifə: video tapılmadı')
    except (OSError, ValueError) as e:
        errors.append(f'səhifə: {e}')
    try:
        t, rss = parse_rss(http_get(f'https://www.youtube.com/feeds/videos.xml?playlist_id={list_id}'))
        rss.sort(key=lambda x: x[2])   # köhnədən yeniyə — yeni videolar siyahının sonuna əlavə olunur
        return t, [(v, n) for v, n, _ in rss], False, 'RSS'
    except (OSError, ValueError, ET.ParseError) as e:
        errors.append(f'RSS: {e}')
    raise ValueError('; '.join(errors))


# ---- Birləşdirmə ---------------------------------------------------------------------------------

def merge(existing, fetched, ordered):
    """existing/fetched: [(id, ad)]. Qaytarır: (yeni siyahı, əlavə olunanlar, playlist-də tapılmayanlar)."""
    have = dict(existing)
    got = {v for v, _ in fetched}
    added = [(v, t or v) for v, t in fetched if v not in have]
    missing = [(v, t) for v, t in existing if v not in got]
    if ordered:
        new = [(v, have.get(v) or t or v) for v, t in fetched] + missing
    else:
        new = list(existing) + added
    return new, added, missing


def set_synced_at(text, stamp):
    line = f"window.VIDEO_SYNCED_AT = '{stamp}';"
    if 'window.VIDEO_SYNCED_AT' in text:
        return re.sub(r"window\.VIDEO_SYNCED_AT = '[^']*';", line, text)
    return re.sub(r"(window\.VIDEO_CHANNEL = '[^']*';\n)", lambda m: m.group(1) + line + '\n', text, count=1)


def load_config():
    if not CONFIG.exists():
        return {}
    return json.loads(CONFIG.read_text(encoding='utf-8'))


def slug(s, fallback):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:30] or fallback


def sync(text, key, channel, only=None, log=print, fetcher=fetch_playlist, discover=discover_api, now=None):
    """videos.js mətnini yeniləyir. Qaytarır: (yeni mətn, hesabat dict)."""
    cfg = load_config()
    ignore = set(cfg.get('ignore_playlists', []))
    courses = parse_courses(text)
    known = {c['list'] for c in courses}
    report = {'added': [], 'missing': [], 'errors': [], 'new_courses': [], 'checked': 0}
    edits = []   # (start, end, yeni mətn)

    for c in courses:
        if only and only not in (c['id'], c['list']):
            continue
        if not c['list'] or c['list'] in ignore:
            continue
        report['checked'] += 1
        try:
            _, items, ordered, src = fetcher(c['list'], key, log)
        except ValueError as e:
            report['errors'].append(f'{c["id"]}: {e}')
            log(f'  ! {c["id"]}: oxunmadı — {e}')
            continue
        new, added, missing = merge(c['videos'], items, ordered)
        log(f'  {c["id"]}: {len(items)} video ({src}), {len(added)} yeni' + (f', {len(missing)} playlist-də tapılmadı' if missing else ''))
        report['added'] += [(c['id'], v, t) for v, t in added]
        report['missing'] += [(c['id'], v, t) for v, t in missing]
        if new != c['videos']:
            edits.append((c['span'][0], c['span'][1], render_videos(new)))

    # Yeni kurslar: config-dəki extra_playlists + (API açarı və kanal ID-si varsa) kanaldakı playlist-lər
    wanted = {e['list']: e for e in cfg.get('extra_playlists', []) if e.get('list')}
    if key and channel and not only:
        try:
            for pid, ptitle in discover(channel, key):
                wanted.setdefault(pid, {'list': pid, 'title': ptitle})
        except (OSError, ValueError, KeyError) as e:
            report['errors'].append(f'kanal playlist-ləri: {e}')
            log(f'  ! kanal playlist-ləri oxunmadı — {e}')
    used = {c['id'] for c in courses}
    new_blocks = ''
    for pid, meta in wanted.items():
        if pid in known or pid in ignore or (only and only != pid):
            continue
        try:
            title, items, _, src = fetcher(pid, key, log)
        except ValueError as e:
            report['errors'].append(f'{pid}: {e}')
            log(f'  ! yeni playlist {pid} oxunmadı — {e}')
            continue
        if not items:
            continue
        cid = meta.get('id') or slug(title or meta.get('title', ''), pid[-8:].lower())
        while cid in used:
            cid += '-2'
        used.add(cid)
        title = meta.get('title') or title or cid
        new_blocks += render_course(cid, title, meta.get('desc', ''), meta.get('icon', 'circle-play'), pid,
                                    meta.get('lessons', []), items)
        report['new_courses'].append((cid, title, len(items)))
        log(f'  + yeni kurs: {cid} ({len(items)} video, {src})')

    for s, e, repl in sorted(edits, reverse=True):
        text = text[:s] + repl + text[e:]
    if new_blocks:
        i = text.rindex('];')
        text = text[:i] + new_blocks + text[i:]
    if edits or new_blocks:
        stamp = (now or datetime.datetime.now(datetime.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')
        text = set_synced_at(text, stamp)
    return text, report


def main(argv):
    ap = argparse.ArgumentParser(description='YouTube playlist-lərini assets/videos.js ilə sinxronlaşdırır')
    ap.add_argument('--dry-run', action='store_true', help='fayla yazma, yalnız göstər')
    ap.add_argument('--only', help='yalnız bu kurs (id və ya playlist ID)')
    args = ap.parse_args(argv)
    key = os.environ.get('YT_API_KEY', '').strip() or None
    channel = os.environ.get('YT_CHANNEL_ID', '').strip() or None
    text = VIDEOS_JS.read_text(encoding='utf-8')
    print(f'Mənbə: {"YouTube Data API" if key else "playlist səhifəsi / RSS (API açarı yoxdur)"}')
    new, rep = sync(text, key, channel, only=args.only)
    changed = new != text
    for cid, v, t in rep['added']:
        print(f'  + [{cid}] {v}  {t}')
    for cid, v, t in rep['missing']:
        print(f'  ? [{cid}] {v}  "{t}" playlist-də tapılmadı (silinmir — gizlədilib/silinib ola bilər)')
    print(f'Yoxlanan kurs: {rep["checked"]}, yeni video: {len(rep["added"])}, yeni kurs: {len(rep["new_courses"])}, '
          f'xəta: {len(rep["errors"])}')
    if changed and not args.dry_run:
        VIDEOS_JS.write_text(new, encoding='utf-8')
        print('assets/videos.js yeniləndi')
    gh = os.environ.get('GITHUB_OUTPUT')
    if gh:
        with open(gh, 'a', encoding='utf-8') as f:
            f.write(f'changed={"true" if changed and not args.dry_run else "false"}\n')
            f.write(f'added={len(rep["added"])}\n')
    # Bütün kurslar oxunmayıbsa (şəbəkə/format problemi) workflow qırmızı olsun ki, xəbər tutulsun
    if rep['checked'] and len(rep['errors']) >= rep['checked']:
        print('XƏTA: heç bir playlist oxunmadı', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
