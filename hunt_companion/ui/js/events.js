/* Event wiring: clicks, inputs and keyboard shortcuts for every view. */
"use strict";

/* ---------- events ---------- */

function handleClick(event) {
  if (!(event.target instanceof Element)) return;
  if (state.menuOpen && !event.target.closest(".menu-wrap")) setMenu(false);
  if (event.target.classList.contains("overlay")) {
    closeOverlays(); // click on the dimmed backdrop
    return;
  }
  const actionEl = event.target.closest("[data-action]");
  if (!actionEl || actionEl.disabled) return;
  const action = actionEl.dataset.action;

  switch (action) {
    case "filter":
      setFilter(actionEl.dataset.filter);
      break;
    case "clear-filters":
      state.search = "";
      if (els.search) els.search.value = "";
      setFilter("all");
      break;
    case "favorite":
      toggleFavorite();
      break;
    case "delete-menu":
      setMenu(!state.menuOpen);
      break;
    case "delete-short":
      confirmDelete("short");
      break;
    case "delete-fight":
      confirmDelete("fight");
      break;
    case "confirm-yes": {
      const fn = state.confirmFn;
      closeOverlays();
      if (fn) fn();
      break;
    }
    case "confirm-no":
    case "close-overlay":
      closeOverlays();
      break;
    case "help":
      openHelp();
      break;
    case "music-play":
      toggleMusic(Number(actionEl.dataset.idx));
      break;
    case "music-reload":
      loadMusic();
      break;
    case "music-pack":
      startMusicPack();
      break;
    case "map-select":
      selectMap(actionEl.dataset.map);
      break;
    case "map-place":
      if (event.shiftKey) {  // Shift+click shows or hides one category
        mapState.hidden[actionEl.dataset.cat] = !mapState.hidden[actionEl.dataset.cat];
        refreshMapPoints();
        refreshMapRail();
      } else {
        setMapPlace(actionEl.dataset.cat);
      }
      break;
    case "map-hide-group":
      toggleMapGroup(actionEl.dataset.group);
      break;
    case "map-pick":
      if (event.detail === 0) pickMapPoint(actionEl.dataset.layer, actionEl.dataset.id); // keyboard; the mouse is handled on the sheet
      break;
    case "map-zoom":
      mapZoomButton(Number(actionEl.dataset.dir));
      break;
    case "map-delete":
      deleteSelectedPoint();
      break;
    case "map-export":
      exportMapPoints();
      break;
    case "map-download":
      startMapDownload();
      break;
    case "map-link":
      openMapLink(actionEl.dataset.key);
      break;
    case "map-reload":
      loadMap();
      break;
    case "map-ctx-clear":
      mapState.ctx = null;
      refreshMapPoints();
      refreshMapRail();
      break;
    case "open-map":
      openMapForMatch(actionEl.dataset.map, actionEl.dataset.match, actionEl.dataset.label);
      break;
    case "lo-new":
      if (lo.dirty && !window.confirm("Drop the unsaved changes to this loadout?")) break;
      lo.sel = null;
      lo.draft = loEmptyDraft();
      lo.dirty = false;
      renderLoadouts();
      { const nameInput = document.querySelector("input[data-lo-name]"); if (nameInput) nameInput.focus(); }
      break;
    case "lo-select":
      loSelect(actionEl.dataset.id);
      break;
    case "lo-save":
      loSave();
      break;
    case "lo-delete":
      loDelete();
      break;
    case "copy-credit":
      copyText(actionEl.dataset.text || "", "Credit copied. Paste it into the video description.");
      break;
    case "settings-save":
      saveSettings();
      break;
    case "settings-reset":
      state.configDraft = JSON.parse(JSON.stringify(state.config));
      state.configSaved = "saved";
      renderSettings();
      break;
    case "nav-settings-retry":
      loadSettings();
      break;
    case "capture-hotkey":
      state.hotkeyCapture = !state.hotkeyCapture;
      renderSettings();
      if (state.hotkeyCapture) {
        const btn = els.settingsView.querySelector('[data-action="capture-hotkey"]');
        if (btn) btn.focus();
      }
      break;
    case "setting-layout":
      setDraft("shorts.layout", actionEl.dataset.layout);
      Array.prototype.forEach.call(els.settingsView.querySelectorAll('[data-action="setting-layout"]'), function (t) {
        t.setAttribute("aria-checked", t === actionEl ? "true" : "false");
      });
      break;
    case "clean":
      cleanCache(actionEl.dataset.what);
      break;
    case "update-check":
      loadUpdate(true);
      break;
    case "update-install":
      confirmUpdate();
      break;
    case "update-notes":
      requestJson("/api/link", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: "release" }) })
        .catch(function () { toast("Could not open the release page."); });
      break;
    case "nav-update":
      switchView("settings");
      window.setTimeout(function () {
        const box = document.getElementById("updateBox");
        if (box) box.scrollIntoView({ block: "center" });
      }, 300);
      break;
    case "nav":
      switchView(actionEl.dataset.view);
      break;
    case "rec-select":
      selectRecording(actionEl.dataset.id);
      break;
    case "rec-play": {
      const v = recVideo();
      if (v) (v.paused ? v.play().catch(function () {}) : v.pause());
      break;
    }
    case "rec-step":
      seekRec(recNow() + Number(actionEl.dataset.s));
      break;
    case "rec-mark":
      addMark(actionEl.dataset.kind);
      break;
    case "rec-pick":
      recState.selMark = Number(actionEl.dataset.i);
      seekRec(recState.detail.marks[recState.selMark].t);
      refreshLedger();
      drawStrips();
      break;
    case "rec-unmark":
      event.stopPropagation();
      removeMark(Number(actionEl.dataset.i));
      break;
    case "rec-seek":
      seekRec(Number(actionEl.dataset.t));
      break;
    case "rec-accept":
      event.stopPropagation();
      addMark("death", Number(actionEl.dataset.t));
      break;
    case "rec-render":
      renderRecording();
      break;
    case "open-recording":
      openRecording(actionEl.dataset.id, actionEl.dataset.t);
      break;
    case "select-group":
      selectGroup(actionEl.dataset.id);
      break;
    case "open-group":
      openGroupFromStats(actionEl.dataset.group);
      break;
    case "stats-more":
      state.statsLimit += 50;
      renderStats();
      break;
    case "stats-retry":
      fetchMatches();
      break;
    case "open-folder":
      openFolder(actionEl.dataset.kind);
      break;
    case "toggle-log":
      setDrawer(!isDrawerOpen());
      break;
    case "close-log":
      setDrawer(false);
      break;
    case "watcher":
      toggleWatcher();
      break;
    case "clip-tab":
      switchClip(Number(actionEl.dataset.idx));
      break;
    case "source-mode":
      switchMode(actionEl.dataset.mode);
      break;
    case "mute-track":
      toggleTrackMute(Number(actionEl.dataset.track));
      break;
    case "layout":
      setLayout(actionEl.dataset.layout);
      break;
    case "render":
      startRender();
      break;
    case "open-short":
      openCurrentShort();
      break;
    case "open-raw":
      openCurrentRaw();
      break;
    case "retry-source":
      if (currentGroup()) {
        state.sourceRetry = Date.now();
        buildSource(currentGroup());
      }
      break;
    case "retry-short":
      if (currentGroup()) {
        state.shortRetry = Date.now();
        buildShort(currentGroup());
      }
      break;
    default:
      break;
  }
}

function readSetting(el) {
  const path = el.dataset.setting;
  const parts = path.split(".");
  const current = state.configDraft[parts[0]][parts[1]];
  if (el.type === "checkbox") return el.checked;
  if (el.type === "radio") return el.value;
  if (typeof current === "number") {
    const n = Number(el.value);
    return Number.isFinite(n) ? n : current;
  }
  return el.value;
}

function handleInput(event) {
  if (!(event.target instanceof Element)) return;
  if (event.target.matches("input[data-lo-name]") && lo.draft) {
    lo.draft.name = event.target.value;  // no re-render: keep the caret
    lo.dirty = true;
    return;
  }
  if (event.target === els.search) {
    state.search = els.search.value;
    renderSidebar();
    return;
  }
  const setting = event.target.closest("[data-setting]");
  if (setting && state.configDraft) {
    if (setting.type === "radio" && !setting.checked) return;
    setDraft(setting.dataset.setting, readSetting(setting));
    if (setting.dataset.setting === "shorts.music_vol") {
      const lab = document.getElementById("setMusicVol");
      if (lab) lab.textContent = Math.round(Number(setting.value) * 100) + "%";
    }
    return;
  }
  const input = event.target.closest("input[data-range]");
  if (!input) return;
  const value = clamp01(input.value);

  if (input.dataset.range === "music") {
    state.musicVol = value;
    const label = document.getElementById("musicVolValue");
    if (label) label.textContent = Math.round(value * 100) + "%";
    return;
  }

  if (input.dataset.range === "track") {
    const index = Number(input.dataset.track);
    const group = currentGroup();
    const clip = currentClip();
    if (!group || !clip) return;
    const mix = getMix(group, clip);
    if (!mix[index]) return;
    mix[index].volume = value;
    applyTrackLevels();
    const label = document.querySelector(
      '#sourcePanel [data-vol-label="' + index + '"]'
    );
    if (label) label.textContent = Math.round(value * 100) + "%";
  }
}

function handleChange(event) {
  if (!(event.target instanceof Element)) return;
  if (handleLoadoutChange(event.target)) return;
  if (handleMapChange(event.target)) return;
  const setting = event.target.closest("[data-setting]");
  if (setting && state.configDraft) {
    if (setting.type === "radio" && !setting.checked) return;
    setDraft(setting.dataset.setting, readSetting(setting));
    return;
  }
  const select = event.target.closest("select[data-select]");
  if (!select) return;
  if (select.dataset.select === "audio") {
    state.audio = select.value === "music" || select.value === "keep" ? select.value : "auto";
    const hint = document.getElementById("audioHint");
    if (hint) hint.textContent = audioHintText(currentGroup());
  }
}

function isTypingTarget(target) {
  if (!target) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable === true
  );
}

function isMediaTarget(target) {
  if (!target || !target.closest) return false;
  return !!target.closest(
    "video, audio, input, textarea, select, a, [contenteditable='true'], .log-pre, .job-log, #logDrawer"
  );
}

// Space on a focused button presses it, so the player shortcuts leave it alone
function isButtonTarget(target) {
  return !!(target && target.closest && target.closest("button, [role='button']"));
}

function overlayOpen() {
  return !els.help.hidden || !els.confirm.hidden;
}

/* The key the summary hotkey would be, from a keydown: "Ctrl+Alt+S", "F8". Same rules as
   capture/hotkey.py: F1-F24, NumPad0-9, Insert/Delete/Home/End/PageUp/PageDown/Pause/ScrollLock,
   or a letter/digit with Ctrl, Alt or Win. null = not usable (yet: a lone modifier). */
function hotkeySpec(event) {
  const code = event.code || "";
  let key = null;
  if (/^F([1-9]|1\d|2[0-4])$/.test(code)) key = code;
  else if (/^Numpad[0-9]$/.test(code)) key = "NumPad" + code.slice(6);
  else if (/^Key[A-Z]$/.test(code)) key = code.slice(3);
  else if (/^Digit[0-9]$/.test(code)) key = code.slice(5);
  else if (["Insert", "Delete", "Home", "End", "PageUp", "PageDown", "Pause", "ScrollLock"].indexOf(code) >= 0) key = code;
  if (!key) return null;
  const mods = [];
  if (event.ctrlKey) mods.push("Ctrl");
  if (event.altKey) mods.push("Alt");
  if (event.shiftKey) mods.push("Shift");
  if (event.metaKey) mods.push("Win");
  if (key.length === 1 && !(event.ctrlKey || event.altKey || event.metaKey)) return null;
  return mods.concat([key]).join("+");
}

function handleKeydown(event) {
  if (event.defaultPrevented) return;

  // capture only while its button has the focus: a click elsewhere (an input, another tab)
  // ends it, so Ctrl+C in a field never becomes the summary hotkey
  if (state.hotkeyCapture && !(event.target && event.target.closest &&
      event.target.closest('[data-action="capture-hotkey"]'))) {
    state.hotkeyCapture = false;
    if (state.view === "settings") renderSettings();
  }
  if (state.hotkeyCapture) {
    if (["Control", "Alt", "Shift", "Meta"].indexOf(event.key) >= 0) return;
    event.preventDefault();
    if (event.key === "Escape") {
      state.hotkeyCapture = false;
    } else if (event.key === "Backspace") {
      state.hotkeyCapture = false;
      setDraft("summary.hotkey", "");
    } else {
      const spec = hotkeySpec(event);
      if (!spec) {
        toast("Use an F key, or a letter or digit with Ctrl or Alt.");
        return;
      }
      state.hotkeyCapture = false;
      setDraft("summary.hotkey", spec);
    }
    renderSettings();
    return;
  }

  if (event.key === "Escape") {
    if (closeOverlays()) {
      event.preventDefault();
    } else if (state.menuOpen) {
      event.preventDefault();
      setMenu(false);
    } else if (isDrawerOpen()) {
      event.preventDefault();
      setDrawer(false);
    } else if ((!isTypingTarget(event.target) || event.target.closest(".map-rail")) && handleMapKey(event)) {
      event.preventDefault();
    } else if (event.target === els.search && els.search.value) {
      event.preventDefault();
      els.search.value = "";
      state.search = "";
      renderSidebar();
    } else if (event.target === els.search) {
      els.search.blur();
    } else if (!isTypingTarget(event.target) && handleMatchesKey(event)) {
      event.preventDefault(); // clears the selected mark on the match timeline
    }
    return;
  }

  if (overlayOpen()) {
    if (event.key === "Tab") {
      // keep focus inside the dialog
      const box = (!els.confirm.hidden ? els.confirm : els.help).querySelector(".dialog");
      const items = box.querySelectorAll("button");
      if (items.length) {
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    return;
  }

  if (isTypingTarget(event.target)) {
    if (event.target === els.search && (event.key === "ArrowDown" || event.key === "Enter")) {
      event.preventDefault();
      els.search.blur();
      moveSelection(event.key === "ArrowDown" ? 1 : 0);
    }
    return;
  }
  if (event.altKey || event.ctrlKey || event.metaKey) return;

  // the match timeline owns K, D, arrows, , . [ ] while it is open
  if (handleMatchesKey(event)) {
    event.preventDefault();
    return;
  }
  // the Map tab owns Del, + and - while it is open
  if (handleMapKey(event)) {
    event.preventDefault();
    return;
  }
  // global keys
  const key = event.key;
  const views = { c: "clips", x: "matches", s: "stats", p: "map", o: "loadouts", m: "music", ",": "settings" };
  if (views[key.toLowerCase()] && !event.shiftKey) {
    event.preventDefault();
    switchView(views[key.toLowerCase()]);
    return;
  }
  if (key === "?") {
    event.preventDefault();
    openHelp();
    return;
  }
  if (key === "l" || key === "L") {
    event.preventDefault();
    setDrawer(!isDrawerOpen());
    return;
  }
  if (state.view !== "clips") return;

  if (key === "/") {
    event.preventDefault();
    els.search.focus();
    els.search.select();
    return;
  }
  const lower = key.toLowerCase();
  if (lower === "j" || lower === "k") {
    event.preventDefault();
    moveSelection(lower === "j" ? 1 : -1);
    return;
  }
  if (lower === "f") {
    event.preventDefault();
    toggleFavorite();
    return;
  }
  if (key === "Delete") {
    event.preventDefault();
    confirmDelete("fight");
    return;
  }
  if (lower === "e") {
    event.preventDefault();
    const g = currentGroup();
    if (g && g.short) openCurrentShort();
    else openCurrentRaw();
    return;
  }
  if (lower === "r") {
    event.preventDefault();
    startRender();
    return;
  }
  if (lower === "t") {
    event.preventDefault();
    switchMode(state.activeMode === "tracks" ? "nvidia" : "tracks");
    return;
  }
  if (key === "[" || key === "]") {
    event.preventDefault();
    const g = currentGroup();
    if (g && g.clips && g.clips.length > 1) {
      const n = g.clips.length;
      switchClip((state.activeClipIdx + (key === "]" ? 1 : n - 1)) % n);
    }
    return;
  }
  if (/^[1-5]$/.test(key)) {
    const layout = state.layouts[Number(key) - 1];
    if (layout) {
      event.preventDefault();
      setLayout(layout);
    }
    return;
  }

  if (event.key === " " || event.code === "Space") {
    if (isMediaTarget(event.target) || isButtonTarget(event.target)) return;
    const video = document.getElementById("sourceVideo");
    if (!video) return;
    event.preventDefault();
    if (video.paused) {
      const promise = video.play();
      if (promise && typeof promise.catch === "function") promise.catch(function () {});
    } else {
      video.pause();
    }
    return;
  }

  if (event.key === "ArrowUp" || event.key === "ArrowDown") {
    if (isMediaTarget(event.target)) return;
    event.preventDefault();
    moveSelection(event.key === "ArrowDown" ? 1 : -1);
  }
}
