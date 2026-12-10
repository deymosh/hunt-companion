/* Clips tab: the fight list, the fight header, the clip/Tracks player, the Short preview and the Render panel. */
"use strict";

/* ---------- sidebar ---------- */

function groupBadges(group) {
  const parts = [];
  const kills = Number(group.kills) || 0;
  const deaths = Number(group.deaths) || 0;
  if (kills > 0) {
    parts.push(
      '<span class="badge kill">' + kills + " " + plural(kills, "kill") + "</span>"
    );
  }
  if (deaths > 0) {
    parts.push(
      '<span class="badge death">' + (deaths === 1 ? "died" : deaths + " deaths") + "</span>"
    );
  }
  if (groupHasObs(group)) {
    parts.push(
      '<span class="badge feature" title="Separate OBS audio tracks">' +
        ICONS.tracks +
        "tracks</span>"
    );
  }
  if (group.short && group.short.url) {
    parts.push(
      '<span class="badge feature short" title="Short rendered">' +
        ICONS.short +
        "short</span>"
    );
  }
  return parts.join("");
}

/* filters + search: "kills" hides the death-only fights that crowd the list */
function groupMatches(group) {
  switch (state.filter) {
    case "kills":
      if (!(Number(group.kills) > 0)) return false;
      break;
    case "short":
      if (!group.short) return false;
      break;
    case "tracks":
      if (!groupHasObs(group)) return false;
      break;
    case "favorites":
      if (!group.favorite) return false;
      break;
    default:
      break;
  }
  const q = state.search.trim().toLowerCase();
  if (!q) return true;
  const d = parseIso(group.time);
  const hay = [
    group.id,
    group.match ? group.match.map_name : "",
    d ? formatTime(group.time) + " " + formatDateLong(group.time) + " " + DAYS_SHORT[d.getDay()] + " " + MONTHS_SHORT[d.getMonth()] : "",
    Number(group.kills) > 0 ? "kill kills" : "death died",
    group.short ? "short" : "",
    groupHasObs(group) ? "tracks obs" : ""
  ].join(" ").toLowerCase();
  return q.split(/\s+/).every(function (word) {
    return hay.indexOf(word) !== -1;
  });
}

function visibleGroups() {
  return state.groups.filter(groupMatches);
}

function tallySvg(kills) {
  // tally marks, the fifth stroke struck across the first four
  const out = [];
  let left = kills;
  while (left > 0) {
    const n = Math.min(5, left);
    left -= n;
    const w = n === 5 ? 24 : n * 5.5 + 1;
    let paths = "";
    for (let i = 0; i < Math.min(n, 4); i += 1) paths += "M" + (3 + i * 5.5) + " 2.5v17";
    if (n === 5) paths += "M0.5 16.5L23.5 5.5";
    out.push(
      '<svg viewBox="0 0 ' + w + ' 22" ' + SVG_ATTRS + '><path d="' + paths +
        '" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" fill="none"/></svg>'
    );
  }
  return out.join("");
}

function cardBadges(group) {
  // the tally on the thumbnail already shows kills; badges keep the rest
  const parts = [];
  const kills = Number(group.kills) || 0;
  const deaths = Number(group.deaths) || 0;
  if (kills > 0) parts.push('<span class="badge kill">' + kills + " " + plural(kills, "kill") + "</span>");
  if (deaths > 0) parts.push('<span class="badge death">' + (deaths === 1 ? "died" : deaths + " deaths") + "</span>");
  if (groupHasObs(group)) parts.push('<span class="badge feature" title="Separate OBS audio tracks">' + ICONS.tracks + "tracks</span>");
  if (group.short && group.short.url) parts.push('<span class="badge feature short" title="Short rendered">' + ICONS.short + "Short</span>");
  return parts.join("");
}

function skeletonCards(n) {
  let html = "";
  for (let i = 0; i < n; i += 1) {
    html +=
      '<div class="skel-card" aria-hidden="true"><span class="skel skel-thumb"></span>' +
      '<span class="skel-lines"><span class="skel skel-line" style="width:46%"></span>' +
      '<span class="skel skel-line" style="width:' + (58 + ((i * 17) % 30)) + '%"></span></span></div>';
  }
  return html;
}

function sessionHeadHtml(group, count) {
  const m = group.match;
  if (m) {
    const start = parseIso(m.start);
    const when = start
      ? DAYS_SHORT[start.getDay()] + " " + start.getDate() + " " + MONTHS_SHORT[start.getMonth()] + ", " + formatTime(m.start)
      : "";
    return (
      '<div class="session-head' + (m.kind === "aborted" ? " aborted" : "") + '">' +
      '<span class="session-map">' + escapeHtml(m.map_name || "Unknown map") + "</span>" +
      '<span class="session-when">' + escapeHtml(when) + "</span>" +
      '<span class="session-rule"></span><span class="session-count">' + count + " " + plural(count, "fight") + "</span></div>"
    );
  }
  return (
    '<div class="session-head no-match"><span class="session-map">No match in Game.log</span>' +
    '<span class="session-when">' + escapeHtml(formatSession(sessionKeyFor(group))) + "</span>" +
    '<span class="session-rule"></span><span class="session-count">' + count + " " + plural(count, "fight") + "</span></div>"
  );
}

function sidebarHtml() {
  if (!state.groupsLoaded) {
    return polls.groupsFail
      ? '<div class="list-empty">Waiting for the local service…</div>'
      : skeletonCards(7);
  }
  if (!state.groups.length) {
    return '<div class="list-empty">No fights recorded yet.<br>Clips appear here after a kill.</div>';
  }
  const groups = visibleGroups();
  if (!groups.length) {
    return (
      '<div class="no-results">No fights match ' +
      (state.search ? "“" + escapeHtml(state.search) + "”" : "this filter") +
      '.<br><button type="button" class="btn btn-ghost btn-sm" data-action="clear-filters">Show all fights</button></div>'
    );
  }

  const order = [];
  const sessions = new Map();
  groups.forEach(function (group) {
    const key = group.match ? group.match.id : sessionKeyFor(group);
    if (!sessions.has(key)) {
      sessions.set(key, []);
      order.push(key);
    }
    sessions.get(key).push(group);
  });

  return order
    .map(function (key) {
      const list = sessions.get(key);
      const cards = list
        .map(function (group) {
          const clips = Array.isArray(group.clips) ? group.clips : [];
          const kills = Number(group.kills) || 0;
          const thumb = group.thumb_url
            ? '<img class="group-thumb" src="' + escapeHtml(group.thumb_url) + '" alt="" loading="lazy" decoding="async">'
            : "";
          const label =
            formatTime(group.time) + ", " +
            (kills ? kills + " " + plural(kills, "kill") : "no kill") +
            (group.deaths ? ", died" : "") +
            (group.favorite ? ", favorite" : "");
          return (
            '<button type="button" class="group-card' + (kills ? "" : " death-only") +
            '" data-action="select-group" data-id="' + escapeHtml(group.id) +
            '" aria-label="' + escapeHtml(label) +
            '" aria-current="' + (group.id === state.selectedId ? "true" : "false") + '">' +
            '<span class="thumb-wrap">' + thumb +
            '<span class="thumb-fallback">' + ICONS.thumb + "</span>" +
            (kills ? '<span class="tally" aria-hidden="true">' + tallySvg(kills) + "</span>" : "") +
            (group.favorite ? '<span class="fav-mark" aria-hidden="true">★</span>' : "") +
            "</span>" +
            '<span class="group-main">' +
            '<span class="group-top"><span class="group-time">' + escapeHtml(formatTime(group.time)) +
            '</span><span class="group-sub">' + clips.length + " " + plural(clips.length, "clip") + "</span></span>" +
            '<span class="group-badges">' + cardBadges(group) + "</span>" +
            "</span></button>"
          );
        })
        .join("");
      return '<div class="session">' + sessionHeadHtml(list[0], list.length) + cards + "</div>";
    })
    .join("");
}

function setFilter(filter) {
  state.filter = filter || "all";
  Array.prototype.forEach.call(document.querySelectorAll("#filters .filter"), function (b) {
    b.setAttribute("aria-pressed", b.dataset.filter === state.filter ? "true" : "false");
  });
  renderSidebar();
  keepSelectionVisible();
}

function keepSelectionVisible() {
  const groups = visibleGroups();
  if (groups.length && !groups.some(function (g) { return g.id === state.selectedId; })) {
    selectGroup(groups[0].id);
  }
}

function bindThumbErrors() {
  Array.prototype.forEach.call(els.groupList.querySelectorAll("img.group-thumb"), function (img) {
    if (img.complete && img.naturalWidth === 0) {
      img.classList.add("failed");
      return;
    }
    img.addEventListener(
      "error",
      function () {
        img.classList.add("failed");
      },
      { once: true }
    );
  });
}

function renderSidebar() {
  if (!els.groupList) return;
  const sig = sidebarSig();
  const changed = sig !== state.sidebarSig;
  state.sidebarSig = sig;
  if (changed) {
    const scrollTop = els.groupList.scrollTop;
    els.groupList.innerHTML = sidebarHtml();
    els.groupList.scrollTop = scrollTop;
    bindThumbErrors();
  }
  if (els.groupCount) {
    const shown = visibleGroups().length;
    els.groupCount.textContent = !state.groupsLoaded
      ? "—"
      : shown === state.groups.length
        ? String(shown)
        : shown + " of " + state.groups.length;
  }
  syncSidebarSelection();
}

function syncSidebarSelection() {
  if (!els.groupList) return;
  Array.prototype.forEach.call(els.groupList.querySelectorAll(".group-card"), function (card) {
    const selected = card.dataset.id === state.selectedId;
    card.setAttribute("aria-current", selected ? "true" : "false");
  });
}

function scrollSelectedCard() {
  if (!els.groupList) return;
  const cards = els.groupList.querySelectorAll(".group-card");
  for (let i = 0; i < cards.length; i += 1) {
    if (cards[i].dataset.id === state.selectedId) {
      cards[i].scrollIntoView({ block: "nearest" });
      return;
    }
  }
}

function selectGroup(id) {
  if (!id || id === state.selectedId) return;
  state.selectedId = id;
  state.activeClipIdx = 0;
  state.activeMode = "nvidia";
  syncSidebarSelection();
  renderDetail();
  scrollSelectedCard();
}

function moveSelection(delta) {
  const groups = visibleGroups();
  if (!groups.length) return;
  let index = groups.findIndex(function (group) {
    return group && group.id === state.selectedId;
  });
  if (index < 0) index = 0;
  const next = Math.max(0, Math.min(groups.length - 1, index + delta));
  if (groups[next].id !== state.selectedId) {
    selectGroup(groups[next].id);
  } else {
    scrollSelectedCard();
  }
}

/* ---------- detail area ---------- */

function emptyVariant() {
  if (!state.groupsLoaded) return polls.groupsFail ? "offline" : "loading";
  return "empty";
}

function emptyStateHtml(variant) {
  const watcherRunning = !!(state.status && state.status.watcher && state.status.watcher.running);
  if (variant === "loading") {
    return (
      '<div class="skel-detail" aria-busy="true" aria-label="Loading fights">' +
      '<div class="skel skel-head"></div>' +
      '<div class="skel-detail-grid"><div class="skel"></div>' +
      '<div style="display:flex;flex-direction:column;gap:14px"><div class="skel" style="flex:1.4"></div>' +
      '<div class="skel" style="flex:1"></div></div></div></div>'
    );
  }
  if (variant === "offline") {
    return (
      '<div class="empty-state">' +
      '<div class="empty-icon" aria-hidden="true"><span class="empty-dot"></span></div>' +
      "<h2>Backend offline</h2>" +
      "<p>Hunt Companion can't reach its local service. It may be restarting; this window will reconnect on its own.</p>" +
      "</div>"
    );
  }
  return (
    '<div class="empty-state">' +
    '<div class="empty-icon" aria-hidden="true"><span class="empty-dot"></span></div>' +
    "<h2>No fights yet</h2>" +
    "<p>Start the watcher, then play Hunt: Showdown. New kill highlights appear here without any manual step.</p>" +
    '<div class="empty-actions">' +
    (watcherRunning
      ? ""
      : '<button type="button" class="btn btn-primary btn-sm" data-action="watcher">Start watcher</button>') +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="open-folder" data-kind="raw">Open clips folder</button>' +
    "</div></div>"
  );
}

function renderEmptyState(variant) {
  const watcherRunning = !!(state.status && state.status.watcher && state.status.watcher.running);
  const sig = variant + "|" + (watcherRunning ? "running" : "stopped");
  if (state.emptyVariant === sig) return;
  state.emptyVariant = sig;
  cleanupSource();
  state.detail = { groupId: null, sourceSig: null, shortSig: null };
  els.detail.innerHTML = emptyStateHtml(variant);
}

function renderDetail() {
  const group = currentGroup();
  if (!group) {
    renderEmptyState(emptyVariant());
    return;
  }
  state.emptyVariant = null;

  if (state.detail.groupId !== group.id) {
    cleanupSource();
    state.activeClipIdx = 0;
    state.activeMode = "nvidia";
    state.detail = { groupId: group.id, sourceSig: null, shortSig: null };
    els.detail.innerHTML =
      '<div class="detail-head" id="detailHead"></div>' +
      '<div class="detail-grid">' +
      '<section class="panel source-panel" id="sourcePanel" aria-label="Source clip"></section>' +
      '<div class="right-col">' +
      '<section class="panel short-panel" id="shortPanel" aria-label="Short"></section>' +
      '<section class="panel render-panel" id="renderPanel" aria-label="Render settings"></section>' +
      "</div></div>";
    updateDetailHeader(group);
    buildSource(group);
    buildShort(group);
    buildRender(group);
  } else {
    updateDetailHeader(group);
    updateShort(group);
    if (sourceSig(group) !== state.detail.sourceSig) buildSource(group);
    syncRenderGroupBits(group);
  }

  renderJobArea();
  syncRenderButton();
}

function updateDetailHeader(group) {
  const head = document.getElementById("detailHead");
  if (!head) return;
  const clips = Array.isArray(group.clips) ? group.clips : [];
  const notes = [clips.length + " " + plural(clips.length, "clip"), formatBytes(group.size)];
  if (!group.short) {
    /* no Short: the old render's audio note would be stale */
  } else if (group.audio_source === "obs") notes.push("Short uses the OBS game track");
  else if (group.audio_source === "demucs") notes.push("Short has voices removed");
  else if (group.audio_source === "mix") notes.push("Short keeps the original mix");
  const m = group.match;
  const matchLine = m
    ? '<p class="match-line"><strong>' + escapeHtml(m.map_name) + "</strong><span>match from " +
      escapeHtml(formatTime(m.start)) + (m.end ? " to " + escapeHtml(formatTime(m.end)) : "") + "</span></p>"
    : '<p class="match-line"><span>Not inside a match in Game.log</span></p>';
  const sig = JSON.stringify([group.id, group.favorite, !!group.short, notes, m && m.id, state.menuOpen, group.weapon || "", !!lo.data]);
  if (head.dataset.sig === sig) return;
  head.dataset.sig = sig;

  head.innerHTML =
    '<div class="detail-title">' +
    matchLine +
    '<h1 class="detail-time">' + escapeHtml(formatTime(group.time)) +
    '<span class="detail-date">' + escapeHtml(formatDateLong(group.time)) + "</span></h1>" +
    '<div class="detail-badges">' + groupBadges(group) + fightWeaponHtml(group) + "</div></div>" +
    '<div class="detail-aside">' +
    '<div class="head-actions">' +
    '<button type="button" class="icon-btn fav-btn" data-action="favorite" aria-pressed="' +
    (group.favorite ? "true" : "false") + '" title="' + (group.favorite ? "Remove from favorites" : "Add to favorites") +
    ' (F)" aria-label="Favorite">' + (group.favorite ? ICONS.starFilled : ICONS.star) + "</button>" +
    '<div class="menu-wrap"><button type="button" class="icon-btn head-btn" data-action="delete-menu" aria-haspopup="menu" aria-label="Delete…" title="Delete… (Del)" aria-expanded="' +
    (state.menuOpen ? "true" : "false") + '">' + ICONS.trash + "</button>" +
    (state.menuOpen
      ? '<div class="menu" role="menu">' +
        '<button type="button" role="menuitem" data-action="delete-short"' + (group.short ? "" : " disabled") +
        ">Delete the Short<span class=\"menu-note\">Keeps the clips, so you can render it again</span></button>" +
        '<button type="button" role="menuitem" class="danger" data-action="delete-fight">Delete the whole fight' +
        '<span class="menu-note">Clips, OBS replays and the Short go to the Recycle Bin</span></button></div>'
      : "") +
    "</div></div>" +
    '<span class="aside-note">' + escapeHtml(notes.join(", ")) + "</span>" +
    '<span class="group-id" title="Fight id">' + escapeHtml(group.id) + "</span>" +
    "</div>";
}

/* ---------- source panel ---------- */

function mixKey(group, clip) {
  return String(group.id) + ":" + String(clip && clip.idx != null ? clip.idx : "?");
}

function getMix(group, clip) {
  const tracks = clip && clip.obs && Array.isArray(clip.obs.tracks) ? clip.obs.tracks : [];
  const key = mixKey(group, clip);
  let mix = state.mixes.get(key);
  if (!Array.isArray(mix)) {
    mix = [];
    state.mixes.set(key, mix);
  }
  for (let i = 0; i < tracks.length; i += 1) {
    if (!mix[i]) {
      const name = String((tracks[i] && tracks[i].name) || "").toLowerCase();
      const isGame = name.indexOf("game") !== -1 || name.indexOf("hunt") !== -1 || i === 0;
      mix[i] = { muted: false, volume: isGame ? 1 : 0.7 };
    }
  }
  return mix;
}

function trackRowHtml(track, index, mix) {
  const t = track && typeof track === "object" ? track : {};
  const name = t.name != null ? String(t.name) : "Track " + (index + 1);
  const m = mix[index] || { muted: false, volume: 0.7 };
  const url = t.url ? String(t.url) : "";
  const label = (m.muted ? "Unmute " : "Mute ") + name;
  return (
    '<div class="track-row" data-track="' +
    index +
    '">' +
    '<span class="track-dot" aria-hidden="true"></span>' +
    '<button type="button" class="mute-btn" data-action="mute-track" data-track="' +
    index +
    '" aria-pressed="' +
    (m.muted ? "true" : "false") +
    '" aria-label="' +
    escapeHtml(label) +
    '" title="' +
    escapeHtml(label) +
    '">' +
    (m.muted ? ICONS.speakerOff : ICONS.speaker) +
    "</button>" +
    '<span class="track-name" title="' +
    escapeHtml(name) +
    '">' +
    escapeHtml(name) +
    "</span>" +
    '<input type="range" min="0" max="1" step="0.01" value="' +
    clamp01(m.volume) +
    '" data-range="track" data-track="' +
    index +
    '" aria-label="' +
    escapeHtml(name + " volume") +
    '">' +
    '<span class="track-vol" data-vol-label="' +
    index +
    '">' +
    Math.round(clamp01(m.volume) * 100) +
    "%</span>" +
    '<audio class="track-audio" data-track-audio="' +
    index +
    '"' +
    (url ? ' src="' + escapeHtml(url) + '"' : "") +
    ' preload="auto"></audio>' +
    "</div>"
  );
}

function buildSource(group) {
  cleanupSource();
  const panel = document.getElementById("sourcePanel");
  if (!panel || !group) return;

  const clips = Array.isArray(group.clips) ? group.clips : [];
  if (!clips.length) {
    panel.innerHTML =
      '<div class="panel-head"><h2>Source</h2></div>' +
      '<div class="empty-inline">No source clips in this group.</div>';
    state.detail.sourceSig = sourceSig(group);
    return;
  }

  if (
    !Number.isInteger(state.activeClipIdx) ||
    state.activeClipIdx < 0 ||
    state.activeClipIdx >= clips.length
  ) {
    state.activeClipIdx = 0;
  }

  const clip = clips[state.activeClipIdx] || {};
  if (state.activeMode === "tracks" && !clip.obs) state.activeMode = "nvidia";
  const tracksMode = state.activeMode === "tracks" && !!clip.obs;
  const tracks = tracksMode && Array.isArray(clip.obs.tracks) ? clip.obs.tracks : [];
  const mix = getMix(group, clip);

  let videoUrl = tracksMode ? clip.obs.video_url || "" : clip.raw_url || "";
  const retry = state.sourceRetry;
  state.sourceRetry = 0;
  if (videoUrl && retry) videoUrl = appendQuery(videoUrl, "r=" + retry);

  const tabs = clips
    .map(function (item, index) {
      const number = item && item.idx != null ? item.idx : index + 1;
      const kind = item && item.kill ? "kill" : "death";
      return (
        '<button type="button" class="clip-tab" role="tab" aria-selected="' +
        (index === state.activeClipIdx ? "true" : "false") +
        '" data-action="clip-tab" data-idx="' +
        index +
        '">' +
        (item && item.mark ? "Mark" : "#" + escapeHtml(number)) +
        " " +
        kind +
        "</button>"
      );
    })
    .join("");

  const modeSwitch =
    '<div class="mode-switch" role="group" aria-label="Preview mode">' +
    '<button type="button" class="mode-btn" data-action="source-mode" data-mode="nvidia" aria-pressed="' +
    (tracksMode ? "false" : "true") +
    '">' + (clip.mark ? "Recording" : "NVIDIA clip") + "</button>" +
    (clip.obs
      ? '<button type="button" class="mode-btn" data-action="source-mode" data-mode="tracks" aria-pressed="' +
        (tracksMode ? "true" : "false") +
        '"' +
        (Array.isArray(clip.obs.tracks) && clip.obs.tracks.length ? "" : " disabled") +
        ">Tracks</button>"
      : "") +
    "</div>";

  const tag = tracksMode
    ? (clip.obs.audio_only ? "NVIDIA picture · OBS " : "OBS replay · ") +
      tracks.length +
      " " +
      plural(tracks.length, "track") +
      " · video muted"
    : clip.mark
      ? "Match recording · game track"
      : "NVIDIA clip · mixed audio";

  const tracksHtml = tracksMode
    ? '<div class="track-mixer" aria-label="Audio tracks">' +
      '<div class="mixer-head"><span>Audio tracks</span><span>Video is muted</span></div>' +
      tracks
        .map(function (track, index) {
          return trackRowHtml(track, index, mix);
        })
        .join("") +
      "</div>"
    : "";

  const clipName = clip.name != null ? String(clip.name) : "";
  // the poster is the frame at the event, so the player isn't black before it plays
  const srcAttr =
    (videoUrl ? ' src="' + escapeHtml(videoUrl) + '"' : "") +
    (clip.poster_url ? ' poster="' + escapeHtml(clip.poster_url) + '"' : "");

  panel.innerHTML =
    '<div class="panel-head source-head">' +
    '<div class="clip-tabs" role="tablist" aria-label="Clips">' +
    tabs +
    "</div>" +
    modeSwitch +
    "</div>" +
    '<div class="player-frame">' +
    '<video id="sourceVideo" class="source-video" controls preload="metadata"' +
    (tracksMode ? " muted" : "") +
    srcAttr +
    "></video>" +
    '<span class="frame-tag">' +
    escapeHtml(tag) +
    "</span>" +
    '<div class="media-overlay" data-overlay="source" hidden>' +
    "<strong>Clip preview unavailable</strong>" +
    "<span>The file may still render. Check that it exists on disk.</span>" +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="retry-source">Try again</button>' +
    "</div></div>" +
    tracksHtml +
    '<div class="source-foot">' +
    '<div class="file-meta">' +
    '<span class="clip-time">' +
    escapeHtml(formatClock(clip.time)) +
    "</span>" +
    '<span class="file-name" title="' +
    escapeHtml(clipName) +
    '">' +
    escapeHtml(clipName || "Unknown clip") +
    "</span></div>" +
    (clip.mark
      ? '<button type="button" class="btn btn-ghost btn-sm" data-action="open-recording" data-id="' +
        escapeHtml(clip.mark.recording) + '" data-t="' + escapeHtml(clip.mark.t) + '">Open in timeline</button>'
      : '<button type="button" class="btn btn-ghost btn-sm" data-action="open-raw"' +
        (clipName ? "" : " disabled") +
        ">Show raw clip</button>") +
    "</div>";

  state.detail.sourceSig = sourceSig(group);
  attachSourceMedia(group, clip, tracksMode);
}

function attachSourceMedia(group, clip, tracksMode) {
  const video = document.getElementById("sourceVideo");
  if (!video) return;
  const overlay = document.querySelector('#sourcePanel [data-overlay="source"]');
  const showOverlay = function () {
    if (overlay) overlay.hidden = false;
  };
  video.addEventListener("error", showOverlay);
  video.addEventListener("loadeddata", function () {
    if (overlay) overlay.hidden = true;
  });
  if (!video.getAttribute("src")) showOverlay();
  if (tracksMode) setupTrackSync(group, clip);
}

function setupTrackSync(group, clip) {
  const video = document.getElementById("sourceVideo");
  if (!video) return;
  const audios = Array.prototype.slice.call(
    document.querySelectorAll("#sourcePanel audio[data-track-audio]")
  );
  if (!audios.length) return;

  video.muted = true;
  audios.forEach(function (audio) {
    audio.addEventListener("error", function () {
      const row = audio.closest(".track-row");
      if (row) row.classList.add("unavailable");
    });
  });
  const graph = trackGraph(audios, clip);

  function syncAudios(force) {
    const target = Number(video.currentTime);
    if (!Number.isFinite(target)) return;
    audios.forEach(function (audio) {
      try {
        const drift = Math.abs(audio.currentTime - target);
        if (force || drift > 0.08) audio.currentTime = target;
      } catch (_) {
        /* metadata not ready yet */
      }
    });
  }

  function playAudios() {
    const rate = Number(video.playbackRate) || 1;
    audios.forEach(function (audio) {
      try {
        audio.playbackRate = rate;
      } catch (_) {
        /* ignore */
      }
      const promise = audio.play();
      if (promise && typeof promise.catch === "function") promise.catch(function () {});
    });
  }

  function pauseAudios() {
    audios.forEach(function (audio) {
      try {
        audio.pause();
      } catch (_) {
        /* ignore */
      }
    });
  }

  function onPlay() {
    resumeTrackAudio();
    syncAudios(true);
    playAudios();
  }

  function onSeek() {
    syncAudios(true);
  }

  function onRate() {
    audios.forEach(function (audio) {
      try {
        audio.playbackRate = video.playbackRate;
      } catch (_) {
        /* ignore */
      }
    });
    syncAudios(true);
  }

  video.addEventListener("play", onPlay);
  video.addEventListener("pause", pauseAudios);
  video.addEventListener("seeking", onSeek);
  video.addEventListener("seeked", onSeek);
  video.addEventListener("ratechange", onRate);
  video.addEventListener("ended", pauseAudios);

  const timer = window.setInterval(function () {
    if (!video.isConnected) return;
    if (video.paused) {
      const anyPlaying = audios.some(function (audio) {
        return !audio.paused;
      });
      if (anyPlaying) pauseAudios();
      return;
    }
    syncAudios(false);
    audios.forEach(function (audio) {
      // an ended track (a few ms shorter than the video) would restart from 0 on play()
      const ended = audio.ended || (audio.duration && video.currentTime >= audio.duration - 0.05);
      if (audio.paused && !ended) {
        const promise = audio.play();
        if (promise && typeof promise.catch === "function") promise.catch(function () {});
      }
    });
  }, 500);

  state.trackCtx = { video: video, audios: audios, timer: timer, graph: graph };
  applyTrackLevels();
  if (!video.paused) onPlay();
}

/* OBS records the game and Discord much quieter than NVIDIA's clip (about +13 dB in the clip, see
   align.mix_gain), and an <audio> element can't play above 100 %. So the tracks play through Web
   Audio: element -> gain (clip level x slider, 0 when muted) -> one limiter -> speakers. The
   elements themselves stay at full volume, unmuted. The mic isn't in NVIDIA's mix and is already
   loud, so it keeps its own level. */
const obsLevels = new Map(); // clip stem -> gain from /api/obs-level
let trackAudioCtx = null;
let trackLimiter = null;

function trackAudioContext() {
  if (trackAudioCtx) return trackAudioCtx;
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return null;
  trackAudioCtx = new Ctx();
  trackLimiter = trackAudioCtx.createDynamicsCompressor();
  trackLimiter.threshold.value = -3;
  trackLimiter.knee.value = 0;
  trackLimiter.ratio.value = 20;
  trackLimiter.attack.value = 0.003;
  trackLimiter.release.value = 0.15;
  trackLimiter.connect(trackAudioCtx.destination);
  return trackAudioCtx;
}

function resumeTrackAudio() {
  if (trackAudioCtx && trackAudioCtx.state === "suspended") {
    trackAudioCtx.resume().catch(function () {});
  }
}

function clipStem(clip) {
  return clip && clip.name ? String(clip.name).replace(/\.mp4$/i, "") : "";
}

function trackGraph(audios, clip) {
  const ctx = trackAudioContext();
  if (!ctx) return null; // no Web Audio: plain element volume, as before
  const graph = audios.map(function (audio, index) {
    const source = ctx.createMediaElementSource(audio);
    const gain = ctx.createGain();
    source.connect(gain);
    gain.connect(trackLimiter);
    const name = String((clip.obs.tracks[index] && clip.obs.tracks[index].name) || "").toLowerCase();
    return { source: source, gain: gain, leveled: name.indexOf("mic") === -1 };
  });
  const stem = clipStem(clip);
  if (stem && !obsLevels.has(stem)) {
    requestJson("/api/obs-level?stem=" + encodeURIComponent(stem))
      .then(function (data) {
        const g = Number(data && data.gain);
        obsLevels.set(stem, Number.isFinite(g) && g > 0 ? g : 1);
        applyTrackLevels();
      })
      .catch(function () {
        obsLevels.set(stem, 1);
      });
  }
  return graph;
}

function applyTrackLevels() {
  const ctx = state.trackCtx;
  const group = currentGroup();
  const clip = currentClip();
  if (!ctx || !group || !clip) return;
  const mix = getMix(group, clip);
  const level = obsLevels.get(clipStem(clip)) || 1;
  ctx.audios.forEach(function (audio, index) {
    const m = mix[index] || { muted: false, volume: 0.7 };
    const node = ctx.graph && ctx.graph[index];
    if (!node) {
      audio.muted = !!m.muted;
      audio.volume = clamp01(m.volume);
      return;
    }
    audio.muted = false;
    audio.volume = 1;
    node.gain.gain.value = m.muted ? 0 : clamp01(m.volume) * (node.leveled ? level : 1);
  });
}

function cleanupSource() {
  if (state.trackCtx) {
    window.clearInterval(state.trackCtx.timer);
    state.trackCtx.audios.forEach(function (audio) {
      try {
        audio.pause();
      } catch (_) {
        /* ignore */
      }
    });
    (state.trackCtx.graph || []).forEach(function (node) {
      try {
        node.source.disconnect();
        node.gain.disconnect();
      } catch (_) {
        /* ignore */
      }
    });
    try {
      state.trackCtx.video.pause();
    } catch (_) {
      /* ignore */
    }
    state.trackCtx = null;
  }
  const video = document.getElementById("sourceVideo");
  if (video) {
    try {
      video.pause();
    } catch (_) {
      /* ignore */
    }
  }
}

function switchClip(index) {
  const group = currentGroup();
  if (!group || !Array.isArray(group.clips) || !group.clips[index]) return;
  state.activeClipIdx = index;
  if (state.activeMode === "tracks" && !group.clips[index].obs) state.activeMode = "nvidia";
  buildSource(group);
}

function switchMode(mode) {
  if (mode !== "nvidia" && mode !== "tracks") return;
  const group = currentGroup();
  const clip = currentClip();
  if (!group || !clip) return;
  if (mode === "tracks" && !clip.obs) return;
  if (state.activeMode === mode) return;
  state.activeMode = mode;
  buildSource(group);
}

function toggleTrackMute(index) {
  const group = currentGroup();
  const clip = currentClip();
  if (!group || !clip || !clip.obs || !Array.isArray(clip.obs.tracks)) return;
  const track = clip.obs.tracks[index];
  if (!track) return;
  const mix = getMix(group, clip);
  const setting = mix[index];
  if (!setting) return;
  setting.muted = !setting.muted;

  const audio = document.querySelector(
    '#sourcePanel audio[data-track-audio="' + index + '"]'
  );
  applyTrackLevels();

  const button = document.querySelector(
    '#sourcePanel .mute-btn[data-track="' + index + '"]'
  );
  if (button) {
    const name = track.name != null ? String(track.name) : "Track " + (index + 1);
    const label = (setting.muted ? "Unmute " : "Mute ") + name;
    button.setAttribute("aria-pressed", setting.muted ? "true" : "false");
    button.setAttribute("aria-label", label);
    button.title = label;
    button.innerHTML = setting.muted ? ICONS.speakerOff : ICONS.speaker;
  }
}

/* ---------- short panel ---------- */

function shortUrl(short) {
  const base = String(short.url || "");
  let url = appendQuery(base, "v=" + encodeURIComponent(short.mtime || "0"));
  if (state.shortRetry) url = appendQuery(url, "r=" + state.shortRetry);
  return url;
}

function buildShort(group) {
  const panel = document.getElementById("shortPanel");
  if (!panel || !group) return;
  const short = group.short && group.short.url ? group.short : null;
  state.detail.shortSig = shortSig(group);

  let stage;
  if (short) {
    stage =
      '<div class="short-stage">' +
      '<video id="shortVideo" class="short-video" controls preload="metadata" src="' +
      escapeHtml(shortUrl(short)) +
      '"' + (short.poster_url ? ' poster="' + escapeHtml(short.poster_url) + '"' : "") + "></video>" +
      '<div class="media-overlay" data-overlay="short" hidden>' +
      "<strong>Short preview unavailable</strong>" +
      "<span>The file may have moved. Render again to rebuild it.</span>" +
      '<button type="button" class="btn btn-ghost btn-sm" data-action="retry-short">Try again</button>' +
      "</div></div>";
  } else {
    stage =
      '<div class="short-stage"><div class="short-empty">' +
      ICONS.shortLarge +
      "<p>Not rendered yet</p>" +
      "<span>Pick a layout below, then render the short.</span>" +
      "</div></div>";
  }

  const layoutName = group.layout ? LAYOUT_LABELS[group.layout] || group.layout : null;
  const meta = short
    ? '<div class="short-meta"><span>' +
      escapeHtml(formatStamp(short.mtime)) +
      "</span><span>" +
      escapeHtml(formatBytes(short.size)) +
      "</span>" +
      (layoutName ? "<span>" + escapeHtml(layoutName) + " layout</span>" : "") +
      (group.music ? '<span title="' + escapeHtml(group.music) + '">with music</span>' : "<span>no music</span>") +
      "</div>" +
      (group.music_credit
        ? '<div class="music-credit"><span>The track needs this credit in the video description.</span>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="copy-credit" data-text="' +
          escapeHtml(group.music_credit) + '" title="' + escapeHtml(group.music_credit) + '">Copy credit</button></div>'
        : "")
    : '<div class="short-meta"><span>No Short for this fight yet</span></div>';

  panel.innerHTML =
    '<div class="panel-head"><h2>Short</h2><span class="chip">1080 × 1920</span></div>' +
    '<div class="short-stage-wrap">' +
    stage +
    "</div>" +
    meta +
    '<div class="short-actions">' +
    '<button type="button" class="btn btn-primary btn-sm render-trigger" data-action="render" title="Render with the settings below (R)">' +
    (short ? "Re-render" : "Render") + "</button>" +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="open-short"' +
    (short ? "" : " disabled") +
    ' title="Show in Explorer (E)">Show in Explorer</button></div>';

  if (short) {
    const video = document.getElementById("shortVideo");
    const overlay = panel.querySelector('[data-overlay="short"]');
    if (video) {
      video.addEventListener("error", function () {
        if (overlay) overlay.hidden = false;
      });
      video.addEventListener("loadeddata", function () {
        if (overlay) overlay.hidden = true;
      });
    }
  }
}

function updateShort(group) {
  if (shortSig(group) === state.detail.shortSig) return;
  buildShort(group);
  syncRenderButton();
}

/* ---------- render panel ---------- */

function layoutTile(layout) {
  const label = LAYOUT_LABELS[layout] || layout;
  return (
    '<button type="button" class="layout-tile" role="radio" aria-checked="' +
    (state.layout === layout ? "true" : "false") +
    '" data-action="layout" data-layout="' +
    escapeHtml(layout) +
    '" title="' +
    escapeHtml(label) +
    '">' +
    '<span class="layout-frame" aria-hidden="true"><span class="layout-block"></span></span>' +
    '<span class="layout-name">' +
    escapeHtml(label) +
    "</span></button>"
  );
}

function buildRender(group) {
  const panel = document.getElementById("renderPanel");
  if (!panel) return;
  if (!state.layouts.includes(state.layout)) state.layout = state.layouts[0] || "square";

  panel.innerHTML =
    '<div class="panel-head"><h2>Render</h2><span class="chip">9:16 · MP4</span></div>' +
    '<div class="render-body">' +
    '<div class="field">' +
    '<span class="field-label" id="layoutLabel">Layout</span>' +
    '<div class="layout-picker" role="radiogroup" aria-labelledby="layoutLabel">' +
    state.layouts.map(layoutTile).join("") +
    "</div></div>" +
    '<div class="field">' +
    '<div class="field-row"><label for="musicVol">Music volume</label>' +
    '<span class="field-value" id="musicVolValue">' +
    Math.round(clamp01(state.musicVol) * 100) +
    "%</span></div>" +
    '<input id="musicVol" type="range" min="0" max="1" step="0.01" value="' +
    clamp01(state.musicVol) +
    '" data-range="music" aria-label="Music volume">' +
    "</div>" +
    '<div class="field">' +
    '<label for="audioSelect">Audio</label>' +
    '<div class="select-wrap"><select id="audioSelect" data-select="audio">' +
    '<option value="auto">Auto (OBS track, else voice removal)</option>' +
    '<option value="demucs">Voice removal (Demucs)</option>' +
    '<option value="keep">Keep original mix</option>' +
    "</select></div>" +
    '<p class="hint" id="audioHint"></p>' +
    "</div>" +
    '<button type="button" class="btn btn-primary render-btn" id="renderBtn" data-action="render">Render</button>' +
    '<p class="inline-error" id="renderError" hidden></p>' +
    '<div id="jobArea"></div>' +
    "</div>";

  const select = document.getElementById("audioSelect");
  if (select) {
    select.value = state.audio === "demucs" || state.audio === "keep" ? state.audio : "auto";
  }
  const hint = document.getElementById("audioHint");
  if (hint) hint.textContent = audioHintText(group);
  syncRenderButton();
  renderJobArea();
}

function syncRenderGroupBits(group) {
  const panel = document.getElementById("renderPanel");
  if (!panel) return;
  const select = document.getElementById("audioSelect");
  if (select) {
    const wanted = state.audio === "demucs" || state.audio === "keep" ? state.audio : "auto";
    if (select.value !== wanted) select.value = wanted;
  }
  const hint = document.getElementById("audioHint");
  if (hint) hint.textContent = audioHintText(group);
  Array.prototype.forEach.call(panel.querySelectorAll(".layout-tile"), function (tile) {
    tile.setAttribute(
      "aria-checked",
      tile.dataset.layout === state.layout ? "true" : "false"
    );
  });
  syncRenderButton();
}

function audioHintText(group) {
  if (state.audio === "keep") {
    return "Keeps the original mix, including voices. Use it only when you want the raw sound.";
  }
  if (state.audio === "demucs") {
    return "Separates voices with Demucs. Some in-game screams may be removed too.";
  }
  if (group && (group.audio_source === "obs" || groupHasObs(group))) {
    return "Uses the clean OBS game track when it exists; otherwise removes voices with Demucs.";
  }
  return "No OBS replay for this fight, so voices are removed with Demucs.";
}

function syncRenderButton() {
  const group = currentGroup();
  const jobRunning = !!(state.job && state.job.state === "running");
  const busy = state.renderBusy || jobRunning;
  Array.prototype.forEach.call(document.querySelectorAll("#renderBtn, .render-trigger"), function (button) {
    button.disabled = busy || !group;
    if (state.renderBusy) button.textContent = "Starting…";
    else if (jobRunning) button.textContent = state.job.group === (group && group.id) ? "Rendering…" : "Busy…";
    else if (group && group.short) button.textContent = "Re-render";
    else button.textContent = "Render";
    button.setAttribute("aria-busy", busy ? "true" : "false");
    button.title = jobRunning ? "A render is already running" : "Render with the current settings (R)";
  });
}

function setRenderError(message) {
  const error = document.getElementById("renderError");
  if (!error) return;
  if (message) {
    error.textContent = message;
    error.hidden = false;
  } else {
    error.textContent = "";
    error.hidden = true;
  }
}

function renderJobArea() {
  const area = document.getElementById("jobArea");
  if (!area) return;
  const job = state.job;
  if (!job) {
    area.innerHTML = "";
    return;
  }
  const running = job.state === "running";
  const done = job.state === "done";
  const stateName = running ? "running" : done ? "done" : "failed";
  const title = running ? "Rendering" : done ? "Render complete" : "Render failed";
  const group = state.groups.find(function (item) {
    return item && item.id === job.group;
  });
  const groupLabel = group ? formatTime(group.time) : job.group || "";
  const p = jobProgress(job);
  const logOpen = !!state.jobLogOpen || job.state === "failed";

  area.innerHTML =
    '<div class="job ' + stateName + '">' +
    '<div class="job-head">' +
    (running ? '<span class="spinner" aria-hidden="true"></span>' : done ? ICONS.check : ICONS.cross) +
    '<span class="job-title">' + title + "</span>" +
    '<span class="job-group" title="' + escapeHtml(job.group) + '">' + escapeHtml(groupLabel) + "</span></div>" +
    '<div class="progress" role="progressbar" aria-label="Render progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' +
    Math.round(p.total * 100) + '">' +
    '<ol class="stages">' +
    p.stages.map(function (s) {
      return (
        '<li class="stage ' + s.cls + '"><span class="stage-bar"><span style="width:' + Math.round(s.frac * 100) +
        '%"></span></span><span class="stage-name">' + escapeHtml(s.label) + "</span></li>"
      );
    }).join("") +
    "</ol>" +
    '<div class="progress-meta"><span>' + escapeHtml(p.text) + "</span><span>" + escapeHtml(p.elapsed) + "</span></div>" +
    "</div>" +
    '<details' + (logOpen ? " open" : "") + '><summary>Render log</summary><pre class="job-log"></pre></details>' +
    "</div>";

  const det = area.querySelector("details");
  if (det) det.addEventListener("toggle", function () { state.jobLogOpen = det.open; });
  const pre = area.querySelector(".job-log");
  if (pre) {
    pre.textContent = Array.isArray(job.log) ? job.log.join("\n") : "";
    pre.scrollTop = pre.scrollHeight;
  }
}

function jobProgress(job) {
  const seen = Array.isArray(job.stages) ? job.stages : [];
  const order = ["prepare"];
  if (job.needs_demucs || seen.indexOf("demucs") !== -1 || job.audio === "demucs") order.push("demucs");
  order.push("render");
  let cur = job.stage === "scan" || job.stage === "start" ? "prepare" : job.stage;
  const finished = job.state !== "running";
  if (cur === "short" || cur === "done") cur = "render";
  const curIdx = Math.max(0, order.indexOf(cur));
  const stages = order.map(function (name, i) {
    let cls = "";
    let frac = 0;
    if (finished && job.state === "done") {
      cls = "done";
      frac = 1;
    } else if (i < curIdx) {
      cls = "done";
      frac = 1;
    } else if (i === curIdx) {
      if (finished) {
        cls = "failed";
      } else if (name === "demucs" && Number.isFinite(job.pct)) {
        cls = "active";
        frac = job.pct / 100;
      } else {
        cls = "active indeterminate";
      }
    }
    return { name: name, label: STAGE_LABELS[name] || name, cls: cls, frac: frac };
  });
  const total = stages.reduce(function (sum, s) { return sum + s.frac; }, 0) / stages.length;
  let text;
  if (job.state === "done") text = "Short ready";
  else if (job.state === "failed") text = "Stopped at: " + (STAGE_LABELS[order[curIdx]] || order[curIdx]);
  else if (order[curIdx] === "demucs") text = "Removing voices" + (Number.isFinite(job.pct) ? " · " + job.pct + "%" : "") + " (the slow step, about 35 s per clip)";
  else text = (STAGE_LABELS[order[curIdx]] || "Working") + "…";
  const start = parseIso(job.started);
  const end = job.ended ? parseIso(job.ended) : new Date();
  const secs = start && end ? Math.max(0, Math.round((end - start) / 1000)) : 0;
  return {
    stages: stages,
    total: finished && job.state === "done" ? 1 : total,
    text: text,
    elapsed: Math.floor(secs / 60) + ":" + pad2(secs % 60),
    label: order[curIdx]
  };
}

function updateTopJob() {
  const box = document.getElementById("topJob");
  if (!box) return;
  const job = state.job;
  const running = !!(job && job.state === "running");
  box.hidden = !running;
  if (!running) return;
  const p = jobProgress(job);
  const group = state.groups.find(function (g) { return g.id === job.group; });
  document.getElementById("topJobText").textContent =
    "Rendering " + (group ? formatTime(group.time) : "") + " · " + (STAGE_LABELS[p.label] || "");
  document.getElementById("topJobFill").style.width = Math.round(p.total * 100) + "%";
  box.title = "Show this fight";
  box.dataset.action = "open-group";
  box.dataset.group = job.group;
}

function updateJobView(previousJob, job) {
  renderJobArea();
  syncRenderButton();
  updateTopJob();

  const wasRunning = !!(previousJob && previousJob.state === "running");
  const finishedNow = wasRunning && job && job.state !== "running";
  const newlyFinished =
    job &&
    job.state !== "running" &&
    (!previousJob || previousJob.id !== job.id || previousJob.state === "running");
  if (finishedNow) {
    if (job.state === "done") {
      toast("Short rendered.");
    } else {
      toast("Render failed — see the job log.");
    }
  }
  if (newlyFinished) refreshGroupsSoon(150);
}

async function startRender() {
  const group = currentGroup();
  if (!group || state.renderBusy) return;
  if (state.job && state.job.state === "running") return;

  state.renderBusy = true;
  setRenderError("");
  syncRenderButton();

  try {
    const data = await requestJson("/api/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        group: group.id,
        layout: state.layout,
        music_vol: Math.round(clamp01(state.musicVol) * 100) / 100,
        audio: state.audio
      })
    });
    if (data && data.job && typeof data.job === "object") {
      state.job = data.job;
      renderJobArea();
    }
    requestStatusSoon(150);
  } catch (error) {
    const message =
      error && error.status === 409
        ? error.message || "A render is already running."
        : "Could not start the render. Check that the backend is running.";
    setRenderError(message);
    toast(error && error.status === 409 ? message : "Render request failed.");
    requestStatusSoon(400);
  } finally {
    state.renderBusy = false;
    syncRenderButton();
  }
}

function setLayout(layout) {
  if (!state.layouts.includes(layout)) return;
  state.layout = layout;
  syncRenderGroupBits(currentGroup());
}
