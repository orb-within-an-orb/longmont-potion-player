#!/usr/bin/env sh
set -eu

exec python3 scripts/transcript_api.py \
  --host "${LPC_HOST:-0.0.0.0}" \
  --port "${LPC_PORT:-8000}" \
  --root-dir "${LPC_ROOT_DIR:-/app}" \
  --db "${LPC_DB_PATH:-/app/transcripts/transcripts.db}" \
  --index "${LPC_INDEX_PATH:-/app/transcripts/index.json}" \
  --audio-dir "${LPC_AUDIO_DIR:-/audio}"
