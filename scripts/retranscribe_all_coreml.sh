#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "Starting re-transcription of all tracks (forces overwrite of existing transcripts)..."
exec "$ROOT/scripts/transcribe_remaining_coreml.sh" --force "$@"
