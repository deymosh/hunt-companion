/* Loadouts tab: requisition slips, loadouts per night and price changes. */
"use strict";

/* ---------- loadouts ---------- */
/* A loadout is a requisition slip: two weapons, four tools, four consumables, priced from the
   wiki's item data. Tag it on a night to see what that night cost per match and per kill. */

const LO_SLOTS = [["weapon", "Weapons", 2], ["tool", "Tools", 4], ["consumable", "Consumables", 4]];
const lo = { data: null, loadouts: [], nights: {}, sel: null, draft: null, dirty: false, loading: false };

function loEmptyDraft() {
  return { id: null, name: "", quartermaster: false, slots: { weapon: ["", ""], tool: ["", "", "", ""], consumable: ["", "", "", ""] } };
}

function loItem(id) {
  return id && lo.byId ? lo.byId[id] || null : null;
}

function loDraftFrom(l) {
  const d = loEmptyDraft();
  d.id = l.id;
  d.name = l.name;
  d.quartermaster = !!l.quartermaster;
  const fill = { weapon: 0, tool: 0, consumable: 0 };
  (l.items || []).forEach(function (id) {
    const it = loItem(id);
    if (!it || fill[it.category] === undefined || fill[it.category] >= d.slots[it.category].length) return;
    d.slots[it.category][fill[it.category]++] = id;
  });
  return d;
}

function loCost(ids) {
  return ids.reduce(function (sum, id) {
    const it = loItem(id);
    return sum + (it && typeof it.price === "number" ? it.price : 0);
  }, 0);
}

function loDraftIds(d) {
  return LO_SLOTS.reduce(function (acc, s) {
    return acc.concat(d.slots[s[0]].filter(Boolean));
  }, []);
}

function loChanged(id) {
  const ch = lo.data && lo.data.price_changes ? lo.data.price_changes.items || [] : [];
  return ch.find(function (c) { return c.id === id; }) || null;
}

async function loadLoadouts() {
  if (!lo.data) els.loadoutsView.innerHTML = pageSkeleton("Loadouts");
  lo.loading = true;
  try {
    const res = await Promise.all([requestJson("/api/items"), requestJson("/api/loadouts"),
      state.matchesLoaded ? Promise.resolve(state.matches) : requestJson("/api/matches").catch(function () { return null; })]);
    lo.data = res[0] || { items: [] };
    lo.byId = {};
    (lo.data.items || []).forEach(function (it) { lo.byId[it.id] = it; });
    lo.loadouts = (res[1] && res[1].loadouts) || [];
    lo.nights = (res[1] && res[1].nights) || {};
    if (res[2] && Array.isArray(res[2].matches)) {
      state.matches = res[2];
      state.matchesLoaded = true;
    }
  } catch (e) {
    lo.data = lo.data || { items: [], error: true };
  }
  lo.loading = false;
  if (!lo.draft) {
    const first = lo.loadouts[0];
    lo.sel = first ? first.id : null;
    lo.draft = first ? loDraftFrom(first) : loEmptyDraft();
    lo.dirty = false;
  }
  renderLoadouts();
}

function loWeaponOptions(cur, maxSlot) {
  const groups = {};
  (lo.data.items || []).forEach(function (it) {
    if (it.category !== "weapon") return;
    if (maxSlot && it.slot && it.slot > maxSlot && it.id !== cur) return;
    const g = it.type ? it.type.charAt(0).toUpperCase() + it.type.slice(1) : "Other";
    (groups[g] = groups[g] || []).push(it);
  });
  return Object.keys(groups).sort().map(function (g) {
    return '<optgroup label="' + escapeHtml(g) + '">' + groups[g].map(function (it) {
      return '<option value="' + escapeHtml(it.id) + '"' + (it.id === cur ? " selected" : "") + ">" +
        escapeHtml(it.name + " ($" + it.price + (it.slot ? ", size " + it.slot : "") + ")") + "</option>";
    }).join("") + "</optgroup>";
  }).join("");
}

function loPlainOptions(cat, cur, taken) {
  return (lo.data.items || []).filter(function (it) {
    return it.category === cat && (it.id === cur || taken.indexOf(it.id) === -1);
  }).map(function (it) {
    return '<option value="' + escapeHtml(it.id) + '"' + (it.id === cur ? " selected" : "") + ">" +
      escapeHtml(it.name + " ($" + it.price + ")") + "</option>";
  }).join("");
}

function loSlotRow(cat, i, label) {
  const d = lo.draft;
  const cur = d.slots[cat][i];
  let opts;
  if (cat === "weapon") {
    const other = loItem(d.slots.weapon[1 - i]);
    const budget = d.quartermaster ? 5 : 4;
    const maxSlot = other && other.slot ? Math.min(3, budget - other.slot) : 3;
    opts = loWeaponOptions(cur, maxSlot);
  } else {
    opts = loPlainOptions(cat, cur, d.slots[cat].filter(function (x, j) { return j !== i && x; }));
  }
  const it = loItem(cur);
  const ch = cur ? loChanged(cur) : null;
  return (
    '<div class="lo-line">' +
    '<span class="lo-line-label">' + escapeHtml(label) + "</span>" +
    '<div class="select-wrap"><select data-lo-slot="' + cat + ":" + i + '" aria-label="' + escapeHtml(label) + '">' +
    '<option value="">Empty</option>' + opts + "</select></div>" +
    '<span class="lo-leader" aria-hidden="true"></span>' +
    '<span class="lo-price' + (ch ? " changed" : "") + '"' +
    (ch ? ' title="' + escapeHtml("Was $" + ch.old + " before the last update") + '"' : "") + ">" +
    (it ? "$" + formatInt(it.price) : "") + "</span></div>"
  );
}

function loNightsHtml(sessions) {
  const recent = sessions.slice(-10).reverse();
  if (!recent.length) {
    return '<p class="lo-muted">Nights show up here once Game.log has matches.</p>';
  }
  const opts = function (night) {
    const cur = lo.nights[night] || "";
    return '<option value="">No loadout</option>' + lo.loadouts.map(function (l) {
      return '<option value="' + escapeHtml(l.id) + '"' + (l.id === cur ? " selected" : "") + ">" + escapeHtml(l.name) + "</option>";
    }).join("");
  };
  return '<ol class="lo-nights">' + recent.map(function (s) {
    const l = lo.loadouts.find(function (x) { return x.id === lo.nights[s.night]; });
    const cost = l ? loCost(l.items) : 0;
    const spent = cost * s.matches;
    const sums = l
      ? '<span class="lo-night-sum"><b>$' + formatInt(spent) + "</b> for " + formatInt(s.matches) + " " +
        plural(s.matches, "match", "matches") +
        (s.kills ? ", $" + formatInt(Math.round(spent / s.kills)) + " per kill" : ", no kills on clip") + "</span>"
      : '<span class="lo-night-sum lo-muted">' + formatInt(s.matches) + " " + plural(s.matches, "match", "matches") +
        (s.kills || s.deaths ? ", " + s.kills + " K / " + s.deaths + " D" : "") + "</span>";
    return '<li class="lo-night"><span class="lo-night-date">' + escapeHtml(nightLabel(s.night)) + "</span>" +
      '<div class="select-wrap"><select data-lo-night="' + escapeHtml(s.night) + '" aria-label="Loadout on ' +
      escapeHtml(nightLabel(s.night)) + '">' + opts(s.night) + "</select></div>" + sums + "</li>";
  }).join("") + "</ol>";
}

function renderLoadouts() {
  if (!els.loadoutsView) return;
  const data = lo.data || { items: [] };
  const head =
    '<div class="page-head"><div><h1>Loadouts</h1><p>What a night of Hunt costs you. Build a loadout from current shop prices, ' +
    "then tag the nights you played it. Ammo upgrades and traits aren't counted.</p></div>" +
    '<div class="page-actions"><button type="button" class="btn btn-primary btn-sm" data-action="lo-new">New loadout</button></div></div>';
  if (!data.items || !data.items.length) {
    els.loadoutsView.innerHTML = head +
      '<section class="panel"><div class="music-empty"><span></span><div><h2>No item prices yet</h2>' +
      "<p>Item prices come from the Hunt wiki. Run <code>tools\\hunt_items.py</code> once to fetch them " +
      "(setup.ps1 does this for you).</p></div></div></section>";
    return;
  }
  const d = lo.draft || loEmptyDraft();
  const ids = loDraftIds(d);
  const total = loCost(ids);
  const list = lo.loadouts.length
    ? lo.loadouts.map(function (l) {
        const nights = Object.keys(lo.nights).filter(function (n) { return lo.nights[n] === l.id; }).length;
        const stale = l.items.some(function (id) { return loChanged(id); });
        return '<button type="button" class="lo-item' + (l.id === lo.sel ? " active" : "") + '" data-action="lo-select" data-id="' +
          escapeHtml(l.id) + '"><span class="lo-item-name">' + escapeHtml(l.name) + "</span>" +
          '<span class="lo-item-cost">$' + formatInt(loCost(l.items)) + "</span>" +
          '<span class="lo-item-sub">' + (nights ? nights + " " + plural(nights, "night") : "not tagged yet") +
          (stale ? ", prices changed" : "") + "</span></button>";
      }).join("")
    : '<p class="lo-muted">Nothing saved yet. Fill in the slip and save it.</p>';

  const slip =
    '<section class="panel lo-slip" aria-label="Loadout">' +
    '<div class="lo-slip-head"><input class="lo-name" type="text" maxlength="60" placeholder="Name this loadout" value="' +
    escapeHtml(d.name) + '" data-lo-name aria-label="Loadout name">' +
    '<div class="lo-total"><span class="lo-total-label">Total</span><span class="lo-total-value">$' + formatInt(total) + "</span></div></div>" +
    LO_SLOTS.map(function (s) {
      let rows = "";
      for (let i = 0; i < s[2]; i++) {
        rows += loSlotRow(s[0], i, s[0] === "weapon" ? (i ? "Secondary" : "Primary") : s[1].replace(/s$/, "") + " " + (i + 1));
      }
      const sub = loCost(d.slots[s[0]].filter(Boolean));
      return '<div class="lo-group"><div class="lo-group-head"><h3>' + s[1] + "</h3><span>$" + formatInt(sub) + "</span></div>" + rows +
        (s[0] === "weapon"
          ? '<label class="lo-check"><input type="checkbox" data-lo-qm' + (d.quartermaster ? " checked" : "") +
            "> Quartermaster (a large and a medium weapon)</label>"
          : "") + "</div>";
    }).join("") +
    '<div class="lo-actions"><button type="button" class="btn btn-primary btn-sm" data-action="lo-save"' +
    (ids.length ? "" : " disabled") + ">" + (d.id ? "Save changes" : "Save loadout") + "</button>" +
    (d.id ? '<button type="button" class="btn btn-ghost btn-sm" data-action="lo-delete">Delete</button>' : "") +
    (lo.dirty ? '<span class="lo-muted">Not saved</span>' : "") + "</div></section>";

  const ch = data.price_changes && data.price_changes.items ? data.price_changes.items : [];
  const changes = ch.length
    ? '<section class="panel lo-changes"><div class="panel-head"><h2>Prices changed</h2><span class="chip">since ' +
      escapeHtml(data.price_changes.since || "the last check") + "</span></div><ul>" +
      ch.slice(0, 12).map(function (c) {
        return "<li><span>" + escapeHtml(c.name) + "</span><span>" +
          (c.old == null ? "new, $" + c.new : c.new == null ? "removed" : "$" + c.old + " to $" + c.new) + "</span></li>";
      }).join("") + (ch.length > 12 ? "<li><span>and " + (ch.length - 12) + " more</span></li>" : "") + "</ul></section>"
    : "";

  const sessions = state.matches && Array.isArray(state.matches.sessions) ? state.matches.sessions : [];
  els.loadoutsView.innerHTML =
    head +
    '<div class="lo-layout">' +
    '<section class="panel lo-list"><div class="panel-head"><h2>Saved</h2><span class="chip">' + lo.loadouts.length + "</span></div>" +
    '<div class="lo-list-body">' + list + "</div></section>" +
    slip +
    '<div class="lo-side"><section class="panel"><div class="panel-head"><h2>Nights</h2><span class="chip">if bought every match</span></div>' +
    loNightsHtml(sessions) + "</section>" + changes + "</div></div>" +
    '<p class="lo-credit">' + escapeHtml(data.attribution || "") +
    (data.game_version ? " Prices for game version " + escapeHtml(data.game_version) + "." : "") + "</p>";
}

function loSetDraft(fn) {
  fn(lo.draft);
  lo.dirty = true;
  renderLoadouts();
}

async function loSave() {
  const d = lo.draft;
  try {
    const res = await requestJson("/api/loadout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ loadout: { id: d.id, name: d.name.trim() || "Loadout", items: loDraftIds(d), quartermaster: d.quartermaster } })
    });
    const saved = res.loadout;
    const i = lo.loadouts.findIndex(function (x) { return x.id === saved.id; });
    if (i >= 0) lo.loadouts[i] = saved; else lo.loadouts.push(saved);
    lo.sel = saved.id;
    lo.draft = loDraftFrom(saved);
    lo.dirty = false;
    toast("Saved " + saved.name + ".");
  } catch (e) {
    toast("Could not save the loadout: " + (e && e.message ? e.message : "no answer"));
  }
  renderLoadouts();
}

async function loDelete() {
  const d = lo.draft;
  if (!d.id || !window.confirm("Delete " + (d.name || "this loadout") + "? Nights tagged with it lose the tag.")) return;
  try {
    await requestJson("/api/loadout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ delete: d.id }) });
  } catch (e) {
    toast("Could not delete the loadout.");
    return;
  }
  lo.loadouts = lo.loadouts.filter(function (x) { return x.id !== d.id; });
  Object.keys(lo.nights).forEach(function (n) { if (lo.nights[n] === d.id) delete lo.nights[n]; });
  lo.sel = lo.loadouts[0] ? lo.loadouts[0].id : null;
  lo.draft = lo.loadouts[0] ? loDraftFrom(lo.loadouts[0]) : loEmptyDraft();
  lo.dirty = false;
  renderLoadouts();
}

function loSelect(id) {
  if (lo.dirty && !window.confirm("Drop the unsaved changes to this loadout?")) return;
  const l = lo.loadouts.find(function (x) { return x.id === id; });
  lo.sel = l ? l.id : null;
  lo.draft = l ? loDraftFrom(l) : loEmptyDraft();
  lo.dirty = false;
  renderLoadouts();
}

async function loSetNight(night, id) {
  if (id) lo.nights[night] = id; else delete lo.nights[night];
  renderLoadouts();
  try {
    await requestJson("/api/night-loadout", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ night: night, loadout: id || null }) });
  } catch (e) {
    toast("Could not save the night's loadout.");
  }
}

/* lo-change: selects and the checkbox in the Loadouts view; returns true when handled */
function handleLoadoutChange(t) {
  if (t.matches("select[data-lo-slot]")) {
    const parts = t.dataset.loSlot.split(":");
    loSetDraft(function (d) { d.slots[parts[0]][Number(parts[1])] = t.value; });
    return true;
  }
  if (t.matches("input[data-lo-qm]")) {
    loSetDraft(function (d) { d.quartermaster = t.checked; });
    return true;
  }
  if (t.matches("select[data-lo-night]")) {
    loSetNight(t.dataset.loNight, t.value);
    return true;
  }
  if (t.matches("select[data-fight-weapon]")) {
    setFightWeapon(t.value);
    return true;
  }
  return false;
}

/* weapon a fight was won with (Clips view header) */
async function ensureItems() {
  if (lo.data) return;
  try {
    lo.data = await requestJson("/api/items");
    lo.byId = {};
    (lo.data.items || []).forEach(function (it) { lo.byId[it.id] = it; });
  } catch (e) {
    lo.data = null;
  }
}

function fightWeaponHtml(group) {
  if (!lo.data || !(lo.data.items || []).length) return "";
  if (!group.kills) return "";
  return '<label class="fight-weapon"><span>Weapon</span><div class="select-wrap"><select data-fight-weapon aria-label="Weapon used in this fight">' +
    '<option value="">Not set</option>' + loWeaponOptions(group.weapon || "", 0) + "</select></div></label>";
}

async function setFightWeapon(id) {
  const g = currentGroup();
  if (!g) return;
  g.weapon = id || null;
  try {
    await requestJson("/api/fight-weapon", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: g.id, weapon: id || null }) });
  } catch (e) {
    toast("Could not save the weapon.");
  }
}
