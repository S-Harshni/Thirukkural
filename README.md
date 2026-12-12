# திருக்குறள் · Thirukkural

[![tests](https://github.com/S-Harshni/Thirukkural/actions/workflows/tests.yml/badge.svg)](https://github.com/S-Harshni/Thirukkural/actions/workflows/tests.yml)
[![AI evaluation page](https://img.shields.io/badge/live-AI_evaluation_page-e0a94a)](https://s-harshni.github.io/Thirukkural/)

A reader for all 1,330 couplets of Thiruvalluvar's Thirukkural, set like a palm-leaf manuscript read by lamplight:
six Tamil commentaries beside an English translation, Tamil narration that lights up each word as it is spoken,
accounts that remember how you like to read, and **Thirukkural AI**, a search and grounded tutor you can ask in
English, Tamil or Hindi.

![Home page](docs/screenshots/home-desktop.png)

| Chapter with live narration | Ask the Kural | Mobile |
|---|---|---|
| ![Narration highlighting the spoken word](docs/screenshots/narration-desktop.png) | ![Ask page with a labelled recorded answer](docs/screenshots/ask-desktop.png) | ![Chapter on a phone](docs/screenshots/chapter-mobile.png) |

**Live:** the AI evaluation page (in-browser keyword search, recorded tutor answers with audio, all metrics) is on
GitHub Pages: https://s-harshni.github.io/Thirukkural/. The Flask app is ready for Render (`render.yaml`); see
[Deploying](#deploying).

## Features

**Reader**
- 3 books (பால்), 13 sections (இயல்), 133 chapters (அதிகாரம்), 1,330 couplets, each chapter on one page with
  previous/next and arrow-key navigation, a book index, and permalinks (`/kural/<n>`).
- Six commentaries per couplet: மு. வரதராசனார், சாலமன் பாப்பையா, மு. கருணாநிதி, வீ. முனிசாமி, மணக்குடவர்,
  பரிமேலழகர். Pick the one shown first; the rest and the English explanation open below.
- Jump box in the header: a number opens that couplet, words go to search.
- Couplet of the day on the home page.

**Narration**
- Tamil text-to-speech (gTTS) for a couplet or a whole chapter, with word-by-word highlighting and a speed setting.
- The browser sends only a couplet or chapter number; the server builds the text, caches the MP3 on disk and
  rate-limits cache misses per IP.

**Accounts and settings**
- Email and password (8+ characters). Google sign-in appears only when `GOOGLE_CLIENT_ID/SECRET` are set; phone
  sign-in by SMS code appears only when Twilio is configured.
- Settings work for guests (kept in the session) and for accounts (kept in the database): theme, commentary,
  English on/off, narration speed; plus change password and delete account.

**Thirukkural AI on the web** (`/ask`, `/api/search`, `/api/ask`)
- Keyword search (BM25 written from scratch over English, Tamil and Devanagari tokens) is always on.
- Semantic and hybrid search with `intfloat/multilingual-e5-small` when `SEMANTIC_SEARCH=1` and
  `requirements-ai.txt` are installed.
- Grounded tutor: retrieves 3 couplets and answers citing only them, through a local model when `LLM_URL` points at
  Ollama. Questions in Tamil are answered with the best couplet and மு. வரதராசனார்'s commentary, verbatim, with no
  model at all.
- With no model connected, the page shows the nearest question from the recorded evaluation run
  (`results/tutor.json`), labelled **"Recorded answer · not generated for your question"**. The status chips at the top
  of the page say what is on.

**Security**
- `SECRET_KEY` is required in production (`APP_ENV=production` or on Render); secure, HttpOnly, SameSite cookies.
- CSRF tokens on every form and on JSON posts that use the session (Flask-WTF).
- Rate limits (Flask-Limiter): sign-in 10/min, sign-up 10/h, SMS codes 3 per 10 min per IP and 3 per hour per number,
  code checks 10 per 10 min, 5 wrong codes burn the code, narration 20/min and 200/day per IP on cache misses.
- Twilio and TTS errors are logged, never shown. Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`.
- Safe `next` redirects; logout is a POST.

## Thirukkural AI: how it was measured

```
question ──► dense multilingual search (e5-small) over 1,330 couplets ──► top 3 couplets
         ──► few-shot tutor prompt ──► qwen2.5:3b (Ollama) ──► JSON {answer, cited, declined}
         ──► checks: cited couplets were retrieved · answer in the asked language · off-topic declined
```

- Test sets: 133 chapter-theme queries (titles are not in the searched text), 120 student questions written by
  llama3.2:3b from sampled couplets, the same 120 in Hindi (translated separately), and 30 off-topic questions.
- Code: [`kuralai/`](kuralai) and [`eval/`](eval); raw results in [`results/`](results).

<!-- results -->
### Finding the right couplet (hit@5 / MRR@10)

| Search | Chapter themes (133) | Student questions, English (120) | Student questions, Hindi (120) |
|---|---:|---:|---:|
| Keywords (BM25) | 36.8% / 0.226 | 33.3% / 0.250 | 0.0% / 0.001 |
| Dense multilingual (e5-small) | 54.1% / 0.355 | 41.7% / 0.319 | 38.3% / 0.251 |
| Hybrid (rank fusion) | 40.6% / 0.302 | 41.7% / 0.316 | 11.7% / 0.068 |

### Grounded tutor (40 questions asked in English and in Hindi + 30 off-topic)

| Prompt · model | Cites the right couplet | …when it was retrieved | Declines off-topic | Citations valid | Right language | Valid JSON | p50 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Zero-shot · qwen2.5 · 3b | 23.7% | 59.4% | 86.7% | 100.0% | 75.5% | 98.2% | 5,533 |
| Few-shot · qwen2.5 · 3b | 31.2% | 78.1% | 90.0% | 100.0% | 98.0% | 90.9% | 8,785 |
<!-- /results -->

Dense multilingual search is the only method that works across languages: Hindi questions share no words with the
Tamil and English text, so keyword search finds the right couplet 0% of the time and e5 38%. Voice questions
(`eval/eval_voice.py`, Whisper) are implemented but have not been run, so no voice numbers are reported.

## Architecture

```mermaid
flowchart LR
  B[Browser] -->|HTML forms + CSRF| F[Flask app<br/>kuralweb]
  B -->|POST /api/speak| A[audio blueprint]
  F --> L[(data/*.json<br/>1,330 couplets,<br/>6 commentaries)]
  F --> D[(SQLite or Postgres<br/>users, settings, OTP)]
  F --> K[kuralai]
  K --> BM[BM25 search]
  K -. SEMANTIC_SEARCH=1 .-> E[e5 multilingual]
  K -. LLM_URL .-> O[Ollama tutor]
  K --> R[(results/tutor.json<br/>recorded answers)]
  A --> G[gTTS] --> C[(audio cache)]
  P[docs/ GitHub Pages] --> J[(docs/data.json)]
```

```
kuralweb/        Flask app factory and blueprints: reader, auth, account (settings), ask, audio
kuralai/         search (BM25, e5, hybrid), grounded tutor, Ollama client, voice
templates/ static/   Jinja templates, hand-written CSS (no framework), vanilla JS
eval/            evaluation scripts and the Pages data builder
docs/            GitHub Pages evaluation site and screenshots
tests/           pytest: Flask app (auth, CSRF, settings, reader, search/ask APIs, narration, rate limits) + kuralai
```

## Run it

```bash
git clone https://github.com/S-Harshni/Thirukkural.git && cd Thirukkural
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python app.py                      # http://127.0.0.1:5000, SQLite in ./instance
```

Optional AI extras:

```bash
pip install -r requirements-ai.txt && ollama pull qwen2.5:3b
SEMANTIC_SEARCH=1 LLM_URL=http://localhost:11434/api/chat python app.py
python ask.py "What does Valluvar say about friendship?"     # the same tutor from the terminal
```

### Environment variables

All optional locally; see [`.env.example`](.env.example).

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Session signing key. **Required** when `APP_ENV=production` or on Render |
| `APP_ENV` | `production` turns on secure cookies, HSTS and the secret-key check |
| `DATABASE_URL` | Postgres URL; SQLite in `instance/` when empty |
| `INSTANCE_DIR`, `AUDIO_CACHE_DIR` | Where SQLite and the narration cache live |
| `RATELIMIT_STORAGE_URI` | `memory://` by default; use Redis with several workers/instances |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` | Phone sign-in by SMS |
| `SEMANTIC_SEARCH`, `LLM_URL`, `LLM_MODEL` | Thirukkural AI extras |
| `TTS_ENABLED` | `0` turns narration off |

## Tests

```bash
ruff check . && pytest -q          # 37 tests: 30 for the Flask app, 7 for kuralai; no models or network needed
python scripts/screenshots.py http://127.0.0.1:5000 docs/screenshots   # Playwright: 3 viewports + sign-up/narration journey
```

CI runs ruff, pytest and a production-mode boot check on every push and pull request.

## Deploying

`render.yaml` defines a free Render web service (`./start.sh` creates tables, then runs Gunicorn) with a generated
`SECRET_KEY` and `APP_ENV=production`. The free plan has no persistent disk: the reader, narration and search work
as they are, but SQLite accounts are lost on redeploy unless you set `DATABASE_URL` (any managed Postgres) or use a
paid plan with the commented disk. The earlier Render Postgres database expired on 2026-10-09, which is why SQLite is
now the default.

The `docs/` folder is served by GitHub Pages from `main`.

## Limitations

- Narration uses Google Translate's TTS through gTTS (needs internet; not an official API). Word highlighting is
  timed by an estimate of word length, not by real alignment.
- The hosted app has no LLM, so English and Hindi tutor answers there are recorded ones. Semantic search needs about
  500 MB of RAM for the e5 model, more than a free instance has.
- Keyword search cannot match Hindi questions; only semantic search can.
- The tutor uses a 3B model: it cites the right couplet 31% of the time overall (78% when that couplet was retrieved).

## Credits

- Couplet text and English translation/explanation: public-domain sources as collected in `data/thirukkural.json`;
  Tamil commentaries and structure: `data/thirukkural_meanings.json`, `data/detail.json`. Eight couplets with
  corrupted Tamil characters (483, 599, 851, 913, 957, 1118, 1192, 1321) were repaired.
- Models: `intfloat/multilingual-e5-small`, Qwen2.5 3B and Llama 3.2 3B through Ollama, Whisper via faster-whisper.
- Fonts: Noto Serif Tamil, Mukta Malar, Cormorant Garamond and Inter (Google Fonts, OFL).

Built together by S Harshni and Khushal Narsaria. MIT licence.
