/* Map tab: the four maps, shared points and the player's own points (spawns, clues, tools, supply,
   fights, notes). Positions are fractions of the square map, so they fit any copy of the image. */
"use strict";

const mapState = {
  info: null,         // /api/maps
  sel: null,          // map id
  detail: null,       // /api/map?id=
  place: null,        // category armed for placing, or null
  selPt: null,        // { id, layer: "mine" | "shared" }
  hidden: {},         // category key -> true when hidden
  layers: { shared: true, mine: true },
  ctx: null,          // { match, map, label } when opened from a match
  z: 1, px: 0, py: 0, // zoom and pan of the map sheet
  drag: null
};

const MAP_ZOOM_MAX = 6;
const MAP_IDS_KNOWN = ["cemetery", "civilwar", "creek", "colorado"]; // level ids with a map in the Map tab

/* one glyph per category: shape carries the meaning, colour repeats it */
const MAP_GLYPHS = {
  spawn: '<path d="M8 2.2L13.8 8 8 13.8 2.2 8z"/>',
  clue: '<circle cx="8" cy="8" r="5.2"/><circle cx="8" cy="8" r="1.6" class="fill"/>',
  tool: '<rect x="3.2" y="3.2" width="9.6" height="9.6"/><path d="M3.2 8h9.6"/>',
  supply: '<path d="M8 2.6l5.8 10.2H2.2z"/>',
  fight: '<path d="M3.4 3.4l9.2 9.2M12.6 3.4l-9.2 9.2"/>',
  note: '<path d="M3 3h10v7.4H8.6L6 13v-2.6H3z"/>'
};

function mapGlyph(cat, size) {
  const s = size || 14;
  return '<svg class="map-glyph g-' + cat + '" viewBox="0 0 16 16" width="' + s + '" height="' + s + '" ' + SVG_ATTRS + ">" +
    (MAP_GLYPHS[cat] || MAP_GLYPHS.note) + "</svg>";
}

function mapCatLabel(cat) {
  const c = ((mapState.info && mapState.info.categories) || []).find(function (x) { return x.key === cat; });
  return c ? c.label : cat;
}

function mapCatSingular(cat) {
  return { spawn: "Spawn", clue: "Clue", tool: "Tools", supply: "Supply", fight: "Fight", note: "Note" }[cat] || cat;
}

async function loadMap(openId) {
  if (!mapState.info) els.mapView.innerHTML = pageSkeleton("Map");
  try {
    mapState.info = await requestJson("/api/maps");
  } catch (_) {
    if (!mapState.info) {
      els.mapView.innerHTML = '<div class="page-head"><div><h1>Map</h1><p>The map list did not load. ' +
        '<button type="button" class="link-btn" data-action="map-reload">Try again</button></p></div></div>';
    }
    return;
  }
  const ids = mapState.info.maps.map(function (m) { return m.id; });
  const want = openId || mapState.sel;
  await selectMap(ids.indexOf(want) >= 0 ? want : ids[0], true);
}

async function selectMap(id, keepView) {
  if (mapState.sel !== id) {
    mapState.selPt = null;
    mapState.z = 1;
    mapState.px = mapState.py = 0;
  }
  mapState.sel = id;
  if (!keepView && mapState.ctx && mapState.ctx.map !== id) mapState.ctx = null;
  try {
    mapState.detail = await requestJson("/api/map?id=" + encodeURIComponent(id));
  } catch (_) {
    mapState.detail = { map: id, shared: [], mine: [], export: [] };
    toast("Could not load the points of this map.");
  }
  renderMap();
}

/* opened from a match (Stats or Matches): show that map; new points carry the match */
function openMapForMatch(map, match, label) {
  mapState.ctx = match ? { match: match, map: map, label: label || "" } : null;
  mapState.place = null;
  if (state.view !== "map") {
    mapState.pendingOpen = map;
    switchView("map");
  } else {
    loadMap(map);
  }
}

function currentMapInfo() {
  return ((mapState.info && mapState.info.maps) || []).find(function (m) { return m.id === mapState.sel; }) || null;
}

function mapPoints(layer) {
  const d = mapState.detail;
  return d && Array.isArray(d[layer]) ? d[layer] : [];
}

function selectedPoint() {
  if (!mapState.selPt) return null;
  return mapPoints(mapState.selPt.layer).find(function (p) { return p.id === mapState.selPt.id; }) || null;
}

function mapCounts() {
  const counts = {};
  ["shared", "mine"].forEach(function (layer) {
    mapPoints(layer).forEach(function (p) { counts[p.cat] = (counts[p.cat] || 0) + 1; });
  });
  return counts;
}

function renderMap() {
  const info = mapState.info;
  if (!info || !els.mapView) return;
  const m = currentMapInfo();
  if (!m) return;
  const links = info.links || {};
  const head =
    '<div class="page-head map-head"><div><h1>' + escapeHtml(m.name) + "</h1>" +
    "<p>Your own marks on the map: spawns, clues, tools, supply, fights and notes. " +
    "Pick a category on the right, then click the map.</p></div>" +
    '<div class="page-actions">' +
    (links.ravenhq
      ? '<button type="button" class="btn btn-ghost btn-sm" data-action="map-link" data-key="ravenhq" ' +
        'title="Open huntshowdownravenhq.com\'s map in your browser">' + MAP_EXT_ICON + "ravenhq map</button>"
      : "") +
    '<button type="button" class="btn btn-ghost btn-sm" data-action="open-folder" data-kind="maps">Open maps folder</button>' +
    "</div></div>";
  els.mapView.innerHTML =
    head +
    '<div class="map-layout">' +
    '<aside class="panel map-ledger" aria-label="Maps">' + mapLedgerHtml(info) + "</aside>" +
    '<div class="map-stage" id="mapStage">' + mapSheetHtml(m) + "</div>" +
    '<aside class="map-rail">' + mapRailHtml(info, m) + "</aside>" +
    "</div>";
  applyMapTransform();
  bindMapSheet();
}

function mapLedgerHtml(info) {
  return '<div class="panel-head"><h2>Maps</h2></div><div class="map-ledger-body">' +
    info.maps.map(function (m) {
      const on = m.id === mapState.sel;
      const pts = m.shared + m.mine;
      return '<button type="button" class="map-ledger-item' + (on ? " active" : "") + '" data-action="map-select" data-map="' +
        escapeHtml(m.id) + '"' + (on ? ' aria-current="true"' : "") + ">" +
        '<span class="map-ledger-name">' + escapeHtml(m.name) + "</span>" +
        '<span class="map-ledger-sub"><b>' + formatInt(m.matches) + "</b> " + plural(m.matches, "match", "matches") +
        (pts ? " · " + pts + " " + plural(pts, "mark") : "") + "</span>" +
        (m.image_url ? "" : '<span class="map-ledger-warn">no image yet</span>') +
        "</button>";
    }).join("") +
    "</div>";
}

const MAP_EXT_ICON = '<svg viewBox="0 0 16 16" width="12" height="12" ' + SVG_ATTRS + '><path d="M9 2.5h4.5V7M13.5 2.5L7.5 8.5M11.5 9.5v4h-9v-9h4" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

function mapSheetHtml(m) {
  if (!m.image_url) {
    const dl = mapState.info.download || null;
    const running = !!(dl && dl.running);
    return '<div class="map-frame map-frame-empty"><div class="map-empty">' +
      "<h2>The map images aren't on this PC yet</h2>" +
      "<p>Hunt Companion downloads the four blank maps from huntshowdown.wiki.gg (about 25 MB). " +
      "They are Crytek's art, so they stay in your Hunt Clips folder and never go anywhere else.</p>" +
      "<p>You can also put your own image in the maps folder, named <code>" + escapeHtml(m.id) + ".png</code>.</p>" +
      (dl && dl.error ? '<p class="map-error">The download stopped: ' + escapeHtml(dl.error) + "</p>" : "") +
      '<div class="map-empty-actions"><button type="button" class="btn btn-primary btn-sm" data-action="map-download"' +
      (running ? " disabled" : "") + ">" + (running ? "Downloading the maps…" : "Download the maps") + "</button>" +
      '<button type="button" class="btn btn-ghost btn-sm" data-action="open-folder" data-kind="maps">Open maps folder</button></div>' +
      "</div></div>";
  }
  return '<div class="map-frame' + (mapState.place ? " placing" : "") + '" id="mapFrame" tabindex="0" aria-label="' +
    escapeHtml(m.name) + ' map. Scroll to zoom, drag to move.">' +
    '<div class="map-world" id="mapWorld">' +
    '<img class="map-img" src="' + escapeHtml(m.image_url) + '" alt="" draggable="false">' +
    '<div class="map-points" id="mapPoints">' + mapPointsHtml() + "</div>" +
    "</div>" +
    '<span class="map-tick tl"></span><span class="map-tick tr"></span><span class="map-tick bl"></span><span class="map-tick br"></span>' +
    '<div class="map-zoom">' +
    '<button type="button" class="icon-btn" data-action="map-zoom" data-dir="1" title="Zoom in" aria-label="Zoom in">' +
    '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M8 3.5v9M3.5 8h9" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg></button>' +
    '<button type="button" class="icon-btn" data-action="map-zoom" data-dir="-1" title="Zoom out" aria-label="Zoom out">' +
    '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M3.5 8h9" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg></button>' +
    '<button type="button" class="icon-btn" data-action="map-zoom" data-dir="0" title="Whole map" aria-label="Whole map">' +
    '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10" fill="none" stroke="currentColor" stroke-width="1.2"/></svg></button>' +
    "</div>" +
    (mapState.place
      ? '<div class="map-placing">' + mapGlyph(mapState.place, 13) + "Click the map to mark " +
        escapeHtml(mapCatSingular(mapState.place).toLowerCase()) + ". <kbd>Esc</kbd> stops.</div>"
      : "") +
    "</div>";
}

function mapPointsHtml() {
  const out = [];
  const sel = mapState.selPt;
  const ctx = mapState.ctx && mapState.ctx.map === mapState.sel ? mapState.ctx.match : null;
  ["shared", "mine"].forEach(function (layer) {
    if (!mapState.layers[layer]) return;
    mapPoints(layer).forEach(function (p) {
      if (mapState.hidden[p.cat]) return;
      const on = sel && sel.id === p.id && sel.layer === layer;
      const lit = ctx && p.match === ctx;
      out.push(
        '<button type="button" class="map-pt ' + layer + " c-" + p.cat + (on ? " selected" : "") + (lit ? " lit" : "") +
        '" style="left:' + (p.x * 100).toFixed(3) + "%;top:" + (p.y * 100).toFixed(3) + '%" data-action="map-pick" data-layer="' +
        layer + '" data-id="' + escapeHtml(p.id) + '" title="' + escapeHtml((p.label ? p.label + " · " : "") + mapCatSingular(p.cat) +
        (layer === "shared" ? " (shared)" : "")) + '">' + mapGlyph(p.cat, 16) + "</button>"
      );
    });
  });
  return out.join("");
}

function refreshMapPoints() {
  const box = document.getElementById("mapPoints");
  if (box) box.innerHTML = mapPointsHtml();
}

function mapRailHtml(info, m) {
  const counts = mapCounts();
  const cats = info.categories.map(function (c) {
    const armed = mapState.place === c.key;
    const hidden = !!mapState.hidden[c.key];
    return '<div class="map-cat' + (armed ? " armed" : "") + (hidden ? " off" : "") + '">' +
      '<button type="button" class="map-cat-place" data-action="map-place" data-cat="' + c.key + '" aria-pressed="' + armed +
      '" title="' + (armed ? "Stop marking" : "Mark " + escapeHtml(mapCatSingular(c.key).toLowerCase()) + " on the map") + '"' +
      (m.image_url ? "" : " disabled") + ">" +
      mapGlyph(c.key, 15) + '<span class="map-cat-name">' + escapeHtml(c.label) + "</span>" +
      '<span class="map-cat-count">' + (counts[c.key] || 0) + "</span></button>" +
      '<button type="button" class="icon-btn map-cat-eye" data-action="map-hide" data-cat="' + c.key + '" aria-pressed="' + !hidden +
      '" title="' + (hidden ? "Show " : "Hide ") + escapeHtml(c.label.toLowerCase()) + '" aria-label="' + (hidden ? "Show " : "Hide ") +
      escapeHtml(c.label.toLowerCase()) + '">' + (hidden ? MAP_EYE_OFF : MAP_EYE) + "</button></div>";
  }).join("");
  const nShared = mapPoints("shared").length;
  const nMine = mapPoints("mine").length;
  const layer = function (key, label, n, help) {
    return '<label class="map-layer"><span class="switch"><input type="checkbox" data-map-layer="' + key + '"' +
      (mapState.layers[key] ? " checked" : "") + '><span></span></span><span class="map-layer-text"><b>' + label +
      '</b><small>' + escapeHtml(help) + '</small></span><span class="map-cat-count">' + n + "</span></label>";
  };
  const ctx = mapState.ctx && mapState.ctx.map === mapState.sel ? mapState.ctx : null;
  return (
    (ctx
      ? '<section class="panel map-ctx"><div class="map-ctx-body"><span>Marking for the match of</span><b>' + escapeHtml(ctx.label) + "</b>" +
        '<button type="button" class="link-btn" data-action="map-ctx-clear">Stop linking marks to it</button></div></section>'
      : "") +
    '<section class="panel"><div class="panel-head"><h2>Marks</h2><span class="chip">click one to place</span></div>' +
    '<div class="map-cats">' + cats + "</div></section>" +
    '<section class="panel"><div class="panel-head"><h2>Layers</h2></div><div class="map-layers">' +
    layer("mine", "Yours", nMine, "Saved on this PC") +
    layer("shared", "Shared", nShared, nShared ? "Comes with Hunt Companion" : "None for this map yet") +
    "</div></section>" +
    '<section class="panel map-sel" id="mapSel">' + mapSelHtml() + "</section>"
  );
}

const MAP_EYE = '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M1.8 8s2.3-4.3 6.2-4.3S14.2 8 14.2 8s-2.3 4.3-6.2 4.3S1.8 8 1.8 8z" fill="none" stroke="currentColor" stroke-width="1.1"/><circle cx="8" cy="8" r="1.9" fill="currentColor"/></svg>';
const MAP_EYE_OFF = '<svg viewBox="0 0 16 16" width="14" height="14" ' + SVG_ATTRS + '><path d="M1.8 8s2.3-4.3 6.2-4.3S14.2 8 14.2 8s-2.3 4.3-6.2 4.3S1.8 8 1.8 8z" fill="none" stroke="currentColor" stroke-width="1.1" opacity=".5"/><path d="M3 13L13 3" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/></svg>';

function mapSelHtml() {
  const p = selectedPoint();
  if (!p) {
    const nMine = mapPoints("mine").length;
    return '<div class="panel-head"><h2>Selected</h2></div><p class="map-hint">' +
      (nMine
        ? "Click a mark to name it, move it or delete it. Drag your own marks to move them."
        : "Nothing marked on this map yet.") + "</p>" +
      (nMine
        ? '<div class="map-sel-foot"><button type="button" class="link-btn" data-action="map-export" ' +
          'title="Your marks without fights, matches or dates, in the format of the shared file">Copy my marks as shared points</button></div>'
        : "");
  }
  const mine = mapState.selPt.layer === "mine";
  const cats = (mapState.info.categories || []).map(function (c) {
    return '<option value="' + c.key + '"' + (c.key === p.cat ? " selected" : "") + ">" + escapeHtml(mapCatSingular(c.key)) + "</option>";
  }).join("");
  return '<div class="panel-head"><h2>Selected</h2><span class="chip">' + (mine ? "yours" : "shared") + "</span></div>" +
    '<div class="map-sel-body">' +
    '<div class="map-sel-title">' + mapGlyph(p.cat, 18) + "<span>" + escapeHtml(p.label || mapCatSingular(p.cat)) + "</span></div>" +
    (mine
      ? '<label class="map-field"><span>Name</span><input type="text" class="map-input" data-map-label maxlength="60" ' +
        'placeholder="e.g. Ammo crate by the barn" value="' + escapeHtml(p.label || "") + '"></label>' +
        '<label class="map-field"><span>Category</span><span class="select-wrap"><select data-map-cat>' + cats + "</select></span></label>"
      : "") +
    '<dl class="map-facts"><dt>Position</dt><dd>' + (p.x * 100).toFixed(1) + " , " + (p.y * 100).toFixed(1) + "</dd>" +
    (p.match ? "<dt>Match</dt><dd>" + escapeHtml(mapMatchLabel(p.match)) + "</dd>" : "") +
    (p.created ? "<dt>Marked</dt><dd>" + escapeHtml(formatStamp(p.created)) + "</dd>" : "") + "</dl>" +
    (mine
      ? '<div class="map-sel-foot"><button type="button" class="btn btn-ghost btn-sm" data-action="map-delete">Delete mark</button></div>'
      : '<p class="map-hint small">Shared marks come with the app (CC0). Hide the layer to see only yours.</p>') +
    "</div>";
}

function mapMatchLabel(id) {
  const m = /^(\d{4})-(\d\d)-(\d\d)_(\d\d)(\d\d)/.exec(id || "");
  return m ? formatSession(m[1] + "-" + m[2] + "-" + m[3]) + ", " + m[4] + ":" + m[5] : id;
}

function refreshMapRail() {
  const rail = document.querySelector(".map-rail");
  const m = currentMapInfo();
  if (rail && m) rail.innerHTML = mapRailHtml(mapState.info, m);
}

/* ---------- zoom and pan ---------- */

function clampMapPan() {
  const frame = document.getElementById("mapFrame");
  if (!frame) return;
  const w = frame.clientWidth;
  const max = 0, min = w - w * mapState.z;
  mapState.px = Math.min(max, Math.max(min, mapState.px));
  mapState.py = Math.min(max, Math.max(min, mapState.py));
}

function applyMapTransform() {
  const world = document.getElementById("mapWorld");
  if (!world) return;
  clampMapPan();
  world.style.transform = "translate(" + mapState.px + "px," + mapState.py + "px) scale(" + mapState.z + ")";
  world.style.setProperty("--inv", String(1 / mapState.z));
}

function zoomMapAt(factor, cx, cy) {
  const frame = document.getElementById("mapFrame");
  if (!frame) return;
  const z = Math.min(MAP_ZOOM_MAX, Math.max(1, mapState.z * factor));
  if (cx == null) {
    cx = frame.clientWidth / 2;
    cy = frame.clientHeight / 2;
  }
  // keep the map point under (cx, cy) where it is
  mapState.px = cx - (cx - mapState.px) * (z / mapState.z);
  mapState.py = cy - (cy - mapState.py) * (z / mapState.z);
  mapState.z = z;
  applyMapTransform();
}

function mapZoomButton(dir) {
  if (dir === 0) {
    mapState.z = 1;
    mapState.px = mapState.py = 0;
    applyMapTransform();
  } else {
    zoomMapAt(dir > 0 ? 1.5 : 1 / 1.5);
  }
}

function mapFraction(event) {
  const world = document.getElementById("mapWorld");
  const r = world.getBoundingClientRect();
  return { x: clamp01((event.clientX - r.left) / r.width), y: clamp01((event.clientY - r.top) / r.height) };
}

function bindMapSheet() {
  const frame = document.getElementById("mapFrame");
  if (!frame) return;
  frame.addEventListener("wheel", onMapWheel, { passive: false });
  frame.addEventListener("pointerdown", onMapDown);
  frame.addEventListener("pointermove", onMapMove);
  frame.addEventListener("pointerup", onMapUp);
  frame.addEventListener("pointercancel", onMapUp);
}

function onMapWheel(event) {
  event.preventDefault();
  const r = event.currentTarget.getBoundingClientRect();
  zoomMapAt(event.deltaY < 0 ? 1.25 : 0.8, event.clientX - r.left, event.clientY - r.top);
}

function onMapDown(event) {
  if (event.button !== 0 || event.target.closest(".map-zoom")) return;
  const pt = event.target.closest(".map-pt.mine");
  mapState.drag = {
    x: event.clientX, y: event.clientY, px: mapState.px, py: mapState.py, moved: false,
    point: pt && !mapState.place ? pt.dataset.id : null, el: pt
  };
  event.currentTarget.setPointerCapture(event.pointerId);
}

function onMapMove(event) {
  const d = mapState.drag;
  if (!d) return;
  const dx = event.clientX - d.x, dy = event.clientY - d.y;
  if (!d.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
  d.moved = true;
  if (d.point && d.el) {
    const f = mapFraction(event);
    d.el.style.left = (f.x * 100).toFixed(3) + "%";
    d.el.style.top = (f.y * 100).toFixed(3) + "%";
    d.to = f;
    return;
  }
  if (mapState.z > 1) {
    event.currentTarget.classList.add("panning");
    mapState.px = d.px + dx;
    mapState.py = d.py + dy;
    applyMapTransform();
  }
}

function onMapUp(event) {
  const d = mapState.drag;
  mapState.drag = null;
  event.currentTarget.classList.remove("panning");
  if (!d || event.type === "pointercancel") return;
  if (d.moved) {
    if (d.point && d.to) {
      const p = mapPoints("mine").find(function (x) { return x.id === d.point; });
      if (p) savePoint(Object.assign({}, p, { x: d.to.x, y: d.to.y }), "Mark moved.");
    }
    return;
  }
  // the frame holds the pointer capture, so the click lands on it: pick the mark here
  const ptEl = event.target.closest(".map-pt");
  if (ptEl && !mapState.place) {
    pickMapPoint(ptEl.dataset.layer, ptEl.dataset.id);
    return;
  }
  if (mapState.place) {
    const f = mapFraction(event);
    const p = { cat: mapState.place, x: f.x, y: f.y };
    if (mapState.ctx && mapState.ctx.map === mapState.sel) p.match = mapState.ctx.match;
    savePoint(p, null, true);
  } else if (mapState.selPt) {
    mapState.selPt = null;
    refreshMapPoints();
    refreshMapRail();
  }
}

function pickMapPoint(layer, id) {
  mapState.selPt = { layer: layer, id: id };
  refreshMapPoints();
  refreshMapRail();
}

/* ---------- saving ---------- */

async function savePoint(point, message, isNew) {
  let res;
  try {
    res = await requestJson("/api/map-point", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ map: mapState.sel, point: point })
    });
  } catch (e) {
    toast("Could not save the mark: " + (e && e.message ? e.message : "no answer"));
    refreshMapPoints();
    return;
  }
  const saved = res.point;
  const mine = mapPoints("mine");
  const i = mine.findIndex(function (x) { return x.id === saved.id; });
  if (i >= 0) mine[i] = saved;
  else mine.push(saved);
  mapState.selPt = { layer: "mine", id: saved.id };
  syncMapCount();
  refreshMapPoints();
  refreshMapRail();
  if (isNew) {
    const input = document.querySelector("input[data-map-label]");
    if (input) input.focus();
  }
  if (message) toast(message);
}

async function deleteSelectedPoint() {
  const p = selectedPoint();
  if (!p || mapState.selPt.layer !== "mine") return;
  try {
    await requestJson("/api/map-point", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ map: mapState.sel, delete: p.id })
    });
  } catch (e) {
    toast("Could not delete the mark.");
    return;
  }
  mapState.detail.mine = mapPoints("mine").filter(function (x) { return x.id !== p.id; });
  mapState.selPt = null;
  syncMapCount();
  refreshMapPoints();
  refreshMapRail();
  toast("Mark deleted.");
}

function syncMapCount() {
  const m = currentMapInfo();
  if (m) m.mine = mapPoints("mine").length;
  const ledger = document.querySelector(".map-ledger");
  if (ledger && mapState.info) ledger.innerHTML = mapLedgerHtml(mapState.info);
}

function setMapPlace(cat) {
  mapState.place = mapState.place === cat ? null : cat;
  if (mapState.place) mapState.selPt = null;
  const stage = document.getElementById("mapStage");
  const m = currentMapInfo();
  if (stage && m) {
    stage.innerHTML = mapSheetHtml(m);
    applyMapTransform();
    bindMapSheet();
  }
  refreshMapRail();
}

function exportMapPoints() {
  const list = (mapState.detail && mapState.detail.export) || [];
  const fresh = mapPoints("mine").filter(function (p) { return p.cat !== "fight"; }).map(function (p) {
    const o = { id: p.id, cat: p.cat, x: p.x, y: p.y };
    if (p.label) o.label = p.label;
    return o;
  });
  const out = fresh.length ? fresh : list;
  if (!out.length) {
    toast("Only fights are marked here, and fights stay private.");
    return;
  }
  copyText(JSON.stringify(out, null, 1), "Copied " + out.length + " " + plural(out.length, "mark") +
    " for the shared file (no fights, matches or dates).");
}

async function startMapDownload() {
  try {
    const res = await requestJson("/api/maps/download", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    mapState.info.download = res.download;
  } catch (_) {
    toast("Could not start the download.");
    return;
  }
  renderMap();
  const poll = async function () {
    if (state.view !== "map") return;
    try {
      mapState.info = await requestJson("/api/maps");
    } catch (_) {
      return;
    }
    const dl = mapState.info.download;
    if (dl && dl.running) {
      setTimeout(poll, 1500);
      return;
    }
    renderMap();
    if (dl && !dl.error) toast("Maps downloaded.");
  };
  setTimeout(poll, 1500);
}

async function openMapLink(key) {
  try {
    await requestJson("/api/link", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: key }) });
  } catch (_) {
    toast("Could not open the browser.");
  }
}

/* inputs in the Selected panel: the name saves on Enter or when the field loses focus */
function handleMapChange(target) {
  if (!target.closest || !target.closest("#mapView")) return false;
  const p = selectedPoint();
  if (target.matches("[data-map-layer]")) {
    mapState.layers[target.dataset.mapLayer] = target.checked;
    if (mapState.selPt && !mapState.layers[mapState.selPt.layer]) mapState.selPt = null;
    refreshMapPoints();
    refreshMapRail();
    return true;
  }
  if (!p || mapState.selPt.layer !== "mine") return false;
  if (target.matches("input[data-map-label]")) {
    const label = target.value.trim();
    if (label !== (p.label || "")) savePoint(Object.assign({}, p, { label: label }));
    return true;
  }
  if (target.matches("select[data-map-cat]")) {
    savePoint(Object.assign({}, p, { cat: target.value }));
    return true;
  }
  return false;
}

/* keys while the Map tab is open: Esc stops placing or clears the selection, Del deletes */
function handleMapKey(event) {
  if (state.view !== "map") return false;
  if (event.key === "Escape" && (mapState.place || mapState.selPt)) {
    if (mapState.place) setMapPlace(mapState.place);
    else {
      mapState.selPt = null;
      refreshMapPoints();
      refreshMapRail();
    }
    return true;
  }
  if (event.key === "Delete" && mapState.selPt && mapState.selPt.layer === "mine") {
    deleteSelectedPoint();
    return true;
  }
  if (event.key === "+" || event.key === "=" || event.key === "-") {
    mapZoomButton(event.key === "-" ? -1 : 1);
    return true;
  }
  return false;
}
