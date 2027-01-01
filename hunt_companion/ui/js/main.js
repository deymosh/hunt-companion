/* Boot: wire everything up and start polling. Loaded last. */
"use strict";

/* ---------- init ---------- */

function init() {
  els = {
    detail: document.getElementById("detail"),
    statsView: document.getElementById("statsView"),
    sidebar: document.getElementById("sidebar"),
    groupList: document.getElementById("groupList"),
    groupCount: document.getElementById("groupCount"),
    conn: document.getElementById("connState"),
    logDrawer: document.getElementById("logDrawer"),
    logToggle: document.getElementById("logToggle"),
    watcherLog: document.getElementById("watcherLog"),
    logMeta: document.getElementById("logMeta"),
    watcherBtn: document.getElementById("watcherBtn"),
    toast: document.getElementById("toast"),
    musicView: document.getElementById("musicView"),
    mapView: document.getElementById("mapView"),
    loadoutsView: document.getElementById("loadoutsView"),
    matchesView: document.getElementById("matchesView"),
    settingsView: document.getElementById("settingsView"),
    search: document.getElementById("search"),
    help: document.getElementById("helpOverlay"),
    confirm: document.getElementById("confirmOverlay"),
    pills: {
      hunt: { root: document.getElementById("pillHunt"), value: document.getElementById("huntValue") },
      watcher: { root: document.getElementById("pillWatcher"), value: document.getElementById("watcherValue") },
      obs: { root: document.getElementById("pillObs"), value: document.getElementById("obsValue") },
      nvidia: { root: document.getElementById("pillNvidia"), value: document.getElementById("nvidiaValue") }
    }
  };

  document.addEventListener("click", handleClick);
  document.addEventListener("input", handleInput);
  document.addEventListener("change", handleChange);
  document.addEventListener("keydown", handleKeydown);
  document.addEventListener("pointerdown", onStripDown);
  document.addEventListener("pointermove", onStripMove);
  document.addEventListener("pointerup", onStripUp);
  document.addEventListener("pointercancel", onStripUp);
  els.statsView.addEventListener("pointerover", onWatchOver);
  els.statsView.addEventListener("pointerout", onWatchOver);

  document.addEventListener("visibilitychange", onVisibility);

  window.addEventListener("beforeunload", function (e) {
    if (configUnsaved()) e.preventDefault();
  });

  // the tray notification ("Short ready") calls this to open that fight
  window.HC = { openGroup: openGroupFromStats, openRecording: openRecording };
  const hash = /^#group=(.+)$/.exec(window.location.hash || "");
  if (hash) state.pendingGroupId = decodeURIComponent(hash[1]);

  syncNav();
  renderSidebar();
  renderDetail();
  updateConn();

  pollStatus();
  pollGroups();
  startUpdateChecks();
  ensureItems().then(function () {
    const g = currentGroup();
    if (g && state.view === "clips") updateDetailHeader(g);
  });
}

init();
