#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="$ROOT/.venv-parakeet/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Missing Python env at $PY" >&2
  echo "Create it first: uv venv .venv-parakeet --python 3.12" >&2
  exit 1
fi

if ! command -v swift >/dev/null 2>&1; then
  echo "Swift is required but not found in PATH." >&2
  echo "Install Xcode Command Line Tools and rerun." >&2
  exit 1
fi

CHECKPOINT_EVERY="${CHECKPOINT_EVERY:-1}"
SWIFT_BUILD_MODE="${SWIFT_BUILD_MODE:-release}"
SWIFT_MODEL_VERSION="${SWIFT_MODEL_VERSION:-v3}"
SWIFT_COMPUTE_UNITS="${SWIFT_COMPUTE_UNITS:-all}"
PARAKEET_MODEL_ID="${PARAKEET_MODEL_ID:-parakeet-v3_494MB}"
COREML_MODEL_DIR="${COREML_MODEL_DIR:-$HOME/Library/Application Support/FluidAudio/Models/parakeet-tdt-0.6b-v3-coreml}"
SWIFT_CLI_PROJECT_DIR="${SWIFT_CLI_PROJECT_DIR:-$ROOT/tools/parakeet-coreml-cli}"
SWIFT_CLI_BINARY="${SWIFT_CLI_BINARY:-$SWIFT_CLI_PROJECT_DIR/.build/$SWIFT_BUILD_MODE/parakeet-coreml-cli}"
AUDIO_ROOT="${AUDIO_ROOT:-$ROOT/audio}"

echo "Starting transcription of remaining tracks (skips existing transcripts)..."
exec "$PY" scripts/transcribe_lpc_parakeet.py \
  --backend swift-coreml-cli \
  --audio-root "$AUDIO_ROOT" \
  --model "$PARAKEET_MODEL_ID" \
  --coreml-model-dir "$COREML_MODEL_DIR" \
  --swift-model-version "$SWIFT_MODEL_VERSION" \
  --swift-compute-units "$SWIFT_COMPUTE_UNITS" \
  --swift-cli-project-dir "$SWIFT_CLI_PROJECT_DIR" \
  --swift-cli-binary "$SWIFT_CLI_BINARY" \
  --swift-build-mode "$SWIFT_BUILD_MODE" \
  --checkpoint-every "$CHECKPOINT_EVERY" \
  "$@"
