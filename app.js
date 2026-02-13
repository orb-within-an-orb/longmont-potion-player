/* ═══════════════════════════════════════════════════════════
   LPC SWITCHBOARD DISPATCH — Wallet-Sized Wildfire Player
   ═══════════════════════════════════════════════════════════ */

// ── DOM ──
const $ = (id) => document.getElementById(id);
const operatorEl = $("operator");
const statsEl = $("stats");
const signalEl = $("signal");
const patchCountEl = $("patchCount");
const patchAllBtn = $("patchAllBtn");
const dropAllBtn = $("dropAllBtn");
const runBtn = $("runBtn");
const shuffleBtn = $("shuffleBtn");
const lineMatrix = $("lineMatrix");
const matrixView = $("matrixView");
const calllogView = $("calllogView");
const calllog = $("calllog");
const backBtn = $("backBtn");
const consoleTrack = $("consoleTrack");
const consoleChain = $("consoleChain");
const prevBtn = $("prevBtn");
const skipBackBtn = $("skipBackBtn");
const engageBtn = $("engageBtn");
const skipFwdBtn = $("skipFwdBtn");
const nextBtn = $("nextBtn");
const seekBar = $("seekBar");
const seekTime = $("seekTime");
const audio = $("audio");
const searchInput = $("searchInput");
const searchBtn = $("searchBtn");
const searchClearBtn = $("searchClearBtn");
const searchStatus = $("searchStatus");
const searchResults = $("searchResults");
const consoleTranscript = $("consoleTranscript");
const consoleTranscriptLine = $("consoleTranscriptLine");

// ── STATE ──
const state = {
  library: null,
  patched: new Set(),
  openAlbumId: null,
  queue: [],
  queueIdx: -1,
  queueLabel: "",
  seeking: false,
  trackLookup: new Map(),
  transcriptIndex: null,
  transcriptIndexByTrackPath: new Map(),
  transcriptByTrackPath: new Map(),
  transcriptApiAvailable: null,
  transcriptLoadToken: 0,
  transcriptEntryCount: 0,
  searchSegmentsByTrackPath: new Map(),
  searchRunToken: 0,
  searchDebounceTimer: null,
  currentTranscriptTrackPath: "",
  currentTranscriptText: "",
  currentTranscriptSegments: [],
  currentTranscriptSegmentIdx: -1,
};

// ── CONSTANTS ──
const SEARCH_RESULT_LIMIT = 40;
const SEARCH_SEGMENT_ENRICH_LIMIT = 20;
const SEARCH_CLICK_PREROLL_SEC = 2;
const SEARCH_INPUT_DEBOUNCE_MS = 180;
const API_TIMEOUT_MS = 3500;
const TRANSCRIPT_INDEX_REFRESH_MS = 30000;
const OPERATORS = [
  "Mummy Napkin",
  "Grover Knox",
  "Cornelius Fiddlebone",
  "Prick Baxter",
  "Rick Stedman Slick",
  "Dirk Funk",
  "Peg-Leg Howell",
  "Duncan Whopper",
  "Fifi Nono",
  "Nannette Nunanacci",
  "Buddy Gripple",
  "Hoyt Herringbone",
  "Frederick Frick",
  "Reginald Mapplethorpe",
  "Embroidered Nipper",
  "Admiral Whip Babbit",
  "Doctor Strunk",
  "Arthur Schattner",
];

const SIGNALS = [
  "Line noise check: who is this?",
  "Caller ID reports Mummy Napkin.",
  "Crime desk energy, no clean handoffs.",
  "Patch through: medley mode engaged.",
  "Interloper routing active on this switchboard.",
  "Wallet-sized wildfire in progress.",
  "Septic talk levels: volatile.",
  "This line sounds choppy and dangerous.",
  "Do you have... Turtle Pleasure?",
  "UPS. Got a bowel for you out here.",
  "Trapezoid of Discovery: membership pending.",
  "Orb Within An Orb routing protocol.",
  "Historical Hair Society teleconference.",
  "Himalayan Quasar Magnet School on line two.",
  "Conference bridge: patching unknown parties.",
  "Dormant Utopia Records, how may I direct your call?",
  "Raccoon Hunters dispatch. Signal strong.",
  "Fog machine installation inquiry in progress.",
  "Sausage desk. Crime-level seasoning detected.",
  "Pork Chop Surprise: all units mobilize.",
  "Who is this? What do you want?",
  "Talkin' whip on an open line.",
  "Gelatinous parcel en route. No signature required.",
  "Satan City CD Store: checking inventory.",
  "Implement of Prognosis on standby.",
  "Rub-A-Dub House dispatch. All clear.",
  "NBS Electronics: signal interference detected.",
  "Evergreen Motel: no vacancies. Line hot.",
];

// ── COVER PATTERNS ──
const PATTERNS = [
  (v) => `radial-gradient(circle at ${25 + (v % 50)}% ${25 + (v % 50)}%, #fff 1.5%, transparent 2.5%, transparent 6%, rgba(255,255,255,.35) 6.5%, transparent 7.5%, transparent 13%, rgba(255,255,255,.25) 13.5%, transparent 14.5%, transparent 22%, rgba(255,255,255,.18) 22.5%, transparent 23.5%), #111`,
  (v) => `repeating-linear-gradient(${30 + (v % 120)}deg, transparent, transparent 2px, rgba(255,255,255,.4) 2px, rgba(255,255,255,.4) 3px), #111`,
  (v) => `radial-gradient(circle, rgba(255,255,255,.6) 1px, transparent 1.5px) 0 0/${(v % 4) + 4}px ${(v % 4) + 4}px, #111`,
  (v) => `repeating-conic-gradient(from ${v % 180}deg at 50% 50%, transparent 0deg 4deg, rgba(255,255,255,.25) 4deg 5.5deg), #111`,
  (v) => `repeating-linear-gradient(${v % 50}deg, transparent, transparent 2px, rgba(255,255,255,.25) 2px, rgba(255,255,255,.25) 3px), repeating-linear-gradient(${90 + (v % 50)}deg, transparent, transparent 3px, rgba(255,255,255,.2) 3px, rgba(255,255,255,.2) 4px), #111`,
  (v) => `linear-gradient(rgba(255,255,255,.2) 1px, transparent 1px) 0 0/${(v % 5) + 4}px ${(v % 5) + 4}px, linear-gradient(90deg, rgba(255,255,255,.2) 1px, transparent 1px) 0 0/${(v % 5) + 4}px ${(v % 5) + 4}px, #111`,
  (v) => `repeating-conic-gradient(rgba(255,255,255,.18) 0% 25%, transparent 0% 50%) 0 0/${(v % 5) + 6}px ${(v % 5) + 6}px, #111`,
  (v) => `radial-gradient(circle at ${20 + (v % 30)}% ${60 + (v % 20)}%, rgba(255,255,255,.3) 0%, transparent 30%), radial-gradient(circle at ${60 + (v % 30)}% ${20 + (v % 30)}%, rgba(255,255,255,.25) 0%, transparent 35%), repeating-linear-gradient(${v % 180}deg, transparent, transparent 5px, rgba(255,255,255,.12) 5px, rgba(255,255,255,.12) 6px), #111`,
];

// ── UTILITIES ──
function esc(s) {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function enc(path) {
  return path.split("/").map(encodeURIComponent).join("/");
}

function hash(s) {
  let h = 0;
  for (const c of s) {
    h = (h << 5) - h + c.charCodeAt(0);
    h |= 0;
  }
  return Math.abs(h);
}

function shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function pick(arr) {
  return arr[Math.floor(Math.random() * arr.length)];
}

function fmtTime(s) {
  if (!s || !isFinite(s)) {
    return "0:00";
  }
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, "0")}`;
}

function fmtClock(s) {
  return `[${fmtTime(s)}]`;
}

function getPattern(seed) {
  return PATTERNS[seed % PATTERNS.length]((seed >> 3) % 100);
}

function normalizeText(value) {
  return String(value || "").trim().replace(/\s+/g, " ");
}

function lc(value) {
  return normalizeText(value).toLowerCase();
}

function slugify(value) {
  const s = String(value || "").toLowerCase();
  const slug = s.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return slug || "track";
}

function makeSnippet(text, queryLower) {
  const clean = normalizeText(text);
  if (!clean) {
    return "";
  }
  const textLower = clean.toLowerCase();
  const idx = textLower.indexOf(queryLower);
  if (idx < 0) {
    return clean.length > 160 ? `${clean.slice(0, 157)}...` : clean;
  }
  const start = Math.max(0, idx - 70);
  const end = Math.min(clean.length, idx + queryLower.length + 90);
  const prefix = start > 0 ? "..." : "";
  const suffix = end < clean.length ? "..." : "";
  return `${prefix}${clean.slice(start, end)}${suffix}`;
}

function getAlbum(id) {
  return state.library.albums.find((a) => a.id === id);
}

function nowEntry() {
  return state.queue[state.queueIdx] || null;
}

function getTrackLookup(trackPath) {
  return state.trackLookup.get(trackPath) || null;
}

function setSearchStatus(text) {
  searchStatus.textContent = text;
}

function setTranscriptLine(text) {
  consoleTranscriptLine.textContent = text;
}

async function fetchJson(url, timeoutMs = API_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      cache: "no-store",
      signal: controller.signal,
    });
    return res;
  } finally {
    clearTimeout(timer);
  }
}

// ── TRANSCRIPT DATA ──
function buildTrackLookupMap() {
  state.trackLookup = new Map();
  state.library.albums.forEach((album) => {
    album.tracks.forEach((track) => {
      state.trackLookup.set(track.path, {
        albumId: album.id,
        albumTitle: album.title,
        trackNumber: track.number,
        trackTitle: track.title,
        path: track.path,
      });
    });
  });
}

async function loadTranscriptIndex(options = {}) {
  const silent = Boolean(options.silent);
  try {
    const res = await fetch("transcripts/index.json", { cache: "no-store" });
    if (!res.ok) {
      throw new Error(String(res.status));
    }
    const payload = await res.json();
    const entries = payload.entries || [];
    const changed = entries.length !== state.transcriptEntryCount;
    state.transcriptEntryCount = entries.length;
    state.transcriptIndex = payload;
    state.transcriptIndexByTrackPath = new Map(
      entries
        .filter((entry) => entry.trackPath)
        .map((entry) => [entry.trackPath, entry]),
    );
    if (!silent || changed) {
      setSearchStatus(`TRANSCRIPTS READY (${entries.length} TRACKS INDEXED).`);
    }
  } catch {
    state.transcriptIndex = null;
    state.transcriptIndexByTrackPath = new Map();
    state.transcriptEntryCount = 0;
    if (!silent) {
      setSearchStatus("TRANSCRIPT INDEX NOT FOUND. API SEARCH WILL STILL BE TRIED.");
    }
  }
}

async function searchViaApi(query) {
  if (state.transcriptApiAvailable === false) {
    return null;
  }
  const url = `/api/transcripts/search?q=${encodeURIComponent(query)}&limit=${SEARCH_RESULT_LIMIT}`;
  try {
    const res = await fetchJson(url);
    if (!res.ok) {
      if (res.status === 404) {
        state.transcriptApiAvailable = false;
      }
      return null;
    }
    const payload = await res.json();
    if (!Array.isArray(payload.results)) {
      return null;
    }
    state.transcriptApiAvailable = true;
    return {
      source: payload.source || "sqlite",
      results: payload.results,
    };
  } catch {
    return null;
  }
}

function findSegmentTextMatch(segments, queryLower) {
  if (!queryLower || !Array.isArray(segments) || !segments.length) {
    return null;
  }
  for (const segment of segments) {
    if (segment.text.toLowerCase().includes(queryLower)) {
      return segment;
    }
  }
  return null;
}

async function loadSearchSegmentsForEntry(entry) {
  const trackPath = normalizeText(entry.trackPath);
  if (!trackPath) {
    return [];
  }

  if (state.searchSegmentsByTrackPath.has(trackPath)) {
    return state.searchSegmentsByTrackPath.get(trackPath);
  }

  const cachedTrack = state.transcriptByTrackPath.get(trackPath);
  if (cachedTrack && Array.isArray(cachedTrack.segments) && cachedTrack.segments.length) {
    const normalized = normalizeSegments(cachedTrack.segments);
    state.searchSegmentsByTrackPath.set(trackPath, normalized);
    return normalized;
  }

  const jsonPath = normalizeText(entry.jsonPath);
  if (!jsonPath) {
    state.searchSegmentsByTrackPath.set(trackPath, []);
    return [];
  }

  try {
    const res = await fetch(enc(jsonPath), { cache: "force-cache" });
    if (!res.ok) {
      state.searchSegmentsByTrackPath.set(trackPath, []);
      return [];
    }
    const payload = await res.json();
    const normalized = normalizeSegments(payload.segments || []);
    state.searchSegmentsByTrackPath.set(trackPath, normalized);
    return normalized;
  } catch {
    state.searchSegmentsByTrackPath.set(trackPath, []);
    return [];
  }
}

async function hydrateIndexJsonResultTimestamps(results, query) {
  const queryLower = lc(query);
  if (!queryLower || !Array.isArray(results) || !results.length) {
    return results;
  }

  const candidates = results
    .filter((result) => {
      const startSec = Number(result.startSec);
      return !isFinite(startSec) || startSec <= 0;
    })
    .slice(0, SEARCH_SEGMENT_ENRICH_LIMIT);

  await Promise.all(
    candidates.map(async (result) => {
      const trackPath = normalizeText(result.trackPath);
      if (!trackPath) {
        return;
      }
      const entry = state.transcriptIndexByTrackPath.get(trackPath);
      if (!entry) {
        return;
      }
      const segments = await loadSearchSegmentsForEntry(entry);
      const matchedSegment = findSegmentTextMatch(segments, queryLower);
      if (!matchedSegment) {
        return;
      }
      result.startSec = matchedSegment.start;
      result.endSec = matchedSegment.end;
      result.snippet = makeSnippet(matchedSegment.text, queryLower);
    }),
  );

  return results;
}

async function searchViaIndex(query) {
  const queryLower = lc(query);
  const payload = state.transcriptIndex;
  if (!payload || !Array.isArray(payload.entries)) {
    return [];
  }

  const matches = [];
  for (const entry of payload.entries) {
    const albumTitle = normalizeText(entry.albumTitle);
    const trackTitle = normalizeText(entry.trackTitle);
    const trackPath = normalizeText(entry.trackPath);
    const text = normalizeText(entry.text);
    if (!trackPath) {
      continue;
    }

    const albumL = albumTitle.toLowerCase();
    const trackL = trackTitle.toLowerCase();
    const textL = text.toLowerCase();
    const albumIdx = albumL.indexOf(queryLower);
    const trackIdx = trackL.indexOf(queryLower);
    const textIdx = textL.indexOf(queryLower);

    if (albumIdx < 0 && trackIdx < 0 && textIdx < 0) {
      continue;
    }

    let score = 0;
    if (trackIdx >= 0) {
      score += 500 - Math.min(trackIdx, 250);
    }
    if (albumIdx >= 0) {
      score += 240 - Math.min(albumIdx, 160);
    }
    if (textIdx >= 0) {
      score += 120 - Math.min(textIdx, 100);
    }

    matches.push({
      albumId: normalizeText(entry.albumId),
      albumTitle,
      trackNumber: Number(entry.trackNumber) || 0,
      trackTitle,
      trackPath,
      startSec: null,
      endSec: null,
      snippet: textIdx >= 0 ? makeSnippet(text, queryLower) : `${trackTitle} · ${albumTitle}`,
      score,
      source: "index-json",
      textMatched: textIdx >= 0,
      entry,
    });
  }

  matches.sort((a, b) => b.score - a.score || a.trackPath.localeCompare(b.trackPath));
  const ranked = matches.slice(0, SEARCH_RESULT_LIMIT);
  const enrichCandidates = ranked.slice(0, SEARCH_SEGMENT_ENRICH_LIMIT);

  await Promise.all(
    enrichCandidates.map(async (result) => {
      if (!result.textMatched || !result.entry) {
        return;
      }
      const segments = await loadSearchSegmentsForEntry(result.entry);
      const matchedSegment = findSegmentTextMatch(segments, queryLower);
      if (!matchedSegment) {
        return;
      }
      result.startSec = matchedSegment.start;
      result.endSec = matchedSegment.end;
      result.snippet = makeSnippet(matchedSegment.text, queryLower);
    }),
  );

  ranked.forEach((result) => {
    delete result.textMatched;
    delete result.entry;
  });

  return ranked;
}

function renderSearchResults(results, query, source) {
  if (!query.trim()) {
    searchResults.innerHTML = "";
    setSearchStatus("ENTER A TERM TO SEARCH TRANSCRIPTS.");
    return;
  }

  if (!results.length) {
    searchResults.innerHTML = "";
    setSearchStatus("NO TRANSCRIPT MATCHES FOUND.");
    return;
  }

  setSearchStatus(`FOUND ${results.length} MATCHES VIA ${String(source).toUpperCase()}.`);

  const html = results
    .map((result, idx) => {
      const timeLabel = result.startSec != null ? fmtTime(Number(result.startSec) || 0) : "--:--";
      const trackNum = result.trackNumber ? String(result.trackNumber).padStart(2, "0") : "--";
      return `
        <li class="intel-result" data-track-path="${esc(result.trackPath)}" data-start-sec="${Number(result.startSec) || 0}">
          <div class="intel-result-head">
            <span class="intel-result-rank">${String(idx + 1).padStart(2, "0")}</span>
            <span class="intel-result-track">${trackNum} · ${esc(result.trackTitle || "UNKNOWN TRACK")}</span>
            <span class="intel-result-time">${esc(timeLabel)}</span>
          </div>
          <div class="intel-result-album">${esc(result.albumTitle || "UNKNOWN ALBUM")}</div>
          <div class="intel-result-snippet">${esc(result.snippet || "")}</div>
        </li>
      `;
    })
    .join("");

  searchResults.innerHTML = html;
}

async function runTranscriptSearch() {
  const runToken = ++state.searchRunToken;
  const query = normalizeText(searchInput.value);
  if (!query) {
    if (runToken === state.searchRunToken) {
      renderSearchResults([], "", "none");
    }
    return;
  }

  if (!state.transcriptIndex) {
    await loadTranscriptIndex({ silent: true });
    if (runToken !== state.searchRunToken) {
      return;
    }
  }

  setSearchStatus("SEARCHING TRANSCRIPTS...");

  const apiResults = await searchViaApi(query);
  if (runToken !== state.searchRunToken) {
    return;
  }
  if (apiResults && Array.isArray(apiResults.results) && apiResults.results.length > 0) {
    const resolvedResults = apiResults.source === "index-json"
      ? await hydrateIndexJsonResultTimestamps(apiResults.results, query)
      : apiResults.results;
    if (runToken !== state.searchRunToken) {
      return;
    }
    renderSearchResults(resolvedResults, query, apiResults.source);
    return;
  }

  const localResults = await searchViaIndex(query);
  if (runToken !== state.searchRunToken) {
    return;
  }
  renderSearchResults(localResults, query, "index-json");
}

function normalizeSegments(rawSegments) {
  if (!Array.isArray(rawSegments)) {
    return [];
  }
  return rawSegments
    .map((segment) => {
      const start = Number(segment.start);
      const end = Number(segment.end);
      const text = normalizeText(segment.text);
      if (!isFinite(start) || !isFinite(end) || !text) {
        return null;
      }
      return {
        start: Math.max(0, start),
        end: Math.max(start, end),
        text,
      };
    })
    .filter(Boolean);
}

function setCurrentTranscript(trackPath, payload) {
  state.currentTranscriptTrackPath = trackPath;
  state.currentTranscriptText = normalizeText(payload.text || "");
  state.currentTranscriptSegments = normalizeSegments(payload.segments || []);
  state.currentTranscriptSegmentIdx = -1;

  if (state.currentTranscriptSegments.length) {
    updateTranscriptLineForTime(audio.currentTime || 0, true);
    return;
  }
  if (state.currentTranscriptText) {
    const summary = state.currentTranscriptText.length > 190
      ? `${state.currentTranscriptText.slice(0, 187)}...`
      : state.currentTranscriptText;
    setTranscriptLine(summary);
    return;
  }
  setTranscriptLine("TRANSCRIPT NOT AVAILABLE FOR THIS TRACK.");
}

function clearCurrentTranscript(message) {
  state.currentTranscriptTrackPath = "";
  state.currentTranscriptText = "";
  state.currentTranscriptSegments = [];
  state.currentTranscriptSegmentIdx = -1;
  setTranscriptLine(message);
}

async function loadTrackTranscriptFromApi(trackPath) {
  if (state.transcriptApiAvailable === false) {
    return null;
  }
  try {
    const url = `/api/transcripts/track?trackPath=${encodeURIComponent(trackPath)}`;
    const res = await fetchJson(url);
    if (!res.ok) {
      return null;
    }
    const payload = await res.json();
    if (!payload || !payload.track) {
      return null;
    }
    state.transcriptApiAvailable = true;
    return payload.track;
  } catch {
    return null;
  }
}

async function loadTrackTranscriptFromFiles(trackPath) {
  const entry = state.transcriptIndexByTrackPath.get(trackPath) || null;
  const track = getTrackLookup(trackPath);
  const candidates = [];

  if (entry && entry.jsonPath) {
    candidates.push({
      url: enc(entry.jsonPath),
      entry,
    });
  }

  if (track) {
    const baseName = `${String(track.trackNumber).padStart(3, "0")}-${slugify(track.trackTitle)}`;
    candidates.push({
      url: enc(`transcripts/${track.albumId}/${baseName}.json`),
      entry: entry || {
        albumId: track.albumId,
        albumTitle: track.albumTitle,
        trackNumber: track.trackNumber,
        trackTitle: track.trackTitle,
        trackPath: track.path,
        text: "",
      },
    });
  }

  for (const candidate of candidates) {
    try {
      const res = await fetch(candidate.url, { cache: "no-store" });
      if (!res.ok) {
        continue;
      }
      const payload = await res.json();
      const fallbackEntry = candidate.entry || {};
      return {
        albumId: payload.albumId || fallbackEntry.albumId,
        albumTitle: payload.albumTitle || fallbackEntry.albumTitle,
        trackNumber: payload.trackNumber || fallbackEntry.trackNumber,
        trackTitle: payload.trackTitle || fallbackEntry.trackTitle,
        trackPath: payload.trackPath || fallbackEntry.trackPath,
        text: payload.text || fallbackEntry.text || "",
        segments: payload.segments || [],
      };
    } catch {
      continue;
    }
  }

  return null;
}

async function maybeLoadTrackTranscript(trackPath) {
  if (!trackPath) {
    clearCurrentTranscript("NO TRACK PLAYING.");
    return;
  }

  if (state.transcriptByTrackPath.has(trackPath)) {
    setCurrentTranscript(trackPath, state.transcriptByTrackPath.get(trackPath));
    return;
  }

  const token = ++state.transcriptLoadToken;
  setTranscriptLine("LOADING TRANSCRIPT...");

  let payload = await loadTrackTranscriptFromApi(trackPath);
  if (!payload) {
    payload = await loadTrackTranscriptFromFiles(trackPath);
    if (!payload) {
      await loadTranscriptIndex({ silent: true });
      payload = await loadTrackTranscriptFromFiles(trackPath);
    }
  }

  if (token !== state.transcriptLoadToken) {
    return;
  }

  if (!payload) {
    clearCurrentTranscript("TRANSCRIPT NOT FOUND FOR THIS TRACK.");
    return;
  }

  state.transcriptByTrackPath.set(trackPath, payload);
  setCurrentTranscript(trackPath, payload);
}

function findSegmentIndexForTime(segments, timeSec, previousIdx) {
  if (!segments.length) {
    return -1;
  }

  if (
    Number.isInteger(previousIdx) &&
    previousIdx >= 0 &&
    previousIdx < segments.length &&
    timeSec >= segments[previousIdx].start &&
    timeSec <= segments[previousIdx].end
  ) {
    return previousIdx;
  }

  for (let i = 0; i < segments.length; i += 1) {
    const segment = segments[i];
    if (timeSec >= segment.start && timeSec <= segment.end) {
      return i;
    }
  }

  for (let i = segments.length - 1; i >= 0; i -= 1) {
    if (timeSec >= segments[i].start) {
      return i;
    }
  }

  return 0;
}

function updateTranscriptLineForTime(timeSec, force) {
  const current = nowEntry();
  if (!current || current.path !== state.currentTranscriptTrackPath) {
    if (!current) {
      clearCurrentTranscript("NO TRACK PLAYING.");
    }
    return;
  }

  const segments = state.currentTranscriptSegments;
  if (!segments.length) {
    return;
  }

  const idx = findSegmentIndexForTime(segments, timeSec, state.currentTranscriptSegmentIdx);
  if (idx < 0) {
    return;
  }
  if (!force && idx === state.currentTranscriptSegmentIdx) {
    return;
  }

  state.currentTranscriptSegmentIdx = idx;
  const segment = segments[idx];
  setTranscriptLine(`${fmtClock(segment.start)} ${segment.text}`);
}

async function playTrackPath(trackPath, startSec = 0) {
  const track = getTrackLookup(trackPath);
  if (!track) {
    return;
  }
  playAlbum(track.albumId, false, track.trackNumber);
  if (track.albumId) {
    openAlbum(track.albumId);
  }

  const seekTarget = Number(startSec) || 0;
  if (seekTarget <= 0) {
    return;
  }

  const setSeek = () => {
    if (!isFinite(audio.duration) || audio.duration <= 0) {
      audio.currentTime = seekTarget;
      return;
    }
    audio.currentTime = Math.min(audio.duration, Math.max(0, seekTarget));
  };

  if (audio.readyState >= 1) {
    setSeek();
  } else {
    audio.addEventListener("loadedmetadata", setSeek, { once: true });
  }
}

// ── RENDER: LINE MATRIX ──
function renderMatrix() {
  lineMatrix.innerHTML = "";
  const current = nowEntry();
  state.library.albums.forEach((album, i) => {
    const card = document.createElement("article");
    card.className = "line-card";
    card.dataset.id = album.id;
    card.style.setProperty("--d", `${i * 25}ms`);

    if (current && current.albumId === album.id) {
      card.classList.add("is-playing");
    }
    if (state.patched.has(album.id)) {
      card.classList.add("is-patched");
    }

    const lineNum = String(i + 1).padStart(2, "0");
    const seed = hash(album.title);
    const isPatched = state.patched.has(album.id);

    let coverHtml;
    if (album.coverPath) {
      coverHtml = `<img src="${enc(album.coverPath)}" alt="${esc(album.title)}" loading="lazy">`;
    } else {
      coverHtml = `<div class="cover-pattern" style="background:${getPattern(seed)}"></div>`;
    }

    card.innerHTML = `
      <div class="line-header">
        <div class="line-dot"></div>
        <span class="line-id">LINE ${lineNum}</span>
        <label class="line-patch">
          <input type="checkbox" class="patch-chk" ${isPatched ? "checked" : ""}>
          PATCH
        </label>
      </div>
      <button class="line-cover" type="button"><div class="cover-art">${coverHtml}</div></button>
      <div class="line-info">
        <div class="line-title">${esc(album.title)}</div>
        <div class="line-meta">${album.trackCount} CALLS · ${album.year || "????"}</div>
      </div>
      <div class="line-actions">
        <button class="la-btn la-btn--run" type="button">RUN</button>
        <button class="la-btn la-btn--shuffle" type="button">SHUFFLE</button>
        <button class="la-btn" type="button">OPEN</button>
      </div>
    `;

    card.querySelector(".patch-chk").addEventListener("change", (e) => {
      if (e.target.checked) {
        state.patched.add(album.id);
      } else {
        state.patched.delete(album.id);
      }
      card.classList.toggle("is-patched", e.target.checked);
      updatePatchCount();
    });
    card.querySelector(".line-cover").addEventListener("click", () => openAlbum(album.id));
    const btns = card.querySelectorAll(".la-btn");
    btns[0].addEventListener("click", () => playAlbum(album.id, false));
    btns[1].addEventListener("click", () => playAlbum(album.id, true));
    btns[2].addEventListener("click", () => openAlbum(album.id));

    lineMatrix.appendChild(card);
  });
}

// ── RENDER: CALL LOG (Album Detail) ──
function renderCalllog() {
  const album = getAlbum(state.openAlbumId);
  if (!album) {
    calllog.innerHTML = "";
    return;
  }

  const current = nowEntry();
  const seed = hash(album.title);
  const isPatched = state.patched.has(album.id);

  let coverHtml;
  if (album.coverPath) {
    coverHtml = `<img src="${enc(album.coverPath)}" alt="${esc(album.title)}">`;
  } else {
    coverHtml = `<div class="cover-pattern" style="background:${getPattern(seed)}"></div>`;
  }

  const tracks = album.tracks
    .map((track) => {
      const isCurrent = current && current.albumId === album.id && current.trackNumber === track.number;
      return `
      <li class="calllog-entry${isCurrent ? " is-current" : ""}" data-num="${track.number}">
        <span class="calllog-num">${String(track.number).padStart(2, "0")}</span>
        <span class="calllog-name">${esc(track.title)}</span>
        <button class="calllog-patch-btn" type="button" data-num="${track.number}">PATCH</button>
      </li>
    `;
    })
    .join("");

  calllog.innerHTML = `
    <div class="calllog-hero">
      <div class="cover-art">${coverHtml}</div>
      <div class="calllog-hero-info">
        <div class="calllog-hero-title">${esc(album.title)}</div>
        <div class="calllog-hero-meta">${album.trackCount} CALLS · ${album.year || "????"}</div>
        <div class="calllog-hero-actions">
          <button class="cl-btn cl-btn--run" type="button" data-role="run">RUN ALBUM</button>
          <button class="cl-btn cl-btn--shuffle" type="button" data-role="shuffle">SHUFFLE</button>
          <button class="cl-btn" type="button" data-role="toggle">${isPatched ? "DROP LINE" : "PATCH LINE"}</button>
        </div>
      </div>
    </div>
    <div class="calllog-label">DISPATCH RECORD</div>
    <ol class="calllog-list">${tracks}</ol>
  `;

  calllog.querySelector("[data-role='run']").addEventListener("click", () => playAlbum(album.id, false));
  calllog.querySelector("[data-role='shuffle']").addEventListener("click", () => playAlbum(album.id, true));
  calllog.querySelector("[data-role='toggle']").addEventListener("click", () => {
    if (state.patched.has(album.id)) {
      state.patched.delete(album.id);
    } else {
      state.patched.add(album.id);
    }
    updatePatchCount();
    renderMatrix();
    renderCalllog();
  });
  calllog.querySelectorAll(".calllog-entry").forEach((li) => {
    li.addEventListener("click", (e) => {
      if (e.target.closest(".calllog-patch-btn")) {
        return;
      }
      playAlbum(album.id, false, Number(li.dataset.num));
    });
  });
  calllog.querySelectorAll(".calllog-patch-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      playAlbum(album.id, false, Number(btn.dataset.num));
    });
  });
}

// ── NAVIGATION ──
function openAlbum(id) {
  state.openAlbumId = id;
  matrixView.hidden = true;
  calllogView.hidden = false;
  renderCalllog();
  window.scrollTo(0, 0);
}

function showMatrix() {
  state.openAlbumId = null;
  calllogView.hidden = true;
  matrixView.hidden = false;
}

// ── PATCH COUNT ──
function updatePatchCount() {
  const n = state.patched.size;
  patchCountEl.textContent = `${n} LINE${n === 1 ? "" : "S"} PATCHED`;
  runBtn.textContent = n > 0 ? `RUN ${n}` : "RUN ALL";
  shuffleBtn.textContent = n > 0 ? `SHUFFLE ${n}` : "SHUFFLE ALL";
}

// ── QUEUE / PLAYBACK ──
function buildQueue(albumId, doShuffle) {
  const album = getAlbum(albumId);
  if (!album) {
    return [];
  }
  const entries = album.tracks.map((track) => ({
    albumId: album.id,
    albumTitle: album.title,
    trackNumber: track.number,
    trackTitle: track.title,
    path: track.path,
  }));
  return doShuffle ? shuffle(entries) : entries;
}

function buildMultiQueue(ids, doShuffle) {
  let q = [];
  ids.forEach((id) => {
    q = q.concat(buildQueue(id, false));
  });
  return doShuffle ? shuffle(q) : q;
}

async function playAt(idx) {
  const entry = state.queue[idx];
  if (!entry) {
    return;
  }
  state.queueIdx = idx;
  audio.src = enc(entry.path);
  updateConsole();
  markPlaying();
  if (state.openAlbumId) {
    renderCalllog();
  }
  maybeLoadTrackTranscript(entry.path);
  try {
    await audio.play();
  } catch {
    consoleChain.textContent = "BROWSER BLOCKED. TAP ENGAGE.";
  }
}

function startQueue(entries, startIdx, label) {
  if (!entries.length) {
    consoleChain.textContent = "NO CALLABLE TRACKS.";
    return;
  }
  state.queue = entries;
  state.queueLabel = label;
  playAt(startIdx);
}

function playAlbum(albumId, doShuffle, startTrack = null) {
  const album = getAlbum(albumId);
  if (!album) {
    return;
  }
  const q = buildQueue(albumId, doShuffle);
  let idx = 0;
  if (startTrack !== null && !doShuffle) {
    const found = q.findIndex((entry) => entry.trackNumber === startTrack);
    if (found >= 0) {
      idx = found;
    }
  }
  const label = doShuffle ? `WILD SHUFFLE · ${album.title}` : `DIRECT LINE · ${album.title}`;
  startQueue(q, idx, label);
}

function playSelected(doShuffle) {
  const ids = state.patched.size
    ? state.library.albums.filter((album) => state.patched.has(album.id)).map((album) => album.id)
    : state.library.albums.map((album) => album.id);
  const prefix = doShuffle ? "WILD SHUFFLE" : "LINEAR SWEEP";
  startQueue(buildMultiQueue(ids, doShuffle), 0, `${prefix} · ${ids.length} LINES`);
}

function playNext(auto) {
  const next = state.queueIdx + 1;
  if (next < state.queue.length) {
    playAt(next);
    return;
  }
  if (auto) {
    consoleChain.textContent = "END OF CHAIN.";
  }
}

function playPrev() {
  if (state.queueIdx > 0) {
    playAt(state.queueIdx - 1);
  }
}

// ── UI UPDATES ──
function updateConsole() {
  const entry = nowEntry();
  if (!entry) {
    consoleTrack.textContent = "NO SIGNAL";
    consoleChain.textContent = "CHAIN DORMANT";
    return;
  }
  consoleTrack.textContent = `${String(entry.trackNumber).padStart(2, "0")} — ${entry.trackTitle}`;
  consoleChain.textContent = `${entry.albumTitle} · ${state.queueIdx + 1}/${state.queue.length} IN CHAIN · ${state.queueLabel}`;
}

function markPlaying() {
  const entry = nowEntry();
  document.querySelectorAll(".line-card").forEach((card) => {
    card.classList.toggle("is-playing", entry && card.dataset.id === entry.albumId);
  });
}

// ── SEEK BAR ──
function updateSeek() {
  if (state.seeking || !audio.duration) {
    return;
  }
  seekBar.value = Math.floor((audio.currentTime / audio.duration) * 1000);
  seekTime.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration)}`;
}

// ── SIGNAL TICKER ──
function startSignalFeed() {
  let idx = Math.floor(Math.random() * SIGNALS.length);
  signalEl.textContent = SIGNALS[idx].toUpperCase();
  setInterval(() => {
    idx = (idx + 1) % SIGNALS.length;
    signalEl.textContent = SIGNALS[idx].toUpperCase();
  }, 5000);
}

// ── EVENTS ──
function bindEvents() {
  patchAllBtn.addEventListener("click", () => {
    state.library.albums.forEach((album) => state.patched.add(album.id));
    updatePatchCount();
    renderMatrix();
  });

  dropAllBtn.addEventListener("click", () => {
    state.patched.clear();
    updatePatchCount();
    renderMatrix();
    if (state.openAlbumId) {
      renderCalllog();
    }
  });

  runBtn.addEventListener("click", () => playSelected(false));
  shuffleBtn.addEventListener("click", () => playSelected(true));
  backBtn.addEventListener("click", showMatrix);

  prevBtn.addEventListener("click", playPrev);
  skipBackBtn.addEventListener("click", () => {
    if (audio.duration) {
      audio.currentTime = Math.max(0, audio.currentTime - 15);
    }
  });
  skipFwdBtn.addEventListener("click", () => {
    if (audio.duration) {
      audio.currentTime = Math.min(audio.duration, audio.currentTime + 15);
    }
  });
  nextBtn.addEventListener("click", () => playNext(false));

  engageBtn.addEventListener("click", async () => {
    if (audio.src) {
      if (audio.paused) {
        await audio.play();
      } else {
        audio.pause();
      }
    } else if (state.queue.length) {
      playAt(Math.max(state.queueIdx, 0));
    }
  });

  audio.addEventListener("ended", () => playNext(true));
  audio.addEventListener("play", () => {
    engageBtn.textContent = "PAUSE";
  });
  audio.addEventListener("pause", () => {
    engageBtn.textContent = "ENGAGE";
  });
  audio.addEventListener("timeupdate", () => {
    updateSeek();
    updateTranscriptLineForTime(audio.currentTime, false);
  });
  audio.addEventListener("loadedmetadata", () => {
    updateSeek();
    updateTranscriptLineForTime(audio.currentTime, true);
  });

  seekBar.addEventListener("input", () => {
    state.seeking = true;
    if (audio.duration) {
      const t = (seekBar.value / 1000) * audio.duration;
      seekTime.textContent = `${fmtTime(t)} / ${fmtTime(audio.duration)}`;
    }
  });
  seekBar.addEventListener("change", () => {
    if (audio.duration) {
      audio.currentTime = (seekBar.value / 1000) * audio.duration;
      updateTranscriptLineForTime(audio.currentTime, true);
    }
    state.seeking = false;
  });

  searchBtn.addEventListener("click", () => {
    if (state.searchDebounceTimer) {
      clearTimeout(state.searchDebounceTimer);
      state.searchDebounceTimer = null;
    }
    runTranscriptSearch();
  });
  searchInput.addEventListener("input", () => {
    if (state.searchDebounceTimer) {
      clearTimeout(state.searchDebounceTimer);
    }
    state.searchDebounceTimer = window.setTimeout(() => {
      state.searchDebounceTimer = null;
      runTranscriptSearch();
    }, SEARCH_INPUT_DEBOUNCE_MS);
  });
  searchInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      if (state.searchDebounceTimer) {
        clearTimeout(state.searchDebounceTimer);
        state.searchDebounceTimer = null;
      }
      runTranscriptSearch();
    }
  });
  searchClearBtn.addEventListener("click", () => {
    if (state.searchDebounceTimer) {
      clearTimeout(state.searchDebounceTimer);
      state.searchDebounceTimer = null;
    }
    state.searchRunToken += 1;
    searchInput.value = "";
    searchResults.innerHTML = "";
    setSearchStatus("ENTER A TERM TO SEARCH TRANSCRIPTS.");
  });
  searchResults.addEventListener("click", (event) => {
    const item = event.target.closest(".intel-result");
    if (!item) {
      return;
    }
    const trackPath = item.dataset.trackPath || "";
    const startSec = Number(item.dataset.startSec) || 0;
    const seekStartSec = startSec > 0 ? Math.max(0, startSec - SEARCH_CLICK_PREROLL_SEC) : 0;
    playTrackPath(trackPath, seekStartSec);
  });
}

// ── BOOT ──
async function boot() {
  try {
    const res = await fetch("library.json", { cache: "no-store" });
    if (!res.ok) {
      throw new Error(`${res.status}`);
    }
    state.library = await res.json();
  } catch (err) {
    statsEl.textContent = "LIBRARY LOAD FAILED";
    lineMatrix.innerHTML = `<div style="padding:2rem;color:var(--red)">ERROR: ${esc(err.message)}</div>`;
    return;
  }

  const totalTracks = state.library.albums.reduce((sum, album) => sum + album.trackCount, 0);
  operatorEl.textContent = `OPERATOR: ${pick(OPERATORS).toUpperCase()}`;
  statsEl.textContent = `${state.library.albums.length} LINES · ${totalTracks} CALLS INDEXED`;

  buildTrackLookupMap();
  await loadTranscriptIndex();

  startSignalFeed();
  bindEvents();
  updatePatchCount();
  renderMatrix();
  window.setInterval(() => {
    loadTranscriptIndex({ silent: true }).catch(() => {});
  }, TRANSCRIPT_INDEX_REFRESH_MS);

  if (!consoleTranscript.hidden) {
    setTranscriptLine("NO TRACK PLAYING.");
  }
}

boot();

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  });
}
