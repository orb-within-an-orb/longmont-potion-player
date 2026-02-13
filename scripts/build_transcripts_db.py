#!/usr/bin/env python3
"""
Build a SQLite transcript index from transcripts/index.json.

Outputs (default):
  transcripts/transcripts.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX = ROOT / "transcripts" / "index.json"
DEFAULT_DB = ROOT / "transcripts" / "transcripts.db"


@dataclass(frozen=True)
class TrackRow:
  album_id: str
  album_title: str
  track_number: int
  track_title: str
  track_path: str
  json_path: str
  txt_path: str
  srt_path: str
  text: str


def utc_now() -> str:
  return datetime.now(timezone.utc).isoformat()


def resolve_path(path: Path) -> Path:
  return path if path.is_absolute() else (ROOT / path)


def ensure_parent(path: Path) -> None:
  path.parent.mkdir(parents=True, exist_ok=True)


def parse_args() -> argparse.Namespace:
  parser = argparse.ArgumentParser(description="Build transcripts SQLite database.")
  parser.add_argument(
    "--index",
    type=Path,
    default=DEFAULT_INDEX,
    help=f"Path to transcript index JSON (default: {DEFAULT_INDEX})",
  )
  parser.add_argument(
    "--output",
    type=Path,
    default=DEFAULT_DB,
    help=f"Path to output SQLite database (default: {DEFAULT_DB})",
  )
  parser.add_argument(
    "--replace",
    action="store_true",
    help="Delete existing DB file before rebuilding.",
  )
  return parser.parse_args()


def create_schema(conn: sqlite3.Connection) -> bool:
  conn.execute("PRAGMA foreign_keys = ON")
  conn.execute(
    """
    CREATE TABLE IF NOT EXISTS meta (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    )
    """
  )
  conn.execute(
    """
    CREATE TABLE IF NOT EXISTS tracks (
      id INTEGER PRIMARY KEY,
      album_id TEXT NOT NULL,
      album_title TEXT NOT NULL,
      track_number INTEGER NOT NULL,
      track_title TEXT NOT NULL,
      track_path TEXT NOT NULL UNIQUE,
      json_path TEXT NOT NULL,
      txt_path TEXT NOT NULL,
      srt_path TEXT NOT NULL,
      text TEXT NOT NULL DEFAULT ''
    )
    """
  )
  conn.execute(
    """
    CREATE TABLE IF NOT EXISTS segments (
      id INTEGER PRIMARY KEY,
      track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
      segment_index INTEGER NOT NULL,
      start_sec REAL NOT NULL,
      end_sec REAL NOT NULL,
      text TEXT NOT NULL,
      UNIQUE(track_id, segment_index)
    )
    """
  )
  conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album_id, track_number)")
  conn.execute("CREATE INDEX IF NOT EXISTS idx_segments_track_time ON segments(track_id, start_sec)")

  fts_enabled = True
  try:
    conn.execute(
      """
      CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts
      USING fts5(
        album_title,
        track_title,
        text,
        track_path UNINDEXED
      )
      """
    )
    conn.execute(
      """
      CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts
      USING fts5(
        album_title,
        track_title,
        text,
        track_path UNINDEXED,
        start_sec UNINDEXED,
        end_sec UNINDEXED
      )
      """
    )
  except sqlite3.OperationalError as exc:
    fts_enabled = False
    print(f"Warning: SQLite FTS5 unavailable, search will use LIKE fallback ({exc})")

  return fts_enabled


def reset_tables(conn: sqlite3.Connection, fts_enabled: bool) -> None:
  conn.execute("DELETE FROM segments")
  conn.execute("DELETE FROM tracks")
  conn.execute("DELETE FROM meta")
  if fts_enabled:
    conn.execute("DELETE FROM tracks_fts")
    conn.execute("DELETE FROM segments_fts")


def load_index(index_path: Path) -> dict[str, Any]:
  return json.loads(index_path.read_text(encoding="utf-8"))


def load_track_row(entry: dict[str, Any]) -> TrackRow:
  return TrackRow(
    album_id=str(entry.get("albumId") or "").strip(),
    album_title=str(entry.get("albumTitle") or "").strip(),
    track_number=int(entry.get("trackNumber") or 0),
    track_title=str(entry.get("trackTitle") or "").strip(),
    track_path=str(entry.get("trackPath") or "").strip(),
    json_path=str(entry.get("jsonPath") or "").strip(),
    txt_path=str(entry.get("txtPath") or "").strip(),
    srt_path=str(entry.get("srtPath") or "").strip(),
    text=str(entry.get("text") or ""),
  )


def load_segments_from_json(transcript_json_path: Path) -> list[dict[str, Any]]:
  if not transcript_json_path.exists():
    return []
  try:
    payload = json.loads(transcript_json_path.read_text(encoding="utf-8"))
  except Exception:
    return []

  rows: list[dict[str, Any]] = []
  for idx, segment in enumerate(payload.get("segments") or [], start=1):
    text = str(segment.get("text") or "").strip()
    if not text:
      continue
    try:
      start_sec = float(segment.get("start", 0.0))
      end_sec = float(segment.get("end", start_sec))
    except Exception:
      continue
    if end_sec < start_sec:
      end_sec = start_sec
    rows.append(
      {
        "segment_index": idx,
        "start_sec": round(start_sec, 3),
        "end_sec": round(end_sec, 3),
        "text": text,
      }
    )
  return rows


def insert_track(
  conn: sqlite3.Connection,
  row: TrackRow,
  fts_enabled: bool,
) -> int:
  cur = conn.execute(
    """
    INSERT INTO tracks (
      album_id,
      album_title,
      track_number,
      track_title,
      track_path,
      json_path,
      txt_path,
      srt_path,
      text
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    (
      row.album_id,
      row.album_title,
      row.track_number,
      row.track_title,
      row.track_path,
      row.json_path,
      row.txt_path,
      row.srt_path,
      row.text,
    ),
  )
  track_id = int(cur.lastrowid)
  if fts_enabled:
    conn.execute(
      """
      INSERT INTO tracks_fts (rowid, album_title, track_title, text, track_path)
      VALUES (?, ?, ?, ?, ?)
      """,
      (track_id, row.album_title, row.track_title, row.text, row.track_path),
    )
  return track_id


def insert_segments(
  conn: sqlite3.Connection,
  track_id: int,
  track_row: TrackRow,
  segments: list[dict[str, Any]],
  fts_enabled: bool,
) -> int:
  count = 0
  for segment in segments:
    cur = conn.execute(
      """
      INSERT INTO segments (
        track_id,
        segment_index,
        start_sec,
        end_sec,
        text
      ) VALUES (?, ?, ?, ?, ?)
      """,
      (
        track_id,
        int(segment["segment_index"]),
        float(segment["start_sec"]),
        float(segment["end_sec"]),
        str(segment["text"]),
      ),
    )
    segment_id = int(cur.lastrowid)
    if fts_enabled:
      conn.execute(
        """
        INSERT INTO segments_fts (
          rowid,
          album_title,
          track_title,
          text,
          track_path,
          start_sec,
          end_sec
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
          segment_id,
          track_row.album_title,
          track_row.track_title,
          str(segment["text"]),
          track_row.track_path,
          float(segment["start_sec"]),
          float(segment["end_sec"]),
        ),
      )
    count += 1
  return count


def main() -> int:
  args = parse_args()
  index_path = resolve_path(args.index)
  db_path = resolve_path(args.output)

  if not index_path.exists():
    print(f"Transcript index not found: {index_path}")
    return 1

  if args.replace and db_path.exists():
    db_path.unlink()

  ensure_parent(db_path)
  payload = load_index(index_path)
  entries = payload.get("entries") or []

  conn = sqlite3.connect(str(db_path))
  conn.row_factory = sqlite3.Row
  try:
    fts_enabled = create_schema(conn)
    reset_tables(conn, fts_enabled)

    track_count = 0
    segment_count = 0
    missing_json_count = 0

    for entry in entries:
      row = load_track_row(entry)
      if not row.track_path:
        continue
      track_id = insert_track(conn, row, fts_enabled)
      track_count += 1

      transcript_json_path = resolve_path(Path(row.json_path))
      segments = load_segments_from_json(transcript_json_path)
      if not segments and row.json_path:
        if not transcript_json_path.exists():
          missing_json_count += 1
      segment_count += insert_segments(conn, track_id, row, segments, fts_enabled)

    conn.executemany(
      "INSERT INTO meta (key, value) VALUES (?, ?)",
      [
        ("generated_at", utc_now()),
        ("index_path", str(index_path.resolve())),
        ("source_model", str(payload.get("model") or "")),
        ("track_count", str(track_count)),
        ("segment_count", str(segment_count)),
        ("fts_enabled", "1" if fts_enabled else "0"),
      ],
    )

    conn.commit()
  finally:
    conn.close()

  print(f"Wrote SQLite transcript index: {db_path}")
  print(f"Tracks: {track_count}")
  print(f"Segments: {segment_count}")
  if missing_json_count:
    print(f"Warning: {missing_json_count} transcript JSON files were missing.")
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
