/* Music tab: tracks, preview player, licences and the starter pack. */
"use strict";

/* ---------- music ---------- */

async function loadMusic() {
  if (!state.music) els.musicView.innerHTML = pageSkeleton("Music");
  try {
    state.music = await requestJson("/api/music");
  } catch (_) {
    state.music = state.music || { tracks: [], error: true };
  }
  renderMusic();
}

function pageSkeleton(title) {
  return (
    '<div class="page-head"><div><h1>' + escapeHtml(title) + "</h1></div></div>" +
    '<div class="skel-tiles" aria-hidden="true"><span class="skel"></span><span class="skel"></span><span class="skel"></span>' +
    '<span class="skel"></span><span class="skel"></span><span class="skel"></span></div>' +
    '<div class="skel" style="height:260px" aria-hidden="true"></div>'
  );
}

function renderMusic() {
  const data = state.music || { tracks: [] };
  const tracks = Array.isArray(data.tracks) ? data.tracks : [];
  const pack = data.pack || null;
  const packRunning = !!(pack && pack.running);
  const head =
    '<div class="page-head"><div><h1>Music</h1><p>Each Short picks a track from your music folder that fits the fight (faster for more kills), ' +
    "starts it on a beat and ducks it under the game sound. Only use music you're allowed to publish on YouTube.</p></div>" +
    '<div class="page-actions"><button type="button" class="btn btn-ghost btn-sm" data-action="music-reload">Refresh</button>' +
    (tracks.length ? '<button type="button" class="btn btn-primary btn-sm" data-action="open-folder" data-kind="music">Open music folder</button>' : "") +
    "</div></div>";
  if (!tracks.length) {
    els.musicView.innerHTML =
      head +
      '<section class="panel"><div class="music-empty">' +
      '<svg class="stave" viewBox="0 0 56 56" ' + SVG_ATTRS + '><path d="M8 16h40M8 23h40M8 30h40M8 37h40M8 44h40" stroke="currentColor" stroke-width="1"/>' +
      '<path d="M33 12v26" stroke="currentColor" stroke-width="1.6"/><ellipse cx="29.5" cy="38.5" rx="4.5" ry="3.3" fill="currentColor"/></svg>' +
      "<div><h2>No music yet, so Shorts have game sound only</h2>" +
      "<p>The starter pack has 8 old-time tracks that are free to publish: 1920s blues and jazz recordings in the public domain, " +
      "plus saloon and banjo pieces under CC0 and CC BY. Each one comes with its licence record.</p>" +
      "<p>You can also add your own MP3 or WAV files, for example tracks from the YouTube Audio Library marked “no attribution required”.</p>" +
      (pack && pack.error ? '<p class="music-error">The download stopped: ' + escapeHtml(pack.error) + "</p>" : "") +
      '<div class="music-empty-actions">' +
      '<button type="button" class="btn btn-primary btn-sm" data-action="music-pack"' + (packRunning ? " disabled" : "") + ">" +
      (packRunning ? "Downloading the starter pack…" : "Download the starter pack") + "</button>" +
      '<button type="button" class="btn btn-ghost btn-sm" data-action="open-folder" data-kind="music">Open music folder</button></div></div>' +
      "</div></section>";
    return;
  }
  const rows = tracks.map(function (t, i) {
    const playing = state.musicPlaying === i;
    const lic = t.licence || null;
    const licLabel = licenceLabel(lic);
    const needsCredit = !!(lic && lic.attribution && /^cc by/i.test(lic.licence || ""));
    return (
      '<div class="music-row">' +
      '<button type="button" class="play-btn" data-action="music-play" data-idx="' + i + '" aria-pressed="' + (playing ? "true" : "false") +
      '" aria-label="' + (playing ? "Stop " : "Play ") + escapeHtml(t.name) + '">' +
      (playing
        ? '<svg viewBox="0 0 12 12" width="10" height="10" ' + SVG_ATTRS + '><rect x="2.5" y="2.5" width="7" height="7" fill="currentColor"/></svg>'
        : '<svg viewBox="0 0 12 12" width="10" height="10" ' + SVG_ATTRS + '><path d="M3.5 2v8l6.5-4z" fill="currentColor"/></svg>') +
      "</button>" +
      '<span class="music-title" title="' + escapeHtml(t.name) + '"><span class="music-name">' +
      escapeHtml(lic && lic.title ? lic.title : t.name) + "</span>" +
      (lic && lic.artist ? '<span class="music-by">' + escapeHtml(lic.artist + (lic.year ? ", " + lic.year : "")) + "</span>" : "") +
      "</span>" +
      (licLabel
        ? '<span class="music-lic' + (needsCredit ? " credit" : "") + '" title="' +
          escapeHtml(needsCredit ? "Needs this credit in the description: " + lic.attribution : (lic.source_page || "")) + '">' +
          escapeHtml(licLabel) + "</span>"
        : '<span class="music-lic unknown" title="No licence record: check you may publish it">Your file</span>') +
      '<span class="music-meta">' + (t.used ? "in " + t.used + " " + plural(t.used, "Short") : "unused") + "</span>" +
      '<span class="music-meta">' + escapeHtml(formatBytes(t.size)) + "</span></div>"
    );
  }).join("");
  // the player outlives a re-render (a refresh, the pack poll), so a playing track keeps playing
  let audio = document.getElementById("musicAudio");
  if (audio) audio.remove();
  else {
    audio = document.createElement("audio");
    audio.id = "musicAudio";
    audio.preload = "none";
  }
  els.musicView.innerHTML =
    head +
    '<section class="panel"><div class="panel-head"><h2>Library</h2><span class="chip">' + tracks.length + " " +
    plural(tracks.length, "track") + '</span></div><div class="music-list">' + rows + "</div>" +
    (tracks.some(function (t) { return t.licence && /^cc by/i.test(t.licence.licence || ""); })
      ? '<p class="music-note">CC BY tracks need a credit line in the video description. ' +
        "A Short that uses one shows a Copy credit button.</p>"
      : "") +
    "</section>";
  els.musicView.appendChild(audio);
}

async function startMusicPack() {
  try {
    const res = await requestJson("/api/music/pack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}"
    });
    state.music = Object.assign({}, state.music || { tracks: [] }, { pack: res.pack });
  } catch (e) {
    toast("Could not start the download.");
    return;
  }
  renderMusic();
  const poll = async function () {
    if (state.view !== "music") return;
    try {
      state.music = await requestJson("/api/music");
    } catch (e) {
      return;
    }
    if (state.music.pack && state.music.pack.running) {
      renderMusic();
      setTimeout(poll, 1500);
      return;
    }
    renderMusic();
    const n = (state.music.tracks || []).length;
    if (n) toast("Starter pack ready: " + n + " " + plural(n, "track") + ".");
  };
  setTimeout(poll, 1500);
}

function copyText(text, done) {
  function fallback() {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    toast(ok ? done : "Could not copy. The credit is: " + text);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(function () { toast(done); }, fallback);
  } else {
    fallback();
  }
}

const LICENCE_LABELS = { "public domain": "Public domain", "public domain mark 1.0": "Public domain", "cc0": "CC0", "cc0 1.0": "CC0" };

function licenceLabel(lic) {
  if (!lic || !lic.licence) return null;
  return LICENCE_LABELS[String(lic.licence).toLowerCase()] || lic.licence;
}

function stopMusic() {
  const a = document.getElementById("musicAudio");
  if (a) a.pause();
  if (state.musicPlaying !== null) {
    state.musicPlaying = null;
    if (state.view === "music") renderMusic();
  }
}

function toggleMusic(i) {
  const t = state.music && state.music.tracks ? state.music.tracks[i] : null;
  if (!t) return;
  if (state.musicPlaying === i) {
    stopMusic();
    return;
  }
  state.musicPlaying = i;
  renderMusic();
  const a = document.getElementById("musicAudio");
  a.src = t.url;
  a.volume = 0.6;
  a.addEventListener("ended", stopMusic, { once: true });
  const pr = a.play(); // started by the user's click
  if (pr && pr.catch) pr.catch(function () { stopMusic(); });
}
