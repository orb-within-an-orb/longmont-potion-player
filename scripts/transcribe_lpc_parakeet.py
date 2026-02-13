#!/usr/bin/env python3
"""
Batch-transcribe LPC tracks with Parakeet.

Outputs:
  - transcripts/<album-id>/<track>.json
  - transcripts/<album-id>/<track>.srt
  - transcripts/<album-id>/<track>.txt
  - transcripts/index.json

Backends:
  - swift-coreml-cli (default): Native Swift CLI + local CoreML bundle
  - nemo: NeMo ASR model via PyTorch

Install (default backend):
  No extra Python deps; requires Swift/Xcode command-line tools

Install (nemo backend):
  python3 -m pip install --upgrade "nemo_toolkit[asr]" torch

Usage:
  python3 scripts/transcribe_lpc_parakeet.py
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIBRARY_PATH = ROOT / "library.json"
DEFAULT_OUTPUT_DIR = ROOT / "transcripts"
DEFAULT_AUDIO_ROOT = ROOT / "audio"
DEFAULT_BACKEND = "swift-coreml-cli"
DEFAULT_NEMO_MODEL = "nvidia/parakeet-tdt-0.6b-v3"
DEFAULT_SWIFT_MODEL = "parakeet-v3_494MB"
DEFAULT_SWIFT_MODEL_VERSION = "v3"
DEFAULT_SWIFT_COMPUTE_UNITS = "all"
DEFAULT_SWIFT_CLI_PROJECT_DIR = ROOT / "tools" / "parakeet-coreml-cli"
DEFAULT_COREML_MODEL_DIR = (
  Path.home() / "Library" / "Application Support" / "FluidAudio" / "Models" / "parakeet-tdt-0.6b-v3-coreml"
)
DEFAULT_CPU_THREADS = 2
DEFAULT_INTEROP_THREADS = 1
DEFAULT_NICE_INCREMENT = 10


@dataclass(frozen=True)
class TrackEntry:
  album_id: str
  album_folder: str
  album_title: str
  track_number: int
  track_title: str
  track_rel_path: str
  track_path: Path


def utc_now() -> str:
  return datetime.now(timezone.utc).isoformat()


def slugify(value: str) -> str:
  slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
  return slug or "track"


def resolve_path(value: Path) -> Path:
  return value if value.is_absolute() else (ROOT / value)


def ensure_binary(name: str, required: bool = True) -> bool:
  available = shutil.which(name) is not None
  if required and not available:
    raise RuntimeError(f"Required binary not found in PATH: {name}")
  return available


def import_torch_for_nemo() -> Any:
  try:
    import torch  # type: ignore
  except Exception as exc:
    raise RuntimeError(
      "NeMo backend requires PyTorch. Install with: "
      "python3 -m pip install --upgrade torch"
    ) from exc
  return torch


def load_tracks_from_library(library_path: Path, audio_root: Path) -> list[TrackEntry]:
  payload = json.loads(library_path.read_text(encoding="utf-8"))
  albums = payload.get("albums") or []
  tracks: list[TrackEntry] = []

  for album in albums:
    album_id = str(album.get("id") or "").strip()
    album_folder = str(album.get("folder") or album_id or "").strip()
    album_title = str(album.get("title") or album_folder or album_id or "").strip()
    if not album_id:
      continue

    for idx, track in enumerate(album.get("tracks") or [], start=1):
      track_number = int(track.get("number") or idx)
      track_title = str(track.get("title") or f"Track {track_number}")
      rel_path = str(track.get("path") or "").strip()
      if not rel_path:
        continue
      rel = Path(rel_path)
      full_path = rel if rel.is_absolute() else (audio_root / rel).resolve()
      tracks.append(
        TrackEntry(
          album_id=album_id,
          album_folder=album_folder,
          album_title=album_title,
          track_number=track_number,
          track_title=track_title,
          track_rel_path=rel_path,
          track_path=full_path,
        )
      )

  return tracks


def filter_tracks(
  tracks: Iterable[TrackEntry],
  album_filters: list[str] | None,
  limit: int | None,
) -> list[TrackEntry]:
  album_filter_set = {item.lower().strip() for item in (album_filters or []) if item.strip()}

  filtered: list[TrackEntry] = []
  for track in tracks:
    if album_filter_set:
      candidates = {
        track.album_id.lower(),
        track.album_folder.lower(),
        track.album_title.lower(),
      }
      if not candidates.intersection(album_filter_set):
        continue
    filtered.append(track)

  if limit is not None and limit >= 0:
    filtered = filtered[:limit]
  return filtered


def convert_to_wav(src_path: Path, temp_dir: Path) -> Path:
  out_path = temp_dir / f"{src_path.stem}.wav"
  command = [
    "ffmpeg",
    "-v",
    "error",
    "-y",
    "-i",
    str(src_path),
    "-ar",
    "16000",
    "-ac",
    "1",
    "-acodec",
    "pcm_s16le",
    str(out_path),
  ]
  subprocess.run(command, check=True)
  return out_path


def load_wav_mono_float32(path: Path) -> tuple[np.ndarray, int]:
  with wave.open(str(path), "rb") as reader:
    channels = reader.getnchannels()
    sample_width = reader.getsampwidth()
    sample_rate = reader.getframerate()
    frame_count = reader.getnframes()
    raw = reader.readframes(frame_count)

  if channels != 1:
    raise RuntimeError(f"Expected mono wav, got {channels} channels: {path}")

  if sample_width == 1:
    arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
    arr = (arr - 128.0) / 128.0
  elif sample_width == 2:
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
  elif sample_width == 4:
    arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
  else:
    raise RuntimeError(
      f"Unsupported wav sample width {sample_width} for {path}. "
      "Expected 8/16/32-bit PCM."
    )

  return np.ascontiguousarray(arr, dtype=np.float32), int(sample_rate)


def probe_duration_seconds(path: Path) -> float | None:
  if not ensure_binary("ffprobe", required=False):
    return None
  command = [
    "ffprobe",
    "-v",
    "error",
    "-show_entries",
    "format=duration",
    "-of",
    "default=nokey=1:noprint_wrappers=1",
    str(path),
  ]
  try:
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    value = float(result.stdout.strip())
    if value > 0:
      return value
  except Exception:
    return None
  return None


def extract_text_from_hypothesis(hypothesis: Any) -> str:
  if isinstance(hypothesis, str):
    return hypothesis.strip()

  if isinstance(hypothesis, dict):
    for key in ("text", "pred_text", "transcript"):
      value = hypothesis.get(key)
      if isinstance(value, str) and value.strip():
        return value.strip()

  for attr in ("text", "pred_text", "transcript"):
    value = getattr(hypothesis, attr, None)
    if isinstance(value, str) and value.strip():
      return value.strip()

  return ""


def _extract_candidate_lists(value: Any) -> list[Any]:
  candidates: list[Any] = []
  if value is None:
    return candidates

  if isinstance(value, dict):
    for key in ("word", "words", "segments", "segment", "items"):
      maybe = value.get(key)
      if maybe is not None:
        candidates.append(maybe)
    candidates.append(value)
    return candidates

  candidates.append(value)
  return candidates


def _parse_float_from_keys(payload: dict[str, Any], keys: tuple[str, ...]) -> float | None:
  for key in keys:
    if key in payload and payload[key] is not None:
      try:
        return float(payload[key])
      except Exception:
        continue
  return None


def extract_word_timestamps(hypothesis: Any) -> list[dict[str, Any]]:
  raw_candidates: list[Any] = []

  if isinstance(hypothesis, dict):
    for key in ("timestamp", "timestamps", "word_timestamps"):
      raw_candidates.extend(_extract_candidate_lists(hypothesis.get(key)))
  else:
    for attr in ("timestamp", "timestamps", "word_timestamps"):
      raw_candidates.extend(_extract_candidate_lists(getattr(hypothesis, attr, None)))

  words: list[dict[str, Any]] = []
  for candidate in raw_candidates:
    if not isinstance(candidate, list):
      continue
    for item in candidate:
      token: str | None = None
      start: float | None = None
      end: float | None = None

      if isinstance(item, dict):
        token = str(item.get("word") or item.get("token") or item.get("text") or "").strip()
        start = _parse_float_from_keys(
          item,
          ("start", "start_time", "start_sec", "start_offset"),
        )
        end = _parse_float_from_keys(
          item,
          ("end", "end_time", "end_sec", "end_offset"),
        )
      elif isinstance(item, (list, tuple)) and len(item) >= 3:
        token = str(item[0]).strip()
        try:
          start = float(item[1])
          end = float(item[2])
        except Exception:
          start = None
          end = None

      if not token or start is None:
        continue
      if end is None:
        end = start
      if end < start:
        end = start

      words.append(
        {
          "word": token,
          "start": round(start, 3),
          "end": round(end, 3),
        }
      )

  return words


def normalize_timestamp_units(
  words: list[dict[str, Any]],
  duration_seconds: float | None,
) -> list[dict[str, Any]]:
  if not words or duration_seconds is None or duration_seconds <= 0:
    return words

  max_end = max(item["end"] for item in words)
  # Some outputs can be milliseconds; convert if scale obviously mismatches seconds.
  if max_end > duration_seconds * 5:
    if (max_end / 1000.0) <= duration_seconds * 5:
      for item in words:
        item["start"] = round(item["start"] / 1000.0, 3)
        item["end"] = round(item["end"] / 1000.0, 3)
  return words


def normalize_text_spacing(text: str) -> str:
  text = re.sub(r"\s+([,.;!?])", r"\1", text)
  text = re.sub(r"\s{2,}", " ", text)
  return text.strip()


def build_segments(
  words: list[dict[str, Any]],
  transcript_text: str,
  duration_seconds: float | None,
  max_words_per_segment: int = 20,
  max_gap_seconds: float = 1.2,
) -> list[dict[str, Any]]:
  if not words:
    if not transcript_text:
      return []
    end = duration_seconds if duration_seconds and duration_seconds > 0 else 0.0
    if end == 0.0:
      end = 0.5
    return [{"start": 0.0, "end": round(end, 3), "text": transcript_text}]

  segments: list[dict[str, Any]] = []
  bucket: list[dict[str, Any]] = []

  def flush_bucket() -> None:
    if not bucket:
      return
    start = bucket[0]["start"]
    end = bucket[-1]["end"]
    if duration_seconds is not None and duration_seconds > 0:
      end = min(end, duration_seconds)
    if end <= start:
      end = start + 0.2

    text = normalize_text_spacing(" ".join(word["word"] for word in bucket))
    if text:
      segments.append(
        {
          "start": round(start, 3),
          "end": round(end, 3),
          "text": text,
        }
      )
    bucket.clear()

  for word in words:
    if bucket:
      gap = word["start"] - bucket[-1]["end"]
      if gap > max_gap_seconds:
        flush_bucket()

    bucket.append(word)
    end_of_sentence = bool(re.search(r"[.!?]$", word["word"]))

    if len(bucket) >= max_words_per_segment or end_of_sentence:
      flush_bucket()

  flush_bucket()

  return segments


def to_srt_timestamp(seconds: float) -> str:
  total_ms = max(0, int(round(seconds * 1000)))
  hours = total_ms // 3_600_000
  total_ms -= hours * 3_600_000
  minutes = total_ms // 60_000
  total_ms -= minutes * 60_000
  secs = total_ms // 1000
  millis = total_ms - (secs * 1000)
  return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def segments_to_srt(segments: list[dict[str, Any]]) -> str:
  lines: list[str] = []
  prev_end = 0.0
  for idx, segment in enumerate(segments, start=1):
    start = max(float(segment["start"]), prev_end)
    end = max(float(segment["end"]), start + 0.2)
    prev_end = end
    text = str(segment["text"]).strip()
    if not text:
      continue
    lines.append(str(idx))
    lines.append(f"{to_srt_timestamp(start)} --> {to_srt_timestamp(end)}")
    lines.append(text)
    lines.append("")
  return "\n".join(lines).strip() + "\n"


def ensure_parent(path: Path) -> None:
  path.parent.mkdir(parents=True, exist_ok=True)


def relative_to_root(path: Path) -> str:
  return str(path.resolve().relative_to(ROOT))


def resolve_device(requested: str, allow_cpu_fallback: bool) -> str:
  torch = import_torch_for_nemo()

  if requested == "auto":
    if torch.backends.mps.is_built() and torch.backends.mps.is_available():
      return "mps"
    if torch.cuda.is_available():
      return "cuda"
    if allow_cpu_fallback:
      return "cpu"
    raise RuntimeError(
      "No GPU backend available for --device auto (MPS/CUDA unavailable). "
      "Install an MPS-enabled PyTorch build or pass --allow-cpu-fallback."
    )

  if requested == "cuda" and not torch.cuda.is_available():
    raise RuntimeError("Requested device 'cuda' but CUDA is not available.")
  if requested == "mps":
    if not torch.backends.mps.is_built():
      raise RuntimeError("Requested device 'mps' but this PyTorch build has no MPS backend.")
    if not torch.backends.mps.is_available():
      raise RuntimeError("Requested device 'mps' but MPS is not available on this machine.")

  return requested


def apply_cpu_guardrails(cpu_threads: int, interop_threads: int, nice_increment: int) -> None:
  torch = import_torch_for_nemo()

  cpu_threads = max(1, int(cpu_threads))
  interop_threads = max(1, int(interop_threads))
  nice_increment = max(0, int(nice_increment))

  if nice_increment > 0 and hasattr(os, "nice"):
    try:
      os.nice(nice_increment)
    except Exception as exc:
      print(f"Warning: unable to raise process niceness by {nice_increment}: {exc}", file=sys.stderr)

  try:
    torch.set_num_threads(cpu_threads)
  except Exception as exc:
    print(f"Warning: unable to set torch CPU threads to {cpu_threads}: {exc}", file=sys.stderr)

  if hasattr(torch, "set_num_interop_threads"):
    try:
      torch.set_num_interop_threads(interop_threads)
    except Exception as exc:
      print(f"Warning: unable to set torch interop threads to {interop_threads}: {exc}", file=sys.stderr)

  interop_label = "n/a"
  if hasattr(torch, "get_num_interop_threads"):
    try:
      interop_label = str(torch.get_num_interop_threads())
    except Exception:
      pass

  print(
    "CPU guardrails: "
    f"nice=+{nice_increment}, "
    f"torch_threads={torch.get_num_threads()}, "
    f"torch_interop_threads={interop_label}",
    file=sys.stderr,
  )


class SwiftCoreMLCLITranscriber:
  def __init__(
    self,
    model_name: str,
    model_version: str,
    model_dir: Path,
    compute_units: str,
    cli_project_dir: Path,
    cli_binary: Path,
    build_mode: str,
    debug: bool,
  ):
    self.model_name = model_name
    self.model_version = model_version
    self.model_dir = model_dir
    self.compute_units = compute_units
    self.cli_project_dir = cli_project_dir
    self.cli_binary = cli_binary
    self.build_mode = build_mode
    self.debug = debug
    self._ensure_cli_binary()

  def _ensure_cli_binary(self) -> None:
    if self.cli_binary.exists():
      return
    if not self.cli_project_dir.exists():
      raise RuntimeError(f"Swift CLI project directory not found: {self.cli_project_dir}")

    ensure_binary("swift", required=True)
    print(
      f"Building Swift CLI ({self.build_mode}) at {relative_to_root(self.cli_project_dir)}",
      file=sys.stderr,
    )
    subprocess.run(
      ["swift", "build", "-c", self.build_mode],
      cwd=str(self.cli_project_dir),
      check=True,
    )
    if not self.cli_binary.exists():
      raise RuntimeError(f"Swift CLI binary missing after build: {self.cli_binary}")

  def transcribe_wav(self, wav_path: Path) -> dict[str, Any]:
    command = [
      str(self.cli_binary),
      "--audio",
      str(wav_path),
      "--model-dir",
      str(self.model_dir),
      "--model-name",
      self.model_name,
      "--model-version",
      self.model_version,
      "--compute-units",
      self.compute_units,
    ]
    if self.debug:
      command.append("--debug")
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    try:
      payload = json.loads(result.stdout)
    except Exception as exc:
      stderr_preview = (result.stderr or "").strip()
      if len(stderr_preview) > 400:
        stderr_preview = stderr_preview[:400] + "..."
      raise RuntimeError(
        f"Swift CLI returned invalid JSON for {wav_path.name}. stderr={stderr_preview!r}"
      ) from exc

    if not isinstance(payload, dict):
      raise RuntimeError(f"Swift CLI output must be a JSON object, got {type(payload)!r}")
    return payload


class ParakeetTranscriber:
  def __init__(self, model_name: str, batch_size: int, requested_device: str, resolved_device: str):
    self.model_name = model_name
    self.batch_size = batch_size
    self.requested_device = requested_device
    self.device = resolved_device
    self.model = self._load_model()

  def _load_model(self) -> Any:
    try:
      from nemo.collections.asr.models import ASRModel
    except Exception as exc:
      raise RuntimeError(
        "Failed to import NeMo ASR. Install with: "
        "python3 -m pip install --upgrade \"nemo_toolkit[asr]\" torch"
      ) from exc

    print(
      f"Loading model: {self.model_name} "
      f"(requested_device={self.requested_device}, using_device={self.device})",
      file=sys.stderr,
    )
    try:
      model = ASRModel.from_pretrained(model_name=self.model_name)
    except Exception as exc:
      raise RuntimeError(f"Unable to load model '{self.model_name}': {exc}") from exc

    if self.device != "cpu":
      try:
        model = model.to(self.device)
      except Exception as exc:
        raise RuntimeError(f"Unable to move model to device '{self.device}': {exc}") from exc

    if hasattr(model, "eval"):
      model.eval()
    return model

  def transcribe(self, audio_samples: np.ndarray) -> Any:
    signature = inspect.signature(self.model.transcribe)
    kwargs: dict[str, Any] = {}

    if "batch_size" in signature.parameters:
      kwargs["batch_size"] = self.batch_size
    if "return_hypotheses" in signature.parameters:
      kwargs["return_hypotheses"] = True
    if "timestamps" in signature.parameters:
      kwargs["timestamps"] = True
    if "verbose" in signature.parameters:
      kwargs["verbose"] = False

    try:
      raw = self.model.transcribe([audio_samples], **kwargs)
    except TypeError:
      kwargs.pop("timestamps", None)
      raw = self.model.transcribe([audio_samples], **kwargs)

    if isinstance(raw, tuple) and raw:
      raw = raw[0]
    if isinstance(raw, list):
      return raw[0] if raw else ""
    return raw


def write_transcript_files(
  output_dir: Path,
  track: TrackEntry,
  model_name: str,
  transcript_text: str,
  segments: list[dict[str, Any]],
) -> dict[str, str]:
  base_name = f"{track.track_number:03d}-{slugify(track.track_title)}"
  album_out_dir = output_dir / track.album_id
  json_path = album_out_dir / f"{base_name}.json"
  txt_path = album_out_dir / f"{base_name}.txt"
  srt_path = album_out_dir / f"{base_name}.srt"

  ensure_parent(json_path)
  ensure_parent(txt_path)
  ensure_parent(srt_path)

  payload = {
    "generatedAt": utc_now(),
    "model": model_name,
    "albumId": track.album_id,
    "albumFolder": track.album_folder,
    "albumTitle": track.album_title,
    "trackNumber": track.track_number,
    "trackTitle": track.track_title,
    "trackPath": track.track_rel_path,
    "text": transcript_text,
    "segmentCount": len(segments),
    "segments": segments,
  }

  json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
  txt_path.write_text((transcript_text.strip() + "\n") if transcript_text else "", encoding="utf-8")
  srt_path.write_text(segments_to_srt(segments), encoding="utf-8")

  return {
    "json": relative_to_root(json_path),
    "txt": relative_to_root(txt_path),
    "srt": relative_to_root(srt_path),
  }


def write_index_file(
  output_dir: Path,
  model_name: str,
  library_path: Path,
  index_entries: list[dict[str, Any]],
  failures: list[dict[str, Any]],
  interrupted: bool = False,
) -> Path:
  index_payload = {
    "generatedAt": utc_now(),
    "model": model_name,
    "libraryPath": relative_to_root(library_path),
    "trackCount": len(index_entries),
    "failedCount": len(failures),
    "interrupted": interrupted,
    "entries": index_entries,
    "failures": failures,
  }
  index_path = output_dir / "index.json"
  index_path.write_text(json.dumps(index_payload, indent=2), encoding="utf-8")
  return index_path


def entry_sort_key(entry: dict[str, Any]) -> tuple[Any, ...]:
  try:
    track_number = int(entry.get("trackNumber") or 0)
  except Exception:
    track_number = 0
  return (
    str(entry.get("albumId") or ""),
    track_number,
    str(entry.get("trackPath") or ""),
  )


def load_existing_entries_from_output_dir(output_dir: Path) -> dict[str, dict[str, Any]]:
  entries_by_track_path: dict[str, dict[str, Any]] = {}
  for transcript_json in output_dir.glob("*/*.json"):
    if transcript_json.name == "index.json":
      continue
    try:
      payload = json.loads(transcript_json.read_text(encoding="utf-8"))
    except Exception:
      continue

    track_path = str(payload.get("trackPath") or "").strip()
    if not track_path:
      continue

    txt_path = transcript_json.with_suffix(".txt")
    srt_path = transcript_json.with_suffix(".srt")

    segment_count = payload.get("segmentCount")
    if segment_count is None:
      segment_count = len(payload.get("segments") or [])

    entries_by_track_path[track_path] = {
      "albumId": str(payload.get("albumId") or "").strip(),
      "albumTitle": str(payload.get("albumTitle") or "").strip(),
      "trackNumber": int(payload.get("trackNumber") or 0),
      "trackTitle": str(payload.get("trackTitle") or "").strip(),
      "trackPath": track_path,
      "jsonPath": relative_to_root(transcript_json),
      "txtPath": relative_to_root(txt_path),
      "srtPath": relative_to_root(srt_path),
      "text": str(payload.get("text") or ""),
      "segmentCount": int(segment_count or 0),
    }
  return entries_by_track_path


def parse_args() -> argparse.Namespace:
  parser = argparse.ArgumentParser(
    description=(
      "Transcribe all tracks in library.json with Parakeet "
      "(Swift CoreML CLI or NeMo)."
    )
  )
  parser.add_argument(
    "--library",
    type=Path,
    default=DEFAULT_LIBRARY_PATH,
    help=f"Path to library JSON (default: {DEFAULT_LIBRARY_PATH})",
  )
  parser.add_argument(
    "--output-dir",
    type=Path,
    default=DEFAULT_OUTPUT_DIR,
    help=f"Output transcript directory (default: {DEFAULT_OUTPUT_DIR})",
  )
  parser.add_argument(
    "--audio-root",
    type=Path,
    default=DEFAULT_AUDIO_ROOT,
    help=(
      "Base directory used to resolve relative track paths in library.json "
      f"(default: {DEFAULT_AUDIO_ROOT})"
    ),
  )
  parser.add_argument(
    "--backend",
    default=DEFAULT_BACKEND,
    choices=("swift-coreml-cli", "nemo"),
    help=(
      "Transcription backend (default: swift-coreml-cli). "
      "Use 'nemo' for legacy NeMo/PyTorch behavior."
    ),
  )
  parser.add_argument(
    "--model",
    help=(
      "Model identifier. "
      f"Defaults: '{DEFAULT_SWIFT_MODEL}' for swift-coreml-cli, "
      f"'{DEFAULT_NEMO_MODEL}' for nemo."
    ),
  )
  parser.add_argument(
    "--coreml-model-dir",
    type=Path,
    default=DEFAULT_COREML_MODEL_DIR,
    help=f"CoreML Parakeet model bundle directory (default: {DEFAULT_COREML_MODEL_DIR})",
  )
  parser.add_argument(
    "--swift-model-version",
    choices=("v2", "v3"),
    default=DEFAULT_SWIFT_MODEL_VERSION,
    help=(
      "Parakeet model version for Swift backend "
      f"(default: {DEFAULT_SWIFT_MODEL_VERSION})."
    ),
  )
  parser.add_argument(
    "--swift-compute-units",
    choices=("all", "cpu-only", "cpu-and-gpu", "cpu-and-neural-engine"),
    default=DEFAULT_SWIFT_COMPUTE_UNITS,
    help=(
      "CoreML compute units for Swift backend "
      f"(default: {DEFAULT_SWIFT_COMPUTE_UNITS})."
    ),
  )
  parser.add_argument(
    "--swift-cli-project-dir",
    type=Path,
    default=DEFAULT_SWIFT_CLI_PROJECT_DIR,
    help=f"Swift CLI project directory (default: {DEFAULT_SWIFT_CLI_PROJECT_DIR})",
  )
  parser.add_argument(
    "--swift-cli-binary",
    type=Path,
    help=(
      "Swift CLI binary path. "
      "Defaults to <swift-cli-project-dir>/.build/<swift-build-mode>/parakeet-coreml-cli."
    ),
  )
  parser.add_argument(
    "--swift-build-mode",
    choices=("debug", "release"),
    default="release",
    help=(
      "Swift build mode used when building CLI automatically "
      "(default: release)."
    ),
  )
  parser.add_argument(
    "--swift-cli-debug",
    action="store_true",
    help="Enable debug logging from Swift CLI (only used with --backend swift-coreml-cli).",
  )
  parser.add_argument(
    "--batch-size",
    type=int,
    default=1,
    help="NeMo transcription batch size (default: 1; only used with --backend nemo)",
  )
  parser.add_argument(
    "--device",
    default="auto",
    choices=("auto", "cpu", "cuda", "mps"),
    help="NeMo device override for model.to() (default: auto; only used with --backend nemo)",
  )
  parser.add_argument(
    "--allow-cpu-fallback",
    action="store_true",
    help=(
      "Allow --device auto to fall back to CPU when GPU backends are unavailable. "
      "By default auto fails fast instead of silently using CPU (only used with --backend nemo)."
    ),
  )
  parser.add_argument(
    "--cpu-threads",
    type=int,
    default=DEFAULT_CPU_THREADS,
    help=(
      f"Max torch CPU threads when running NeMo on CPU (default: {DEFAULT_CPU_THREADS})"
    ),
  )
  parser.add_argument(
    "--interop-threads",
    type=int,
    default=DEFAULT_INTEROP_THREADS,
    help=(
      f"Max torch interop threads when running NeMo on CPU (default: {DEFAULT_INTEROP_THREADS})"
    ),
  )
  parser.add_argument(
    "--nice",
    type=int,
    default=DEFAULT_NICE_INCREMENT,
    help=(
      "Increase process niceness when running NeMo on CPU to keep macOS responsive "
      f"(default: {DEFAULT_NICE_INCREMENT})"
    ),
  )
  parser.add_argument(
    "--album",
    action="append",
    help="Filter to album id/folder/title. Repeat to include multiple albums.",
  )
  parser.add_argument(
    "--limit",
    type=int,
    help="Limit number of tracks processed (for testing).",
  )
  parser.add_argument(
    "--force",
    action="store_true",
    help="Re-transcribe even when transcript JSON already exists.",
  )
  parser.add_argument(
    "--stop-on-error",
    action="store_true",
    help="Stop immediately on first transcription failure.",
  )
  parser.add_argument(
    "--keep-temp-wavs",
    action="store_true",
    help="Keep ffmpeg-converted temp wav files for debugging.",
  )
  parser.add_argument(
    "--checkpoint-every",
    type=int,
    default=1,
    help="Write transcripts/index.json every N tracks processed/skipped (default: 1).",
  )
  return parser.parse_args()


def main() -> int:
  args = parse_args()
  library_path = resolve_path(args.library)
  output_dir = resolve_path(args.output_dir)
  audio_root = resolve_path(args.audio_root).resolve()

  if not library_path.exists():
    print(f"Library file not found: {library_path}", file=sys.stderr)
    return 1
  if not audio_root.exists():
    print(f"Audio root not found: {audio_root}", file=sys.stderr)
    return 1
  if not audio_root.is_dir():
    print(f"Audio root is not a directory: {audio_root}", file=sys.stderr)
    return 1

  ensure_binary("ffmpeg", required=True)
  ensure_binary("ffprobe", required=False)

  model_name = (args.model or "").strip()
  if not model_name:
    model_name = DEFAULT_SWIFT_MODEL if args.backend == "swift-coreml-cli" else DEFAULT_NEMO_MODEL

  all_tracks = load_tracks_from_library(library_path, audio_root)
  selected_tracks = filter_tracks(all_tracks, args.album, args.limit)
  if not selected_tracks:
    print("No tracks matched the provided filters.")
    return 0

  if args.backend == "swift-coreml-cli":
    coreml_model_dir = resolve_path(args.coreml_model_dir)
    swift_cli_project_dir = resolve_path(args.swift_cli_project_dir)
    if args.swift_cli_binary:
      swift_cli_binary = resolve_path(args.swift_cli_binary)
    else:
      swift_cli_binary = swift_cli_project_dir / ".build" / args.swift_build_mode / "parakeet-coreml-cli"
    if not coreml_model_dir.exists():
      print(f"CoreML model directory not found: {coreml_model_dir}", file=sys.stderr)
      return 1
    transcriber = SwiftCoreMLCLITranscriber(
      model_name=model_name,
      model_version=args.swift_model_version,
      model_dir=coreml_model_dir,
      compute_units=args.swift_compute_units,
      cli_project_dir=swift_cli_project_dir,
      cli_binary=swift_cli_binary,
      build_mode=args.swift_build_mode,
      debug=bool(args.swift_cli_debug),
    )
    effective_model_name = f"swift-coreml-cli:{transcriber.model_name}"
  else:
    try:
      resolved_device = resolve_device(args.device, allow_cpu_fallback=args.allow_cpu_fallback)
    except RuntimeError as exc:
      print(f"Device resolution failed: {exc}", file=sys.stderr)
      return 1

    if resolved_device == "cpu":
      if args.device == "auto":
        print(
          "Device auto-resolved to CPU (--allow-cpu-fallback enabled). "
          "Applying CPU guardrails.",
          file=sys.stderr,
        )
      else:
        print(
          "Using explicit CPU device (--device cpu). Applying CPU guardrails.",
          file=sys.stderr,
        )
      apply_cpu_guardrails(
        cpu_threads=args.cpu_threads,
        interop_threads=args.interop_threads,
        nice_increment=args.nice,
      )

    transcriber = ParakeetTranscriber(
      model_name=model_name,
      batch_size=max(1, args.batch_size),
      requested_device=args.device,
      resolved_device=resolved_device,
    )
    effective_model_name = transcriber.model_name

  print(f"Backend: {args.backend}", file=sys.stderr)
  print(f"Model: {effective_model_name}", file=sys.stderr)

  output_dir.mkdir(parents=True, exist_ok=True)

  entries_by_track_path: dict[str, dict[str, Any]] = load_existing_entries_from_output_dir(output_dir)
  failures_by_track_path: dict[str, dict[str, Any]] = {}
  processed_counter = 0
  interrupted = False
  checkpoint_every = max(1, int(args.checkpoint_every))

  def maybe_checkpoint(force: bool = False) -> None:
    if not force and (processed_counter % checkpoint_every != 0):
      return
    index_entries = sorted(entries_by_track_path.values(), key=entry_sort_key)
    failures = list(failures_by_track_path.values())
    write_index_file(
      output_dir=output_dir,
      model_name=effective_model_name,
      library_path=library_path,
      index_entries=index_entries,
      failures=failures,
      interrupted=interrupted,
    )

  with tempfile.TemporaryDirectory(prefix="lpc-parakeet-") as temp_dir_name:
    temp_dir = Path(temp_dir_name)
    total = len(selected_tracks)

    try:
      for i, track in enumerate(selected_tracks, start=1):
        base_name = f"{track.track_number:03d}-{slugify(track.track_title)}"
        transcript_json = output_dir / track.album_id / f"{base_name}.json"
        transcript_txt = output_dir / track.album_id / f"{base_name}.txt"
        transcript_srt = output_dir / track.album_id / f"{base_name}.srt"

        print(f"[{i}/{total}] {track.track_rel_path}")

        if not track.track_path.exists():
          message = f"Missing audio file: {track.track_path}"
          print(f"  ERROR: {message}", file=sys.stderr)
          failures_by_track_path[track.track_rel_path] = {"trackPath": track.track_rel_path, "error": message}
          processed_counter += 1
          maybe_checkpoint()
          if args.stop_on_error:
            break
          continue

        if transcript_json.exists() and not args.force:
          try:
            existing = json.loads(transcript_json.read_text(encoding="utf-8"))
            entry = {
              "albumId": track.album_id,
              "albumTitle": track.album_title,
              "trackNumber": track.track_number,
              "trackTitle": track.track_title,
              "trackPath": track.track_rel_path,
              "jsonPath": relative_to_root(transcript_json),
              "txtPath": relative_to_root(transcript_txt),
              "srtPath": relative_to_root(transcript_srt),
              "text": existing.get("text") or "",
              "segmentCount": int(existing.get("segmentCount") or 0),
            }
            entries_by_track_path[track.track_rel_path] = entry
            processed_counter += 1
            maybe_checkpoint()
            print("  Skipped (already transcribed)")
            continue
          except Exception:
            print("  Existing transcript unreadable; regenerating")

        wav_path = convert_to_wav(track.track_path, temp_dir)
        duration_seconds = probe_duration_seconds(wav_path)

        try:
          if args.backend == "swift-coreml-cli":
            hypothesis = transcriber.transcribe_wav(wav_path)
          else:
            audio_samples, sample_rate = load_wav_mono_float32(wav_path)
            if sample_rate != 16000:
              raise RuntimeError(
                f"Unexpected wav sample rate {sample_rate} for {wav_path}; expected 16000."
              )
            hypothesis = transcriber.transcribe(audio_samples)

          transcript_text = extract_text_from_hypothesis(hypothesis)
          words = extract_word_timestamps(hypothesis)
          words = normalize_timestamp_units(words, duration_seconds)
          segments = build_segments(words, transcript_text, duration_seconds)
          if not transcript_text and segments:
            transcript_text = " ".join(segment["text"] for segment in segments).strip()
        except Exception as exc:
          message = f"{type(exc).__name__}: {exc}"
          print(f"  ERROR: {message}", file=sys.stderr)
          failures_by_track_path[track.track_rel_path] = {"trackPath": track.track_rel_path, "error": message}
          processed_counter += 1
          maybe_checkpoint()
          if args.stop_on_error:
            break
          continue
        finally:
          if not args.keep_temp_wavs:
            try:
              wav_path.unlink(missing_ok=True)
            except Exception:
              pass

        written = write_transcript_files(
          output_dir=output_dir,
          track=track,
          model_name=effective_model_name,
          transcript_text=transcript_text,
          segments=segments,
        )

        entries_by_track_path[track.track_rel_path] = {
          "albumId": track.album_id,
          "albumTitle": track.album_title,
          "trackNumber": track.track_number,
          "trackTitle": track.track_title,
          "trackPath": track.track_rel_path,
          "jsonPath": written["json"],
          "txtPath": written["txt"],
          "srtPath": written["srt"],
          "text": transcript_text,
          "segmentCount": len(segments),
        }
        processed_counter += 1
        maybe_checkpoint()
    except KeyboardInterrupt:
      interrupted = True
      print("\nInterrupted by user, writing partial transcript index...", file=sys.stderr)

  index_entries = sorted(entries_by_track_path.values(), key=entry_sort_key)
  failures = list(failures_by_track_path.values())
  index_path = write_index_file(
    output_dir=output_dir,
    model_name=effective_model_name,
    library_path=library_path,
    index_entries=index_entries,
    failures=failures,
    interrupted=interrupted,
  )

  print("")
  print(f"Wrote transcript index: {relative_to_root(index_path)}")
  print(f"Indexed transcripts: {len(index_entries)}")
  print(f"Failures: {len(failures)}")

  if interrupted:
    return 130
  return 1 if failures else 0


if __name__ == "__main__":
  raise SystemExit(main())
