#!/usr/bin/env python3
"""videos_sync.py üçün testlər (şəbəkə lazım deyil): python3 _dev/test_videos_sync.py"""
import datetime
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import videos_sync as vs  # noqa: E402

SAMPLE = '''window.VIDEO_CHANNEL = 'https://www.youtube.com/@cavadmikayil/courses';

window.VIDEO_COURSES = [
    {
        id: "monitoring",
        title: "Monitoring",
        desc: "Təsvir",
        icon: "activity",
        playlist: "https://www.youtube.com/playlist?list=PLmon",
        lessons: ["server-monitoring"],
        videos: [
            { id: "AAAAAAAAAAA", title: "PRTG 1" },
            { id: "BBBBBBBBBBB", title: "PRTG 2" },
        ]
    },
    {
        id: "voip",
        title: "VoIP",
        desc: "",
        icon: "phone",
        playlist: "https://www.youtube.com/playlist?list=PLvoip",
        lessons: [],
        videos: [
            { id: "VVVVVVVVVVV", title: "3CX \\"PBX\\"" },
        ]
    },
];
'''

RSS = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
 <title>Monitoring</title>
 <entry><yt:videoId>CCCCCCCCCCC</yt:videoId><title>Zabbix 2 \U0001F525</title><published>2026-12-02T10:00:00+00:00</published></entry>
 <entry><yt:videoId>BBBBBBBBBBB</yt:videoId><title>PRTG 2</title><published>2026-01-02T10:00:00+00:00</published></entry>
 <entry><yt:videoId>DDDDDDDDDDD</yt:videoId><title>Zabbix 1</title><published>2026-11-20T10:00:00+00:00</published></entry>
</feed>'''

PAGE = ('<html><script>var ytInitialData = ' + json.dumps({'contents': {'x': [
    {'playlistVideoRenderer': {'videoId': 'AAAAAAAAAAA', 'title': {'runs': [{'text': 'PRTG 1'}]}}},
    {'playlistVideoRenderer': {'videoId': 'DDDDDDDDDDD', 'title': {'runs': [{'text': 'Zabbix '}, {'text': '1'}]}}},
    {'playlistVideoRenderer': {'videoId': 'BBBBBBBBBBB', 'title': {'simpleText': 'PRTG 2'}}},
]}, 'metadata': {'playlistMetadataRenderer': {'title': 'Monitoring'}}}) + ';</script></html>')


class Parse(unittest.TestCase):
    def test_courses_and_roundtrip(self):
        cs = vs.parse_courses(SAMPLE)
        self.assertEqual([c['id'] for c in cs], ['monitoring', 'voip'])
        self.assertEqual(cs[0]['list'], 'PLmon')
        self.assertEqual(cs[1]['videos'], [('VVVVVVVVVVV', '3CX "PBX"')])
        for c in cs:
            self.assertEqual(SAMPLE[c['span'][0]:c['span'][1]], vs.render_videos(c['videos']))

    def test_real_file_roundtrip(self):
        text = vs.VIDEOS_JS.read_text(encoding='utf-8')
        cs = vs.parse_courses(text)
        self.assertEqual(len(cs), text.count('        videos: ['))
        for c in cs:
            self.assertTrue(c['list'])
            self.assertEqual(text[c['span'][0]:c['span'][1]], vs.render_videos(c['videos']))

    def test_rss(self):
        title, items = vs.parse_rss(RSS)
        self.assertEqual(title, 'Monitoring')
        self.assertEqual(items[0][:2], ('CCCCCCCCCCC', 'Zabbix 2'))   # emoji təmizlənir

    def test_page(self):
        title, items = vs.parse_playlist_page(PAGE)
        self.assertEqual(title, 'Monitoring')
        self.assertEqual(items, [('AAAAAAAAAAA', 'PRTG 1'), ('DDDDDDDDDDD', 'Zabbix 1'), ('BBBBBBBBBBB', 'PRTG 2')])

    def test_page_without_data(self):
        with self.assertRaises(ValueError):
            vs.parse_playlist_page('<html>consent</html>')


class Merge(unittest.TestCase):
    ex = [('A', 'a'), ('B', 'b')]

    def test_unordered_appends(self):
        new, added, missing = vs.merge(self.ex, [('C', 'c'), ('B', 'B2')], False)
        self.assertEqual(new, [('A', 'a'), ('B', 'b'), ('C', 'c')])
        self.assertEqual(added, [('C', 'c')])
        self.assertEqual(missing, [('A', 'a')])

    def test_ordered_follows_source_keeps_titles(self):
        new, added, missing = vs.merge(self.ex, [('A', 'x'), ('C', 'c'), ('B', 'y')], True)
        self.assertEqual(new, [('A', 'a'), ('C', 'c'), ('B', 'b')])
        self.assertEqual(added, [('C', 'c')])
        self.assertEqual(missing, [])

    def test_missing_video_kept_not_deleted(self):
        new, _, missing = vs.merge(self.ex, [('A', 'a')], True)
        self.assertEqual(new, [('A', 'a'), ('B', 'b')])
        self.assertEqual(missing, [('B', 'b')])

    def test_no_change(self):
        new, added, missing = vs.merge(self.ex, list(self.ex), True)
        self.assertEqual((new, added, missing), (self.ex, [], []))


class Sync(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 4, 12, 0, 0, tzinfo=datetime.timezone.utc)

    @staticmethod
    def fetcher(data):
        def f(list_id, key, log):
            if list_id not in data:
                raise ValueError('şəbəkə')
            return data[list_id]
        return f

    def run_sync(self, data, **kw):
        return vs.sync(SAMPLE, None, None, log=lambda *_: None, fetcher=self.fetcher(data), now=self.NOW, **kw)

    def test_adds_new_videos_and_stamps(self):
        data = {'PLmon': ('Monitoring', [('AAAAAAAAAAA', 'PRTG 1'), ('BBBBBBBBBBB', 'PRTG 2'), ('DDDDDDDDDDD', 'Zabbix 1')], True, 'test'),
                'PLvoip': ('VoIP', [('VVVVVVVVVVV', 'x')], True, 'test')}
        out, rep = self.run_sync(data)
        self.assertEqual(rep['added'], [('monitoring', 'DDDDDDDDDDD', 'Zabbix 1')])
        self.assertIn('{ id: "DDDDDDDDDDD", title: "Zabbix 1" },', out)
        self.assertIn("window.VIDEO_SYNCED_AT = '2026-12-04T12:00:00Z';", out)
        self.assertIn('3CX \\"PBX\\"', out)              # toxunulmayan kurs dəyişmir
        cs = vs.parse_courses(out)                        # nəticə yenə düzgün parse olunur
        self.assertEqual(len(cs[0]['videos']), 3)

    def test_no_change_means_identical_text(self):
        data = {'PLmon': ('M', [('AAAAAAAAAAA', 'a'), ('BBBBBBBBBBB', 'b')], True, 't'),
                'PLvoip': ('V', [('VVVVVVVVVVV', 'v')], True, 't')}
        out, rep = self.run_sync(data)
        self.assertEqual(out, SAMPLE)
        self.assertEqual(rep['added'], [])

    def test_failed_playlist_is_reported_and_untouched(self):
        out, rep = self.run_sync({'PLvoip': ('V', [('VVVVVVVVVVV', 'v')], True, 't')})
        self.assertEqual(out, SAMPLE)
        self.assertEqual(len(rep['errors']), 1)

    def test_only_filter(self):
        data = {'PLmon': ('M', [('AAAAAAAAAAA', 'a'), ('BBBBBBBBBBB', 'b'), ('DDDDDDDDDDD', 'z')], True, 't')}
        out, rep = self.run_sync(data, only='monitoring')
        self.assertEqual(rep['checked'], 1)
        self.assertEqual(len(rep['added']), 1)

    def test_new_course_from_extra_playlist(self):
        orig = vs.load_config
        vs.load_config = lambda: {'extra_playlists': [{'list': 'PLnew', 'id': 'zabbix', 'icon': 'activity', 'desc': 'Zabbix kursu'}]}
        try:
            data = {'PLmon': ('M', [('AAAAAAAAAAA', 'a'), ('BBBBBBBBBBB', 'b')], True, 't'),
                    'PLvoip': ('V', [('VVVVVVVVVVV', 'v')], True, 't'),
                    'PLnew': ('Zabbix Dərsləri', [('ZZZZZZZZZZZ', 'Zabbix 1')], True, 't')}
            out, rep = self.run_sync(data)
        finally:
            vs.load_config = orig
        self.assertEqual(rep['new_courses'], [('zabbix', 'Zabbix Dərsləri', 1)])
        cs = vs.parse_courses(out)
        self.assertEqual([c['id'] for c in cs], ['monitoring', 'voip', 'zabbix'])
        self.assertEqual(cs[2]['list'], 'PLnew')
        self.assertTrue(out.rstrip().endswith('];'))


if __name__ == '__main__':
    unittest.main(verbosity=1)
