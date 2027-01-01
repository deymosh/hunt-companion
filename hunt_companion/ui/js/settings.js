/* Settings tab: the config.json editor and Storage. */
"use strict";

/* ---------- settings ---------- */

// The draft holds edits that aren't on disk: changed, or a save that failed
function configUnsaved() {
  return state.configSaved === "dirty" || state.configSaved === "error";
}

async function loadSettings() {
  if (!state.config) els.settingsView.innerHTML = pageSkeleton("Settings");
  try {
    const data = await requestJson("/api/config");
    state.config = data.config;
    state.configChoices = data.choices || {};
    if (!configUnsaved()) state.configDraft = JSON.parse(JSON.stringify(data.config));
  } catch (_) {
    if (!state.config) {
      els.settingsView.innerHTML =
        '<div class="stats-state"><h1>Settings unavailable</h1><p>The local service did not answer.</p>' +
        '<button type="button" class="btn btn-primary btn-sm" data-action="nav-settings-retry">Try again</button></div>';
      return;
    }
  }
  renderSettings();
  loadDisk();
}

async function loadDisk() {
  try {
    state.disk = await requestJson("/api/disk");
  } catch (_) {
    /* keep the old numbers */
  }
  const box = document.getElementById("storageBox");
  if (box) box.innerHTML = storageHtml();
}

function switchHtml(path, on) {
  return '<label class="switch"><input type="checkbox" data-setting="' + path + '"' + (on ? " checked" : "") +
    '><span></span></label>';
}

function settingRow(name, help, control, wide) {
  return (
    '<div class="setting' + (wide ? " wide" : "") + '"><div class="setting-text"><span class="setting-name">' + name + "</span>" +
    (help ? '<span class="setting-help">' + help + "</span>" : "") + "</div>" +
    '<div class="setting-control">' + control + "</div></div>"
  );
}

function numInput(path, value, step, unit) {
  return '<input class="num-input" type="number" step="' + step + '" data-setting="' + path + '" value="' +
    escapeHtml(value) + '"><span class="unit">' + unit + "</span>";
}

function renderSettings() {
  const c = state.configDraft;
  if (!c) return;
  const scroll = els.settingsView.scrollTop;
  const layoutTiles = state.layouts.map(function (l) {
    const label = LAYOUT_LABELS[l] || l;
    return (
      '<button type="button" class="layout-tile" role="radio" aria-checked="' + (c.shorts.layout === l ? "true" : "false") +
      '" data-action="setting-layout" data-layout="' + escapeHtml(l) + '" title="' + escapeHtml(label) + '">' +
      '<span class="layout-frame" aria-hidden="true"><span class="layout-block"></span></span>' +
      '<span class="layout-name">' + escapeHtml(label) + "</span></button>"
    );
  }).join("");
  const when = [
    ["manual", "Manual", "Fights wait in Clips until you press Render. Nothing renders on its own."],
    ["after_hunt", "After Hunt closes", "Nothing renders while the game runs. Lightest on your PC."],
    ["between_matches", "Between matches", "Right after a match ends, in the menu. Quick on the GPU encoder."],
    ["while_playing", "As soon as a fight ends", "Renders mid-match too. Can cost frames."]
  ].map(function (o) {
    return (
      '<label class="choice"><input type="radio" name="render_when" data-setting="watcher.render_when" value="' + o[0] + '"' +
      (c.watcher.render_when === o[0] ? " checked" : "") + "><b>" + o[1] + "</b><span>" + o[2] + "</span></label>"
    );
  }).join("");
  const audioSel =
    '<div class="select-wrap" style="width:240px"><select data-setting="shorts.audio">' +
    [["auto", "OBS game track, else original mix"], ["music", "Music only"], ["keep", "Original mix, with voices"]]
      .map(function (o) {
        return '<option value="' + o[0] + '"' + (c.shorts.audio === o[0] ? " selected" : "") + ">" + o[1] + "</option>";
      }).join("") +
    "</select></div>";
  const overlaySel =
    '<div class="select-wrap" style="width:240px"><select data-setting="shorts.overlay">' +
    [["kills", "Kill banner (KILL / DOUBLE KILL)"], ["off", "No banner"]]
      .map(function (o) {
        return '<option value="' + o[0] + '"' + (c.shorts.overlay === o[0] ? " selected" : "") + ">" + o[1] + "</option>";
      }).join("") +
    "</select></div>";
  const cap = c.capture || { record_matches: "auto", quality: "balanced", keep_after_cut: "fights", keep_days: 7, max_gb: 100 };
  const sel = function (path, value, opts, width) {
    return '<div class="select-wrap" style="width:' + (width || 240) + 'px"><select data-setting="' + path + '">' +
      opts.map(function (o) {
        return '<option value="' + o[0] + '"' + (value === o[0] ? " selected" : "") + ">" + o[1] + "</option>";
      }).join("") + "</select></div>";
  };
  const captureRows =
    settingRow("Record whole matches", "For marking kills by hand in Matches. Auto records when NVIDIA Highlights can't make clips (AMD or Intel graphics, or Highlights off).",
      sel("capture.record_matches", cap.record_matches, [["auto", "Auto"], ["on", "Always"], ["off", "Never"]], 150)) +
    settingRow("Video quality", "Takes effect the next time OBS starts. Balanced matches NVIDIA's own clips.",
      sel("capture.quality", cap.quality, [["high", "High · about 11.7 GB/hour"], ["balanced", "Balanced · about 5.9 GB/hour"], ["small", "Small · about 3.6 GB/hour"]], 240)) +
    settingRow("After the Shorts are cut", "Keeping only the fights frees most of the space; your marks stay.",
      sel("capture.keep_after_cut", cap.keep_after_cut, [["fights", "Keep 30 s around each fight"], ["all", "Keep the whole match"]], 240)) +
    settingRow("Delete unmarked recordings after", "Matches you never marked.", numInput("capture.keep_days", cap.keep_days, "1", "days")) +
    settingRow("Space for recordings", "The oldest go first beyond this (never one with fights still to cut).", numInput("capture.max_gb", cap.max_gb, "10", "GB"));
  const sum = c.summary || { mode: "auto", hotkey: "F8" };
  const ov = c.overlay || { notes: false, counter: false };
  const keyLabel = state.hotkeyCapture ? "Press a key…" : sum.hotkey || "Off";
  const inGameRows =
    settingRow("Read the match summary", "XP, Hunt Dollars, kills, bounty and monsters, read from the summary page into the match. One screenshot per summary, read in memory; player names are never kept.",
      sel("summary.mode", sum.mode, [["auto", "When it opens"], ["hotkey", "Only with the key"]], 170)) +
    settingRow("Summary key", "Reads the summary page again (or the first time, with Only with the key). Only taken from Hunt between matches. Click, then press the key; Backspace turns it off.",
      '<button type="button" class="key-capture' + (state.hotkeyCapture ? " listening" : "") + (sum.hotkey ? "" : " off") +
      '" data-action="capture-hotkey" aria-label="Summary key: ' + escapeHtml(keyLabel) + '">' + escapeHtml(keyLabel) + "</button>") +
    settingRow("Kill counter", "This match's kills as tally marks and your deaths, with the session below, in the top-right corner of Hunt under NVIDIA's performance numbers. From match start until the summary closes. Counted from your NVIDIA clips, then corrected from the summary.",
      switchHtml("overlay.counter", ov.counter)) +
    settingRow("Status notes", "A short note when a match starts, a clip is saved or the summary is read. Each fades out after a few seconds.",
      switchHtml("overlay.notes", ov.notes)) +
    overlayFoot();
  const saveText = { saved: "All changes saved", dirty: "Unsaved changes", saving: "Saving…", error: "Could not save" }[state.configSaved] || "";

  els.settingsView.innerHTML =
    '<div class="page-head"><div><h1>Settings</h1><p>Saved in ' +
    escapeHtml(state.status && state.status.paths && state.status.paths.config ? state.status.paths.config : "config.json") +
    ". The watcher picks up changes within a few seconds; new renders use them right away.</p></div>" +
    '<div class="page-actions"><span class="save-state ' + state.configSaved + '" id="saveState">' + saveText + "</span>" +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="settings-reset"' + (configUnsaved() ? "" : " disabled") + ">Discard</button>" +
    '<button type="button" class="btn btn-primary btn-sm" data-action="settings-save"' + (configUnsaved() ? "" : " disabled") + ">Save changes</button></div></div>" +
    '<div class="settings-grid">' +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Shorts</h2><p>Defaults for new renders</p></div>' +
    settingRow("Layout", "Follow and Square crop the centre, so hunters look 1.8× bigger than in Fit. Follow pans that crop towards fighters when they run wide.", '<div class="layout-picker" role="radiogroup" aria-label="Default layout">' + layoutTiles + "</div>", true) +
    settingRow("Music volume", "Ducked under gunshots and footsteps.",
      '<div class="range-wrap"><input type="range" min="0" max="1" step="0.01" data-setting="shorts.music_vol" value="' + c.shorts.music_vol +
      '" aria-label="Music volume"><span class="field-value" id="setMusicVol">' + Math.round(c.shorts.music_vol * 100) + "%</span></div>") +
    settingRow("Before the first kill", "How much of the approach the Short keeps.", numInput("shorts.pre_roll", c.shorts.pre_roll, "0.5", "s")) +
    settingRow("After the last event", "Keeps the reaction after the kill.", numInput("shorts.post_roll", c.shorts.post_roll, "0.5", "s")) +
    settingRow("Audio", "The OBS game track has no voices. A fight without one keeps NVIDIA's mix, voices included, unless you pick Music only.", audioSel) +
    settingRow("Kill banner", "A brass KILL or DOUBLE KILL fades in near the kill.", overlaySel) +
    "</section>" +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Watcher</h2><p>Capture, and when Shorts render</p></div>' +
    settingRow("When to render", "", '<div class="choice-list">' + when + "</div>", true) +
    settingRow("Wait after the last clip", "A fight counts as over after this long without a new highlight.", numInput("watcher.settle", c.watcher.settle, "5", "s")) +
    settingRow("Record separate tracks with OBS", "Game, Discord and mic on their own tracks, so Shorts keep the game sound without voices.", switchHtml("watcher.use_obs", c.watcher.use_obs)) +
    settingRow("Keep the replay buffer on after Hunt closes", "", switchHtml("watcher.keep_buffer", c.watcher.keep_buffer)) +
    settingRow("Keep OBS video", "Off: each OBS replay keeps only its audio tracks (about 3 MB instead of 150 MB). Shorts only use the audio.", switchHtml("watcher.keep_obs_video", c.watcher.keep_obs_video)) +
    settingRow("Remove NVIDIA's copy", "Once a clip is safely copied to Hunt Clips\\raw, NVIDIA's own file is deleted so it isn't stored twice. NVIDIA's gallery then no longer lists it.", switchHtml("watcher.remove_nvidia_original", c.watcher.remove_nvidia_original)) +
    "</section>" +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Capture</h2><p>Whole-match recordings</p></div>' +
    captureRows + "</section>" +
    '<div class="settings-col">' +
    '<section class="panel settings-panel"><div class="panel-head"><h2>In game</h2><p>Summary screen and overlay</p></div>' +
    inGameRows + "</section>" +
    '<section class="panel settings-panel"><div class="panel-head"><h2>App</h2><p>Window, notifications and updates</p></div>' +
    settingRow("Closing the window keeps Hunt Companion in the tray", "Quit from the tray icon.", switchHtml("app.close_to_tray", c.app.close_to_tray)) +
    settingRow("Notify me when a Short is ready", "Click the notification to open the fight.", switchHtml("app.notify_shorts", c.app.notify_shorts)) +
    settingRow("Start with Windows", "A tray icon and the watcher, without opening the window.", switchHtml("app.start_at_logon", c.app.start_at_logon)) +
    settingRow("Check for updates", "Once a day, asks GitHub for the latest release. Nothing about you is sent.", switchHtml("app.check_updates", c.app.check_updates)) +
    '<div id="updateBox">' + updateHtml() + "</div>" +
    "</section>" +
    "</div>" +
    '<section class="panel settings-panel storage-wide"><div class="panel-head"><h2>Storage</h2><p>Videos in Hunt Clips, work files in the app folder</p></div>' +
    '<div id="storageBox">' + storageHtml() + "</div></section>" +
    "</div>";
  els.settingsView.scrollTop = scroll;
}

// Hunt's window mode comes from its game.cfg (status.hunt_window). Fullscreen is exclusive: no other
// window can show over the game, so the overlay would show nothing.
function overlayFoot() {
  const hw = state.status && state.status.hunt_window;
  if (hw && hw.exclusive) {
    return '<p class="setting-foot warn" role="note">Hunt is set to <b>Fullscreen</b>, which covers every other window, so neither can show in game. ' +
      "In Hunt's video settings, pick <b>Fullscreen borderless</b>.</p>";
  }
  const mode = hw && hw.name ? " Hunt is set to " + escapeHtml(hw.name) + "." : "";
  return '<p class="setting-foot">Both are windows of their own over Hunt: they never take a click and are left out of recordings. ' +
    "They show in every window mode but Fullscreen." + mode + "</p>";
}

const STORAGE_PARTS = [
  ["clips", "NVIDIA clips", "raw\\ (your backups of the highlights)", "#8b1e1e", null],
  ["obs", "OBS replays", "raw\\obs\\ (multi-track recordings)", "#a85a3a", null],
  ["recordings", "Match recordings", "raw\\matches\\ (whole matches for marking kills)", "#6e3b2c", null],
  ["shorts", "Shorts", "shorts\\", "#b08d57", null],
  ["music", "Music", "music\\", "#7e9466", null],
  ["work", "Render work files", "merged videos and audio per fight; rebuilt on the next render", "#73808c", "work"],
  ["app_cache", "Thumbnails and previews", "work\\_app\\; rebuilt when needed", "#4a4237", "app_cache"]
];

function storageHtml() {
  const d = state.disk;
  if (!d) return '<div class="storage-rows"><div class="skel" style="height:120px;margin:8px 0"></div></div>';
  const total = Math.max(1, d.total);
  const bar = STORAGE_PARTS.map(function (p) {
    const v = d.parts[p[0]] || 0;
    return v ? '<span style="width:' + ((v / total) * 100).toFixed(2) + "%;background:" + p[3] + '" title="' +
      escapeHtml(p[1] + ": " + formatBytes(v)) + '"></span>' : "";
  }).join("");
  const rows = STORAGE_PARTS.map(function (p) {
    const v = d.parts[p[0]] || 0;
    return (
      '<div class="storage-row"><span class="swatch" style="background:' + p[3] + '"></span>' +
      '<span class="storage-name">' + escapeHtml(p[1]) + "<small>" + escapeHtml(p[2]) + "</small></span>" +
      '<span class="storage-size">' + escapeHtml(formatBytes(v)) + "</span>" +
      (p[4]
        ? '<button type="button" class="btn btn-ghost btn-sm" data-action="clean" data-what="' + p[4] + '"' + (v ? "" : " disabled") + ">Clear</button>"
        : "<span></span>") +
      "</div>"
    );
  }).join("");
  return (
    '<div class="storage-bar" aria-hidden="true">' + bar + "</div>" +
    '<div class="storage-rows">' + rows + "</div>" +
    '<div class="storage-foot">' + escapeHtml(formatBytes(d.total)) + " used by Hunt Companion, " +
    escapeHtml(formatBytes(d.free)) + " free on the drive</div>"
  );
}

function setDraft(path, value) {
  const parts = path.split(".");
  state.configDraft[parts[0]][parts[1]] = value;
  state.configSaved = JSON.stringify(state.configDraft) === JSON.stringify(state.config) ? "saved" : "dirty";
  syncSaveState();
}

function syncSaveState() {
  const el = document.getElementById("saveState");
  if (!el) return;
  const text = { saved: "All changes saved", dirty: "Unsaved changes", saving: "Saving…", error: "Could not save" }[state.configSaved];
  el.textContent = text;
  el.className = "save-state " + state.configSaved;
  const dirty = configUnsaved();
  Array.prototype.forEach.call(els.settingsView.querySelectorAll('[data-action="settings-save"],[data-action="settings-reset"]'), function (b) {
    b.disabled = !dirty;
  });
}

async function saveSettings() {
  state.configSaved = "saving";
  syncSaveState();
  try {
    const res = await requestJson("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ config: state.configDraft })
    });
    state.config = res.config;
    state.configDraft = JSON.parse(JSON.stringify(res.config));
    state.configSaved = "saved";
    // new defaults for the render panel
    state.layout = res.config.shorts.layout;
    state.musicVol = res.config.shorts.music_vol;
    state.audio = res.config.shorts.audio;
    state.detail.groupId = null;
    renderSettings();
    toast(res.warning ? res.warning : "Settings saved.");
  } catch (e) {
    state.configSaved = "error";
    syncSaveState();
    toast("Could not save the settings: " + (e && e.message ? e.message : "no answer"));
  }
}

async function cleanCache(what) {
  const names = { work: "render work files", app_cache: "thumbnails and previews" };
  try {
    const res = await requestJson("/api/clean", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ what: what })
    });
    state.disk = res.disk;
    const box = document.getElementById("storageBox");
    if (box) box.innerHTML = storageHtml();
    toast("Cleared " + names[what] + ": " + formatBytes(res.freed) + " freed.");
  } catch (e) {
    toast("Could not clear " + names[what] + ": " + (e && e.message ? e.message : "no answer"));
  }
}

/* ---------- updates ---------- */

// GET /api/update answers from the server's cache at once and refreshes a stale cache in the
// background, so the first answer after a day may be old: ask again a little later, then hourly.
function startUpdateChecks() {
  loadUpdate(false);
  window.setTimeout(function () { loadUpdate(false); }, 20000);
  window.setInterval(function () { loadUpdate(false); }, 3600000);
}

async function loadUpdate(force) {
  if (force) {
    state.updateBusy = true;
    renderUpdateBox();
  }
  try {
    state.update = force
      ? await requestJson("/api/update/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      : await requestJson("/api/update");
  } catch (e) {
    if (force) state.update = Object.assign({}, state.update || {}, { error: e && e.message ? e.message : "no answer" });
  }
  state.updateBusy = false;
  applyUpdate();
}

function applyUpdate() {
  const u = state.update;
  const btn = document.getElementById("updateBtn");
  if (btn) {
    const newer = !!(u && u.newer && u.latest);
    btn.hidden = !newer;
    if (newer) {
      const text = "Hunt Companion " + u.latest + " is out: open Settings to update";
      btn.title = text;
      const label = document.getElementById("updateBtnLabel");
      if (label) label.textContent = text;
    }
  }
  renderUpdateBox();
}

function renderUpdateBox() {
  const box = document.getElementById("updateBox");
  if (box) box.innerHTML = updateHtml();
}

function agoText(epochSeconds) {
  if (!epochSeconds) return "";
  const mins = Math.max(0, Math.round((Date.now() / 1000 - epochSeconds) / 60));
  if (mins < 1) return "just now";
  if (mins < 60) return mins + " min ago";
  const hours = Math.round(mins / 60);
  return hours < 48 ? hours + " h ago" : Math.round(hours / 24) + " days ago";
}

function updateHtml() {
  const u = state.update;
  const current = (u && u.current) || (state.status && state.status.version) || "";
  let help;
  if (state.updateBusy) help = "Asking GitHub…";
  else if (!u) help = "Not checked yet.";
  else if (u.newer) {
    help = "Hunt Companion " + u.latest + " is out. Update closes the app, installs the release and starts it again.";
    if (u.git) help += " A git checkout moves to the release tag, unless it is on a branch or has changes.";
  } else if (u.error && !u.checked) help = "GitHub didn't answer (" + u.error + ").";
  else if (u.disabled) help = "Update checks are off. Check now still asks once.";
  else if (!u.latest) help = "No release is published yet. Checked " + agoText(u.checked) + ".";
  else help = "You have the latest release. Checked " + agoText(u.checked) + ".";
  if (u && u.error && u.checked) help += " The last check failed: " + u.error + ".";
  const buttons =
    (u && u.newer && u.url ? '<button type="button" class="btn btn-ghost btn-sm" data-action="update-notes">What\'s new</button>' : "") +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="update-check"' + (state.updateBusy ? " disabled" : "") + ">Check now</button>" +
    (u && u.newer ? '<button type="button" class="btn btn-primary btn-sm" data-action="update-install">Update to ' + escapeHtml(u.latest) + "</button>" : "");
  return settingRow("Version " + escapeHtml(current), escapeHtml(help), buttons, true);
}

function confirmUpdate() {
  const u = state.update;
  if (!u || !u.newer) return;
  askConfirm("Update to " + u.latest + "?", "Hunt Companion and the watcher close, a PowerShell window installs " + u.latest +
    " and runs setup, then the app starts again. Your clips, Shorts and settings stay where they are.", "Update", installUpdate);
}

async function installUpdate() {
  try {
    const res = await requestJson("/api/update/install", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    if (res && res.error) throw new Error(res.error);
    toast("Updating to " + res.tag + ". Follow the PowerShell window; the app closes in a moment.");
  } catch (e) {
    toast("Could not start the update: " + (e && e.message ? e.message : "no answer"));
  }
}
