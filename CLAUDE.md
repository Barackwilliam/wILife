# CLAUDE.md — wILife

Faili hili ni "kumbukumbu" ya project. Linasomwa kiotomatiki mwanzoni mwa kila session. Ni chanzo kikuu cha ukweli kuhusu project hii: lisome kwanza, liamini, na liweke likiwa sahihi.

## 🔒 SHERIA ZA KUDUMU (Claude: soma na fuata hizi kila session)

### A. Mwanzo wa session
- Soma faili hili lote kabla ya kufanya kitu chochote.
- Kama sehemu zilizo chini bado zina [placeholders]: chunguza code, jaza kila sehemu, commit na push, kisha nieleze kwa ufupi ulichojaza.
- Kama faili tayari limejazwa: nieleze kwa mistari 3-5 hali ilivyo sasa na hatua inayofuata, kisha niulize tuanze na nini. Usianze kazi kabla sijajibu.
- Usisome files nyingi bila sababu. Soma tu zinazohitajika kwa kazi iliyopo, ili kuokoa token.

### B. Wakati wa kazi
- Fuata Maamuzi muhimu na Conventions zilizo hapa chini. Usizijadili upya bila sababu.
- Ukitaka kufanya kitu kinachopingana na faili hili, niulize kwanza.
- Kabla ya mabadiliko makubwa (kufuta files, kubadilisha database schema, kubadilisha stack, ku-install dependencies mpya), nieleze mpango kwa ufupi na usubiri nikubali.
- Kazi ikiwa na hatua nyingi, fanya hatua moja baada ya nyingine na uthibitishe kila moja inafanya kazi.
- Majibu yawe mafupi na ya moja kwa moja. Usirudie code nzima kama umebadilisha mistari michache tu.

### C. Ku-update faili hili (kiotomatiki)
- Kila unapokamilisha kazi kamili (feature, bug fix, refactor, au badiliko la muundo), update faili hili KABLA ya ku-commit, na mabadiliko yake yaingie kwenye commit ile ile.
- Sehemu za ku-update: Hali ilivyo sasa, Hatua zinazofuata, Maamuzi muhimu (pamoja na sababu, mstari mmoja), Bugs zinazojulikana, na Stack / Muundo / Commands / Env vars ikiwa zimebadilika.
- Usi-update kwa kila badiliko dogo (typo, mstari mmoja). Ni kwa kila kazi iliyokamilika tu.
- Nikisema "tumemaliza", fanya update ya mwisho, commit, push, kisha nionyeshe kwa ufupi ulichobadilisha.

### D. Ubora wa faili hili
- Andika hali ya sasa tu, sio historia ("leo tulifanya…" hapana).
- Lisizidi mistari ~200. Likikaribia, fupisha na ondoa maelezo yaliyopitwa na wakati.
- Usiguse sehemu ambazo hazijabadilika.
- KAMWE usiweke password, API keys, tokens, au data binafsi humu.

### E. Git
- Commit messages ziwe wazi, kwa mfano: `feat: ongeza login ya Google`, `fix: rekebisha hesabu ya bei`.
- Usi-push kwenye main moja kwa moja. Angalia sehemu ya Conventions.
- Usi-commit .env au files zenye siri.

## 📌 Project ni nini
wILife ni Django app yenye pande mbili:
1. **Msaidizi binafsi** (app `core`): fedha (mapato/matumizi, Excel/PDF), kazi, ratiba, afya, malengo na mzunguko wa hedhi, pamoja na **agent** anayetuma briefs, vikumbusho na maombi ya idhini kwa WhatsApp, Telegram na email.
2. **Tovuti ya habari kwa Kiswahili** (app `news`, iko kwenye `/`): habari za Dunia/Afrika/Tanzania zinazoandikwa na AI na kuidhinishwa na mmiliki, pamoja na soka (Soka360): live scores, mechi za leo, matokeo, utabiri (Dixon–Coles + Elo), odds, video fupi za matokeo na WhatsApp Channel.

## 🛠️ Tech stack
- Lugha: Python 3.12 (Node 20+/22 kwa WhatsApp bridge)
- Frontend: Django templates + static CSS/JS (hakuna framework ya JS)
- Backend: Django 5.2, Django REST Framework + SimpleJWT
- Database: PostgreSQL (Supabase), Postgres pekee, hakuna SQLite
- Auth: Django auth (sessions) + JWT kwa API
- Storage: Supabase Storage kupitia django-storages (S3); static kupitia WhiteNoise
- Hosting / Deploy: Render, Docker service moja (`Dockerfile` + `start.sh`): gunicorn + Baileys bridge ndani ya container moja
- Huduma za nje: Groq / Gemini (LLM), Resend (email), Telegram Bot API, WhatsApp (Baileys bridge au Meta Cloud API), API-Football, Highlightly, The Odds API, ScoreBat, YouTube Data API, IndexNow, JamiiTek API

## 📁 Muundo wa project
```
personal_assistant/   # settings, urls kuu, wsgi
core/                 # msaidizi binafsi: models, views, forms, templates, API
core/agent/           # agent: brief, vikumbusho, expiry, goals, review, invoices, LeadScout, approvals, channels
core/management/      # amri: run_agent_tick, channels_check, telegram_setup, check_* ...
news/                 # tovuti ya habari + soka (pipeline, writer, football, predict, odds, live, soka360 ...)
news/management/      # amri: news_generate, news_check, odds_check, backtest_predictions, news_move_covers
whatsapp_bridge/      # Node/Baileys bridge (server.js), session inakaa Postgres
staticfiles/          # matokeo ya collectstatic (yako kwenye .gitignore)
*.md                  # miongozo ya setup: CHANNELS_SETUP, ENABLE_GUIDE, EMAIL_SETUP, EXPIRY_INSTALL, STEP1_INSTALL
```

## ▶️ Jinsi ya ku-run
```bash
python -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp env.example.txt .env   # jaza values halisi
python manage.py migrate && python manage.py runserver
docker build -t wilife . && docker run --env-file .env -p 8000:8000 wilife   # kama production
python manage.py collectstatic --noinput && python manage.py test core news   # inahitaji Postgres; bila collectstatic tests nyingi za news zinaanguka
python manage.py storage_cleanup [--delete] [--shrink-originals]   # safisha bucket ya picha (bila --delete ni dry-run)
python manage.py run_agent_tick   # tick moja ya agent kwa mkono
```

## 🔑 Environment variables
Majina tu, bila values. Values zinakaa kwenye `.env` (haiko kwenye git). Orodha kamili na maelezo: `env.example.txt`.
- Django: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `CANONICAL_HOST_REDIRECT` (default true), `FIXTURE_SITEMAP_DAYS`
- Database: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_CONN_MAX_AGE`
- Agent: `AGENT_TICK_TOKEN` (header `X-Agent-Token` kwa `/agent/tick/`), `AGENT_ENABLED`, `AGENT_SELF_CHANNEL`, `AGENT_OWNER_NUMBERS`, `AGENT_DEFAULT_RECIPIENT`, `AGENT_*`
- WhatsApp: `WHATSAPP_ENABLED`, `WHATSAPP_PROVIDER`, `WHATSAPP_BRIDGE_KEY`, `WHATSAPP_BRIDGE_URL`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_CHANNEL`
- Telegram: `TELEGRAM_ENABLED`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `AGENT_TELEGRAM_CHAT_ID`
- Email: `EMAIL_CHANNEL_ENABLED`, `RESEND_API_KEY`, `AGENT_EMAIL_FROM`, `AGENT_EMAIL_TO`, `EMAIL_*`
- LLM: `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL` (default gemini-3.8-flash), `NEWS_MODEL`
- Gemini 3+: haikubali `thinkingBudget: 0` (400) — `core/gemini.py` inatuma `thinkingLevel` (low; minimal kwa Lite) na ikikataliwa inajaribu tena bila. Gemini 2.5 iliondolewa na Google Desemba 2026.
- Gemini ikijibu 503/500/429 ("high demand"), `core/gemini.py` inasubiri (2s, 5s) na kujaribu tena, kisha inajaribu model nyingine za Gemini (flash → flash-lite → pro) kabla `core/llm.py` haijamwachia Groq. 429 ya kikomo cha siku haisubiriwi.
- Habari: `NEWS_ENABLED`, `NEWS_DRAFT_HOUR`, `NEWS_FEEDS`, `INDEXNOW_KEY`, `SOCIAL_LINKS`, `NEWS_CACHE_SECONDS`
- Soka: `API_FOOTBALL_KEY`, `HIGHLIGHTLY_API_KEY`, `ODDS_API_KEY`, `SCOREBAT_TOKEN`, `YOUTUBE_API_KEY`, `SOKA360_*`, `FOOTBALL_*`
- Storage: `SUPABASE_BUCKET_NAME`, `SUPABASE_S3_*`, `MEDIA_FILES_OFFLINE` (true = bucket imezimwa, picha zinachorwa na Django), `COVER_CACHE_MAX_ENTRIES`
- JamiiTek: `JAMIITEK_URL`, `JAMIITEK_TOKEN`, `JAMIITEK_DB_DSN`, `JAMIITEK_WHATSAPP`, `JAMIITEK_EMAIL`

## 🧭 Maamuzi muhimu
- Postgres pekee (hata kwa tests), kwa sababu production ni Supabase na tunataka tabia ile ile kila mahali.
- Django na WhatsApp bridge kwenye container moja ya Render, kwa sababu ni nafuu na bridge inafikiwa kupitia localhost tu.
- Session ya WhatsApp inahifadhiwa Postgres, ili redeploy isihitaji QR mpya.
- Agent anafanya kazi kwa "ticks" fupi zinazoitwa na pinger ya nje (`/agent/tick/`), kwa sababu Render haina cron/worker ya bure; kila tick inarekodiwa kwenye `AgentRun`.
- Kazi zote za agent (brief pamoja) zinamchukua mmiliki kama mtumiaji active mwenye `pk` ndogo zaidi (`order_by("pk")`), kwa sababu bila mpangilio Postgres inarudisha safu kiholela na brief ilikuwa inajengwa kwa data ya mtumiaji mwingine.
- Habari hazionekani hadharani mpaka mmiliki aidhinishe batch ("OK 1234" kwa WhatsApp/Telegram au ukurasa wa staff), ili kudhibiti ubora wa maudhui ya AI.
- Features nyingi za agent zimezimwa kwa default na zinawashwa kwa env vars, kwa mpangilio wa `ENABLE_GUIDE.md`.
- Files za bucket hazifutwi zikitengenezwa upya (`AWS_S3_FILE_OVERWRITE=False`), kwa hiyo `storage_cleanup` ndiyo inafuta yatima; files mapya kuliko saa 24 hayaguswi.
- `MEDIA_FILES_OFFLINE=true` inazima bucket na picha zote zinachorwa na Django (`news/views.py` `_cover_response`), kisha zinakaa kwenye cache ya disk `covers`, kwa sababu Supabase Storage ikifungwa site isikose picha na egress ya picha isipite Supabase.
- Matumizi ya API za soka yana mipaka ya kila siku (`*_DAILY_LIMIT`, `*_PER_DAY`), kwa sababu tunatumia plans za bure/basic.
- Orodha ndefu (admin na kurasa za fedha) zinasomwa kwa kurasa ndani ya database, si zote kisha kuchujwa kwa JS, ili egress ya Supabase ibaki chini data ikikua.
- Kurasa za mechi (`origin="football"`) hazichanganywi na habari: ukurasa wa mwanzo (habari kuu, Tanzania/Afrika/Dunia), `/habari/` na `/habari/<kundi>/` zinaonyesha habari za kawaida (`news/views.py` `_news()`), mechi zinakaa kwenye sehemu ya "Michezo" ukurasa wa mwanzo, LIVE, ligi na timu; kama hakuna habari za kawaida, mechi zinajaza ili ukurasa usiwe tupu. Sababu: mechi zinajichapisha zenyewe kila siku na zilikuwa zinafunika habari zote.
- "Za hivi punde" (`_rail()` kwenye `news/views.py`): habari ya mwisho ikiwa na zaidi ya saa 24 (batch inasubiri idhini ya mmiliki), hadi mechi 5 zilizochapishwa baada yake zinaingia kwa mpangilio wa muda, bila kurudia zilizo juu au kwenye "Michezo". Sababu: orodha ilibaki na tarehe za zamani kwa siku 11 habari zikisubiri idhini.
- `Article.objects`, `Article.published` na `select_related("article")` (LiveMatch, LiveUpdate, NewsRequest) haziletei `cover_png`/`cover_thumb` (`news/models.py` `LightManager`, `base_manager_name`); zinasomwa tu na view ya picha au zikiombwa wazi. Sababu: tangu 8 Des picha ziko kwenye database, na tick ya kila dakika, sitemap na RSS zilikuwa zinazivuta, egress ya database ikapanda kutoka ~0.8 GB hadi ~10 GB kwa siku.
- Bila bucket, picha za mfumo hazihifadhiwi tena kwenye database: `render_cover` inaacha `cover_png`/`cover_thumb` tupu na `news.views.cover` inazichora zikiombwa, kisha zinakaa kwenye cache ya diski ("covers"). Anwani zote za picha zina `?v=updated_at`, kwa hiyo kichwa kikibadilika picha mpya inachorwa. Nembo za timu zinakaa kwenye cache ile ile siku 30. Migration 0037 ilifuta nakala za zamani. Sababu: kupunguza ukubwa na trafiki ya Supabase (free plan), na picha ya kushiriki ifuate kichwa kipya.

- Anwani zote zisizo `SITE_URL` (*.onrender.com, wlife.online bila www) zinapata 301 kwenda www (`news/seo.py` `CanonicalHostRedirectMiddleware`), GET/HEAD tu, isipokuwa `/agent/`, `/healthz/` na localhost, ili Google ione anwani moja na webhooks/bridge zisivunjike.
- `sitemap.xml` ina kurasa zenye thamani tu: mechi za siku `FIXTURE_SITEMAP_DAYS` (7) za ligi zilizochaguliwa, bila video (ziko `video-sitemap.xml`) wala waandishi, kwa sababu Google inapita mara chache na kurasa 1,000+ zilibaki "Discovered - not indexed".

## 📐 Conventions
- Naming: snake_case kwa Python, PascalCase kwa models/classes, URLs za `news` kwa Kiswahili (`habari/`, `mechi-za-leo/`, `matokeo-ya-jana/`).
- Mtindo wa code: Django function views; mantiki ya nje (APIs, LLM) kwenye modules tofauti ndani ya `news/` na `core/agent/`; settings zinasomwa kupitia `env()` kwenye settings.py.
- Lugha ya UI: Kiswahili kwa tovuti ya habari na ujumbe wa agent; sehemu ya msaidizi binafsi ina Kiingereza zaidi. Docstrings/comments: Kiswahili au Kiingereza.
- Git workflow: kazi kwenye branch `claude/...`, kisha PR kwenda `main`.
- Epuka: ku-commit `.env` au siri; kuongeza SQLite; kuvuka mipaka ya API za kulipia; kuchapisha habari bila idhini ya mmiliki.

## ✅ Hali ilivyo sasa
Imekamilika:
- Salamu ya Mwaka Mpya 2027 (fataki + kadi, SW/EN, mara moja kwa kila kikao, inajifunga baada ya sekunde 8): `news/static/news/newyear.js`, inapakiwa na `news/templates/news/base.html` (kurasa za habari tu). Template inaipakia tarehe 1-7 Jan 2027 tu (saa za EAT, wiki 1 kwa ombi la mmiliki), JS inajizima 8 Jan 00:00 EAT; ondoa baada ya hapo.
- Msaidizi binafsi: fedha (Excel/PDF), kazi, ratiba, kalenda, afya, malengo, mzunguko wa hedhi
- Dashboard: jedwali la mapato na matumizi kwa kila mwezi (tarehe 1 hadi mwisho; miezi 12, `?mwaka=2026` kwa mwaka mmoja, `?miezi=zote` kwa yote), `core/savings.py` `monthly_statement`; akiba (category savings) ina safu yake, haihesabiwi kama matumizi. Kila mwezi unafunguka kwenye `/money/?mwezi=YYYY-MM`
- `/money/` (`core/ledger.py`): mapato na matumizi ya mwezi kwenye jedwali moja (UNION ndani ya database), chuja kwa aina/kundi, tafuta, panga, kurasa za 50, jumla za mwezi zinabaki juu. `/income/` na `/expense/` nazo zina kutafuta upande wa server na kurasa za 50
- Admin: jedwali kubwa zinarithi `news/admin_tools.py` `LargeTableAdmin` (kurasa za 50, bila COUNT ya jedwali zima, `list_defer` ya sehemu nzito, kutafuta kwa ID au kwa kubandika anwani ya habari). Habari: mpya kabisa juu (`Coalesce(published_at, created_at)`), kichujio cha "aina" (habari/mechi/LIVE), hali kwa rangi
- Agent: brief ya asubuhi, vikumbusho, expiry, goals, weekly review, invoice watch, LeadScout, approvals; channels WhatsApp/Telegram/email
- Tovuti ya habari: drafts za kila siku, idhini ya batch, SEO (sitemaps, RSS, IndexNow), covers za picha
- Soka360: live, mechi za leo, matokeo, crests, video za matokeo, utabiri Dixon–Coles + Elo na backtest, odds (The Odds API + odds za mhariri kwenye Admin)

- Amri `storage_cleanup`: inaonyesha/inafuta files za bucket zisizotumika na kupunguza picha asili nzito
- Hali ya `MEDIA_FILES_OFFLINE`: picha za habari zinatoka Render (zinachorwa mara moja, zinakaa kwenye cache)

Inaendelea:
- Kupunguza matumizi ya Supabase (free plan imepitwa: egress na file storage)

## 🐛 Bugs zinazojulikana
- Supabase free plan imepitwa (egress 64 GB kati ya 5 GB, storage > 1 GB): Storage inajibu 402 mpaka cycle mpya (02 Jan 2027); database bado inafanya kazi. Egress yote ni ya database (Shared Pooler), si picha; marekebisho ya `LightManager` yanatakiwa kuishusha, angalia chati ya Supabase siku moja baada ya deploy.
- Kwa `MEDIA_FILES_OFFLINE=true`, picha zilizopakiwa na mhariri hazionekani (cover ya mfumo inaonyeshwa), na usipakie picha mpya kupitia Admin: zinaenda disk ya Render inayofutwa kila deploy.

## 🎯 Hatua zinazofuata (kwa kipaumbele)
1. Render: weka `MEDIA_FILES_OFFLINE=true` ili picha zirudi
2. Huduma zikirudi: endesha `storage_cleanup` (dry-run, kisha `--delete`, kisha `--shrink-originals --delete`)
3. Picha zijazo ziwe nyepesi: covers za mfumo JPEG/WebP badala ya PNG, futa picha ya zamani ikitengenezwa upya
4. Mahali pa kudumu pa picha bila kadi (R2 inaomba kadi) ili egress ya Supabase ibaki ya database tu

Ilisasishwa mwisho: 2026-12-16
