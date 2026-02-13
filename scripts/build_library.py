#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIO_ROOT = ROOT / "audio"
DEFAULT_OUTPUT_FILE = ROOT / "library.json"
DEFAULT_AUDIO_EXTENSIONS = [".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg"]


def parse_args() -> argparse.Namespace:
  parser = argparse.ArgumentParser(description="Build library.json from album folders.")
  parser.add_argument(
    "--audio-root",
    type=Path,
    default=DEFAULT_AUDIO_ROOT,
    help=f"Directory containing album folders (default: {DEFAULT_AUDIO_ROOT})",
  )
  parser.add_argument(
    "--output",
    type=Path,
    default=DEFAULT_OUTPUT_FILE,
    help=f"Output library.json path (default: {DEFAULT_OUTPUT_FILE})",
  )
  parser.add_argument(
    "--ext",
    dest="extensions",
    action="append",
    default=[],
    help=(
      "Audio extension to include (repeatable, example: --ext .mp3 --ext .m4a). "
      f"Defaults: {', '.join(DEFAULT_AUDIO_EXTENSIONS)}"
    ),
  )
  return parser.parse_args()


def resolve_path(path: Path) -> Path:
  return path if path.is_absolute() else (ROOT / path)


def normalize_extensions(values: list[str]) -> set[str]:
  if not values:
    return set(DEFAULT_AUDIO_EXTENSIONS)
  normalized: set[str] = set()
  for value in values:
    text = value.strip().lower()
    if not text:
      continue
    if not text.startswith("."):
      text = f".{text}"
    normalized.add(text)
  return normalized or set(DEFAULT_AUDIO_EXTENSIONS)


def album_sort_key(folder_name: str) -> tuple[int, int | str]:
  match = re.match(r"^LPC\s+(\d+)$", folder_name, re.IGNORECASE)
  if match:
    return (0, int(match.group(1)))
  return (1, folder_name.lower())


def derive_album_title(folder_name: str) -> str:
  return folder_name


def parse_track_from_name(file_name: str) -> tuple[int | None, str]:
  base = Path(file_name).stem
  match = re.match(r"^(\d{1,3})\s*-\s*(.+)$", base)
  if match:
    return int(match.group(1)), match.group(2).strip()
  return None, base.strip()


def probe_album_metadata(audio_path: Path) -> tuple[str | None, str | None]:
  command = [
    "ffprobe",
    "-v",
    "error",
    "-show_entries",
    "format_tags=album,date",
    "-of",
    "json",
    str(audio_path),
  ]
  try:
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    payload = json.loads(result.stdout)
    tags = payload.get("format", {}).get("tags", {})
    album_name = tags.get("album")
    album_year = tags.get("date")
    if album_year and len(album_year) >= 4:
      album_year = album_year[:4]
    return album_name, album_year
  except Exception:
    return None, None


def find_cover_path(album_dir: Path, audio_root: Path) -> str | None:
  preferred = [
    "cover.jpg",
    "cover.jpeg",
    "cover.png",
    "folder.jpg",
    "folder.jpeg",
    "folder.png",
  ]
  lower_name_map = {path.name.lower(): path for path in album_dir.iterdir() if path.is_file()}
  for name in preferred:
    if name in lower_name_map:
      return lower_name_map[name].relative_to(audio_root).as_posix()

  for extension in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
    image = next(album_dir.glob(extension), None)
    if image:
      return image.relative_to(audio_root).as_posix()
  return None


def audio_files_in_album(album_dir: Path, audio_extensions: set[str]) -> list[Path]:
  files = [
    path
    for path in album_dir.iterdir()
    if path.is_file() and path.suffix.lower() in audio_extensions
  ]
  files.sort(
    key=lambda path: (
      parse_track_from_name(path.name)[0]
      if parse_track_from_name(path.name)[0] is not None
      else 100000
    )
  )
  return files


def build_album(album_dir: Path, audio_root: Path, audio_extensions: set[str]) -> dict[str, object] | None:
  track_files = audio_files_in_album(album_dir, audio_extensions)
  if not track_files:
    return None

  metadata_title, metadata_year = probe_album_metadata(track_files[0])
  album_title = metadata_title or derive_album_title(album_dir.name)
  cover_path = find_cover_path(album_dir, audio_root)

  tracks = []
  for idx, track_file in enumerate(track_files, start=1):
    parsed_number, parsed_title = parse_track_from_name(track_file.name)
    track_number = parsed_number if parsed_number is not None else idx
    tracks.append(
      {
        "number": track_number,
        "title": parsed_title,
        "path": track_file.relative_to(audio_root).as_posix(),
      }
    )

  return {
    "id": re.sub(r"[^a-z0-9]+", "-", album_dir.name.lower()).strip("-"),
    "folder": album_dir.name,
    "title": album_title,
    "year": metadata_year,
    "coverPath": cover_path,
    "trackCount": len(tracks),
    "tracks": tracks,
  }


def main() -> int:
  args = parse_args()
  audio_root = resolve_path(args.audio_root).resolve()
  output_path = resolve_path(args.output).resolve()
  audio_extensions = normalize_extensions(args.extensions)

  if not audio_root.exists():
    raise SystemExit(f"Audio root does not exist: {audio_root}")
  if not audio_root.is_dir():
    raise SystemExit(f"Audio root is not a directory: {audio_root}")

  album_dirs = sorted(
    [path for path in audio_root.iterdir() if path.is_dir()],
    key=lambda path: album_sort_key(path.name),
  )
  albums = []
  for album_dir in album_dirs:
    album_payload = build_album(album_dir, audio_root, audio_extensions)
    if album_payload:
      albums.append(album_payload)

  library = {
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "albumCount": len(albums),
    "albums": albums,
  }
  output_path.parent.mkdir(parents=True, exist_ok=True)
  output_path.write_text(json.dumps(library, indent=2), encoding="utf-8")
  print(f"Wrote {output_path} with {len(albums)} albums from {audio_root}.")
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
