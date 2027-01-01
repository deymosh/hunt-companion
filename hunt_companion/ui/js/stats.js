/* Stats tab: totals, per-map numbers, nights, the K/D trend and the match history. */
"use strict";

function stopStatsPoll() {
  if (polls.statsTimer) {
    window.clearTimeout(polls.statsTimer);
    polls.statsTimer = null;
  }
}

function scheduleStatsPoll(delay) {
  stopStatsPoll();
  if (state.view !== "stats") return;
  polls.statsTimer = window.setTimeout(function () {
    polls.statsTimer = null;
    fetchMatches();
  }, pollDelay(delay));
}

async function fetchMatches() {
  if (state.view !== "stats") return;
  if (polls.statsInFlight) {
    polls.statsAgain = true;
    return;
  }
  if (!state.matchesLoaded) {
    polls.statsFail = false;
    renderStats();
    updateConn();
  }
  polls.statsInFlight = true;
  try {
    const data = await requestJson("/api/matches", { timeout: 180000 });
    if (!data || typeof data !== "object" || !Array.isArray(data.matches)) {
      throw new Error("Bad matches response");
    }
    state.matches = data;
    state.matchesLoaded = true;
    state.statsUpdated = Date.now();
    polls.statsFail = false;
  } catch (_) {
    polls.statsFail = true;
  } finally {
    polls.statsInFlight = false;
    if (state.view === "stats") {
      renderStats();
      if (polls.statsAgain) {
        polls.statsAgain = false;
        scheduleStatsPoll(150);
      } else {
        scheduleStatsPoll(60000);
      }
    }
    updateConn();
  }
}

function num(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
}

function maybeNum(value) {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function formatInt(value) {
  return Math.round(num(value)).toLocaleString("en-US");
}

function dateKeyLocal(date) {
  return (
    date.getFullYear() +
    "-" +
    pad2(date.getMonth() + 1) +
    "-" +
    pad2(date.getDate())
  );
}

function formatDayLabel(date) {
  return date.getDate() + " " + MONTHS_SHORT[date.getMonth()];
}

function formatStatsMinutes(value) {
  const n = maybeNum(value);
  if (n === null) return "—";
  if (n >= 60) {
    const hours = Math.floor(n / 60);
    const minutes = Math.round(n % 60);
    return hours + " h" + (minutes ? " " + minutes + " min" : "");
  }
  return Math.round(n) + " min";
}

function formatShare(share) {
  if (share === null || !Number.isFinite(share)) return "—";
  return (share > 0 && share < 10 ? share.toFixed(1) : String(Math.round(share))) + "%";
}

function formatRate(extracted, died) {
  const total = extracted + died;
  return total ? Math.round((extracted / total) * 100) + "%" : "—";
}

function rateCell(extracted, died) {
  const total = extracted + died;
  if (!total) return '<span class="muted-dash">—</span>';
  return '<span class="ext-rate" title="' + escapeHtml(extracted + " of " + total + " finished matches") + '">' +
    formatRate(extracted, died) + "</span>";
}

const OUTCOMES = {
  extracted: { label: "Extracted", tip: "The mission ended with you out alive" },
  died: { label: "Died", tip: "You left the match after dying" },
  left: { label: "Left", tip: "You left the match alive, without extracting" }
};

function outcomeHtml(match) {
  const o = OUTCOMES[match.outcome];
  if (!o) {
    return '<div class="match-outcome" title="Unknown: the match has no clear end in Game.log">' +
      '<span class="muted-dash">—</span></div>';
  }
  return '<div class="match-outcome ' + match.outcome + '" title="' + escapeHtml(o.tip) + '">' + o.label + "</div>";
}

function groupChipLabel(id) {
  const text = String(id == null ? "" : id);
  const match = /_(\d{2})(\d{2})(?:\d{2})?_(kill|death)\b/.exec(text);
  if (match) return match[1] + ":" + match[2] + " " + match[3];
  return text.length > 18 ? "…" + text.slice(-17) : text;
}

// A failed join or a visit to the shooting range: listed, never counted (gamelog.NOT_PLAYED).
function notPlayed(match) {
  return match.kind === "aborted" || match.kind === "range";
}

const MODE_NAMES = {
  hunt: "Bounty Hunt", clash: "Bounty Clash", quickplay: "Quickplay", training: "Training", range: "Shooting range"
};

function buildStatsModel(data) {
  const matches = (Array.isArray(data.matches) ? data.matches : []).filter(function (match) {
    return match && typeof match === "object";
  });
  const totals = data.totals && typeof data.totals === "object" ? data.totals : {};
  const cutoff = parseIso(data.clips_since);
  const cutoffLabel = cutoff ? formatDateLong(data.clips_since) : "";

  let totalMatches = maybeNum(totals.matches);
  if (totalMatches === null) totalMatches = matches.length;
  let totalMinutes = maybeNum(totals.minutes);
  if (totalMinutes === null) {
    totalMinutes = matches.reduce(function (sum, match) {
      return sum + (maybeNum(match.minutes) || 0);
    }, 0);
  }
  let kills = maybeNum(totals.kills);
  if (kills === null) {
    kills = matches.reduce(function (sum, match) {
      return sum + num(match.kills);
    }, 0);
  }
  let deaths = maybeNum(totals.deaths);
  if (deaths === null) {
    deaths = matches.reduce(function (sum, match) {
      return sum + num(match.deaths);
    }, 0);
  }

  let clipKills = 0;
  let clipDeaths = 0;
  matches.forEach(function (match) {
    const start = parseIso(match.start);
    if (match.captured !== false && (!cutoff || (start && start.getTime() >= cutoff.getTime()))) {
      clipKills += num(match.kills);
      clipDeaths += num(match.deaths);
    }
  });
  const kd = clipDeaths > 0 ? clipKills / clipDeaths : null;

  // Extracted or died, from how each match ended in Game.log (see Match.outcome); unknown ones stay out.
  let extracted = 0;
  let died = 0;
  matches.forEach(function (match) {
    if (match.outcome === "extracted") extracted += 1;
    else if (match.outcome === "died") died += 1;
  });

  let durationSum = 0;
  let durationCount = 0;
  matches.forEach(function (match) {
    const minutes = maybeNum(match.minutes);
    if (minutes !== null && !notPlayed(match)) {
      durationSum += minutes;
      durationCount += 1;
    }
  });
  const averageMinutes = durationCount
    ? durationSum / durationCount
    : totalMatches
      ? totalMinutes / totalMatches
      : null;

  // Kills and deaths per map count only matches since clip capture began (map_kd from the server):
  // deaths exist only in clips, so older matches would add kills without deaths.
  const mapKd = data.map_kd && typeof data.map_kd === "object" && data.map_kd.maps ? data.map_kd.maps : null;
  const mapSummary = data.map_summary && typeof data.map_summary === "object" ? data.map_summary : {};
  const mapEntries = new Map();
  matches.forEach(function (match) {
    if (notPlayed(match)) return;
    const name = String(match.map_name || match.map || "Unknown");
    let entry = mapEntries.get(name);
    if (!entry) {
      const kd = mapKd && mapKd[name] ? mapKd[name] : null;
      const money = mapSummary[name] && mapSummary[name].dollars ? mapSummary[name].dollars : null;
      entry = {
        name: name, matches: 0, minutes: 0, kills: 0, deaths: 0, extracted: 0, died: 0,
        kdMatches: kd ? num(kd.matches) : 0,
        dollars: money ? maybeNum(money.per_match) : null,
        dollarsN: money ? num(money.n) : 0
      };
      if (kd) {
        entry.kills = num(kd.kills);
        entry.deaths = num(kd.deaths);
      }
      mapEntries.set(name, entry);
    }
    entry.matches += 1;
    const minutes = maybeNum(match.minutes);
    if (minutes !== null) entry.minutes += minutes;
    if (!mapKd) {
      entry.kills += num(match.kills);
      entry.deaths += num(match.deaths);
    }
    if (match.outcome === "extracted") entry.extracted += 1;
    else if (match.outcome === "died") entry.died += 1;
  });
  const totalMaps = totals.maps && typeof totals.maps === "object" ? totals.maps : {};
  Object.keys(totalMaps).forEach(function (name) {
    if (mapEntries.has(name)) return;
    const raw = totalMaps[name] && typeof totalMaps[name] === "object" ? totalMaps[name] : {};
    mapEntries.set(name, {
      name: name,
      matches: num(raw.matches),
      minutes: 0,
      kills: num(raw.kills),
      deaths: num(raw.deaths),
      extracted: num(raw.extracted),
      died: num(raw.died)
    });
  });
  const mapMinutesTotal = Array.from(mapEntries.values()).reduce(function (sum, entry) {
    return sum + entry.minutes;
  }, 0);
  const maps = Array.from(mapEntries.values())
    .map(function (entry) {
      return Object.assign({}, entry, {
        share: mapMinutesTotal > 0 ? (entry.minutes / mapMinutesTotal) * 100 : null
      });
    })
    .sort(function (a, b) {
      return b.minutes - a.minutes || b.matches - a.matches;
    });

  // The same columns per game mode, from the server's mode_* counts.
  const modeKd = data.mode_kd && data.mode_kd.maps ? data.mode_kd.maps : {};
  const modes = Object.entries(data.modes && typeof data.modes === "object" ? data.modes : {})
    .map(function (pair) {
      const key = pair[0], raw = pair[1];
      const kd = modeKd[key] || {};
      const money = data.mode_summary && data.mode_summary[key] ? data.mode_summary[key].dollars : null;
      return {
        name: MODE_NAMES[key] || key, matches: num(raw.matches), minutes: num(raw.minutes),
        extracted: num(raw.extracted), died: num(raw.died),
        kills: num(kd.kills), deaths: num(kd.deaths), kdMatches: num(kd.matches),
        dollars: money ? maybeNum(money.per_match) : null, dollarsN: money ? num(money.n) : 0,
        share: mapMinutesTotal > 0 ? (num(raw.minutes) / mapMinutesTotal) * 100 : null
      };
    })
    .sort(function (a, b) { return b.matches - a.matches; });

  const today = new Date(Date.now() - NIGHT_START_H * 3600000); // tonight's session
  today.setHours(0, 0, 0, 0);
  const days = [];
  for (let offset = 29; offset >= 0; offset -= 1) {
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - offset);
    days.push({
      key: dateKeyLocal(date),
      date: date,
      count: 0,
      isToday: offset === 0
    });
  }
  const dayMap = new Map();
  days.forEach(function (day) {
    dayMap.set(day.key, day);
  });
  matches.forEach(function (match) {
    const start = parseIso(match.start);
    if (!start || notPlayed(match)) return;
    // a "night" runs 06:00 to 06:00, so a session past midnight counts once
    const night = new Date(start.getTime() - NIGHT_START_H * 3600000);
    const day = dayMap.get(dateKeyLocal(night));
    if (day) day.count += 1;
  });
  const maxDay = days.reduce(function (max, day) {
    return Math.max(max, day.count);
  }, 0);
  const chartTotal = days.reduce(function (sum, day) {
    return sum + day.count;
  }, 0);

  const sessions = (Array.isArray(data.sessions) ? data.sessions : [])
    .filter(function (session) {
      return session && typeof session === "object" && typeof session.night === "string";
    })
    .map(function (session) {
      return {
        night: session.night,
        matches: num(session.matches),
        kills: num(session.kills),
        deaths: num(session.deaths),
        minutes: maybeNum(session.minutes) || 0,
        kd: maybeNum(session.kd),
        extracted: num(session.extracted),
        died: num(session.died),
        summaries: num(session.summaries),
        dollars: num(session.dollars),
        xp: num(session.xp),
        maps: Array.isArray(session.maps) ? session.maps.filter(function (m) { return typeof m === "string"; }) : []
      };
    })
    .sort(function (a, b) {
      return a.night < b.night ? -1 : a.night > b.night ? 1 : 0;
    });

  const trend = (Array.isArray(data.extraction_trend) ? data.extraction_trend : [])
    .filter(function (n) {
      return n && typeof n.night === "string" && maybeNum(n.rolling) !== null;
    });

  return {
    coverage: data.coverage && typeof data.coverage === "object" ? data.coverage : {},
    summaryStats: data.summary_stats && typeof data.summary_stats === "object" ? data.summary_stats : {},
    trend: trend,
    extractWindow: num(data.extract_window) || 30,
    matches: matches,
    matchCount: totalMatches,
    totalMinutes: totalMinutes,
    kills: kills,
    deaths: deaths,
    kd: kd,
    extracted: extracted,
    died: died,
    cutoff: cutoff,
    cutoffLabel: cutoffLabel,
    averageMinutes: averageMinutes,
    maps: maps,
    modes: modes,
    waits: data.waits && typeof data.waits === "object" ? data.waits : null,
    records: data.records && typeof data.records === "object" ? data.records : null,
    steamMinutes: maybeNum(data.steam_minutes),
    days: days,
    maxDay: maxDay,
    chartTotal: chartTotal,
    sessions: sessions,
    note: data.note
  };
}

function statTile(label, value, sub, className) {
  return (
    '<div class="stat-tile ' +
    (className || "") +
    '">' +
    '<span class="stat-label">' +
    escapeHtml(label) +
    "</span>" +
    '<span class="stat-value">' +
    escapeHtml(value) +
    "</span>" +
    '<span class="stat-sub">' +
    escapeHtml(sub) +
    "</span></div>"
  );
}

// "since 8 Dec" from an ISO time, "" when the source has no data yet.
function sinceText(iso) {
  const d = parseIso(iso);
  return d ? "since " + formatDayLabel(d) : "";
}

function statsTilesHtml(model) {
  const kdText = model.kd === null ? "—" : model.kd.toFixed(2);
  const logSince = sinceText(model.coverage.gamelog_since);
  const clipSince = model.cutoff ? clipsSpan(model.coverage) : "";
  const clipSub = clipSince ? "clips " + clipSince : "no clips yet";
  return (
    statTile("Matches played", formatInt(model.matchCount), logSince ? "Game.log " + logSince : "Game.log", "") +
    statTile("Hours in matches", (model.totalMinutes / 60).toFixed(1) + " h",
      model.steamMinutes ? formatInt(model.steamMinutes / 60) + " h on Steam, menus included" : "Game.log " + logSince, "") +
    // summary screens add kills too, but they start after clip capture, so the clip date covers both
    statTile("Kills", formatInt(model.kills), clipSub, "kills") +
    statTile("Deaths", formatInt(model.deaths), clipSub, "deaths") +
    statTile("K/D", kdText, model.kd === null ? "no deaths in clip data" : clipSub, "kd") +
    statTile(
      "Extracted",
      formatRate(model.extracted, model.died),
      model.extracted + model.died
        ? formatInt(model.extracted) + " of " + formatInt(model.extracted + model.died) + ", Game.log"
        : "no finished matches",
      "extracted"
    ) +
    statTile("Avg match", formatStatsMinutes(model.averageMinutes), "length, Game.log", "")
  );
}

// "since 8 Dec", or "8 Dec to 17 Dec" when the newest clip is more than CLIPS_STALE_DAYS old: capture
// stopped (watcher or Highlights off) and the numbers no longer move.
const CLIPS_STALE_DAYS = 3;

function clipsSpan(coverage) {
  const last = parseIso(coverage.clips_until);
  const first = parseIso(coverage.clips_since);
  return first && last && Date.now() - last.getTime() > CLIPS_STALE_DAYS * 86400000
    ? formatDayLabel(first) + " to " + formatDayLabel(last)
    : sinceText(coverage.clips_since);
}

// One chip per data source: what it covers and since when. Every number on the page names one of these.
function statsSourcesHtml(model) {
  const c = model.coverage;
  const chip = function (name, n, since, tip) {
    const text = since
      ? name + ": " + formatInt(n) + " " + plural(num(n), "match", "matches") + " " + since
      : name + ": none yet";
    return '<span class="source-chip' + (since ? "" : " empty") + '" title="' + escapeHtml(tip) + '">' +
      escapeHtml(text) + "</span>";
  };
  return (
    '<div class="stats-sources">' +
    chip("Game.log", c.gamelog_matches, sinceText(c.gamelog_since),
      "Map, length and whether you extracted or died, for every match the game logged") +
    chip("Clips", c.clip_matches, clipsSpan(c),
      "Kills and deaths from NVIDIA highlight clips, since clip capture began") +
    chip("Summary screens", c.summary_matches, sinceText(c.summary_since),
      "XP, Hunt Dollars, bounty, monsters, Blood Bonds, event points and Judgment Marks read from the screen after each match") +
    "</div>"
  );
}

function statsMapTotal(maps, dollars, modeRows) {
  const sum = function (key) {
    return maps.reduce(function (n, entry) { return n + (Number(entry[key]) || 0); }, 0);
  };
  const kills = sum("kills"), deaths = sum("deaths");
  const money = dollars ? maybeNum(dollars.per_match) : null;
  return (
    '<tfoot><tr><td>All maps</td><td class="num">' + escapeHtml(formatInt(sum("matches"))) + "</td><td></td>" +
    '<td class="num">' + rateCell(sum("extracted"), sum("died")) + "</td>" +
    '<td class="num">' + escapeHtml(formatInt(kills)) + '</td><td class="num">' + escapeHtml(formatInt(deaths)) + "</td>" +
    '<td class="num"><span class="kd">' + (deaths ? (kills / deaths).toFixed(2) : kills ? "∞" : "—") + "</span></td>" +
    '<td class="num money">' + (money ? "$" + escapeHtml(formatInt(money)) : '<span class="muted-dash">—</span>') +
    "</td></tr>" + modeRows + "</tfoot>"
  );
}

function statsMapHtml(model) {
  const clipSince = clipsSpan(model.coverage);
  const rowsOf = function (entries) {
    return entries
        .map(function (entry) {
          const share = entry.share;
          const width = share === null ? 0 : Math.min(100, Math.max(0, share));
          return (
            "<tr>" +
            '<td><span class="map-name"><span>' +
            escapeHtml(entry.name) +
            "</span></span></td>" +
            '<td class="num">' +
            escapeHtml(formatInt(entry.matches)) +
            "</td>" +
            '<td class="share-cell"><span class="share-meter" aria-hidden="true"><span style="width:' +
            width.toFixed(1) +
            '%"></span></span><span class="share-pct">' +
            escapeHtml(formatShare(share)) +
            "</span></td>" +
            '<td class="num">' +
            rateCell(entry.extracted, entry.died) +
            "</td>" +
            '<td class="num">' +
            escapeHtml(formatInt(entry.kills)) +
            "</td>" +
            '<td class="num">' +
            escapeHtml(formatInt(entry.deaths)) +
            "</td>" +
            '<td class="num"><span class="kd" title="' +
            escapeHtml("Over " + entry.kdMatches + " " + plural(entry.kdMatches, "match", "matches") + " " + clipSince) +
            '">' +
            (entry.deaths ? (entry.kills / entry.deaths).toFixed(2) : entry.kills ? "∞" : "—") +
            "</span></td>" +
            '<td class="num money">' +
            (entry.dollars === null
              ? '<span class="muted-dash">—</span>'
              : '<span title="' + escapeHtml("Mean of " + entry.dollarsN + " summary " +
                  plural(entry.dollarsN, "screen")) + '">$' + escapeHtml(formatInt(entry.dollars)) + "</span>") +
            "</td></tr>"
          );
        })
        .join("");
  };
  const rows = model.maps.length
    ? rowsOf(model.maps)
    : '<tr><td class="map-empty" colspan="8">No map data yet.</td></tr>';

  return (
    '<section class="panel map-panel">' +
    '<div class="panel-head"><h2>By map</h2><span class="chip">' +
    escapeHtml(clipSince ? "kills and deaths " + clipSince : "share of time") + "</span></div>" +
    '<table class="map-table">' +
    "<thead><tr>" +
    "<th>Map</th>" +
    '<th class="num" title="Matches in Game.log">Matches</th>' +
    '<th title="Share of play time, Game.log">Share of time</th>' +
    '<th class="num" title="Share of finished matches you extracted from, Game.log">Extracted</th>' +
    '<th class="num" title="' + escapeHtml("Kills " + (clipSince || "") + ", from clips and summary screens") + '">Kills</th>' +
    '<th class="num" title="' + escapeHtml("Deaths " + (clipSince || "") + ", from clips") + '">Deaths</th>' +
    '<th class="num" title="' + escapeHtml("Kills per death over the matches " + (clipSince || "with clips")) + '">K/D</th>' +
    '<th class="num" title="Mean Hunt Dollars per match, from summary screens">$ / match</th>' +
    "</tr></thead>" +
    "<tbody>" +
    rows +
    "</tbody>" +
    (model.maps.length > 1 ? statsMapTotal(model.maps, model.summaryStats.dollars,
      model.modes.length > 1 ? rowsOf(model.modes).replace(/<tr>/g, '<tr class="mode-row">') : "") : "") +
    "</table>" +
    "</section>"
  );
}

// Summary-screen values in display order. Judgment Marks come last and quieter: few matches give any.
const LEDGER_ROWS = [
  { key: "dollars", label: "Hunt Dollars", money: true },
  { key: "xp", label: "XP", tip: "Total XP (hunter and bloodline) from the summary screen" },
  { key: "bounty", label: "Bounty" },
  { key: "monsters", label: "Monsters", tip: "Monsters killed" },
  { key: "blood_bonds", label: "Blood Bonds" },
  { key: "battle_pass", label: "Event points", tip: "Battle pass or event points" },
  { key: "judgment_marks", label: "Judgment Marks", minor: true }
];

function ledgerValue(value, row) {
  const n = maybeNum(value);
  if (n === null) return '<span class="muted-dash">—</span>';
  // Small means (Blood Bonds, Judgment Marks) keep one decimal; a rounded 0 would hide them.
  const text = Math.abs(n) < 10 && n % 1 !== 0 ? n.toFixed(1) : formatInt(n);
  return escapeHtml((row.money ? "$" : "") + text);
}

function statsLedgerHtml(model) {
  const s = model.summaryStats;
  const read = num(model.coverage.summary_matches);
  if (!read) return "";
  const rows = LEDGER_ROWS.map(function (row) {
    const v = s[row.key];
    if (!v || typeof v !== "object") return "";
    const n = num(v.n);
    const out = v.by_outcome || {};
    const ext = out.extracted || {}, died = out.died || {};
    const best = v.best && typeof v.best === "object" ? v.best : null;
    const bestWhen = best ? parseIso(best.start) : null;
    return (
      '<tr class="' + (row.minor ? "minor" : "") + (row.money ? " money-row" : "") + '">' +
      '<th scope="row"' + (row.tip ? ' title="' + escapeHtml(row.tip) + '"' : "") + ">" + escapeHtml(row.label) + "</th>" +
      '<td class="num lead">' + (n ? ledgerValue(v.per_match, row) : '<span class="muted-dash">—</span>') + "</td>" +
      '<td class="num">' + (n ? ledgerValue(v.per_hour, row) : '<span class="muted-dash">—</span>') + "</td>" +
      '<td class="num ext" title="' + escapeHtml("Mean over " + num(ext.n) + " extractions") + '">' +
      ledgerValue(ext.n ? ext.per_match : null, row) + '<span class="ledger-n">' + num(ext.n) + "</span></td>" +
      '<td class="num died" title="' + escapeHtml("Mean over " + num(died.n) + " deaths") + '">' +
      ledgerValue(died.n ? died.per_match : null, row) + '<span class="ledger-n">' + num(died.n) + "</span></td>" +
      '<td class="num">' + (n ? ledgerValue(v.total, row) : '<span class="muted-dash">—</span>') + "</td>" +
      '<td class="ledger-best">' +
      (best
        ? '<span class="num">' + ledgerValue(best.value, row) + '</span><span class="ledger-where">' +
          escapeHtml(String(best.map_name || "") + (bestWhen ? ", " + formatDayLabel(bestWhen) : "")) + "</span>"
        : '<span class="muted-dash">—</span>') +
      "</td>" +
      '<td class="ledger-cov">' + escapeHtml(n ? n + " " + plural(n, "match", "matches") + " " + sinceText(v.since) : "not read yet") +
      "</td></tr>"
    );
  }).join("");
  return (
    '<section class="panel ledger-panel">' +
    '<div class="panel-head"><h2>Earnings</h2><span class="chip">' +
    escapeHtml("summary screens, " + read + " " + plural(read, "match", "matches") + " " + sinceText(model.coverage.summary_since)) +
    "</span></div>" +
    '<table class="ledger-table">' +
    "<thead><tr><th></th>" +
    '<th class="num" title="Mean per match that read this value">Per match</th>' +
    '<th class="num" title="Total over the play time of those matches">Per hour</th>' +
    '<th class="num" title="Mean per match you extracted from; the small figure is how many">Extracted</th>' +
    '<th class="num" title="Mean per match you died in; the small figure is how many">Died</th>' +
    '<th class="num">Total</th>' +
    "<th>Best match</th>" +
    "<th>Read in</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table>" +
    '<p class="ledger-foot">Each value counts only the matches whose summary screen showed it. ' +
    "Means sharpen as more summaries come in.</p>" +
    "</section>"
  );
}

function statsChartHtml(model) {
  const bars = model.days
    .map(function (day) {
      const percent = model.maxDay > 0 ? (day.count / model.maxDay) * 100 : 0;
      const height = day.count > 0 ? Math.max(4, percent) : 0;
      const label =
        formatDateLong(day.key) + ": " + day.count + " " + plural(day.count, "match");
      return (
        '<div class="chart-col' +
        (day.isToday ? " today" : "") +
        '" title="' +
        escapeHtml(label) +
        '">' +
        '<span class="chart-bar' +
        (day.count ? "" : " zero") +
        '" style="height:' +
        (day.count ? height.toFixed(1) + "%" : "2px") +
        '"></span></div>'
      );
    })
    .join("");

  const axisLabels = [
    { index: 0, span: 7, text: formatDayLabel(model.days[0].date) },
    { index: 7, span: 7, text: formatDayLabel(model.days[7].date) },
    { index: 14, span: 7, text: formatDayLabel(model.days[14].date) },
    { index: 21, span: 7, text: formatDayLabel(model.days[21].date) },
    { index: 28, span: 2, text: formatDayLabel(model.days[29].date) }
  ];
  const axis = axisLabels
    .map(function (label) {
      return (
        '<span style="grid-column:' +
        (label.index + 1) +
        " / span " +
        label.span +
        '">' +
        escapeHtml(label.text) +
        "</span>"
      );
    })
    .join("");

  const chartLabel =
    model.chartTotal +
    " " +
    plural(model.chartTotal, "match", "matches") +
    " over the last 30 days; peak " +
    model.maxDay +
    " in a day.";

  return (
    '<section class="panel chart-panel">' +
    '<div class="panel-head"><h2>Matches per night</h2><span class="chip">last 30 nights, 06:00 to 06:00</span></div>' +
    '<div class="chart-body">' +
    '<div class="chart-y" aria-hidden="true"><span>' +
    escapeHtml(formatInt(model.maxDay)) +
    '</span><span>0</span></div>' +
    '<div class="chart-main">' +
    '<div class="chart-plot" role="img" aria-label="' +
    escapeHtml(chartLabel) +
    '">' +
    bars +
    "</div>" +
    '<div class="chart-axis" aria-hidden="true">' +
    axis +
    "</div>" +
    "</div></div>" +
    '<div class="chart-foot">' +
    escapeHtml(
      formatInt(model.chartTotal) +
        " " +
        plural(model.chartTotal, "match", "matches") +
        " in the last 30 nights"
    ) +
    "</div></section>"
  );
}

function nightLabel(key) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(key));
  if (!match) return String(key);
  const d = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return DAYS_SHORT[d.getDay()] + " " + d.getDate() + " " + MONTHS_SHORT[d.getMonth()];
}

// viewBox ~= rendered width, so labels and dots keep their CSS size instead of scaling with the panel.
// The Sessions panel spans the page (viewport minus page padding and panel insets); from 1000 px its
// two trends share the row.
function trendWidth() {
  const viewport = document.documentElement.clientWidth || 1000;
  const full = viewport - 76;
  return Math.round(Math.max(380, Math.min(1800, viewport >= 1000 ? (full - 28) / 2 : full)));
}

function kdTrendSvg(sessions) {
  const pts = sessions.slice(-14).map(function (s) {
    return { label: nightLabel(s.night), kd: s.kd, kills: s.kills, deaths: s.deaths };
  });
  const known = pts.filter(function (p) {
    return p.kd !== null;
  });
  if (known.length < 2) return "";
  const top = Math.max(2, Math.ceil(Math.max.apply(null, known.map(function (p) { return p.kd; }).concat([1])) * 2) / 2);
  const W = trendWidth();
  const H = 156, L = 40, R = 58, T = 18, B = 30;
  const dx = pts.length > 1 ? (W - L - R) / (pts.length - 1) : 0;
  const px = function (i) { return L + i * dx; };
  const py = function (v) { return T + (1 - v / top) * (H - T - B); };
  let d = "";
  let started = false;
  let lastKnown = -1;
  pts.forEach(function (p, i) {
    if (p.kd === null) {
      started = false;
      return;
    }
    d += (started ? "L" : "M") + px(i).toFixed(1) + " " + py(p.kd).toFixed(1) + " ";
    started = true;
    lastKnown = i;
  });
  const area = d + "L" + px(lastKnown).toFixed(1) + " " + py(0).toFixed(1) +
    " L" + px(pts.findIndex(function (p) { return p.kd !== null; })).toFixed(1) + " " + py(0).toFixed(1) + " Z";
  const dots = pts.map(function (p, i) {
    if (p.kd === null) return "";
    return '<circle class="trend-dot" cx="' + px(i).toFixed(1) + '" cy="' + py(p.kd).toFixed(1) + '" r="3.4"><title>' +
      escapeHtml(p.label + ": " + p.kd.toFixed(2) + " K/D (" + p.kills + " kills, " + p.deaths + " deaths)") +
      "</title></circle>";
  }).join("");
  const last = pts[lastKnown];
  const grid = [0, top / 2, top].map(function (v) {
    return '<line class="trend-grid" x1="' + L + '" x2="' + (W - R) + '" y1="' + py(v).toFixed(1) +
      '" y2="' + py(v).toFixed(1) + '"></line>' +
      '<text class="trend-axis-label" x="' + (L - 8) + '" y="' + (py(v) + 4).toFixed(1) +
      '" text-anchor="end">' + v.toFixed(1) + "</text>";
  }).join("");
  return '<svg class="trend-svg" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' +
    escapeHtml("K/D per session over the last " + pts.length + " nights") + '">' +
    grid +
    '<line class="trend-ref" x1="' + L + '" x2="' + (W - R) + '" y1="' + py(1).toFixed(1) + '" y2="' + py(1).toFixed(1) + '"></line>' +
    '<path class="trend-area" d="' + area + '"></path>' +
    '<path class="trend-line" d="' + d.trim() + '"></path>' + dots +
    '<text class="trend-last" x="' + (px(lastKnown) + 10).toFixed(1) + '" y="' + (py(last.kd) + 4).toFixed(1) + '">' +
    last.kd.toFixed(2) + "</text>" +
    '<text class="trend-axis-label" x="' + L + '" y="' + (H - 6) + '">' + escapeHtml(pts[0].label) + "</text>" +
    '<text class="trend-axis-label" x="' + (W - R) + '" y="' + (H - 6) + '" text-anchor="end">' +
    escapeHtml(last.label) + "</text></svg>";
}

// Extraction rate per night: the line is the rolling rate over the last `window` finished matches
// (one night alone is too few, see stats.EXTRACT_WINDOW); the faint ticks are each night's own rate.
function extractTrendSvg(trend, window, overall) {
  const pts = trend.slice(-30);
  if (pts.length < 2) return "";
  const W = trendWidth();
  const H = 156, L = 40, R = 58, T = 18, B = 30;
  const dx = (W - L - R) / (pts.length - 1);
  const px = function (i) { return L + i * dx; };
  const py = function (v) { return T + (1 - v / 100) * (H - T - B); };
  const d = pts.map(function (p, i) {
    return (i ? "L" : "M") + px(i).toFixed(1) + " " + py(p.rolling).toFixed(1);
  }).join(" ");
  const ticks = pts.map(function (p, i) {
    const y = py(num(p.rate)).toFixed(1);
    return '<line class="xtrend-night" x1="' + (px(i) - 3).toFixed(1) + '" x2="' + (px(i) + 3).toFixed(1) +
      '" y1="' + y + '" y2="' + y + '"><title>' +
      escapeHtml(nightLabel(p.night) + ": " + num(p.extracted) + " of " + num(p.n) + " extracted (" +
        Math.round(num(p.rate)) + "%); last " + num(p.rolling_n) + " matches " + Math.round(p.rolling) + "%") +
      "</title></line>";
  }).join("");
  const grid = [0, 50, 100].map(function (v) {
    return '<line class="trend-grid" x1="' + L + '" x2="' + (W - R) + '" y1="' + py(v).toFixed(1) +
      '" y2="' + py(v).toFixed(1) + '"></line>' +
      '<text class="trend-axis-label" x="' + (L - 8) + '" y="' + (py(v) + 4).toFixed(1) + '" text-anchor="end">' +
      v + "%</text>";
  }).join("");
  const last = pts[pts.length - 1];
  const ref = overall === null ? "" :
    '<line class="trend-ref" x1="' + L + '" x2="' + (W - R) + '" y1="' + py(overall).toFixed(1) + '" y2="' +
    py(overall).toFixed(1) + '"><title>' + escapeHtml("All matches: " + Math.round(overall) + "%") + "</title></line>";
  return '<svg class="trend-svg" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' +
    escapeHtml("Extraction rate over the last " + window + " finished matches, per night, last " + pts.length + " nights") + '">' +
    grid + ref + ticks +
    '<path class="xtrend-line" d="' + d + '"></path>' +
    '<circle class="xtrend-dot" cx="' + px(pts.length - 1).toFixed(1) + '" cy="' + py(last.rolling).toFixed(1) + '" r="3.4"></circle>' +
    '<text class="trend-last" x="' + (px(pts.length - 1) + 10).toFixed(1) + '" y="' + (py(last.rolling) + 4).toFixed(1) + '">' +
    Math.round(last.rolling) + "%</text>" +
    '<text class="trend-axis-label" x="' + L + '" y="' + (H - 6) + '">' + escapeHtml(nightLabel(pts[0].night)) + "</text>" +
    '<text class="trend-axis-label" x="' + (W - R) + '" y="' + (H - 6) + '" text-anchor="end">' +
    escapeHtml(nightLabel(last.night)) + "</text></svg>";
}

function trendBlock(title, note, svg, tip) {
  return '<figure class="trend-block"' + (tip ? ' title="' + escapeHtml(tip) + '"' : "") +
    '><figcaption><span class="trend-title">' + escapeHtml(title) +
    '</span><span class="trend-note">' + escapeHtml(note) + "</span></figcaption>" + svg + "</figure>";
}

function statsSessionsHtml(model) {
  const sessions = model.sessions;
  if (!sessions.length) return "";
  const kdSvg = kdTrendSvg(sessions);
  const overall = model.extracted + model.died ? (100 * model.extracted) / (model.extracted + model.died) : null;
  const extSvg = extractTrendSvg(model.trend, model.extractWindow, overall);
  const trend =
    (kdSvg ? trendBlock("K/D per night", "clips " + clipsSpan(model.coverage) + ", last 14 nights", kdSvg) : "") +
    (extSvg ? trendBlock("Extraction rate", "last " + model.extractWindow + " matches, Game.log " +
      sinceText(model.coverage.gamelog_since), extSvg,
      "Line: share extracted over the last " + model.extractWindow + " finished matches at the end of each night. " +
      "Short ticks: that night alone. Dashed: all matches.") : "");
  const rows = sessions
    .slice(-8)
    .reverse()
    .map(function (s) {
      const maps = s.maps.slice(0, 2).join(", ") + (s.maps.length > 2 ? " +" + (s.maps.length - 2) : "");
      return (
        '<li class="session-row">' +
        '<span class="session-date">' + escapeHtml(nightLabel(s.night)) + "</span>" +
        '<span class="session-matches">' + formatInt(s.matches) + " " + plural(s.matches, "match", "matches") + "</span>" +
        '<span class="session-time">' + escapeHtml(formatStatsMinutes(s.minutes)) + "</span>" +
        '<span class="session-maps">' + escapeHtml(maps || "—") + "</span>" +
        (s.summaries
          ? '<span class="session-money" title="' + escapeHtml("Hunt Dollars from " + s.summaries + " summary " +
              plural(s.summaries, "screen") + " of " + s.matches) + '">$' + escapeHtml(formatInt(s.dollars)) + "</span>" +
            '<span class="session-xp" title="' + escapeHtml("XP from " + s.summaries + " summary " +
              plural(s.summaries, "screen") + " of " + s.matches) + '">' + escapeHtml(formatInt(s.xp)) + " XP</span>"
          : '<span class="session-money muted-dash" title="No summary screens read this night">—</span>' +
            '<span class="session-xp"></span>') +
        '<span class="session-ext" title="' + escapeHtml(formatInt(s.extracted) + " extracted, " + formatInt(s.died) + " died") + '">' +
        (s.extracted + s.died ? formatInt(s.extracted) + " extracted" : "—") + "</span>" +
        '<span class="session-kd">' + (s.kd === null ? "—" : s.kd.toFixed(2)) + "</span>" +
        '<span class="session-line">' +
        (s.kills === 0 && s.deaths === 0 ? "no clip data" : formatInt(s.kills) + " K / " + formatInt(s.deaths) + " D") +
        "</span>" +
        "</li>"
      );
    })
    .join("");
  return (
    '<section class="panel sessions-panel">' +
    '<div class="panel-head"><h2>Sessions</h2><span class="chip">per night, 06:00 to 06:00</span></div>' +
    (trend ? '<div class="session-trend">' + trend + "</div>" : "") +
    '<ol class="session-list">' + rows + "</ol></section>"
  );
}

/* ---------- the wait: a 24-hour pocket watch ---------- */

// 108 -> "1:48", the watch face; formatWait gives the long form for text.
function clockWait(seconds) {
  const s = Math.round(num(seconds));
  return Math.floor(s / 60) + ":" + pad2(s % 60);
}

function formatWait(seconds) {
  const s = Math.round(num(seconds));
  const m = Math.floor(s / 60);
  return (m ? m + " min" : "") + (m && s % 60 ? " " : "") + (s % 60 || !m ? (s % 60) + " s" : "");
}

// Point on the watch at `hour` (0 at the top, clockwise, 24 h a turn) and radius r.
const WATCH = { x: 130, y: 158, inner: 51, outer: 89 };

function watchPoint(hour, r) {
  const a = (hour / 24) * 2 * Math.PI;
  return (WATCH.x + r * Math.sin(a)).toFixed(2) + " " + (WATCH.y - r * Math.cos(a)).toFixed(2);
}

// One bar per hour, its length the usual wait at that hour (from zero, against the slowest hour).
function watchSvg(waits) {
  const hours = waits.by_hour;
  const top = Math.max.apply(null, hours.map(function (h) { return num(h.median); }).concat([1]));
  const slowest = waits.slowest ? waits.slowest.hour : -1;
  const quickest = waits.quickest ? waits.quickest.hour : -1;
  const bars = hours.map(function (h) {
    const a = h.hour + 0.07, b = h.hour + 0.93;
    const known = h.median !== null;
    const r = WATCH.inner + (known ? ((WATCH.outer - WATCH.inner) * h.median) / top : 3);
    const d = "M" + watchPoint(a, WATCH.inner) + " L" + watchPoint(a, r) +
      " A" + r.toFixed(2) + " " + r.toFixed(2) + " 0 0 1 " + watchPoint(b, r) +
      " L" + watchPoint(b, WATCH.inner) +
      " A" + WATCH.inner + " " + WATCH.inner + " 0 0 0 " + watchPoint(a, WATCH.inner) + " Z";
    const at = pad2(h.hour) + ":00";
    const count = h.n + " " + plural(h.n, "match", "matches");
    const cls = !known ? " unknown" : h.hour === slowest ? " slowest" : h.hour === quickest ? " quickest" : "";
    return '<path class="watch-hour' + cls + '" d="' + d + '" data-read="' + (known ? clockWait(h.median) : "—") +
      '" data-label="' + escapeHtml(at + ", " + (known || !h.n ? count : "only " + count)) + '"></path>';
  }).join("");
  const marks = hours.map(function (h) {
    return h.hour % 6
      ? '<circle class="watch-dot" cx="' + watchPoint(h.hour, 98).replace(" ", '" cy="') + '" r="0.9"></circle>'
      : '<text class="watch-numeral" x="' + watchPoint(h.hour, 98).replace(" ", '" y="') + '" dy="4">' + h.hour + "</text>";
  }).join("");
  const now = new Date();
  const time = now.getHours() + now.getMinutes() / 60;
  const label = "Usual wait " + formatWait(waits.median) + (waits.quickest
    ? "; quickest at " + waits.quickest.hour + ":00, slowest at " + waits.slowest.hour + ":00" : "");
  return (
    '<svg class="watch" viewBox="0 0 260 280" role="img" aria-label="' + escapeHtml(label) + '">' +
    '<circle class="watch-bow" cx="130" cy="17" r="11"></circle>' +
    '<rect class="watch-crown" x="121" y="27" width="18" height="12" rx="2"></rect>' +
    '<circle class="watch-case" cx="130" cy="158" r="118"></circle>' +
    '<circle class="watch-bezel" cx="130" cy="158" r="111"></circle>' +
    marks +
    bars +
    '<path class="watch-hand" d="M' + watchPoint(time, WATCH.inner) + " L" + watchPoint(time, 106) + '"></path>' +
    '<text class="watch-read" x="130" y="164" data-rest="' + clockWait(waits.median) + '">' + clockWait(waits.median) + "</text>" +
    '<text class="watch-label" x="130" y="179" data-rest="usual wait">usual wait</text>' +
    "</svg>"
  );
}

// Pointing at an hour puts its wait in the middle of the watch; leaving puts the overall one back.
function onWatchOver(event) {
  const svg = event.target.closest ? event.target.closest(".watch") : null;
  if (!svg) return;
  const bar = event.type === "pointerover" ? event.target.closest(".watch-hour") : null;
  const read = svg.querySelector(".watch-read");
  const label = svg.querySelector(".watch-label");
  read.textContent = bar ? bar.dataset.read : read.dataset.rest;
  label.textContent = bar ? bar.dataset.label : label.dataset.rest;
}

function statsWaitHtml(model) {
  const w = model.waits;
  if (!w || !w.n || !Array.isArray(w.by_hour)) return "";
  const fact = function (cls, name, value, note) {
    return '<div class="wait-fact ' + cls + '"><dt>' + escapeHtml(name) + "</dt><dd>" + escapeHtml(value) +
      (note ? '<span class="wait-note">' + escapeHtml(note) + "</span>" : "") + "</dd></div>";
  };
  const all = w.total + w.played;
  const perHour = w.played ? Math.round(w.total / (w.played / 3600)) : 0;
  return (
    '<section class="panel wait-panel">' +
    '<div class="panel-head"><h2>The wait</h2><span class="chip">' +
    escapeHtml(formatInt(w.n) + " " + plural(w.n, "match", "matches") + ", Game.log " + sinceText(w.since)) +
    "</span></div>" +
    '<div class="wait-body">' + watchSvg(w) +
    '<div class="wait-side"><dl class="wait-facts">' +
    (w.quickest ? fact("quickest", "Quickest around " + pad2(w.quickest.hour) + ":00", formatWait(w.quickest.median)) +
      fact("slowest", "Slowest around " + pad2(w.slowest.hour) + ":00", formatWait(w.slowest.median)) : "") +
    fact("", "Last " + w.recent_n + " " + plural(w.recent_n, "match", "matches"), formatWait(w.recent)) +
    fact("", "One in ten takes over", formatWait(w.p90)) +
    "</dl>" +
    '<div class="wait-split"><div class="wait-split-bar" aria-hidden="true"><span style="width:' +
    ((100 * w.total) / all).toFixed(1) + '%"></span></div>' +
    "<p>" + escapeHtml(formatStatsMinutes(Math.round(w.total / 3600) * 60) + " waiting, " +
      formatStatsMinutes(Math.round(w.played / 3600) * 60) + " in matches: " +
      formatWait(Math.round(perHour / 30) * 30) + " of waiting for every hour you play.") + "</p></div>" +
    '<p class="wait-foot">From searching for a team or readying up to the loading screen.</p>' +
    "</div></div></section>"
  );
}

/* ---------- records ---------- */

function statsRecordsHtml(model) {
  const r = model.records || {};
  const day = function (iso) {
    const d = parseIso(iso);
    return d ? formatDayLabel(d) : "";
  };
  const where = function (rec) {
    const match = model.matches.find(function (m) { return m.id === rec.id; });
    const fights = match && Array.isArray(match.groups) ? match.groups : [];
    const text = (rec.map_name ? rec.map_name + ", " : "") + day(rec.start);
    return fights.length
      ? '<button type="button" class="record-link" data-action="open-group" data-group="' + escapeHtml(fights[0]) +
        '" title="Open this match\'s first fight in Clips">' + escapeHtml(text) + "</button>"
      : escapeHtml(text);
  };
  const length = function (minutes) {
    return minutes < 10 ? num(minutes).toFixed(1) + " min" : formatStatsMinutes(minutes);
  };
  const row = function (label, value, note, cls, tip) {
    return '<div class="record ' + (cls || "") + '"' + (tip ? ' title="' + escapeHtml(tip) + '"' : "") + "><dt>" +
      escapeHtml(label) + "</dt><dd>" + value + '</dd><dd class="record-where">' + note + "</dd></div>";
  };
  const rows = [
    r.kills && row("Most kills in a match",
      '<span class="record-tally" aria-hidden="true">' + tallySvg(r.kills.value) + "</span>" + formatInt(r.kills.value),
      where(r.kills), "kills"),
    r.run && r.run.value > 1 && row("Longest run of extractions", formatInt(r.run.value) + " in a row",
      escapeHtml(day(r.run.start) === day(r.run.end) ? day(r.run.start) : day(r.run.start) + " to " + day(r.run.end))),
    r.quickest && row("Quickest way out with a bounty", escapeHtml(length(r.quickest.value)), where(r.quickest), "",
      "Bounty Hunt matches whose summary screen was read"),
    r.untouched && row("Extracted without going down", formatInt(r.untouched.value) + " times",
      escapeHtml(formatRate(r.untouched.value, r.untouched.of - r.untouched.value) + " of your extractions"), "",
      "Extractions with no death screen in Game.log, not even one you were revived from"),
    r.longest && row("Longest match", escapeHtml(length(r.longest.value)), where(r.longest)),
    r.night && row("Busiest night", formatInt(r.night.value) + " matches",
      escapeHtml(formatStatsMinutes(r.night.minutes) + " in matches, " + day(r.night.night))),
    r.wait && row("Longest wait", escapeHtml(formatWait(r.wait.value)), where(r.wait))
  ].filter(Boolean).join("");
  if (!rows) return "";
  return (
    '<section class="panel records-panel">' +
    '<div class="panel-head"><h2>Records</h2><span class="chip">your best, and worst, so far</span></div>' +
    '<dl class="records">' + rows + "</dl></section>"
  );
}

function matchRowHtml(match, cutoff) {
  const start = parseIso(match.start);
  const noClip = match.captured === false || !!(cutoff && start && start.getTime() < cutoff.getTime());
  const mapName = String(match.map_name || match.map || "Unknown");
  const mapSlug = String(match.map || "");
  const minutes = maybeNum(match.minutes);
  const kills = num(match.kills);
  const deaths = num(match.deaths);
  const read = match.summary && typeof match.summary === "object" ? match.summary : {};
  const readKills = typeof read.kills === "number";
  const summaryCell = function (value, cls, fmt) {
    return '<div class="match-stat summary-val ' + cls + '">' +
      (typeof value === "number" ? escapeHtml(fmt(value)) : '<span class="muted-dash">—</span>') + "</div>";
  };
  const groups = Array.isArray(match.groups)
    ? match.groups.filter(function (id) {
        return typeof id === "string" && id;
      })
    : [];
  const chips = groups
    .map(function (id) {
      return (
        '<button type="button" class="group-chip" data-action="open-group" data-group="' +
        escapeHtml(id) +
        '" title="Open ' +
        escapeHtml(id) +
        ' in Clips">' +
        escapeHtml(groupChipLabel(id)) +
        "</button>"
      );
    })
    .join("");

  const kind = match.kind === "aborted" || match.kind === "short" || match.kind === "open" ||
    match.kind === "range" ? match.kind : "";
  const kindTag = kind
    ? '<span class="kind-tag ' + kind + '" title="' + escapeHtml(
        kind === "aborted"
          ? "Not counted: " + (match.end_desc || "the game left the match within a minute")
          : kind === "range"
          ? "Not counted: the shooting range isn't a match"
          : kind === "short"
            ? "Shorter than 3 minutes (usually an early death)"
            : "No match end in Game.log (game closed or crashed)"
      ) + '">' + (kind === "aborted" || kind === "range" ? "not counted" : kind === "short" ? "short" : "no end") + "</span>"
    : "";
  const modeTag = match.mode && match.mode !== "hunt" && match.mode !== "range"
    ? '<span class="kind-tag mode" title="' + escapeHtml(MODE_NAMES[match.mode] || match.mode) + '">' +
      escapeHtml((MODE_NAMES[match.mode] || match.mode).replace("Bounty ", "")) + "</span>"
    : "";
  const wait = maybeNum(match.wait);
  return (
    '<div class="match-row' +
    (noClip ? " no-clip" : "") +
    (notPlayed(match) ? " aborted" : "") +
    '"' +
    (noClip ? ' title="No clips were saved that night, so its kills and deaths are unknown"' : "") +
    ">" +
    '<div class="match-when"><span class="match-date">' +
    escapeHtml(start ? formatDateShort(match.start) : "—") +
    "</span>" +
    (start ? '<span class="match-time">' + escapeHtml(formatTime(match.start)) + "</span>" : "") +
    "</div>" +
    '<div class="match-map"><span class="map-mark" aria-hidden="true"></span>' +
    (MAP_IDS_KNOWN.indexOf(mapSlug) >= 0
      ? '<button type="button" class="match-map-link" data-action="open-map" data-map="' + escapeHtml(mapSlug) +
        '" data-match="' + escapeHtml(match.id || "") + '" data-label="' + escapeHtml(start ? formatStamp(match.start) : "") +
        '" title="Open ' + escapeHtml(mapName) + ' in the Map tab">' + escapeHtml(mapName) + "</button>"
      : "<span>" + escapeHtml(mapName) + "</span>") +
    modeTag + kindTag + "</div>" +
    '<div class="match-length"' + (wait === null ? "" : ' title="' + escapeHtml("After a wait of " + formatWait(wait)) + '"') + ">" +
    escapeHtml(formatStatsMinutes(minutes)) +
    "</div>" +
    outcomeHtml(match) +
    '<div class="match-stat' +
    ((!noClip || readKills) && kills > 0 ? " has-kills" : "") +
    '"' + (readKills ? ' title="Hunters killed, from the summary screen"' : "") + ">" +
    (noClip && !readKills ? "—" : escapeHtml(formatInt(kills))) +
    (readKills ? '<span class="from-summary" aria-hidden="true"></span>' : "") +
    "</div>" +
    '<div class="match-stat' +
    (!noClip && deaths > 0 ? " has-deaths" : "") +
    '">' +
    (noClip ? "—" : escapeHtml(formatInt(deaths))) +
    "</div>" +
    summaryCell(typeof read.xp_total === "number" ? read.xp_total : read.xp, "xp", formatInt) +
    summaryCell(read.dollars, "dollars", function (v) { return "$" + formatInt(v); }) +
    summaryCell(read.bounty, "bounty", formatInt) +
    summaryCell(read.monsters, "monsters", formatInt) +
    summaryCell(read.blood_bonds, "bonds" + (read.blood_bonds > 0 ? " got" : ""), formatInt) +
    summaryCell(read.battle_pass, "event", formatInt) +
    summaryCell(read.judgment_marks, "marks", formatInt) +
    '<div class="match-clips">' +
    (noClip
      ? '<span class="no-clip-tag">no clip data</span>'
      : chips || '<span class="muted-dash">—</span>') +
    "</div></div>"
  );
}

function statsMatchesHtml(model) {
  const matches = model.matches;
  const shown = Math.min(state.statsLimit, matches.length);
  const visible = matches.slice(0, shown);
  const rows = visible.length
    ? visible
        .map(function (match) {
          return matchRowHtml(match, model.cutoff);
        })
        .join("")
    : '<div class="match-empty">No matches recorded yet.</div>';
  const remaining = matches.length - visible.length;
  const more = remaining > 0
    ? '<button type="button" class="btn btn-ghost btn-sm" data-action="stats-more">Show 50 more</button>'
    : "";
  return (
    '<section class="panel match-panel">' +
    '<div class="panel-head"><h2>Matches</h2><span class="chip">newest first</span></div>' +
    '<div class="match-head-row">' +
    "<span>Date</span><span>Map</span><span>Length</span><span>Result</span>" +
    '<span class="num">Kills</span><span class="num">Deaths</span>' +
    '<span class="num" title="XP earned (hunter and bloodline), from the summary screen">XP</span>' +
    '<span class="num" title="Hunt Dollars, from the summary screen">Dollars</span>' +
    '<span class="num" title="Bounty, from the summary screen">Bounty</span>' +
    '<span class="num" title="Monsters killed, from the summary screen">Monsters</span>' +
    '<span class="num" title="Blood Bonds, from the summary screen">Bonds</span>' +
    '<span class="num" title="Battle pass or event points, from the summary screen">Event</span>' +
    '<span class="num" title="Judgment Marks, from the summary screen">Marks</span>' +
    "<span>Clips</span>" +
    "</div>" +
    '<div class="match-list">' +
    rows +
    "</div>" +
    '<div class="match-more"><span>Showing ' +
    escapeHtml(formatInt(visible.length)) +
    " of " +
    escapeHtml(formatInt(matches.length)) +
    " matches</span>" +
    more +
    "</div></section>"
  );
}

function statsPageHtml(model) {
  const updated = state.statsUpdated
    ? (function () {
        const d = new Date(state.statsUpdated);
        return "Updated " + pad2(d.getHours()) + ":" + pad2(d.getMinutes());
      })()
    : "";
  const warning = polls.statsFail
    ? '<span class="stats-warning">Refresh failed — showing the last loaded stats</span>'
    : "";
  const note =
    model.note && String(model.note).trim()
      ? String(model.note).trim()
      : "Kills and deaths are counted from NVIDIA clips, so older matches may show no clip data.";
  const mapSub = model.maps.length
    ? model.maps.length + " " + plural(model.maps.length, "map") + " on record"
    : "no map data yet";

  return (
    '<div class="stats-head">' +
    '<div><h1>Stats</h1><span class="stats-sub">' +
    escapeHtml(mapSub) +
    "</span></div>" +
    '<div class="stats-meta">' +
    escapeHtml(updated + (updated ? " · " : "") + formatInt(model.matchCount) + " matches") +
    warning +
    "</div></div>" +
    '<div class="stat-tiles">' +
    statsTilesHtml(model) +
    "</div>" +
    '<div class="stats-note">' +
    statsSourcesHtml(model) +
    "<p>" +
    escapeHtml(note) +
    "</p></div>" +
    '<div class="stats-grid">' +
    statsMapHtml(model) +
    statsChartHtml(model) +
    "</div>" +
    '<div class="stats-grid">' +
    statsWaitHtml(model) +
    statsRecordsHtml(model) +
    "</div>" +
    statsLedgerHtml(model) +
    statsSessionsHtml(model) +
    statsMatchesHtml(model)
  );
}

function statsLoadingHtml() {
  return (
    '<div class="stats-state">' +
    '<div class="empty-spinner" aria-hidden="true"></div>' +
    "<h1>Stats</h1>" +
    "<p>Reading your match logs. The first time after an update this can take a minute.</p>" +
    "</div>"
  );
}

function statsErrorHtml() {
  return (
    '<div class="stats-state">' +
    "<h1>Stats unavailable</h1>" +
    "<p>Couldn't load match history. The local service may be restarting.</p>" +
    '<button type="button" class="btn btn-primary btn-sm" data-action="stats-retry">Try again</button>' +
    "</div>"
  );
}

function renderStats() {
  const view = els.statsView;
  if (!view) return;
  const scrollTop = view.scrollTop;
  if (!state.matchesLoaded) {
    view.innerHTML = polls.statsFail ? statsErrorHtml() : statsLoadingHtml();
    view.scrollTop = scrollTop;
    return;
  }
  const model = buildStatsModel(state.matches || {});
  view.innerHTML = statsPageHtml(model);
  view.scrollTop = scrollTop;
}

function openGroupFromStats(id) {
  if (!id) return;
  switchView("clips");
  const exists = state.groups.some(function (group) {
    return group.id === id;
  });
  if (exists && !visibleGroups().some(function (g) { return g.id === id; })) {
    state.search = "";
    if (els.search) els.search.value = "";
    setFilter("all"); // the filter was hiding it
  }
  if (exists) {
    selectGroup(id);
    scrollSelectedCard();
  } else {
    state.pendingGroupId = id;
    refreshGroupsSoon(0);
  }
}
