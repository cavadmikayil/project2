# Video sinxron: YouTube → portal

YouTube-a yeni video yükləyəndə **Video Dərslər** səhifəsinin özü yenilənsin deyə üç mexanizm var. Üçü də eyni faylla — `assets/videos.js` — işləyir.

| # | Mexanizm | Kim üçün görünür | Nə vaxt işləyir |
|---|---|---|---|
| A | **GitHub Actions** — `.github/workflows/video-sync.yml` | **Hamı üçün** (sayta commit olunur) | Hər 6 saatdan bir, həmçinin əl ilə "Run workflow" |
| B | **"Yeni videoları yoxla" düyməsi** — `videos.html` + `assets/video-sync.js` | Yalnız düyməni basan brauzerdə | Düyməyə basanda, dərhal |
| C | **Lokal skript** — `python3 _dev/videos_sync.py` | Commit etsəniz hamı üçün | Əl ilə |

> **Niyə düymə hamı üçün sayta yaza bilmir?** GitHub Pages yalnız statik fayl verir — server kodu yoxdur. Brauzer repoya yaza bilməz (bunun üçün gizli token lazımdır, saytın içinə qoysaq hamı görər). Ona görə düymə tapdığı videoları **yalnız həmin brauzerdə** (localStorage) saxlayır, hamı üçün sayta isə A mexanizmi əlavə edir. Düymənin də birbaşa sayta yazması üçün kiçik bir backend lazımdır — bax [Backend variantı](#backend-variantı-sonraya).

---

## A. Avtomatik sinxron (GitHub Actions)

`Video sinxron` workflow-u:

1. `_dev/test_videos_sync.py` testlərini işlədir;
2. `python3 _dev/videos_sync.py` ilə `videos.js`-dəki hər playlist-i YouTube-dan oxuyur;
3. yeni video varsa `python3 _dev/build.py check` ilə saytı yoxlayır;
4. `assets/videos.js`-i `main`-ə commit edir və `site.yml` (yoxla və dərc et) workflow-unu işə salır — sayt 1–3 dəqiqəyə yenilənir.

Yeni video yoxdursa **heç nə commit olunmur** (boş commit yoxdur).

### Bir dəfəlik quraşdırma

1. Əlavə ayar **tələb olunmur**: workflow öz `permissions:` blokunda yazma icazəsi istəyir və `main`-ə birbaşa push edir. (Yalnız `main` qorunan branch-dırsa və ya təşkilat səviyyəsində yazma icazəsi bağlıdırsa: **Settings → Actions → General → Workflow permissions** → *Read and write permissions*.)
2. Ehtiyat yol (istəyə bağlı): `main` qorunursa workflow birbaşa push əvəzinə `video-sync/auto` branch-ından PR açır — bunun üçün eyni səhifədə **Allow GitHub Actions to create pull requests** işarələyin, PR-ı siz merge edirsiniz.
3. **Actions → Video sinxron → Run workflow** ilə ilk dəfə əl ilə işə salın və log-a baxın (`Mənbə: ...`, hər kurs üçün `N video, M yeni`).

Bundan sonra hər 6 saatdan bir özü işləyir.

### YouTube API açarı (məsləhətdir, amma məcburi deyil)

Açar olmadan skript playlist-in ictimai səhifəsini, o alınmasa RSS-i oxuyur. Bu işləyir, amma YouTube səhifə formatını dəyişsə pozula bilər. API açarı ilə sinxron daha etibarlıdır, 100-dən çox videolu playlist-ləri tam oxuyur və kanaldakı **yeni playlist-ləri avtomatik tapır**.

1. [Google Cloud Console](https://console.cloud.google.com/) → yeni layihə → **APIs & Services → Library → YouTube Data API v3 → Enable**.
2. **Credentials → Create credentials → API key**. **API restrictions** bölməsində yalnız *YouTube Data API v3* seçin. (Açarı ictimai yerə qoymayın — yalnız GitHub secret-ində olacaq.)
3. GitHub: **Settings → Secrets and variables → Actions**
   * **Secrets → New repository secret**: ad `YT_API_KEY`, dəyər — açar.
   * **Variables → New repository variable**: ad `YT_CHANNEL_ID`, dəyər — kanalın ID-si (`UC...` ilə başlayır; YouTube Studio → Settings → Channel → Advanced settings və ya kanal səhifəsi → *Share channel → Copy channel ID*).
4. Kvota: gündə 10 000 vahid pulsuzdur. Bir playlist oxumaq ~1–3 vahiddir; 13 kurs × gündə 4 dəfə təxminən 150–200 vahid edir.

### Mənbələr və qaydalar

Skript hər kurs üçün aşağıdakı sıra ilə ilk işləyəni götürür:

| Mənbə | Sıra düzgündür? | Qeyd |
|---|---|---|
| YouTube Data API (`YT_API_KEY` varsa) | Bəli | Tam siyahı |
| Playlist səhifəsi (açarsız) | Bəli | İlk ~100 video; YouTube formatı dəyişə bilər |
| RSS (açarsız ehtiyat) | Xeyr | YouTube yalnız 15 video qaytarır; yeni videolar siyahının **sonuna** əlavə olunur |

Davranış qaydaları (təhlükəsizlik üçün):

* Yalnız **yeni videolar əlavə olunur**. `videos.js`-də olub playlist-də tapılmayan video (silinib, gizlədilib) **silinmir** — log-da `?` ilə xəbərdarlıq çıxır.
* Mövcud video adlarına **toxunulmur** (adları əl ilə düzəltmisinizsə qalır). Yeni adlarda emoji təmizlənir.
* Mənbə sıranı dəqiq verirsə (API/səhifə), kursdakı sıra playlist-in sırasına uyğunlaşdırılır — yəni YouTube-da videonu playlist-in ortasına əlavə etsəniz, portalda da ortada görünür.
* Hər kurs ayrıca oxunur: biri alınmasa digərləri yenə işləyir (log-da `!`). **Heç bir** playlist oxunmasa workflow qırmızı olur ki, xəbər tutasınız.
* Dəyişiklik olanda `videos.js`-də `window.VIDEO_SYNCED_AT` yenilənir; səhifədə "Siyahı DD.MM.YYYY tarixində yenilənib" yazısı buradan gəlir.

---

## Yeni playlist (yeni kurs) əlavə etmək

Mövcud kurslara yeni **video** əlavə etmək avtomatikdir. **Yeni playlist** üçün:

* **API açarı + `YT_CHANNEL_ID` qurulubsa** — playlist avtomatik tapılır, yeni kurs kimi `videos.js`-ə düşür (ikon `circle-play`, izah boş).
* **Açar yoxdursa** — `_dev/video-sync.json` faylına əlavə edin:

  ```json
  {
    "extra_playlists": [
      { "list": "PLxxxxxxxxxxxxxxxx", "id": "zabbix", "icon": "activity",
        "desc": "Zabbix ilə monitorinq: quraşdırma, host və trigger-lər.",
        "lessons": ["server-monitoring"] }
    ],
    "ignore_playlists": ["PLyyyyyyyyyyyyyyyy"]
  }
  ```

  `id` linkdə görünür (`videos.html#zabbix`), `lessons` — kursa uyğun portal dərslərinin slug-larıdır, `ignore_playlists` — heç vaxt əlavə olunmayacaq playlist-lər (məs. gizli/test).
* Yeni kursun adı YouTube-dakı playlist adıdır. İkonu, izahı və sırasını sonra `assets/videos.js`-də əl ilə düzəldə bilərsiniz — sinxron bunlara toxunmur. (Əvvəlki Markdown üsulu da qalır: `python3 _dev/videos_import.py Kurslar.md`, bax README.)

---

## B. "Yeni videoları yoxla" düyməsi

Video Dərslər səhifəsinin yuxarısındakı düymə **hər kursun playlist-ini YouTube-dan canlı yoxlayır**:

1. Hər playlist gizli YouTube pleyerində açılır; pleyer siyahını (`getPlaylist()`) verir — API açarı və server lazım deyil.
2. Siyahıda olub portalda olmayan videoların adları YouTube oEmbed-dən alınır.
3. Tapılanlar həmin an siyahıya əlavə olunur və `localStorage`-də (`edu-portal-video-sync`) saxlanılır.

Yadda saxlayın:

* Bu videolar **yalnız həmin brauzerdə** görünür. Hamı üçün sayta A mexanizmi əlavə edir; ondan sonra brauzerdəki nüsxə özü silinir (təkrar olmur).
* Yeni video yükləyib dərhal portalda baxmaq/yoxlamaq istəyəndə düymə ən sürətli yoldur. Sayta tam əlavə etmək üçün isə **Actions → Video sinxron → Run workflow** basın (≈1 dəqiqə + dərc).
* Düymə işləməsə: reklam bloklayıcı/VPN `youtube.com`-u kəsir, ya da playlist **gizlidir** (yalnız ictimai və "link ilə" playlist-lər oxunur). Hansı kurs oxunmayıbsa nəticə qutusunda adı yazılır.
* Brauzer tapıntılarını silmək: DevTools → Application → Local Storage → `edu-portal-video-sync`.

Kodu: `assets/video-sync.js` (skan məntiqi), `videos.html` (düymə və nəticə qutusu). CSP dəyişikliyi lazım olmadı — `youtube.com` artıq `script/frame/connect-src`-dədir.

---

## C. Lokal skript

```bash
python3 _dev/videos_sync.py --dry-run          # nəyin dəyişəcəyini göstərir, fayla yazmır
python3 _dev/videos_sync.py                    # assets/videos.js-i yeniləyir
python3 _dev/videos_sync.py --only monitoring  # yalnız bir kurs (id və ya playlist ID)
YT_API_KEY=... YT_CHANNEL_ID=UC... python3 _dev/videos_sync.py   # API ilə
python3 _dev/test_videos_sync.py               # testlər (şəbəkə lazım deyil)
```

Sonra `python3 _dev/build.py check` və commit.

---

## Problemlərin həlli

| Əlamət | Səbəb / həll |
|---|---|
| Workflow qırmızıdır: `heç bir playlist oxunmadı` | YouTube səhifə formatı dəyişib və ya runner-ə razılıq səhifəsi gəlib. **`YT_API_KEY` əlavə edin** (yuxarıda) — ən etibarlı həll. |
| `main-ə birbaşa push alınmadı` | Branch qorunur. PR açılır (2-ci quraşdırma addımı); PR-ı merge edin. Push də, PR də alınmırsa Settings → Actions → General → *Read and write permissions*. |
| Commit oldu, amma sayt yenilənmədi | `site.yml` işləyirmi? Actions-da baxın. Pages mənbəyi "GitHub Actions" olmalıdır (Settings → Pages). |
| Cədvəl işləmir | GitHub 60 gün repo fəaliyyəti olmayan layihələrdə `schedule`-u söndürür — Actions səhifəsində "Enable workflow" basın. Cədvəl vaxtı dəqiq deyil, bir neçə dəqiqə gecikə bilər. |
| Yeni playlist gəlmir | Açar yoxdursa `_dev/video-sync.json`-a əlavə edin; açar varsa `YT_CHANNEL_ID`-ni yoxlayın və playlist-in ictimai olduğundan əmin olun. |
| Video yanlış yerdədir | RSS mənbəyi sıranı bilmir (sona əlavə edir). API açarı əlavə edin, ya da `videos.js`-də əl ilə yerini dəyişin. |

---

## Backend variantı (sonraya)

Aşağıdakı iki istək GitHub Pages ilə **mümkün deyil**, kiçik pulsuz backend tələb edir. Hazırda lazım deyil — A + B kifayət edir. İstəsəniz sonra əlavə olunar.

### 1. Düymə birbaşa sayta yazsın (admin düyməsi)

Ideya: düymə gizli token saxlayan kiçik bir servisi çağırır, servis də `video-sync.yml` workflow-unu işə salır (`workflow_dispatch`). Nəticədə düyməyə basandan 1–2 dəqiqə sonra video **hamı üçün** sayta düşür.

**Cloudflare Worker** (pulsuz plan kifayətdir):

```js
export default {
  async fetch(req, env) {
    const cors = {
      'Access-Control-Allow-Origin': 'https://portal.cavadmikayil.com',
      'Access-Control-Allow-Headers': 'content-type',
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
    };
    if (req.method === 'OPTIONS') return new Response(null, { headers: cors });
    if (req.method !== 'POST') return new Response('Method not allowed', { status: 405, headers: cors });
    const { password } = await req.json().catch(() => ({}));
    if (!env.SYNC_PASSWORD || password !== env.SYNC_PASSWORD) return new Response('Unauthorized', { status: 401, headers: cors });
    const r = await fetch('https://api.github.com/repos/cavadmikayil/project2/actions/workflows/video-sync.yml/dispatches', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: 'application/vnd.github+json',
        'User-Agent': 'portal-video-sync',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      body: JSON.stringify({ ref: 'main' }),
    });
    return new Response(r.status === 204 ? 'ok' : 'GitHub: ' + r.status, { status: r.status === 204 ? 200 : 502, headers: cors });
  },
};
```

Addımlar:

1. GitHub → Settings → Developer settings → **Fine-grained personal access token**: yalnız `cavadmikayil/project2` reposu, yalnız **Actions: Read and write** icazəsi, 1 il müddət.
2. Cloudflare → Workers → yeni Worker, yuxarıdakı kodu yapışdırın; **Settings → Variables and Secrets**: `GITHUB_TOKEN` (token) və `SYNC_PASSWORD` (yalnız sizin bildiyiniz parol) — hər ikisi *Secret* olaraq.
3. `videos.html`-də ikinci düymə ("Sayta əlavə et") əlavə edilir: parol soruşur, Worker URL-inə `POST {password}` göndərir. Worker URL-i `assets/video-sync.js`-in başındakı konfiqə yazılır.
4. `_dev/build.py`-dəki `CSP_EXTRA['videos.html']['connect-src']` siyahısına Worker-in host adı əlavə olunur (yoxsa CSP sorğunu bloklayır), sonra `python3 _dev/build.py`.

Parolu yalnız siz bilirsiniz; token isə heç vaxt brauzerə çatmır. Worker-ə sui-istifadə riskini azaltmaq üçün Cloudflare-in rate limit qaydası əlavə edilə bilər.

### 2. Video yükləyən kimi dərhal sinxron (push bildiriş)

YouTube kanalın RSS-i üçün **WebSub (PubSubHubbub)** push bildirişi verir: yeni video dərc olunanda `pubsubhubbub.appspot.com` sizin URL-ə xəbər göndərir. Bu URL yenə kiçik bir backend (məs. eyni Worker-də ikinci route) olmalıdır; o da `video-sync.yml`-i yuxarıdakı kimi işə salır. Hazırkı 6 saatlıq cədvəl çox hallarda kifayətdir; dərhal olması vacib deyilsə bunu etməyə dəyməz.

Qeyd: cədvəl intervalını dəyişmək üçün `.github/workflows/video-sync.yml`-dəki `cron` sətrini redaktə edin (məs. `'41 */3 * * *'` — hər 3 saatdan bir).
