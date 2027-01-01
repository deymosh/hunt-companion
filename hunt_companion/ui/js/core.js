/* Shared constants, app state, formatting helpers, data selectors and the status pills. */
"use strict";

const DEFAULT_LAYOUTS = ["follow", "square", "4x3", "stack", "fit"]; // display order; keys 1-5
const LAYOUT_LABELS = { square: "Square", "4x3": "4:3", stack: "Stack", follow: "Follow", fit: "Fit" };
const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const SVG_ATTRS = 'aria-hidden="true" focusable="false"';

const ICONS = {
  tracks: `<svg viewBox="0 0 12 12" width="10" height="10" ${SVG_ATTRS}><path d="M2 7.4V9.1M6 4V9.1M10 2.2V9.1" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>`,
  short: `<svg viewBox="0 0 12 12" width="10" height="10" ${SVG_ATTRS}><rect x="3.6" y="1.4" width="4.8" height="9.2" rx="0.6" fill="none" stroke="currentColor" stroke-width="1.1"/><path d="M5.5 4.2v3.6l2.6-1.8z" fill="currentColor"/></svg>`,
  shortLarge: `<svg viewBox="0 0 40 64" width="34" height="54" ${SVG_ATTRS}><rect x="1.5" y="1.5" width="37" height="61" rx="1" fill="none" stroke="currentColor" stroke-width="1.2" stroke-dasharray="3 3"/><rect x="9" y="13" width="22" height="38" rx="1" fill="none" stroke="currentColor" stroke-width="1.2"/><path d="M17 27v11l8.5-5.5z" fill="currentColor" opacity="0.8"/></svg>`,
  thumb: `<svg viewBox="0 0 32 18" width="26" height="15" ${SVG_ATTRS}><rect x="0.5" y="0.5" width="31" height="17" rx="1" fill="none" stroke="currentColor" stroke-width="1"/><path d="M16 5.5v7M12.5 9h7" stroke="currentColor" stroke-width="1"/></svg>`,
  speaker: `<svg viewBox="0 0 16 16" width="14" height="14" ${SVG_ATTRS}><path d="M2.5 6h2.2L8 3.4v9.2L4.7 10H2.5z" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/><path d="M10.4 5.6c.7.5 1.1 1.3 1.1 2.4s-.4 1.9-1.1 2.4M12.2 3.7c1.2.9 1.9 2.3 1.9 4.3s-.7 3.4-1.9 4.3" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linecap="round"/></svg>`,
  speakerOff: `<svg viewBox="0 0 16 16" width="14" height="14" ${SVG_ATTRS}><path d="M2.5 6h2.2L8 3.4v9.2L4.7 10H2.5z" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/><path d="M10.6 6.2l3.2 3.6M13.8 6.2l-3.2 3.6" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linecap="round"/></svg>`,
  star: `<svg viewBox="0 0 16 16" width="15" height="15" ${SVG_ATTRS}><path d="M8 1.9l1.8 3.9 4.2.5-3.1 2.9.8 4.2L8 11.3l-3.7 2.1.8-4.2L2 6.3l4.2-.5z" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linejoin="round"/></svg>`,
  starFilled: `<svg viewBox="0 0 16 16" width="15" height="15" ${SVG_ATTRS}><path d="M8 1.9l1.8 3.9 4.2.5-3.1 2.9.8 4.2L8 11.3l-3.7 2.1.8-4.2L2 6.3l4.2-.5z" fill="currentColor" stroke="currentColor" stroke-width="1.15" stroke-linejoin="round"/></svg>`,
  trash: `<svg viewBox="0 0 16 16" width="15" height="15" ${SVG_ATTRS}><path d="M2.8 4.3h10.4M6.3 4.3V2.6h3.4v1.7M4.2 4.3l.7 9.1h6.2l.7-9.1M6.8 6.6v4.6M9.2 6.6v4.6" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  check: `<svg class="job-icon" viewBox="0 0 12 12" ${SVG_ATTRS}><path d="M1.8 6.2l2.7 2.7L10.2 3" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  cross: `<svg class="job-icon" viewBox="0 0 12 12" ${SVG_ATTRS}><path d="M2.2 2.2l7.6 7.6M9.8 2.2L2.2 9.8" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>`
};

const state = {
  view: "clips",
  status: null,
  groups: [],
  layouts: DEFAULT_LAYOUTS.slice(),
  groupsLoaded: false,
  selectedId: null,
  activeClipIdx: 0,
  activeMode: "nvidia",
  layout: "square",
  musicVol: 0.35,
  audio: "auto",
  update: null, // /api/update: this version against the latest release
  updateBusy: false,
  mixes: new Map(),
  job: null,
  watcherBusy: false,
  watcherAction: null,
  renderBusy: false,
  detail: { groupId: null, sourceSig: null, shortSig: null },
  emptyVariant: null,
  sidebarSig: null,
  lastWatcherLog: null,
  shortRetry: 0,
  sourceRetry: 0,
  toastTimer: 0,
  trackCtx: null,
  matches: null,
  matchesLoaded: false,
  statsLimit: 50,
  statsUpdated: null,
  pendingGroupId: null,
  filter: "all",
  search: "",
  defaultsApplied: false,
  config: null,
  configDraft: null,
  configSaved: "saved",
  hotkeyCapture: false,
  configChoices: {},
  disk: null,
  music: null,
  musicPlaying: null,
  menuOpen: false,
  confirmFn: null,
  lastFocus: null
};

const VIEWS = ["clips", "matches", "stats", "map", "loadouts", "music", "settings"];
const NIGHT_START_H = 6;
const STAGE_LABELS = { prepare: "Align clips", follow: "Track action", render: "Encode Short" };

const polls = {
  statusTimer: null,
  groupsTimer: null,
  statsTimer: null,
  statusInFlight: false,
  groupsInFlight: false,
  statsInFlight: false,
  statusFail: false,
  groupsFail: false,
  statsFail: false,
  statusAgain: false,
  groupsAgain: false,
  statsAgain: false
};

let els = {};

/* ---------- helpers ---------- */

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
    return ESCAPES[ch];
  });
}

function pad2(n) {
  return n < 10 ? "0" + n : String(n);
}

function parseIso(value) {
  if (!value) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(String(value));
  if (match) {
    const d = new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      Number(match[4] || 0),
      Number(match[5] || 0),
      Number(match[6] || 0)
    );
    return isNaN(d.getTime()) ? null : d;
  }
  const fallback = new Date(value);
  return isNaN(fallback.getTime()) ? null : fallback;
}

function formatTime(value) {
  const d = parseIso(value);
  return d ? pad2(d.getHours()) + ":" + pad2(d.getMinutes()) : "—";
}

function formatClock(value) {
  const d = parseIso(value);
  return d
    ? pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds())
    : "—";
}

function formatDateShort(value) {
  const d = parseIso(value);
  return d ? d.getDate() + " " + MONTHS_SHORT[d.getMonth()] + " " + d.getFullYear() : "—";
}

function formatDateLong(value) {
  const d = parseIso(value);
  return d ? d.getDate() + " " + MONTHS_LONG[d.getMonth()] + " " + d.getFullYear() : "—";
}

function formatStamp(value) {
  const d = parseIso(value);
  return d
    ? formatDateShort(value) + ", " + pad2(d.getHours()) + ":" + pad2(d.getMinutes())
    : "—";
}

function formatSession(value) {
  const key = value == null ? "" : String(value);
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(key);
  if (!match) return key || "Unsorted";
  const d = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  if (isNaN(d.getTime())) return key;
  return DAYS_SHORT[d.getDay()] + " " + d.getDate() + " " + MONTHS_SHORT[d.getMonth()] + " " + d.getFullYear();
}

function sessionKeyFor(group) {
  if (group && typeof group.session === "string" && group.session) return group.session;
  const time = group && group.time ? String(group.time) : "";
  return time.slice(0, 10) || "Unsorted";
}

function formatBytes(value) {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes >= 1073741824) {
    const gb = bytes / 1073741824;
    return (gb >= 100 ? gb.toFixed(0) : gb.toFixed(1)) + " GB";
  }
  if (bytes >= 1048576) {
    const mb = bytes / 1048576;
    return (mb >= 10 ? mb.toFixed(0) : mb.toFixed(1)) + " MB";
  }
  if (bytes >= 1024) return Math.round(bytes / 1024) + " KB";
  return Math.round(bytes) + " B";
}

function clamp01(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.min(1, Math.max(0, n));
}

function plural(count, singular, pluralWord) {
  return count === 1 ? singular : pluralWord || singular + "s";
}

function appendQuery(url, query) {
  if (!url) return url;
  return url + (url.indexOf("?") === -1 ? "?" : "&") + query;
}

async function requestJson(url, options) {
  const controller = new AbortController();
  const timeout = window.setTimeout(function () {
    controller.abort();
  }, (options && options.timeout) || 10000);
  const opts = Object.assign({ cache: "no-store" }, options || {}, { signal: controller.signal });
  delete opts.timeout;
  try {
    const response = await fetch(url, opts);
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (_) {
        data = null;
      }
    }
    if (!response.ok) {
      const message =
        (data && (data.error || data.message)) || "Request failed (" + response.status + ")";
      const error = new Error(message);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  } finally {
    window.clearTimeout(timeout);
  }
}

/* ---------- data selectors ---------- */

function currentGroup() {
  if (!state.selectedId) return null;
  for (let i = 0; i < state.groups.length; i += 1) {
    if (state.groups[i] && state.groups[i].id === state.selectedId) return state.groups[i];
  }
  return null;
}

function currentClip() {
  const group = currentGroup();
  if (!group || !Array.isArray(group.clips)) return null;
  return group.clips[state.activeClipIdx] || null;
}

function groupHasObs(group) {
  return !!(group && Array.isArray(group.clips) && group.clips.some(function (clip) {
    return clip && clip.obs;
  }));
}

function sourceSig(group) {
  const clips = group && Array.isArray(group.clips) ? group.clips : [];
  return JSON.stringify(
    clips.map(function (clip) {
      if (!clip) return null;
      return [
        clip.idx,
        clip.name,
        !!clip.kill,
        clip.time,
        clip.raw_url,
        clip.obs
          ? [
              clip.obs.video_url,
              Array.isArray(clip.obs.tracks)
                ? clip.obs.tracks.map(function (track) {
                    return [track && track.name, track && track.url];
                  })
                : []
            ]
          : null
      ];
    })
  );
}

function shortSig(group) {
  const short = group && group.short;
  return short && short.url ? short.url + "|" + short.mtime + "|" + short.size : "none";
}

function sidebarSig() {
  return JSON.stringify([
    state.groupsLoaded,
    polls.groupsFail,
    state.filter,
    state.search,
    visibleGroups().map(function (g) {
      return [
        g.id,
        g.time,
        g.session,
        g.kills,
        g.deaths,
        g.thumb_url,
        g.audio_source,
        g.favorite,
        g.match ? [g.match.id, g.match.kind] : null,
        g.short ? [g.short.url, g.short.mtime, g.short.size] : null,
        Array.isArray(g.clips)
          ? g.clips.map(function (clip) {
              return [clip && clip.idx, clip && !!clip.kill, clip && clip.obs ? 1 : 0];
            })
          : []
      ];
    })
  ]);
}

/* ---------- status pills ---------- */

function setPill(pill, stateName, value) {
  if (!pill) return;
  pill.root.dataset.state = stateName;
  pill.value.textContent = value;
}

function syncWatcherButton() {
  if (!els.watcherBtn) return;
  const running = !!(state.status && state.status.watcher && state.status.watcher.running);
  els.watcherBtn.disabled = state.watcherBusy;
  if (state.watcherBusy) {
    els.watcherBtn.textContent = state.watcherAction === "stop" ? "Stopping…" : "Starting…";
  } else {
    els.watcherBtn.textContent = running ? "Stop" : "Start";
  }
  els.watcherBtn.setAttribute("aria-label", (running ? "Stop" : "Start") + " watcher");
}

function applyStatus(status, previous) {
  const watcher = status.watcher && typeof status.watcher === "object" ? status.watcher : {};
  const obs = status.obs && typeof status.obs === "object" ? status.obs : {};
  const nvidia = status.nvidia && typeof status.nvidia === "object" ? status.nvidia : {};

  const huntRunning = !!status.hunt_running;
  setPill(els.pills.hunt, huntRunning ? "on" : "idle", huntRunning ? "running" : "not running");

  const watcherRunning = !!watcher.running;
  setPill(els.pills.watcher, watcherRunning ? "on" : "idle", watcherRunning ? "running" : "stopped");

  let obsState = "idle";
  let obsText = "offline";
  if (obs.connected) {
    if (obs.replay_active) {
      obsState = "on";
      obsText = "replay on";
    } else {
      obsState = "warn";
      obsText = "connected";
    }
  }
  setPill(els.pills.obs, obsState, obsText);
  els.pills.obs.root.title = obs.profile
    ? "OBS replay buffer · profile: " + obs.profile
    : "OBS replay buffer";

  let nvidiaState = "unknown";
  let nvidiaText = "unknown";
  if (nvidia.highlights_enabled === true) {
    nvidiaState = "on";
    nvidiaText = "on";
  } else if (nvidia.highlights_enabled === false) {
    nvidiaState = "off";
    nvidiaText = "off";
  }
  setPill(els.pills.nvidia, nvidiaState, nvidiaText);

  if (status.paths && typeof status.paths === "object") {
    const rawButton = document.querySelector('.sidebar-foot .link-btn[data-kind="raw"]');
    const shortsButton = document.querySelector('.sidebar-foot .link-btn[data-kind="shorts"]');
    if (rawButton) rawButton.title = status.paths.raw || "";
    if (shortsButton) shortsButton.title = status.paths.shorts || "";
  }

  syncWatcherButton();
  updateLog(watcher.log);

  const previousJob = previous && previous.job ? previous.job : null;
  state.job = status.job && typeof status.job === "object" ? status.job : null;
  updateJobView(previousJob, state.job);

  updateConn();
  if (!currentGroup()) renderDetail();
}

function updateLog(lines) {
  const entries = Array.isArray(lines) ? lines.map(function (line) { return String(line); }) : [];
  const text = entries.length ? entries.join("\n") : "No log entries yet.";
  if (text === state.lastWatcherLog) return;
  state.lastWatcherLog = text;
  els.watcherLog.textContent = text;
  els.logMeta.textContent = entries.length
    ? entries.length + " " + plural(entries.length, "line")
    : "no entries";
  if (isDrawerOpen()) els.watcherLog.scrollTop = els.watcherLog.scrollHeight;
}

function updateConn() {
  const failing =
    polls.statusFail || polls.groupsFail || (state.view === "stats" && polls.statsFail);
  els.conn.hidden = !failing;
  if (failing) els.conn.title = "The local service may be restarting.";
}
