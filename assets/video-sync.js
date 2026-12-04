// Video Dərslər: YouTube playlist-lərini brauzerdə yoxlayıb yeni videoları tapır ("Yenilə" düyməsi).
// API açarı və server lazım deyil: hər playlist gizli YouTube pleyerində açılır, pleyer playlist-in video siyahısını
// (getPlaylist) verir, yeni videoların adları isə YouTube oEmbed-dən alınır.
//
// Diqqət: brauzerdə tapılan videolar yalnız bu brauzerin yaddaşında (localStorage) saxlanılır.
// Hamı üçün sayta əlavə etməyi GitHub Actions "Video sinxron" workflow-u edir (hər 6 saatdan bir) — _dev/VIDEO-SYNC.md.
(function () {
    'use strict';
    var KEY = 'edu-portal-video-sync';   // { at: ms, courses: { kursId: [{ id, title }] } }
    var EMOJI = /[\u{1F000}-\u{1FAFF}☀-➿⬀-⯿️]/gu;
    var SCAN_TIMEOUT = 20000;
    var CONCURRENCY = 2;

    function read() {
        try {
            var o = JSON.parse(localStorage.getItem(KEY) || 'null');
            if (o && typeof o === 'object' && o.courses && typeof o.courses === 'object') return o;
        } catch (e) { /* yaddaş əlçatan deyil */ }
        return { at: 0, courses: {} };
    }
    function write(o) { try { localStorage.setItem(KEY, JSON.stringify(o)); } catch (e) { /* yaddaş dolu/bağlıdır */ } }

    function clean(s) { return String(s || '').replace(EMOJI, '').replace(/\s+/g, ' ').trim(); }
    function playlistId(url) { var m = String(url || '').match(/[?&]list=([\w-]+)/); return m ? m[1] : null; }
    function videoId(v) { return typeof v === 'string' ? v : v && v.id; }

    // Əvvəl tapılmış videoları kurslara əlavə edir; artıq videos.js-də olanları (Actions əlavə edibsə) yaddaşdan silir
    function apply(courses) {
        var o = read(), changed = false, n = 0;
        Object.keys(o.courses).forEach(function (cid) {
            var c = courses.filter(function (x) { return x.id === cid; })[0];
            if (!c) { delete o.courses[cid]; changed = true; return; }
            c.videos = c.videos || [];
            var have = {};
            c.videos.forEach(function (v) { have[videoId(v)] = 1; });
            o.courses[cid] = o.courses[cid].filter(function (v) {
                if (have[v.id]) { changed = true; return false; }
                c.videos.push({ id: v.id, title: v.title });
                have[v.id] = 1; n++;
                return true;
            });
            if (!o.courses[cid].length) delete o.courses[cid];
        });
        if (changed) write(o);
        return n;
    }

    function loadYT() {
        return new Promise(function (resolve, reject) {
            if (window.YT && window.YT.Player) return resolve();
            if (!document.querySelector('script[src*="youtube.com/iframe_api"]')) {
                var s = document.createElement('script');
                s.src = 'https://www.youtube.com/iframe_api';
                s.onerror = function () { reject(new Error('iframe_api')); };
                document.head.appendChild(s);
            }
            var t0 = Date.now();
            var iv = setInterval(function () {
                if (window.YT && window.YT.Player) { clearInterval(iv); resolve(); }
                else if (Date.now() - t0 > 15000) { clearInterval(iv); reject(new Error('timeout')); }
            }, 200);
        });
    }

    // Playlist-in video ID-ləri (playlist sırası ilə) — gizli pleyer vasitəsilə
    function scanPlaylist(list) {
        return new Promise(function (resolve, reject) {
            var frame = document.createElement('iframe');
            var params = new URLSearchParams({ enablejsapi: '1', origin: location.origin, rel: '0', playsinline: '1' });
            frame.src = 'https://www.youtube.com/embed/videoseries?list=' + encodeURIComponent(list) + '&' + params;
            frame.title = 'Playlist yoxlanılır';
            frame.setAttribute('aria-hidden', 'true');
            frame.setAttribute('tabindex', '-1');
            frame.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
            var st = frame.style;
            st.position = 'fixed'; st.left = '-9999px'; st.top = '0'; st.width = '320px'; st.height = '240px'; st.border = '0';
            document.body.appendChild(frame);
            var player, poll, done = false;
            function finish(err, ids) {
                if (done) return;
                done = true;
                clearInterval(poll);
                try { if (player && player.destroy) player.destroy(); } catch (e) { /* pleyer artıq yoxdur */ }
                if (frame.parentNode) frame.parentNode.removeChild(frame);
                if (err) reject(err); else resolve(ids);
            }
            var timer = setTimeout(function () { finish(new Error('timeout')); }, SCAN_TIMEOUT);
            player = new YT.Player(frame, {
                events: {
                    onReady: function () {
                        poll = setInterval(function () {
                            var ids = player && player.getPlaylist && player.getPlaylist();
                            if (ids && ids.length) { clearTimeout(timer); finish(null, ids.slice()); }
                        }, 250);
                    },
                    onError: function (e) { clearTimeout(timer); finish(new Error('player ' + (e && e.data))); }
                }
            });
        });
    }

    function fetchTitle(v) {
        var url = 'https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + v);
        return fetch(url).then(function (r) { return r.ok ? r.json() : null; })
            .then(function (j) { return j && j.title ? clean(j.title) : null; })
            .catch(function () { return null; });
    }

    function pool(items, worker, n) {
        var i = 0;
        return Promise.all(Array.apply(null, Array(Math.min(n, items.length))).map(function () {
            return (function next() {
                if (i >= items.length) return Promise.resolve();
                var item = items[i++];
                return worker(item).then(next);
            })();
        }));
    }

    // Bütün kursları yoxlayır. onProgress({ done, total, course }) hər kursdan sonra çağırılır.
    // Qaytarır: { added: [{ course, id, title }], checked, failed: [kursId] }
    function run(courses, onProgress) {
        var targets = courses.filter(function (c) { return playlistId(c.playlist); });
        var res = { added: [], checked: 0, failed: [] }, done = 0;
        return loadYT().then(function () {
            return pool(targets, function (c) {
                return scanPlaylist(playlistId(c.playlist)).then(function (ids) {
                    var have = {};
                    (c.videos || []).forEach(function (v) { have[videoId(v)] = 1; });
                    var fresh = ids.filter(function (v) { return !have[v]; });
                    return Promise.all(fresh.map(function (v) {
                        return fetchTitle(v).then(function (t) { return { course: c.id, id: v, title: t || ('Video ' + v) }; });
                    }));
                }).then(function (found) {
                    res.checked++;
                    res.added = res.added.concat(found);
                    // Yaddaşdakı kurs obyektinə də əlavə et — eyni səhifədə təkrar yoxlama eyni videoları yenidən "tapmasın"
                    c.videos = c.videos || [];
                    found.forEach(function (a) { c.videos.push({ id: a.id, title: a.title }); });
                }, function () {
                    res.failed.push(c.id);
                }).then(function () {
                    done++;
                    if (onProgress) onProgress({ done: done, total: targets.length, course: c });
                });
            }, CONCURRENCY);
        }).then(function () {
            var o = read();
            res.added.forEach(function (a) {
                var list = o.courses[a.course] = o.courses[a.course] || [];
                if (!list.some(function (v) { return v.id === a.id; })) list.push({ id: a.id, title: a.title });
            });
            o.at = Date.now();
            write(o);
            return res;
        });
    }

    var restored = apply(window.VIDEO_COURSES || []);
    window.VideoSync = { run: run, restored: restored, lastRun: function () { return read().at || 0; } };
})();
