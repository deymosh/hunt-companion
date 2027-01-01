/* App shell: polling, view switching, menus and dialogs, favourites and delete, Explorer, watcher, log drawer and toast. */
"use strict";

/* ---------- polling ---------- */

// Hidden in the tray (usually while Hunt is played) the page refreshes HIDDEN_SLOWDOWN times less
// often. Showing the window refreshes at once (onVisibility).
const HIDDEN_SLOWDOWN = 20;

function pollDelay(ms) {
  return document.hidden ? ms * HIDDEN_SLOWDOWN : ms;
}

function onVisibility() {
  if (document.hidden) return;
  pollStatus();
  pollGroups();
  if (state.view === "stats") fetchMatches();
}

async function pollStatus() {
  if (polls.statusInFlight) {
    polls.statusAgain = true;
    return;
  }
  polls.statusInFlight = true;
  const wasFailing = polls.statusFail;
  try {
    const status = await requestJson("/api/status");
    if (!status || typeof status !== "object") throw new Error("Bad status response");
    const previous = state.status;
    state.status = status;
    polls.statusFail = false;
    applyStatus(status, previous);
    if (wasFailing) refreshGroupsSoon(250);
  } catch (_) {
    polls.statusFail = true;
    updateConn();
  } finally {
    polls.statusInFlight = false;
    updateConn();
    if (polls.statusAgain) {
      polls.statusAgain = false;
      scheduleStatusPoll(120);
    } else {
      const running = !!(state.job && state.job.state === "running");
      scheduleStatusPoll(running ? 1000 : 3000);
    }
  }
}

function scheduleStatusPoll(delay) {
  if (polls.statusTimer) window.clearTimeout(polls.statusTimer);
  polls.statusTimer = window.setTimeout(function () {
    polls.statusTimer = null;
    pollStatus();
  }, pollDelay(delay));
}

function requestStatusSoon(delay) {
  scheduleStatusPoll(delay == null ? 250 : delay);
}

async function pollGroups() {
  if (polls.groupsInFlight) {
    polls.groupsAgain = true;
    return;
  }
  polls.groupsInFlight = true;
  try {
    const data = await requestJson("/api/groups", { timeout: 180000 });
    if (!data || !Array.isArray(data.groups)) throw new Error("Bad groups response");
    const layouts = Array.isArray(data.layouts)
      ? data.layouts.filter(function (layout) { return typeof layout === "string" && layout; })
      : [];
    state.layouts = layouts.length ? layouts : DEFAULT_LAYOUTS.slice();
    state.layouts.sort(function (a, b) {
      const ia = DEFAULT_LAYOUTS.indexOf(a), ib = DEFAULT_LAYOUTS.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    if (!state.defaultsApplied && data.defaults) {
      // render panel starts from Settings > Shorts
      state.defaultsApplied = true;
      if (typeof data.defaults.layout === "string") state.layout = data.defaults.layout;
      if (Number.isFinite(Number(data.defaults.music_vol))) state.musicVol = clamp01(data.defaults.music_vol);
      if (typeof data.defaults.audio === "string") state.audio = data.defaults.audio;
      if (state.detail.groupId) state.detail.groupId = null; // rebuild with the defaults
    }
    if (!state.layouts.includes(state.layout)) state.layout = state.layouts[0];
    state.groups = data.groups.filter(function (group) {
      return group && typeof group === "object" && group.id;
    });
    state.groupsLoaded = true;
    polls.groupsFail = false;
    let pickedPending = false;
    if (state.pendingGroupId) {
      const wanted = state.pendingGroupId;
      state.pendingGroupId = null;
      if (
        state.groups.some(function (group) {
          return group.id === wanted;
        })
      ) {
        state.selectedId = wanted;
        state.activeClipIdx = 0;
        state.activeMode = "nvidia";
        pickedPending = true;
      } else {
        toast("That clip group isn't in the clips list.");
      }
    }
    ensureSelection();
    renderSidebar();
    renderDetail();
    if (pickedPending) scrollSelectedCard();
  } catch (_) {
    polls.groupsFail = true;
    renderSidebar();
    if (!currentGroup()) renderDetail();
  } finally {
    polls.groupsInFlight = false;
    updateConn();
    if (polls.groupsAgain) {
      polls.groupsAgain = false;
      scheduleGroupsPoll(150);
    } else {
      scheduleGroupsPoll(15000);
    }
  }
}

function scheduleGroupsPoll(delay) {
  if (polls.groupsTimer) window.clearTimeout(polls.groupsTimer);
  polls.groupsTimer = window.setTimeout(function () {
    polls.groupsTimer = null;
    pollGroups();
  }, pollDelay(delay));
}

function refreshGroupsSoon(delay) {
  scheduleGroupsPoll(delay == null ? 150 : delay);
}

function ensureSelection() {
  if (!state.groups.length) {
    state.selectedId = null;
    return;
  }
  const exists = state.groups.some(function (group) {
    return group && group.id === state.selectedId;
  });
  if (!exists) {
    state.selectedId = state.groups[0].id;
    state.activeClipIdx = 0;
    state.activeMode = "nvidia";
  }
}

/* ---------- view switching ---------- */

function syncNav() {
  Array.prototype.forEach.call(document.querySelectorAll(".nav-tab[data-view]"), function (tab) {
    if (tab.dataset.view === state.view) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  });
}

function pauseAllPlayback() {
  const rec = document.getElementById("recVideo");
  if (rec) rec.pause();
  const source = document.getElementById("sourceVideo");
  if (source) {
    try {
      source.pause();
    } catch (_) {
      /* ignore */
    }
  }
  const short = document.getElementById("shortVideo");
  if (short) {
    try {
      short.pause();
    } catch (_) {
      /* ignore */
    }
  }
  Array.prototype.forEach.call(document.querySelectorAll("#sourcePanel audio"), function (audio) {
    try {
      audio.pause();
    } catch (_) {
      /* ignore */
    }
  });
}

function switchView(view) {
  if (VIEWS.indexOf(view) === -1) return;
  if (state.view === view) return;
  if (state.view === "settings" && configUnsaved() && !window.confirm("Leave Settings without saving?")) return;
  state.view = view;
  const clips = view === "clips";

  pauseAllPlayback();
  stopMusic();
  if (view !== "matches") {
    flushMarks();
    stopRecLoop();
  }
  if (els.sidebar) els.sidebar.hidden = !clips;
  if (els.detail) els.detail.hidden = !clips;
  if (els.matchesView) els.matchesView.hidden = view !== "matches";
  if (view === "matches") loadRecordings();
  if (els.statsView) els.statsView.hidden = view !== "stats";
  if (els.musicView) els.musicView.hidden = view !== "music";
  if (els.mapView) els.mapView.hidden = view !== "map";
  if (els.loadoutsView) els.loadoutsView.hidden = view !== "loadouts";
  if (els.settingsView) els.settingsView.hidden = view !== "settings";
  syncNav();
  updateConn();

  if (view === "stats") {
    renderStats();
    fetchMatches();
  } else {
    stopStatsPoll();
  }
  if (view === "music") loadMusic();
  if (view === "map") {
    loadMap(mapState.pendingOpen);
    mapState.pendingOpen = null;
  }
  if (view === "loadouts") loadLoadouts();
  if (view === "settings") loadSettings();
}

/* ---------- favorites / delete ---------- */

async function toggleFavorite() {
  const group = currentGroup();
  if (!group) return;
  const on = !group.favorite;
  group.favorite = on; // optimistic
  renderSidebar();
  updateDetailHeader(group);
  try {
    await requestJson("/api/favorite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: group.id, on: on })
    });
    toast(on ? "Added to favorites." : "Removed from favorites.");
  } catch (_) {
    group.favorite = !on;
    renderSidebar();
    updateDetailHeader(group);
    toast("Could not change the favorite.");
  }
}

function setMenu(open) {
  state.menuOpen = open;
  const group = currentGroup();
  if (group) updateDetailHeader(group);
  if (open) {
    const first = document.querySelector(".menu button:not(:disabled)");
    if (first) first.focus();
  }
}

function askConfirm(title, text, yesLabel, fn) {
  state.confirmFn = fn;
  state.lastFocus = document.activeElement;
  document.getElementById("confirmTitle").textContent = title;
  document.getElementById("confirmText").textContent = text;
  document.getElementById("confirmYes").textContent = yesLabel;
  els.confirm.hidden = false;
  document.querySelector('#confirmOverlay [data-action="confirm-no"]').focus();
}

function closeOverlays() {
  const wasOpen = !els.confirm.hidden || !els.help.hidden;
  els.confirm.hidden = true;
  els.help.hidden = true;
  state.confirmFn = null;
  if (wasOpen && state.lastFocus && state.lastFocus.focus) state.lastFocus.focus();
  return wasOpen;
}

function confirmDelete(what) {
  const group = currentGroup();
  if (!group) return;
  setMenu(false);
  const when = formatTime(group.time) + " on " + formatDateLong(group.time);
  if (what === "short") {
    askConfirm("Delete the Short?", "The Short of the " + when + " fight goes to the Recycle Bin. The clips stay, so you can render it again.",
      "Delete Short", function () { doDelete(group, "short"); });
  } else {
    const n = (group.clips || []).length;
    askConfirm("Delete the whole fight?", "The " + n + " " + plural(n, "clip") + " from " + when +
      ", their OBS replays, the Short and its work files go to the Recycle Bin (" + formatBytes(group.size) +
      "). You can restore them from there.", "Delete fight", function () { doDelete(group, "fight"); });
  }
}

async function doDelete(group, what) {
  try {
    await requestJson("/api/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: group.id, what: what })
    });
    toast(what === "short" ? "Short deleted. It's in the Recycle Bin." : "Fight deleted. It's in the Recycle Bin.");
    if (what === "fight") {
      const vis = visibleGroups();
      const i = vis.findIndex(function (g) { return g.id === group.id; });
      const next = vis[i + 1] || vis[i - 1];
      state.groups = state.groups.filter(function (g) { return g.id !== group.id; });
      if (next) selectGroup(next.id);
      else ensureSelection();
      renderSidebar();
      renderDetail();
    }
    refreshGroupsSoon(100);
  } catch (e) {
    toast("Could not delete: " + (e && e.message ? e.message : "no answer"));
  }
}

function openHelp() {
  state.lastFocus = document.activeElement;
  els.help.hidden = false;
  els.help.querySelector("[data-action=close-overlay]").focus();
}

/* ---------- explorer / watcher ---------- */

async function openInExplorer(kind, name) {
  try {
    const payload = { kind: kind };
    if (name) payload.name = name;
    await requestJson("/api/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
  } catch (_) {
    toast("Could not open Explorer.");
  }
}

function openFolder(kind) {
  if (["raw", "shorts", "base", "music", "maps"].indexOf(kind) === -1) return;
  openInExplorer(kind);
}

function openCurrentShort() {
  const group = currentGroup();
  if (!group || !group.short) return;
  openInExplorer("shorts", group.id + ".mp4");
}

function openCurrentRaw() {
  const clip = currentClip();
  if (!clip || !clip.name) return;
  openInExplorer("raw", clip.name);
}

async function toggleWatcher() {
  if (state.watcherBusy) return;
  const running = !!(state.status && state.status.watcher && state.status.watcher.running);
  const action = running ? "stop" : "start";
  state.watcherBusy = true;
  state.watcherAction = action;
  syncWatcherButton();

  try {
    await requestJson("/api/watcher", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: action })
    });
    if (state.status && state.status.watcher) {
      state.status.watcher.running = action === "start";
      setPill(
        els.pills.watcher,
        action === "start" ? "on" : "idle",
        action === "start" ? "running" : "stopped"
      );
    }
    requestStatusSoon(250);
  } catch (_) {
    toast("Could not " + action + " the watcher.");
  } finally {
    state.watcherBusy = false;
    state.watcherAction = null;
    syncWatcherButton();
    if (!currentGroup()) renderDetail();
  }
}

/* ---------- log drawer / toast ---------- */

function isDrawerOpen() {
  return els.logDrawer.classList.contains("open");
}

function setDrawer(open) {
  els.logDrawer.classList.toggle("open", open);
  els.logDrawer.setAttribute("aria-hidden", open ? "false" : "true");
  els.logToggle.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    window.requestAnimationFrame(function () {
      els.watcherLog.scrollTop = els.watcherLog.scrollHeight;
      els.watcherLog.focus({ preventScroll: true });
    });
  } else if (els.logDrawer.contains(document.activeElement)) {
    els.logToggle.focus({ preventScroll: true });
  }
}

function toast(message) {
  if (!els.toast) return;
  els.toast.textContent = message;
  els.toast.hidden = false;
  if (state.toastTimer) window.clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(function () {
    els.toast.hidden = true;
  }, 3400);
}
