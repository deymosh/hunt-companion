/* Matches tab: full-match recordings on a timeline, with manual kill/death marks. */
"use strict";

/* ---------- matches: full-match recordings + manual marks ---------- */

const REC_FPS = 60;
const LENS_SPAN = 60; // s shown in the zoomed strip
const recState = {
  list: null, capture: null, gbPerHour: null, error: false, sel: null, detail: null, part: 0,
  selMark: -1, save: "saved", saveTimer: null, raf: 0, lensAt: 0, drag: null, pendingT: null, resizeBound: false
};

function fmtRec(t, tenths) {
  t = Math.max(0, Number(t) || 0);
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return m + ":" + (tenths ? (s < 10 ? "0" : "") + s.toFixed(1) : pad2(Math.floor(s)));
}

function fmtDur(t) {
  const m = Math.round((Number(t) || 0) / 60);
  return m >= 60 ? Math.floor(m / 60) + " h " + pad2(m % 60) + " min" : m + " min";
}

async function loadRecordings(selectId, seekT) {
  const token = (recState.loadToken = (recState.loadToken || 0) + 1);
  try {
    const data = await requestJson("/api/recordings");
    recState.list = Array.isArray(data.recordings) ? data.recordings : [];
    recState.capture = data.capture || null;
    recState.gbPerHour = data.gb_per_hour;
    recState.error = false;
  } catch (_) {
    recState.error = true;
    recState.list = recState.list || [];
  }
  if (token !== recState.loadToken) return; // a newer load (e.g. open-in-timeline) wins
  const want = selectId || recState.sel || (recState.list[0] && recState.list[0].id);
  if (want && recState.list.some(function (r) { return r.id === want; })) {
    if (want !== recState.sel || !recState.detail) await selectRecording(want, seekT);
    else if (!recVideo()) {
      recState.pendingT = seekT != null ? seekT : recState.lensAt;
      renderMatches();
    } else {
      // already open: keep the player (re-rendering it would reset its position), refresh the list only
      const list = document.querySelector(".mx-list");
      if (list) list.outerHTML = recListHtml();
      if (seekT != null) seekRec(seekT);
    }
  } else {
    recState.sel = null;
    recState.detail = null;
    renderMatches();
  }
}

async function selectRecording(id, seekT) {
  flushMarks();
  recState.sel = id;
  recState.selMark = -1;
  recState.pendingT = seekT != null ? Number(seekT) : null;
  recState.detail = null;
  const token = (recState.selToken = (recState.selToken || 0) + 1);
  renderMatches();
  try {
    const d = await requestJson("/api/recording?id=" + encodeURIComponent(id));
    if (token !== recState.selToken) return;
    d.marks = (d.marks || []).slice().sort(function (a, b) { return a.t - b.t; });
    recState.detail = d;
    recState.part = 0;
    recState.save = "saved";
  } catch (_) {
    recState.detail = { error: true, id: id };
  }
  renderMatches();
}

function recListHtml() {
  const list = recState.list || [];
  const items = list.map(function (r) {
    const kills = r.kills || 0;
    const tally = kills ? '<span class="mx-tally" aria-label="' + kills + " " + plural(kills, "kill") + ' marked">' +
      new Array(Math.min(kills, 8) + 1).join("<i></i>") + "</span>" : "";
    return (
      '<button type="button" class="mx-item" data-action="rec-select" data-id="' + escapeHtml(r.id) + '"' +
      (r.id === recState.sel ? ' aria-current="true"' : "") + ">" +
      '<span class="mx-item-top"><span class="mx-item-map">' + escapeHtml(r.map_name) + "</span>" + tally + "</span>" +
      '<span class="mx-item-time">' + escapeHtml(formatClock(r.start).slice(0, 5)) + " · " +
      escapeHtml(formatDateLong(r.start)) + "</span>" +
      '<span class="mx-item-meta">' + escapeHtml(fmtDur(r.duration)) +
      (r.deaths ? " · " + r.deaths + " " + plural(r.deaths, "death") : "") +
      " · " + escapeHtml(formatBytes(r.size)) +
      (r.trimmed ? ' · <span class="mx-trim">trimmed to fights</span>' : "") + "</span>" +
      "</button>"
    );
  }).join("");
  return (
    '<aside class="mx-list" aria-label="Recorded matches">' +
    '<div class="sidebar-head"><h2>Recorded matches</h2><span class="count">' + list.length + "</span></div>" +
    '<div class="mx-items">' + (items || '<p class="mx-list-empty">No recordings yet.</p>') + "</div></aside>"
  );
}

function captureSentence(cap) {
  if (!cap) return "";
  const mode = cap.record_matches;
  return mode === "on" ? "Every match is recorded." : mode === "off" ? "Match recording is off." :
    "Matches are recorded when NVIDIA Highlights isn't available (no NVIDIA card, or Highlights off).";
}

function recEmptyHtml() {
  const cap = recState.capture;
  return (
    '<div class="mx-empty">' +
    '<svg class="mx-empty-mark" viewBox="0 0 64 40" ' + SVG_ATTRS + '><path d="M2 20h60" stroke="currentColor" stroke-width="1" opacity=".5"/>' +
    '<path d="M8 20v-6M12 20v-11M16 20v-4M20 20v-15M24 20v-8M28 20v-3M32 20v-17M36 20v-9M40 20v-5M44 20v-12M48 20v-4M52 20v-7M56 20v-3" stroke="currentColor" stroke-width="1.6"/>' +
    '<path d="M32 2v36" stroke="#8b1e1e" stroke-width="2.4"/></svg>' +
    "<div><h2>Record whole matches, then mark your kills</h2>" +
    "<p>When a match starts (Hunt's Game.log says so), OBS records it with the game, Discord and your mic on separate tracks. " +
    "Afterwards you scrub through the match here, press <kbd>K</kbd> where you got a kill, and Hunt Companion cuts the Shorts. " +
    "Deaths are suggested from the log.</p>" +
    "<p class=\"mx-empty-mode\">" + escapeHtml(captureSentence(cap)) +
    (cap && recState.gbPerHour ? " About " + recState.gbPerHour + " GB per hour at " + escapeHtml(cap.quality) + " quality." : "") + "</p>" +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="nav" data-view="settings">Capture settings</button></div></div>'
  );
}

function recNewFights(d) {
  return (d.groups || []).filter(function (g) { return g.kills > 0 && !g.has_short; }).length;
}

function recDetailHtml(d) {
  const r = (recState.list || []).find(function (x) { return x.id === d.id; }) || {};
  const kills = d.marks.filter(function (m) { return m.kind === "kill"; }).length;
  const deaths = d.marks.length - kills;
  const fresh = recNewFights(d);
  const busy = !!(state.job && state.job.state === "running");
  const range = d.match && d.match.end ? "match from " + formatClock(d.match.start).slice(0, 5) + " to " + formatClock(d.match.end).slice(0, 5) : "match recording";
  return (
    '<header class="mx-head">' +
    '<div class="detail-title"><p class="match-line"><strong>' + escapeHtml(d.map_name) + "</strong><span>" + escapeHtml(range) + "</span>" +
    (MAP_IDS_KNOWN.indexOf(d.map) >= 0
      ? '<button type="button" class="map-link-btn" data-action="open-map" data-map="' + escapeHtml(d.map) + '" data-match="' +
        escapeHtml(d.match ? d.match.id : "") + '" data-label="' + escapeHtml(formatStamp(d.start)) + '" title="Mark this match on the map">' +
        '<svg viewBox="0 0 16 16" width="12" height="12" ' + SVG_ATTRS + '><path d="M1.8 3.6l4-1.4 4.4 1.6 4-1.4v10l-4 1.4-4.4-1.6-4 1.4z M5.8 2.2v10 M10.2 3.8v10" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>Map</button>' +
        '<button type="button" class="map-link-btn" data-action="map-link" data-key="ravenhq" title="Open huntshowdownravenhq.com\'s map in your browser">' +
        MAP_EXT_ICON + "ravenhq</button>"
      : "") + "</p>" +
    '<h1 class="detail-time">' + escapeHtml(formatClock(d.start).slice(0, 5)) + ' <span class="detail-date">' + escapeHtml(formatDateLong(d.start)) + "</span></h1></div>" +
    '<div class="mx-head-aside">' +
    '<span class="save-state ' + recState.save + '" id="markSave">' + escapeHtml(recSaveText()) + "</span>" +
    '<button type="button" class="btn btn-primary" data-action="rec-render" id="recRenderBtn"' + (fresh && !busy ? "" : " disabled") + ">" +
    (fresh ? "Make " + fresh + " " + plural(fresh, "Short") : kills ? "Shorts are up to date" : "Mark a kill to make a Short") + "</button>" +
    "</div></header>" +
    '<div class="mx-stage">' +
    '<section class="panel mx-player">' +
    '<div class="player-frame"><video id="recVideo" class="source-video" preload="auto"></video>' +
    '<span class="frame-tag">Match recording · game track</span></div>' +
    '<div class="mx-controls">' +
    '<button type="button" class="icon-btn head-btn" data-action="rec-play" id="recPlay" title="Play / pause (Space)" aria-label="Play">' +
    '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M5 3.2v9.6L12.6 8z" fill="currentColor"/></svg></button>' +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="rec-step" data-s="-5" title="Back 5 s (←)">−5 s</button>' +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="rec-step" data-s="5" title="Ahead 5 s (→)">+5 s</button>' +
    '<span class="mx-clock" id="recClock">0:00.0 <span>/ ' + escapeHtml(fmtRec(d.duration)) + "</span></span>" +
    '<span class="mx-spacer"></span>' +
    '<button type="button" class="btn mx-mark-btn kill" data-action="rec-mark" data-kind="kill" title="Mark a kill at the playhead (K)"><i></i>Kill here <kbd>K</kbd></button>' +
    '<button type="button" class="btn mx-mark-btn death" data-action="rec-mark" data-kind="death" title="Mark a death at the playhead (D)"><i></i>Death here <kbd>D</kbd></button>' +
    "</div></section>" +
    '<section class="panel mx-ledger" aria-label="Marks">' +
    '<div class="panel-head"><h2>Marks</h2><span class="chip">' + kills + " " + plural(kills, "kill") + " · " + deaths + " " + plural(deaths, "death") + "</span></div>" +
    '<div class="mx-ledger-body" id="recLedger">' + recLedgerHtml(d) + "</div></section>" +
    "</div>" +
    '<section class="panel mx-timeline" aria-label="Match timeline">' +
    '<div class="mx-strip-label"><span>Whole match</span><span class="mx-legend">' +
    '<span><i class="lg-kill"></i>kill</span><span><i class="lg-death"></i>death</span>' +
    '<span><i class="lg-sugg"></i>death screen in Game.log</span>' + (d.nvidia.length ? '<span><i class="lg-nv"></i>NVIDIA clip</span>' : "") +
    '<span><i class="lg-loud"></i>game loudness</span></span></div>' +
    '<div class="mx-strip" id="recOverview" data-strip="overview"></div>' +
    '<div class="mx-strip-label"><span>60 seconds around the playhead · drag a mark to move it</span><span id="lensRange"></span></div>' +
    '<div class="mx-strip lens" id="recLens" data-strip="lens"></div>' +
    "</section>"
  );
}

function recSaveText() {
  return { saved: "Marks saved", dirty: "Saving…", saving: "Saving…", error: "Not saved, retrying" }[recState.save] || "";
}

function recLedgerHtml(d) {
  const groups = d.groups || [];
  const rows = d.marks.map(function (m, i) {
    return (
      '<div class="mx-row' + (i === recState.selMark ? " selected" : "") + '" data-action="rec-pick" data-i="' + i + '">' +
      '<span class="mx-row-kind ' + m.kind + '" aria-hidden="true"></span>' +
      '<span class="mx-row-time">' + escapeHtml(fmtRec(m.t, true)) + "</span>" +
      '<span class="mx-row-label">' + (m.kind === "kill" ? "Kill" : "Death") + "</span>" +
      '<button type="button" class="icon-btn mx-x" data-action="rec-unmark" data-i="' + i + '" title="Remove this mark (Del)" aria-label="Remove mark">' + ICONS.trash + "</button></div>"
    );
  }).join("");
  const marked = function (t) { return d.marks.some(function (m) { return Math.abs(m.t - t) < 4; }); };
  const sugg = (d.suggested || []).filter(function (s) { return !marked(s.t); }).map(function (s) {
    return (
      '<div class="mx-row sugg" data-action="rec-seek" data-t="' + s.t + '">' +
      '<span class="mx-row-kind sugg" aria-hidden="true"></span>' +
      '<span class="mx-row-time">' + escapeHtml(fmtRec(s.t, true)) + "</span>" +
      '<span class="mx-row-label">Death screen</span>' +
      '<button type="button" class="btn btn-ghost btn-sm mx-accept" data-action="rec-accept" data-t="' + s.t + '">It was a death</button></div>'
    );
  }).join("");
  const shorts = groups.filter(function (g) { return g.kills > 0; }).map(function (g) {
    return '<button type="button" class="mx-short' + (g.has_short ? " done" : "") + '" data-action="open-group" data-group="' + escapeHtml(g.id) + '">' +
      (g.has_short ? "Short ready" : "Not rendered yet") + " · " + escapeHtml(g.id.slice(11, 13) + ":" + g.id.slice(13, 15) + ":" + g.id.slice(15, 17)) + "</button>";
  }).join("");
  return (
    (rows || '<p class="mx-hint">No marks yet. Play or scrub to a kill and press <kbd>K</kbd>. Loud spikes in the strip below are usually gunfire.</p>') +
    (sugg ? '<div class="mx-sub">Death screens from Game.log</div><p class="mx-hint small">They also open for downs you were revived from and when you stop spectating, so confirm each one.</p>' + sugg : "") +
    (shorts ? '<div class="mx-sub">Fights</div><div class="mx-shorts">' + shorts + "</div>" : "")
  );
}

function renderMatches() {
  const view = els.matchesView;
  if (!view) return;
  stopRecLoop();
  const d = recState.detail;
  let main;
  if (recState.list === null) main = '<div class="mx-loading"><span class="spinner"></span> Loading recordings…</div>';
  else if (!recState.list.length) main = recEmptyHtml();
  else if (!d) main = '<div class="mx-loading"><span class="spinner"></span> Opening the recording…</div>';
  else if (d.error) main = '<div class="mx-empty"><div><h2>This recording could not be opened</h2><p>It may have been moved or deleted. Check the raw\\matches folder.</p></div></div>';
  else main = recDetailHtml(d);
  view.innerHTML = '<div class="mx-layout">' + recListHtml() + '<div class="mx-main">' + main + "</div></div>";
  if (d && !d.error) {
    attachRecVideo();
    drawStrips();
  }
  if (!recState.resizeBound) {
    recState.resizeBound = true;
    window.addEventListener("resize", function () { if (state.view === "matches") drawStrips(); });
  }
}

function recPartAt(t) {
  const parts = recState.detail.parts;
  for (let i = 0; i < parts.length; i += 1) {
    if (t >= parts[i].t0 - 0.001 && t <= parts[i].t0 + parts[i].dur) return i;
  }
  let best = 0;
  parts.forEach(function (p, i) { if (Math.abs(p.t0 - t) < Math.abs(parts[best].t0 - t)) best = i; });
  return best;
}

function recVideo() {
  return document.getElementById("recVideo");
}

function recNow() {
  const v = recVideo();
  const d = recState.detail;
  if (!v || !d || !d.parts.length) return 0;
  return d.parts[recState.part].t0 + (v.currentTime || 0);
}

function attachRecVideo() {
  const v = recVideo();
  const d = recState.detail;
  if (!v || !d || !d.parts.length) return;
  const t = recState.pendingT != null ? recState.pendingT : recState.lensAt || 0;
  recState.pendingT = null;
  recState.part = recPartAt(t);
  v.src = d.parts[recState.part].url;
  v.addEventListener("loadedmetadata", function () {
    v.currentTime = Math.max(0, t - d.parts[recState.part].t0);
  }, { once: true });
  v.addEventListener("play", function () { syncPlayBtn(); startRecLoop(); });
  v.addEventListener("pause", function () { syncPlayBtn(); stopRecLoop(); updatePlayhead(); });
  v.addEventListener("seeked", function () { updatePlayhead(); });
  v.addEventListener("ended", function () {
    const next = recState.part + 1;
    if (next < d.parts.length) seekRec(d.parts[next].t0, true);
  });
}

function syncPlayBtn() {
  const v = recVideo();
  const b = document.getElementById("recPlay");
  if (!v || !b) return;
  const playing = !v.paused;
  b.setAttribute("aria-label", playing ? "Pause" : "Play");
  b.innerHTML = playing
    ? '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M4.5 3h2.6v10H4.5zM8.9 3h2.6v10H8.9z" fill="currentColor"/></svg>'
    : '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M5 3.2v9.6L12.6 8z" fill="currentColor"/></svg>';
}

function seekRec(t, play) {
  const v = recVideo();
  const d = recState.detail;
  if (!v || !d || !d.parts.length) return;
  t = Math.max(0, Math.min(d.duration, t));
  const i = recPartAt(t);
  const local = Math.max(0, t - d.parts[i].t0);
  if (i !== recState.part) {
    recState.part = i;
    const wasPlaying = play || !v.paused;
    v.src = d.parts[i].url;
    v.addEventListener("loadedmetadata", function () {
      v.currentTime = local;
      if (wasPlaying) v.play().catch(function () {});
    }, { once: true });
  } else {
    v.currentTime = local;
    if (play) v.play().catch(function () {});
  }
  recState.lensAt = t;
  updatePlayhead(t);
}

function startRecLoop() {
  stopRecLoop();
  let last = 0;
  const tick = function (ts) {
    if (ts - last > 66) { // ~15 fps is plenty for the strips
      last = ts;
      updatePlayhead();
    }
    recState.raf = window.requestAnimationFrame(tick);
  };
  recState.raf = window.requestAnimationFrame(tick);
}

function stopRecLoop() {
  if (recState.raf) window.cancelAnimationFrame(recState.raf);
  recState.raf = 0;
}

function updatePlayhead(tForced) {
  const d = recState.detail;
  if (!d || d.error) return;
  let t = typeof tForced === "number" ? tForced : recNow();
  if (!Number.isFinite(t)) t = 0;
  recState.lensAt = t;
  const clock = document.getElementById("recClock");
  if (clock) clock.innerHTML = escapeHtml(fmtRec(t, true)) + " <span>/ " + escapeHtml(fmtRec(d.duration)) + "</span>";
  const ov = document.getElementById("recOverview");
  const head = ov && ov.querySelector(".tl-head");
  if (head) {
    const w = ov.clientWidth;
    head.setAttribute("transform", "translate(" + (t / d.duration * w).toFixed(1) + ",0)");
  }
  drawLens(t);
}

function drawStrips() {
  const d = recState.detail;
  if (!d || d.error) return;
  const ov = document.getElementById("recOverview");
  if (ov) ov.innerHTML = stripSvg(d, 0, d.duration, ov.clientWidth, 78, "overview");
  updatePlayhead(recVideo() && recVideo().readyState ? undefined : recState.lensAt);
}

function drawLens(t) {
  const d = recState.detail;
  const lens = document.getElementById("recLens");
  if (!lens || !d) return;
  let from = t - LENS_SPAN / 2;
  from = Math.max(0, Math.min(Math.max(0, d.duration - LENS_SPAN), from));
  lens.dataset.from = from;
  lens.innerHTML = stripSvg(d, from, from + LENS_SPAN, lens.clientWidth, 62, "lens", t);
  const r = document.getElementById("lensRange");
  if (r) r.textContent = fmtRec(from) + " – " + fmtRec(Math.min(d.duration, from + LENS_SPAN));
}

function stripSvg(d, from, to, w, h, kind, playT) {
  if (!w || to <= from) return "";
  const span = to - from;
  const X = function (t) { return ((t - from) / span) * w; };
  const mid = h / 2;
  const out = [];
  out.push('<svg class="tl-svg" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + " " + h + '" ' + SVG_ATTRS + ">");
  out.push('<defs><pattern id="hatch-' + kind + '" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">' +
    '<path d="M0 0v6" stroke="rgba(176,141,87,0.16)" stroke-width="2"/></pattern></defs>');
  // trimmed (not kept) stretches of the match
  const kept = (d.loudness && d.loudness.kept) || [[0, d.duration]];
  let prev = 0;
  kept.concat([[d.duration, d.duration]]).forEach(function (k) {
    if (k[0] > prev + 0.5 && k[0] > from && prev < to) {
      out.push('<rect x="' + X(Math.max(prev, from)).toFixed(1) + '" y="0" width="' + (X(Math.min(k[0], to)) - X(Math.max(prev, from))).toFixed(1) +
        '" height="' + h + '" fill="url(#hatch-' + kind + ')"/>');
    }
    prev = Math.max(prev, k[1]);
  });
  // time grid
  const stepT = kind === "lens" ? 5 : span > 1800 ? 300 : span > 600 ? 120 : 60;
  for (let g = Math.ceil(from / stepT) * stepT; g <= to; g += stepT) {
    const x = X(g).toFixed(1);
    out.push('<path d="M' + x + " " + (h - 9) + "V" + h + '" stroke="rgba(176,141,87,0.35)" stroke-width="1"/>');
    if (g > from + 1 && g < to - 1) out.push('<text class="tl-tick" x="' + x + '" y="' + (h - 11) + '">' + fmtRec(g) + "</text>");
  }
  // game loudness, mirrored like an engraved waveform
  const L = d.loudness;
  if (L && L.values && L.values.length) {
    const step = L.step;
    const cols = Math.max(1, Math.floor(w / (kind === "lens" ? 3 : 2)));
    const colW = w / cols;
    let path = "";
    for (let c = 0; c < cols; c += 1) {
      const a = from + (c / cols) * span, b = from + ((c + 1) / cols) * span;
      let v = 0;
      for (let i = Math.floor(a / step); i <= Math.floor(b / step) && i < L.values.length; i += 1) if (i >= 0) v = Math.max(v, L.values[i]);
      if (v <= 0.02) continue;
      const amp = v * v * (mid - 12); // squared: gunfire towers, ambience stays low
      const x = (c * colW + colW / 2).toFixed(1);
      path += "M" + x + " " + (mid - amp).toFixed(1) + "V" + (mid + amp).toFixed(1);
    }
    out.push('<path d="' + path + '" stroke="#b08d57" stroke-opacity="0.62" stroke-width="' + Math.max(1, colW * 0.62).toFixed(2) + '"/>');
  }
  out.push('<path d="M0 ' + mid + "H" + w + '" stroke="rgba(176,141,87,0.18)" stroke-width="1"/>');
  // Game.log death screens (suggestions): hollow, dashed
  (d.suggested || []).forEach(function (s) {
    if (s.t < from || s.t > to) return;
    const x = X(s.t).toFixed(1);
    out.push('<g class="tl-sugg"><title>Death screen in Game.log at ' + fmtRec(s.t, true) + '</title><path d="M' + x + " 9V" + (h - 12) +
      '" stroke="#73808c" stroke-width="1" stroke-dasharray="2 3"/><path d="M' + x + " 2l4 5 -4 5 -4 -5z" +
      '" fill="#0f0d0b" stroke="#73808c" stroke-width="1.2"/></g>');
  });
  // NVIDIA events (already Shorts material)
  (d.nvidia || []).forEach(function (n) {
    if (n.t < from || n.t > to) return;
    const x = X(n.t).toFixed(1);
    out.push('<path d="M' + x + " " + (h - 2) + "l-4 -6h8z" + '" fill="#b08d57"><title>NVIDIA ' + n.kind + " clip</title></path>");
  });
  // the user's marks: kills as oxblood tally strokes, deaths in slate
  d.marks.forEach(function (m, i) {
    if (m.t < from || m.t > to) return;
    const x = X(m.t);
    const sel = i === recState.selMark;
    const col = m.kind === "kill" ? "#a52a2a" : "#8592a0";
    out.push('<g class="tl-mark' + (sel ? " sel" : "") + '" data-i="' + i + '"><title>' + (m.kind === "kill" ? "Kill" : "Death") + " at " + fmtRec(m.t, true) + "</title>" +
      (sel ? '<rect x="' + (x - 5).toFixed(1) + '" y="3" width="10" height="' + (h - 14) + '" fill="rgba(176,141,87,0.16)" stroke="#b08d57" stroke-width="1"/>' : "") +
      '<path d="M' + x.toFixed(1) + " 4V" + (h - 12) + '" stroke="' + col + '" stroke-width="' + (kind === "lens" ? 3 : 2.4) + '" stroke-linecap="round"' +
      (m.kind === "kill" ? ' transform="rotate(8 ' + x.toFixed(1) + " " + mid + ')"' : "") + "/>" +
      (kind === "lens" ? '<rect x="' + (x - 8).toFixed(1) + '" y="0" width="16" height="' + h + '" fill="transparent"/>' : "") + "</g>");
  });
  // playhead
  if (kind === "overview") {
    out.push('<g class="tl-head" transform="translate(0,0)"><path d="M0 0V' + h + '" stroke="#e8dcc4" stroke-width="1.2"/><path d="M-4 0h8l-4 5z" fill="#e8dcc4"/></g>');
    // the lens window on the overview
    out.push('<rect class="tl-lenswin" x="0" y="0" width="0" height="' + h + '" fill="none"/>');
  } else if (playT != null) {
    const x = X(playT).toFixed(1);
    out.push('<path d="M' + x + " 0V" + h + '" stroke="#e8dcc4" stroke-width="1.2"/><path d="M' + (x - 4) + " 0h8l-4 5z" + '" fill="#e8dcc4"/>');
  }
  out.push("</svg>");
  return out.join("");
}

// pointer: click/drag scrubs; in the lens, dragging a mark moves it
function stripTime(strip, clientX) {
  const d = recState.detail;
  const rect = strip.getBoundingClientRect();
  const f = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  if (strip.dataset.strip === "lens") {
    const from = Number(strip.dataset.from) || 0;
    return from + f * LENS_SPAN;
  }
  return f * d.duration;
}

function onStripDown(event) {
  const strip = event.target.closest && event.target.closest(".mx-strip");
  if (!strip || !recState.detail || event.button !== 0) return;
  event.preventDefault();
  const markEl = event.target.closest(".tl-mark");
  if (markEl && strip.dataset.strip === "lens") {
    const i = Number(markEl.dataset.i);
    recState.selMark = i;
    recState.drag = { i: i, strip: strip, moved: false };
  } else {
    recState.drag = { scrub: true, strip: strip };
    const v = recVideo();
    recState.drag.wasPlaying = v && !v.paused;
    if (v) v.pause();
    seekRec(stripTime(strip, event.clientX));
  }
  strip.setPointerCapture(event.pointerId);
}

function onStripMove(event) {
  const drag = recState.drag;
  if (!drag) return;
  const t = stripTime(drag.strip, event.clientX);
  if (drag.scrub) {
    seekRec(t);
    return;
  }
  const m = recState.detail.marks[drag.i];
  if (!m) return;
  m.t = markTime(t);
  drag.moved = true;
  drawLens(recState.lensAt);
}

function onStripUp() {
  const drag = recState.drag;
  recState.drag = null;
  if (!drag) return;
  if (drag.scrub) {
    if (drag.wasPlaying) {
      const v = recVideo();
      if (v) v.play().catch(function () {});
    }
    return;
  }
  if (drag.moved) {
    const moved = recState.detail.marks[drag.i];
    sortMarks(moved);
    changedMarks();
  } else {
    seekRec(recState.detail.marks[drag.i].t);
    refreshLedger();
    drawStrips();
  }
}

function sortMarks(keep) {
  const d = recState.detail;
  d.marks.sort(function (a, b) { return a.t - b.t; });
  recState.selMark = keep ? d.marks.indexOf(keep) : -1;
}

// A mark's time on the recording, clamped and rounded down to 0.01 s: rounding up past the
// recording's end would make the server refuse every mark of the recording.
function markTime(t) {
  return Math.floor(Math.max(0, Math.min(recState.detail.duration, t)) * 100) / 100;
}

function addMark(kind, t) {
  const d = recState.detail;
  if (!d || d.error) return;
  t = markTime(t != null ? t : recNow());
  const dup = d.marks.find(function (m) { return m.kind === kind && Math.abs(m.t - t) < 1; });
  if (dup) {
    toast("There's already a " + kind + " mark here.");
    return;
  }
  const m = { t: t, kind: kind };
  d.marks.push(m);
  sortMarks(m);
  changedMarks();
  toast((kind === "kill" ? "Kill" : "Death") + " marked at " + fmtRec(t, true));
}

function removeMark(i) {
  const d = recState.detail;
  if (!d || i < 0 || i >= d.marks.length) return;
  d.marks.splice(i, 1);
  recState.selMark = -1;
  changedMarks();
}

function changedMarks() {
  recState.save = "dirty";
  refreshLedger();
  drawStrips();
  syncMarkSave();
  if (recState.saveTimer) window.clearTimeout(recState.saveTimer);
  recState.saveTimer = window.setTimeout(saveMarks, 600);
}

function syncMarkSave() {
  const el = document.getElementById("markSave");
  if (el) {
    el.className = "save-state " + recState.save;
    el.textContent = recSaveText();
  }
}

function flushMarks() {
  if (recState.saveTimer) {
    window.clearTimeout(recState.saveTimer);
    recState.saveTimer = null;
    saveMarks();
  }
}

async function saveMarks() {
  recState.saveTimer = null;
  const d = recState.detail;
  if (!d || d.error) return;
  const id = d.id;
  recState.save = "saving";
  syncMarkSave();
  try {
    await requestJson("/api/marks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recording: id, marks: d.marks.map(function (m) { return { t: m.t, kind: m.kind }; }) })
    });
    if (recState.detail && recState.detail.id === id) {
      recState.save = "saved";
      syncMarkSave();
      const fresh = await requestJson("/api/recording?id=" + encodeURIComponent(id));
      if (recState.detail && recState.detail.id === id) {
        recState.detail.groups = fresh.groups || [];
        refreshHeadButton();
        refreshLedger();
      }
    }
    pollGroups();
    requestJson("/api/recordings").then(function (data) {
      recState.list = data.recordings || recState.list;
      const list = document.querySelector(".mx-list");
      if (list) list.outerHTML = recListHtml();
    }).catch(function () {});
  } catch (_) {
    recState.save = "error";
    syncMarkSave();
    recState.saveTimer = window.setTimeout(saveMarks, 3000);
  }
}

function refreshLedger() {
  const d = recState.detail;
  const el = document.getElementById("recLedger");
  if (el && d) el.innerHTML = recLedgerHtml(d);
  const chip = document.querySelector(".mx-ledger .chip");
  if (chip && d) {
    const k = d.marks.filter(function (m) { return m.kind === "kill"; }).length;
    chip.textContent = k + " " + plural(k, "kill") + " · " + (d.marks.length - k) + " " + plural(d.marks.length - k, "death");
  }
}

function refreshHeadButton() {
  const d = recState.detail;
  const b = document.getElementById("recRenderBtn");
  if (!b || !d) return;
  const fresh = recNewFights(d);
  const kills = d.marks.some(function (m) { return m.kind === "kill"; });
  const busy = !!(state.job && state.job.state === "running");
  b.disabled = !fresh || busy;
  b.textContent = fresh ? "Make " + fresh + " " + plural(fresh, "Short") : kills ? "Shorts are up to date" : "Mark a kill to make a Short";
}

async function renderRecording() {
  const d = recState.detail;
  if (!d) return;
  flushMarks();
  try {
    const data = await requestJson("/api/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recording: d.id, audio: "auto" })
    });
    if (data && data.job) state.job = data.job;
    toast("Cutting the marked fights. The Shorts appear under Clips.");
    requestStatusSoon(150);
    refreshHeadButton();
  } catch (error) {
    toast(error && error.message ? error.message : "Render request failed.");
  }
}

function selectMarkStep(dir) {
  const d = recState.detail;
  if (!d || !d.marks.length) return;
  const t = recNow();
  let i;
  if (dir > 0) i = d.marks.findIndex(function (m) { return m.t > t + 0.05; });
  else {
    i = -1;
    d.marks.forEach(function (m, k) { if (m.t < t - 0.05) i = k; });
  }
  if (i < 0) return;
  recState.selMark = i;
  seekRec(d.marks[i].t);
  refreshLedger();
  drawStrips();
}

function handleMatchesKey(event) {
  if (state.view !== "matches" || !recState.detail || recState.detail.error) return false;
  const key = event.key;
  const v = recVideo();
  const lower = key.toLowerCase();
  if (lower === "k" || lower === "d") {
    addMark(lower === "k" ? "kill" : "death");
    return true;
  }
  if (key === " ") {
    if (isButtonTarget(event.target)) return false;
    if (v) (v.paused ? v.play().catch(function () {}) : v.pause());
    return true;
  }
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const s = (event.shiftKey ? 1 : 5) * (key === "ArrowLeft" ? -1 : 1);
    seekRec(recNow() + s);
    return true;
  }
  if (key === "," || key === ".") {
    if (v) v.pause();
    seekRec(recNow() + (key === "," ? -1 : 1) / REC_FPS);
    return true;
  }
  if (key === "[" || key === "]") {
    selectMarkStep(key === "]" ? 1 : -1);
    return true;
  }
  if ((key === "Delete" || key === "Backspace") && recState.selMark >= 0) {
    removeMark(recState.selMark);
    return true;
  }
  if (key === "Escape" && recState.selMark >= 0) {
    recState.selMark = -1;
    refreshLedger();
    drawStrips();
    return true;
  }
  return false;
}

function openRecording(id, t) {
  switchView("matches"); // starts a plain load; the one below supersedes it
  loadRecordings(id, t != null && t !== "" ? Number(t) : null);
}
