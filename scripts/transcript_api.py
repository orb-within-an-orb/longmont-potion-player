#!/usr/bin/env python3
"""
Serve LPC static files + transcript search/lookup API.

Endpoints:
  GET /api/transcripts/search?q=<query>&limit=<n>
  GET /api/transcripts/track?trackPath=<relative-path>

Default static root:
  project root (same directory as index.html)
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "transcripts" / "transcripts.db"
DEFAULT_INDEX = ROOT / "transcripts" / "index.json"


@dataclass(frozen=True)
class ApiConfig:
  root_dir: Path
  db_path: Path
  index_path: Path
  audio_dir: Path
  host: str
  port: int


class TranscriptStore:
  def __init__(self, root_dir: Path, db_path: Path, index_path: Path):
    self.root_dir = root_dir
    self.db_path = db_path
    self.index_path = index_path
    self._index_lock = threading.Lock()
    self._index_payload: dict[str, Any] | None = None
    self._index_by_track_path: dict[str, dict[str, Any]] | None = None
    self._index_mtime_ns: int | None = None

  def has_db(self) -> bool:
    return self.db_path.exists()

  def _connect(self) -> sqlite3.Connection:
    conn = sqlite3.connect(str(self.db_path))
    conn.row_factory = sqlite3.Row
    return conn

  def _load_index(self) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    with self._index_lock:
      current_mtime_ns: int | None = None
      if self.index_path.exists():
        try:
          current_mtime_ns = self.index_path.stat().st_mtime_ns
        except Exception:
          current_mtime_ns = None

      if (
        self._index_payload is not None
        and self._index_by_track_path is not None
        and current_mtime_ns == self._index_mtime_ns
      ):
        return self._index_payload, self._index_by_track_path

      payload = {}
      by_track: dict[str, dict[str, Any]] = {}
      if self.index_path.exists():
        try:
          payload = json.loads(self.index_path.read_text(encoding="utf-8"))
          for entry in payload.get("entries") or []:
            track_path = str(entry.get("trackPath") or "").strip()
            if track_path:
              by_track[track_path] = entry
        except Exception:
          # Keep previous cache if we hit a transient partial-write read.
          if self._index_payload is not None and self._index_by_track_path is not None:
            return self._index_payload, self._index_by_track_path

      self._index_payload = payload
      self._index_by_track_path = by_track
      self._index_mtime_ns = current_mtime_ns
      return payload, by_track

  @staticmethod
  def _normalize_query(query: str) -> str:
    return " ".join(query.strip().split())

  @staticmethod
  def _clamp_limit(value: int, minimum: int = 1, maximum: int = 100) -> int:
    return max(minimum, min(maximum, value))

  @staticmethod
  def _to_result_row(
    album_id: str,
    album_title: str,
    track_number: int,
    track_title: str,
    track_path: str,
    start_sec: float | None,
    end_sec: float | None,
    snippet: str,
    score: float,
    source: str,
  ) -> dict[str, Any]:
    return {
      "albumId": album_id,
      "albumTitle": album_title,
      "trackNumber": track_number,
      "trackTitle": track_title,
      "trackPath": track_path,
      "startSec": start_sec,
      "endSec": end_sec,
      "snippet": snippet,
      "score": score,
      "source": source,
    }

  def search(self, query: str, limit: int) -> tuple[str, list[dict[str, Any]]]:
    q = self._normalize_query(query)
    if not q:
      return ("none", [])
    limit = self._clamp_limit(limit)

    if self.has_db():
      try:
        db_results = self._search_db(q, limit)
        if db_results:
          return ("sqlite", db_results)
      except Exception:
        pass

    return ("index-json", self._search_index(q, limit))

  def get_track(self, track_path: str) -> tuple[str, dict[str, Any] | None]:
    path = track_path.strip()
    if not path:
      return ("none", None)

    if self.has_db():
      try:
        row = self._get_track_db(path)
        if row:
          return ("sqlite", row)
      except Exception:
        pass

    return ("index-json", self._get_track_index(path))

  def _search_db(self, query: str, limit: int) -> list[dict[str, Any]]:
    conn = self._connect()
    try:
      # Prefer segment-level hits for timestamped playback.
      segment_rows = conn.execute(
        """
        SELECT
          t.album_id,
          t.album_title,
          t.track_number,
          t.track_title,
          t.track_path,
          s.start_sec,
          s.end_sec,
          s.text AS snippet,
          bm25(segments_fts) AS rank
        FROM segments_fts
        JOIN segments AS s
          ON s.id = segments_fts.rowid
        JOIN tracks AS t
          ON t.id = s.track_id
        WHERE segments_fts MATCH ?
        ORDER BY rank ASC
        LIMIT ?
        """,
        (query, limit),
      ).fetchall()

      track_rows = conn.execute(
        """
        SELECT
          t.album_id,
          t.album_title,
          t.track_number,
          t.track_title,
          t.track_path,
          NULL AS start_sec,
          NULL AS end_sec,
          t.text AS snippet,
          bm25(tracks_fts) AS rank
        FROM tracks_fts
        JOIN tracks AS t
          ON t.id = tracks_fts.rowid
        WHERE tracks_fts MATCH ?
        ORDER BY rank ASC
        LIMIT ?
        """,
        (query, limit),
      ).fetchall()

      merged: list[dict[str, Any]] = []
      seen: set[tuple[str, float | None]] = set()
      for row in list(segment_rows) + list(track_rows):
        key = (row["track_path"], row["start_sec"])
        if key in seen:
          continue
        seen.add(key)
        snippet = str(row["snippet"] or "").strip().replace("\n", " ")
        if len(snippet) > 240:
          snippet = f"{snippet[:237]}..."
        rank = float(row["rank"]) if row["rank"] is not None else 0.0
        merged.append(
          self._to_result_row(
            album_id=str(row["album_id"]),
            album_title=str(row["album_title"]),
            track_number=int(row["track_number"]),
            track_title=str(row["track_title"]),
            track_path=str(row["track_path"]),
            start_sec=float(row["start_sec"]) if row["start_sec"] is not None else None,
            end_sec=float(row["end_sec"]) if row["end_sec"] is not None else None,
            snippet=snippet,
            score=-rank,
            source="sqlite",
          )
        )
        if len(merged) >= limit:
          break
      return merged
    finally:
      conn.close()

  def _search_index(self, query: str, limit: int) -> list[dict[str, Any]]:
    payload, _ = self._load_index()
    entries = payload.get("entries") or []
    query_l = query.lower()
    matches: list[dict[str, Any]] = []

    for entry in entries:
      album_title = str(entry.get("albumTitle") or "")
      track_title = str(entry.get("trackTitle") or "")
      track_path = str(entry.get("trackPath") or "")
      text = str(entry.get("text") or "")
      if not track_path:
        continue

      album_l = album_title.lower()
      track_l = track_title.lower()
      text_l = text.lower()

      album_idx = album_l.find(query_l)
      track_idx = track_l.find(query_l)
      text_idx = text_l.find(query_l)
      if album_idx < 0 and track_idx < 0 and text_idx < 0:
        continue

      score = 0
      if track_idx >= 0:
        score += 500 - min(track_idx, 200)
      if album_idx >= 0:
        score += 220 - min(album_idx, 120)
      if text_idx >= 0:
        score += 110 - min(text_idx, 100)

      snippet = text
      if text_idx >= 0 and text:
        start = max(0, text_idx - 70)
        end = min(len(text), text_idx + len(query_l) + 90)
        snippet = text[start:end]
        if start > 0:
          snippet = f"...{snippet}"
        if end < len(text):
          snippet = f"{snippet}..."
      elif not snippet:
        snippet = f"{track_title} · {album_title}"

      matches.append(
        self._to_result_row(
          album_id=str(entry.get("albumId") or ""),
          album_title=album_title,
          track_number=int(entry.get("trackNumber") or 0),
          track_title=track_title,
          track_path=track_path,
          start_sec=0.0,
          end_sec=None,
          snippet=snippet,
          score=float(score),
          source="index-json",
        )
      )

    matches.sort(key=lambda row: (-row["score"], row["trackPath"]))
    return matches[:limit]

  def _get_track_db(self, track_path: str) -> dict[str, Any] | None:
    conn = self._connect()
    try:
      track_row = conn.execute(
        """
        SELECT
          id,
          album_id,
          album_title,
          track_number,
          track_title,
          track_path,
          text
        FROM tracks
        WHERE track_path = ?
        """,
        (track_path,),
      ).fetchone()
      if not track_row:
        return None

      segment_rows = conn.execute(
        """
        SELECT
          segment_index,
          start_sec,
          end_sec,
          text
        FROM segments
        WHERE track_id = ?
        ORDER BY segment_index ASC
        """,
        (int(track_row["id"]),),
      ).fetchall()
      return {
        "albumId": str(track_row["album_id"]),
        "albumTitle": str(track_row["album_title"]),
        "trackNumber": int(track_row["track_number"]),
        "trackTitle": str(track_row["track_title"]),
        "trackPath": str(track_row["track_path"]),
        "text": str(track_row["text"] or ""),
        "segments": [
          {
            "start": float(row["start_sec"]),
            "end": float(row["end_sec"]),
            "text": str(row["text"]),
          }
          for row in segment_rows
        ],
      }
    finally:
      conn.close()

  def _get_track_index(self, track_path: str) -> dict[str, Any] | None:
    _, by_track_path = self._load_index()
    entry = by_track_path.get(track_path)
    if not entry:
      return None

    track = {
      "albumId": str(entry.get("albumId") or ""),
      "albumTitle": str(entry.get("albumTitle") or ""),
      "trackNumber": int(entry.get("trackNumber") or 0),
      "trackTitle": str(entry.get("trackTitle") or ""),
      "trackPath": str(entry.get("trackPath") or ""),
      "text": str(entry.get("text") or ""),
      "segments": [],
    }

    json_path = str(entry.get("jsonPath") or "").strip()
    if json_path:
      full_path = self.root_dir / json_path
      if full_path.exists():
        try:
          payload = json.loads(full_path.read_text(encoding="utf-8"))
          track["segments"] = payload.get("segments") or []
          track["text"] = str(payload.get("text") or track["text"])
        except Exception:
          pass
    return track


class TranscriptApiHandler(SimpleHTTPRequestHandler):
  # assigned during server creation
  store: TranscriptStore
  audio_fallback_dir: Path = Path(os.environ.get("LPC_AUDIO_DIR", "/audio"))

  def translate_path(self, path: str) -> str:
    # Keep app code in /app while allowing audio from a separate mount.
    translated = super().translate_path(path)
    if path.startswith("/api/"):
      return translated

    local_path = Path(translated)
    if local_path.exists():
      return translated

    relative_path = unquote(urlparse(path).path).lstrip("/")
    if not relative_path:
      return translated

    fallback = self.audio_fallback_dir / relative_path
    if fallback.exists():
      return str(fallback)
    return translated

  def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
    body = json.dumps(payload).encode("utf-8")
    self.send_response(int(status))
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.send_header("Cache-Control", "no-store")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def _send_error_json(self, message: str, status: HTTPStatus) -> None:
    self._send_json({"error": message}, status=status)

  @staticmethod
  def _parse_byte_range(range_header: str, file_size: int) -> tuple[int, int]:
    if file_size <= 0:
      raise ValueError("empty file")
    if not range_header.startswith("bytes="):
      raise ValueError("unsupported range unit")

    spec = range_header.split("=", 1)[1].strip()
    if "," in spec:
      spec = spec.split(",", 1)[0].strip()
    if "-" not in spec:
      raise ValueError("invalid range format")

    start_s, end_s = spec.split("-", 1)
    if not start_s:
      suffix_len = int(end_s)
      if suffix_len <= 0:
        raise ValueError("invalid suffix range")
      if suffix_len >= file_size:
        return (0, file_size - 1)
      return (file_size - suffix_len, file_size - 1)

    start = int(start_s)
    if start < 0 or start >= file_size:
      raise ValueError("range start out of bounds")

    if not end_s:
      return (start, file_size - 1)

    end = int(end_s)
    if end < start:
      raise ValueError("range end before start")
    return (start, min(end, file_size - 1))

  def _handle_static_range(self, parsed_path: str, send_body: bool = True) -> bool:
    range_header = self.headers.get("Range")
    if not range_header or parsed_path.startswith("/api/"):
      return False

    local_path = Path(self.translate_path(parsed_path))
    if not local_path.exists() or not local_path.is_file():
      return False

    stat_result = local_path.stat()
    file_size = int(stat_result.st_size)

    try:
      start, end = self._parse_byte_range(range_header, file_size)
    except Exception:
      self.send_response(int(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE))
      self.send_header("Content-Range", f"bytes */{file_size}")
      self.send_header("Accept-Ranges", "bytes")
      self.send_header("Content-Length", "0")
      self.end_headers()
      return True

    content_type = self.guess_type(str(local_path))
    length = end - start + 1
    self.send_response(int(HTTPStatus.PARTIAL_CONTENT))
    self.send_header("Content-type", content_type)
    self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
    self.send_header("Content-Length", str(length))
    self.send_header("Accept-Ranges", "bytes")
    self.send_header("Last-Modified", self.date_time_string(stat_result.st_mtime))
    self.end_headers()

    if not send_body:
      return True

    try:
      with local_path.open("rb") as fh:
        fh.seek(start)
        remaining = length
        while remaining > 0:
          chunk = fh.read(min(64 * 1024, remaining))
          if not chunk:
            break
          self.wfile.write(chunk)
          remaining -= len(chunk)
    except (BrokenPipeError, ConnectionResetError):
      pass

    return True

  def do_GET(self) -> None:
    parsed = urlparse(self.path)
    if parsed.path == "/api/transcripts/search":
      params = parse_qs(parsed.query)
      query = (params.get("q") or [""])[0]
      limit_raw = (params.get("limit") or ["40"])[0]
      try:
        limit = int(limit_raw)
      except Exception:
        limit = 40

      source, results = self.store.search(query=query, limit=limit)
      self._send_json(
        {
          "query": query,
          "limit": limit,
          "source": source,
          "results": results,
        }
      )
      return

    if parsed.path == "/api/transcripts/track":
      params = parse_qs(parsed.query)
      track_path = (params.get("trackPath") or [""])[0]
      source, track = self.store.get_track(track_path=track_path)
      if not track:
        self._send_error_json("track not found", HTTPStatus.NOT_FOUND)
        return
      self._send_json({"source": source, "track": track})
      return

    if self._handle_static_range(parsed.path, send_body=True):
      return

    try:
      super().do_GET()
    except (BrokenPipeError, ConnectionResetError):
      pass

  def do_HEAD(self) -> None:
    parsed = urlparse(self.path)
    if self._handle_static_range(parsed.path, send_body=False):
      return
    super().do_HEAD()

  def log_message(self, format: str, *args: Any) -> None:
    print(f"{self.address_string()} - {format % args}")


def parse_args() -> argparse.Namespace:
  parser = argparse.ArgumentParser(description="Serve LPC app + transcript API.")
  parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
  parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
  parser.add_argument(
    "--root-dir",
    type=Path,
    default=ROOT,
    help=f"Static root containing index.html (default: {ROOT})",
  )
  parser.add_argument(
    "--db",
    type=Path,
    default=DEFAULT_DB,
    help=f"SQLite transcript database path (default: {DEFAULT_DB})",
  )
  parser.add_argument(
    "--index",
    type=Path,
    default=DEFAULT_INDEX,
    help=f"Transcript index JSON path (default: {DEFAULT_INDEX})",
  )
  parser.add_argument(
    "--audio-dir",
    type=Path,
    default=Path(os.environ.get("LPC_AUDIO_DIR", str(ROOT / "audio"))),
    help=(
      "Fallback directory for audio/cover files when they are not under --root-dir "
      "(default: LPC_AUDIO_DIR or ./audio)"
    ),
  )
  return parser.parse_args()


def main() -> int:
  args = parse_args()
  config = ApiConfig(
    root_dir=(args.root_dir if args.root_dir.is_absolute() else ROOT / args.root_dir).resolve(),
    db_path=(args.db if args.db.is_absolute() else ROOT / args.db).resolve(),
    index_path=(args.index if args.index.is_absolute() else ROOT / args.index).resolve(),
    audio_dir=(args.audio_dir if args.audio_dir.is_absolute() else ROOT / args.audio_dir).resolve(),
    host=args.host,
    port=args.port,
  )

  store = TranscriptStore(config.root_dir, config.db_path, config.index_path)

  handler_cls = TranscriptApiHandler
  handler_cls.store = store
  handler_cls.audio_fallback_dir = config.audio_dir
  server = ThreadingHTTPServer(
    (config.host, config.port),
    lambda *handler_args, **handler_kwargs: handler_cls(
      *handler_args,
      directory=str(config.root_dir),
      **handler_kwargs,
    ),
  )

  print(
    f"Serving LPC app + transcript API on http://{config.host}:{config.port} "
    f"(root={config.root_dir}, db={config.db_path}, audio={config.audio_dir})"
  )
  try:
    server.serve_forever()
  except KeyboardInterrupt:
    print("\nShutting down.")
  finally:
    server.server_close()
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
