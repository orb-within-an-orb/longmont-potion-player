# Longmont Potion Castle Switchboard Player

A self-hosted web player and transcript search engine for **Longmont Potion Castle** albums, wrapped in a retro telephone-switchboard interface.

## Support the Artist

**Longmont Potion Castle albums are available for purchase at [noisetent.com/lpcmerchandise.htm](http://noisetent.com/lpcmerchandise.htm).** Please buy the albums rather than downloading them illegally. LPC is a singular, independent artist who has been producing work since the late 1980s — support the craft so it continues.

This player contains no audio files and no transcripts. It is a BYO (bring your own) tool designed to work with albums you already own.

## What Is This

Longmont Potion Castle (LPC) is a prolific, anonymous prank phone caller whose recorded albums span decades of surreal, absurd, and often bewildering telephone interactions. This app gives you a way to:

- **Browse and play** your LPC album collection from a single interface
- **Search transcripts** across your entire library and jump directly to matched moments
- **Follow along** with a live transcript display synchronized to playback
- **Build playlists** by "patching" albums together and running them in order or shuffled

The interface is themed as a dispatch switchboard — albums are "lines," playlists are "patches," and playback is "engaging" a call. Random operator names (Mummy Napkin, Dirk Funk, Admiral Whip Babbit, etc.) and status signals cycle through the header for atmosphere.

## Features

- **Album grid** with cover art (or procedurally generated gradient patterns as fallback)
- **Track-level playback** with seek bar, skip +/-15s, previous/next, and auto-advance
- **Transcript search** powered by SQLite FTS5 (with fallback to a JSON index)
- **Click-to-seek** on search results, with a 2-second pre-roll for context
- **Live transcript** shown in the player footer, scrolling segment-by-segment during playback
- **Patch system** to select multiple albums and play them sequentially or shuffled
- **Progressive Web App** (PWA) — installable, works offline for cached content
- **Dark theme** optimized for low-light listening sessions
- **Zero frontend dependencies** — vanilla HTML, CSS, and JavaScript with no build step

## Project Layout

```
audio/                  Your album folders go here (git-ignored)
  Album Name/
    01 - Track Title.mp3
    02 - Track Title.mp3
    cover.jpg
transcripts/            Generated transcript files + indexes (git-ignored)
  index.json            Template mapping tracks to transcript JSON files
  transcripts.db        Optional SQLite FTS index (generated)
scripts/
  build_library.py      Scans audio/ and builds library.json via ffprobe
  transcript_api.py     Python HTTP server: serves the app + search/lookup API
  build_transcripts_db.py   Converts transcript index.json into SQLite FTS DB
  transcribe_lpc_parakeet.py   Transcription via NeMo or Swift CoreML
library.json            Generated album metadata (artist, date, tracks, covers)
index.html              Single-page app shell
app.js                  All player logic (state, UI rendering, playback, search)
styles.css              Full design system — switchboard theme
sw.js                   Service worker for PWA offline caching
manifest.webmanifest    PWA metadata
docker-compose.yml      Container deployment config
Dockerfile              Container build
```

Albums should be organized as folders inside `audio/`, with tracks named in `NN - Title.mp3` format. Cover art is auto-detected (`cover.jpg`, `cover.png`, or any image file in the folder). Album metadata (artist name, release date) is extracted from audio file tags via `ffprobe`; folder names are used as a fallback.

## Quick Start (No Docker)

1. Place your album folders in `audio/`.

2. Build `library.json` from your audio folders:

```bash
python3 scripts/build_library.py --audio-root audio
```

3. Start the app + API server:

```bash
python3 scripts/transcript_api.py --host 0.0.0.0 --port 8000 --audio-dir audio
```

4. Open `http://localhost:8000`.

The player works immediately for browsing and playback. Transcript search requires the optional transcript pipeline below.

## Docker

```bash
cp .env.example .env
docker compose up -d --build
```

Open `http://localhost:8000` (configurable via `LPC_PUBLIC_PORT` in `.env`).

To point at audio stored elsewhere on the host:

```bash
LPC_AUDIO_HOST_PATH=/absolute/path/to/audio docker compose up -d --build
```

The container serves app code from `/app` and mounts your audio directory read-only at `/audio`.

## Transcript Pipeline (Optional)

Transcripts enable the search feature and live transcript display. The pipeline uses NVIDIA NeMo's Parakeet ASR model (or its CoreML export on macOS) to transcribe each track into timestamped segments.

### A) Swift CoreML backend (macOS)

1. Create a Python env:

```bash
uv venv .venv-parakeet --python 3.12
```

2. Run transcription (skips tracks that already have transcript JSON):

```bash
./scripts/transcribe_remaining_coreml.sh
```

Set model path explicitly if needed:

```bash
COREML_MODEL_DIR="/path/to/parakeet-coreml-model" ./scripts/transcribe_remaining_coreml.sh
```

3. Build SQLite search DB:

```bash
python3 scripts/build_transcripts_db.py --replace
```

### B) NeMo backend (cross-platform)

```bash
uv pip install --python .venv-parakeet/bin/python --upgrade "nemo_toolkit[asr]" torch
.venv-parakeet/bin/python scripts/transcribe_lpc_parakeet.py --backend nemo --device auto --audio-root audio
python3 scripts/build_transcripts_db.py --replace
```

### Search behavior

- When `transcripts/transcripts.db` exists, search uses SQLite FTS5 for fast full-text matching.
- If the DB is missing, search falls back to the JSON index (`transcripts/index.json`).
- Clicking a search result loads the track and seeks to the matched timestamp with a 2-second pre-roll.
- Results are ranked: track title matches > album title matches > transcript content matches.

## Runtime Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `LPC_HOST` | `0.0.0.0` | Server bind address |
| `LPC_PORT` | `8000` | Server port |
| `LPC_ROOT_DIR` | `/app` | App code directory |
| `LPC_DB_PATH` | `/app/transcripts/transcripts.db` | SQLite FTS database path |
| `LPC_INDEX_PATH` | `/app/transcripts/index.json` | Fallback transcript index |
| `LPC_AUDIO_DIR` | `/audio` | Audio files directory |
| `LPC_AUDIO_HOST_PATH` | `./audio` | Host-side audio mount path (Docker Compose only) |
| `LPC_PUBLIC_PORT` | `8000` | Published port on host (Docker Compose only) |

## Tech Stack

- **Frontend:** Vanilla JS, HTML5, CSS3 — no frameworks, no build step
- **Backend:** Python 3.12, SQLite FTS5, SimpleHTTPRequestHandler
- **Transcription:** NVIDIA NeMo Parakeet / Swift CoreML
- **Deployment:** Docker & Docker Compose
- **Audio metadata:** ffprobe (FFmpeg)

## License

This repository contains only application code and tooling. No audio files, transcripts, or copyrighted content are included.
