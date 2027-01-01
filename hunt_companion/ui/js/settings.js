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

// Save clips with OBS is on, but OBS itself is off
function momentsBlocked(c) {
  return !!(c.capture && c.capture.moments && !c.watcher.use_obs);
}

// A key to press: click it, then press the key (events.js handles the press while it listens)
function keyCapture(path, name, value) {
  const listening = state.hotkeyCapture === path;
  const label = listening ? "Press a key…" : value || "Off";
  return '<button type="button" class="key-capture' + (listening ? " listening" : "") + (value ? "" : " off") +
    '" data-action="capture-hotkey" data-path="' + path + '" aria-label="' + name + ": " + escapeHtml(label) + '">' + escapeHtml(label) + "</button>";
}

function renderSettings() {
  const c = state.configDraft;
  if (!c) return;
  const scroll = els.settingsView.scrollTop;
  const cap = c.capture || { record_matches: "auto", quality: "balanced", keep_after_cut: "fights", keep_days: 7, max_gb: 100 };
  const sel = function (path, value, opts, width) {
    return '<div class="select-wrap" style="width:' + (width || 240) + 'px"><select data-setting="' + path + '">' +
      opts.map(function (o) {
        return '<option value="' + o[0] + '"' + (value === o[0] ? " selected" : "") + ">" + o[1] + "</option>";
      }).join("") + "</select></div>";
  };
  const captureRows =
    settingRow("Save clips with OBS", "For when NVIDIA Highlights isn't making them: no NVIDIA card, or Highlights off. Each death is saved by itself, and a key saves your kills. Off until you turn it on, because what OBS costs your frames isn't measured yet.",
      switchHtml("capture.moments", cap.moments)) +
    '<p class="setting-foot warn" role="note" id="momentsNote"' + (momentsBlocked(c) ? "" : " hidden") +
    ">Nothing is saved while <b>Record separate tracks with OBS</b> is off, in Watcher.</p>" +
    settingRow("Keep the last 45 seconds", "Press it after a kill. Only taken from Hunt during a match, and only with Save clips with OBS on, so it can be the same key as the summary's. Backspace turns it off.",
      keyCapture("capture.keep_key", "Keep the last 45 seconds", cap.keep_key)) +
    settingRow("Record whole matches", "For marking kills by hand in Matches. Auto records when nothing else makes clips: no NVIDIA Highlights, and Save clips with OBS off.",
      sel("capture.record_matches", cap.record_matches, [["auto", "Auto"], ["on", "Always"], ["off", "Never"]], 150)) +
    settingRow("Video quality", "Takes effect the next time OBS starts. Balanced matches NVIDIA's own clips.",
      sel("capture.quality", cap.quality, [["high", "High · about 11.7 GB/hour"], ["balanced", "Balanced · about 5.9 GB/hour"], ["small", "Small · about 3.6 GB/hour"]], 240)) +
    settingRow("Once you have marked a match", "Two days after your last mark. Keeping only the fights frees most of the space; your marks stay.",
      sel("capture.keep_after_cut", cap.keep_after_cut, [["fights", "Keep 30 s around each fight"], ["all", "Keep the whole match"]], 240)) +
    settingRow("Delete unmarked recordings after", "Matches you never marked.", numInput("capture.keep_days", cap.keep_days, "1", "days")) +
    settingRow("Space for recordings", "The oldest go first beyond this (never one you marked).", numInput("capture.max_gb", cap.max_gb, "10", "GB"));
  const sum = c.summary || { mode: "auto", hotkey: "F8" };
  const ov = c.overlay || { notes: false, counter: false };
  const inGameRows =
    settingRow("Read the match summary", "XP, Hunt Dollars, kills, bounty and monsters, read from the summary page into the match. One screenshot per summary, read in memory; player names are never kept.",
      sel("summary.mode", sum.mode, [["auto", "When it opens"], ["hotkey", "Only with the key"]], 170)) +
    settingRow("Summary key", "Reads the summary page again (or the first time, with Only with the key). Only taken from Hunt between matches. Click, then press the key; Backspace turns it off.",
      keyCapture("summary.hotkey", "Summary key", sum.hotkey)) +
    settingRow("Kill counter", "This match's kills as tally marks and your deaths, with the session below, in the top-right corner of Hunt under NVIDIA's performance numbers. From match start until the summary closes. Counted from your clips, then corrected from the summary.",
      switchHtml("overlay.counter", ov.counter)) +
    settingRow("Status notes", "A short note when a match starts, a clip is saved or the summary is read. Each fades out after a few seconds.",
      switchHtml("overlay.notes", ov.notes)) +
    overlayFoot();
  const saveText = { saved: "All changes saved", dirty: "Unsaved changes", saving: "Saving…", error: "Could not save" }[state.configSaved] || "";

  els.settingsView.innerHTML =
    '<div class="page-head"><div><h1>Settings</h1><p>Saved in ' +
    escapeHtml(state.status && state.status.paths && state.status.paths.config ? state.status.paths.config : "config.json") +
    ". The watcher picks up changes within a few seconds.</p></div>" +
    '<div class="page-actions"><span class="save-state ' + state.configSaved + '" id="saveState">' + saveText + "</span>" +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="settings-reset"' + (configUnsaved() ? "" : " disabled") + ">Discard</button>" +
    '<button type="button" class="btn btn-primary btn-sm" data-action="settings-save"' + (configUnsaved() ? "" : " disabled") + ">Save changes</button></div></div>" +
    '<div class="settings-grid">' +
    '<div class="settings-col">' +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Watcher</h2><p>Clips, and their separate sound</p></div>' +
    settingRow("Record separate tracks with OBS", "Game, Discord and mic on their own tracks, so you can mute voices, and copied clips leave them out.", switchHtml("watcher.use_obs", c.watcher.use_obs)) +
    settingRow("Keep the replay buffer on after Hunt closes", "", switchHtml("watcher.keep_buffer", c.watcher.keep_buffer)) +
    settingRow("Keep OBS video", "Off: each OBS replay keeps only its audio tracks (about 3 MB instead of 150 MB). The picture is NVIDIA's either way.", switchHtml("watcher.keep_obs_video", c.watcher.keep_obs_video)) +
    settingRow("Remove NVIDIA's copy", "Once a clip is safely copied to Hunt Clips\\raw, NVIDIA's own file is deleted so it isn't stored twice. NVIDIA's gallery then no longer lists it.", switchHtml("watcher.remove_nvidia_original", c.watcher.remove_nvidia_original)) +
    "</section>" +
    '<section class="panel settings-panel"><div class="panel-head"><h2>App</h2><p>Window, notifications and updates</p></div>' +
    settingRow("Closing the window keeps Hunt Companion in the tray", "Quit from the tray icon.", switchHtml("app.close_to_tray", c.app.close_to_tray)) +
    settingRow("Start with Windows", "A tray icon and the watcher, without opening the window.", switchHtml("app.start_at_logon", c.app.start_at_logon)) +
    settingRow("Check for updates", "Once a day, asks GitHub for the latest release. Nothing about you is sent.", switchHtml("app.check_updates", c.app.check_updates)) +
    '<div id="updateBox">' + updateHtml() + "</div>" +
    "</section>" +
    "</div>" +
    '<div class="settings-col">' +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Capture</h2><p>Clips and recordings from OBS</p></div>' +
    captureRows + "</section>" +
    '<section class="panel settings-panel"><div class="panel-head"><h2>Storage</h2><p>On this PC</p></div>' +
    '<div id="storageBox">' + storageHtml() + "</div></section>" +
    "</div>" +
    '<div class="settings-col">' +
    '<section class="panel settings-panel"><div class="panel-head"><h2>In game</h2><p>Summary screen and overlay</p></div>' +
    inGameRows + "</section>" +
    "</div>" +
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

// A part with nothing in it and nothing to do is left out.
const STORAGE_PARTS = [
  ["clips", "Clips", "raw\\ (NVIDIA's highlights and your own)", "#8b1e1e", null],
  ["obs", "OBS replays", "raw\\obs\\ (multi-track recordings)", "#a85a3a", null],
  ["recordings", "Match recordings", "raw\\matches\\ (whole matches for marking kills)", "#6e3b2c", null],
  ["work", "Old work files", "left by versions that made Shorts; nothing uses them", "#73808c", "work"],
  ["app_cache", "Thumbnails, previews and copied clips", "work\\_app\\; made again when needed", "#4a4237", "app_cache"]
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
    if (p[0] === "work" && !v) return "";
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
  const note = document.getElementById("momentsNote");
  if (note) note.hidden = !momentsBlocked(state.configDraft);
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
    renderSettings();
    toast(res.warning ? res.warning : "Settings saved.");
  } catch (e) {
    state.configSaved = "error";
    syncSaveState();
    toast("Could not save the settings: " + (e && e.message ? e.message : "no answer"));
  }
}

async function cleanCache(what) {
  const names = { work: "old work files", app_cache: "thumbnails, previews and copied clips" };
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
    help = "Hunt Companion " + u.latest + " is out. " + (u.kind === "portable"
      ? "This is the portable copy: download the new zip and unzip it over this folder, with the app closed."
      : "Update closes the app, installs the release and starts it again.");
    if (u.git) help += " A git checkout moves to the release tag, unless it is on a branch or has changes.";
  } else if (u.error && !u.checked) help = "GitHub didn't answer (" + u.error + ").";
  else if (u.disabled) help = "Update checks are off. Check now still asks once.";
  else if (!u.latest) help = "No release is published yet. Checked " + agoText(u.checked) + ".";
  else help = "You have the latest release. Checked " + agoText(u.checked) + ".";
  if (u && u.error && u.checked) help += " The last check failed: " + u.error + ".";
  const buttons =
    (u && u.newer && u.url ? '<button type="button" class="btn btn-ghost btn-sm" data-action="update-notes">What\'s new</button>' : "") +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="update-check"' + (state.updateBusy ? " disabled" : "") + ">Check now</button>" +
    (u && u.newer && u.kind === "portable"
      ? '<button type="button" class="btn btn-primary btn-sm" data-action="update-notes">Download ' + escapeHtml(u.latest) + "</button>"
      : u && u.newer
        ? '<button type="button" class="btn btn-primary btn-sm" data-action="update-install"' + (state.updateBusy ? " disabled" : "") + ">Update to " + escapeHtml(u.latest) + "</button>"
        : "");
  return settingRow("Version " + escapeHtml(current), escapeHtml(help), buttons, true);
}

function confirmUpdate() {
  const u = state.update;
  if (!u || !u.newer) return;
  askConfirm("Update to " + u.latest + "?", (u.kind === "installed"
    ? "Hunt Companion downloads " + u.latest + ", closes with the watcher, installs it and starts again."
    : "Hunt Companion and the watcher close, a PowerShell window installs " + u.latest + " and runs setup, then the app starts again.") +
    " Your clips and settings stay where they are.", "Update", installUpdate);
}

async function installUpdate() {
  const installed = state.update && state.update.kind === "installed";
  if (installed) toast("Downloading the update…");
  try {
    const res = await requestJson("/api/update/install", { timeout: 600000, method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    if (res && res.error) throw new Error(res.error);
    toast("Updating to " + res.tag + (installed ? ". The app closes in a moment." : ". Follow the PowerShell window; the app closes in a moment."));
  } catch (e) {
    toast("Could not start the update: " + (e && e.message ? e.message : "no answer"));
  }
}
