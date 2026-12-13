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
  }, delay);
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
    const data = await requestJson("/api/matches");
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
    if (!cutoff || (start && start.getTime() >= cutoff.getTime())) {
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
    if (minutes !== null && match.kind !== "aborted") {
      durationSum += minutes;
      durationCount += 1;
    }
  });
  const averageMinutes = durationCount
    ? durationSum / durationCount
    : totalMatches
      ? totalMinutes / totalMatches
      : null;

  const mapEntries = new Map();
  matches.forEach(function (match) {
    if (match.kind === "aborted") return; // failed join: not a match played
    const name = String(match.map_name || match.map || "Unknown");
    let entry = mapEntries.get(name);
    if (!entry) {
      entry = { name: name, matches: 0, minutes: 0, kills: 0, deaths: 0, extracted: 0, died: 0 };
      mapEntries.set(name, entry);
    }
    entry.matches += 1;
    const minutes = maybeNum(match.minutes);
    if (minutes !== null) entry.minutes += minutes;
    entry.kills += num(match.kills);
    entry.deaths += num(match.deaths);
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
    if (!start || match.kind === "aborted") return;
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
        maps: Array.isArray(session.maps) ? session.maps.filter(function (m) { return typeof m === "string"; }) : []
      };
    })
    .sort(function (a, b) {
      return a.night < b.night ? -1 : a.night > b.night ? 1 : 0;
    });

  return {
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

function statsTilesHtml(model) {
  const kdText = model.kd === null ? "—" : model.kd.toFixed(2);
  const kdSub =
    model.kd === null
      ? "no deaths in clip data"
      : model.cutoff
        ? "clip data only"
        : "all matches";
  return (
    statTile("Matches played", formatInt(model.matchCount), "recorded", "") +
    statTile("Hours played", (model.totalMinutes / 60).toFixed(1) + " h", "total play time", "") +
    statTile(
      "Kills",
      formatInt(model.kills),
      model.cutoff ? "since clip capture" : "recorded",
      "kills"
    ) +
    statTile(
      "Deaths",
      formatInt(model.deaths),
      model.cutoff ? "since clip capture" : "recorded",
      "deaths"
    ) +
    statTile("K/D", kdText, kdSub, "kd") +
    statTile(
      "Extracted",
      formatRate(model.extracted, model.died),
      model.extracted + model.died
        ? formatInt(model.extracted) + " of " + formatInt(model.extracted + model.died) + " matches"
        : "no finished matches",
      "extracted"
    ) +
    statTile(
      "Avg match",
      formatStatsMinutes(model.averageMinutes),
      "per match",
      ""
    )
  );
}

function statsMapTotal(maps) {
  const sum = function (key) {
    return maps.reduce(function (n, entry) { return n + (Number(entry[key]) || 0); }, 0);
  };
  const kills = sum("kills"), deaths = sum("deaths");
  return (
    '<tfoot><tr><td>All maps</td><td class="num">' + escapeHtml(formatInt(sum("matches"))) + "</td><td></td>" +
    '<td class="num">' + rateCell(sum("extracted"), sum("died")) + "</td>" +
    '<td class="num">' + escapeHtml(formatInt(kills)) + '</td><td class="num">' + escapeHtml(formatInt(deaths)) + "</td>" +
    '<td class="num"><span class="kd">' + (deaths ? (kills / deaths).toFixed(2) : kills ? "∞" : "—") + "</span></td></tr></tfoot>"
  );
}

function statsMapHtml(model) {
  const rows = model.maps.length
    ? model.maps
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
            '<td class="num"><span class="kd">' +
            (entry.deaths ? (entry.kills / entry.deaths).toFixed(2) : entry.kills ? "∞" : "—") +
            "</span></td></tr>"
          );
        })
        .join("")
    : '<tr><td class="map-empty" colspan="7">No map data yet.</td></tr>';

  return (
    '<section class="panel map-panel">' +
    '<div class="panel-head"><h2>By map</h2><span class="chip">share of time</span></div>' +
    '<table class="map-table">' +
    "<thead><tr>" +
    "<th>Map</th>" +
    '<th class="num">Matches</th>' +
    "<th>Share of time</th>" +
    '<th class="num" title="Share of finished matches you extracted from">Extracted</th>' +
    '<th class="num">Kills</th>' +
    '<th class="num">Deaths</th>' +
    '<th class="num" title="Kills per death, from clips">K/D</th>' +
    "</tr></thead>" +
    "<tbody>" +
    rows +
    "</tbody>" +
    (model.maps.length > 1 ? statsMapTotal(model.maps) : "") +
    "</table></section>"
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

function kdTrendSvg(sessions) {
  const pts = sessions.slice(-14).map(function (s) {
    return { label: nightLabel(s.night), kd: s.kd, kills: s.kills, deaths: s.deaths };
  });
  const known = pts.filter(function (p) {
    return p.kd !== null;
  });
  if (known.length < 2) return "";
  const top = Math.max(2, Math.ceil(Math.max.apply(null, known.map(function (p) { return p.kd; }).concat([1])) * 2) / 2);
  // viewBox ~= rendered width, so labels and dots keep their CSS size instead of scaling with the panel
  // (the Sessions panel spans the page: viewport minus page padding and panel insets)
  const viewport = document.documentElement.clientWidth || 1000;
  const W = Math.round(Math.max(420, Math.min(1800, viewport - 76)));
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

function statsSessionsHtml(model) {
  const sessions = model.sessions;
  if (!sessions.length) return "";
  const trend = kdTrendSvg(sessions);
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
    '<div class="panel-head"><h2>Sessions</h2><span class="chip">K/D per night, 06:00 to 06:00</span></div>' +
    (trend ? '<div class="session-trend">' + trend + "</div>" : "") +
    '<ol class="session-list">' + rows + "</ol></section>"
  );
}

function matchRowHtml(match, cutoff) {
  const start = parseIso(match.start);
  const noClip = !!(cutoff && start && start.getTime() < cutoff.getTime());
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

  const kind = match.kind === "aborted" || match.kind === "short" || match.kind === "open" ? match.kind : "";
  const kindTag = kind
    ? '<span class="kind-tag ' + kind + '" title="' + escapeHtml(
        kind === "aborted"
          ? "Not counted: " + (match.end_desc || "the game left the match within a minute")
          : kind === "short"
            ? "Shorter than 3 minutes (usually an early death)"
            : "No match end in Game.log (game closed or crashed)"
      ) + '">' + (kind === "aborted" ? "not counted" : kind === "short" ? "short" : "no end") + "</span>"
    : "";
  return (
    '<div class="match-row' +
    (noClip ? " no-clip" : "") +
    (kind === "aborted" ? " aborted" : "") +
    '"' +
    (noClip ? ' title="Recorded before clip capture began"' : "") +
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
    kindTag + "</div>" +
    '<div class="match-length">' +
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
  const cutoffChip = model.cutoff
    ? '<span class="chip">Clip data since ' + escapeHtml(model.cutoffLabel) + "</span>"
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
    cutoffChip +
    "<p>" +
    escapeHtml(note) +
    "</p></div>" +
    '<div class="stats-grid">' +
    statsMapHtml(model) +
    statsChartHtml(model) +
    "</div>" +
    statsSessionsHtml(model) +
    statsMatchesHtml(model)
  );
}

function statsLoadingHtml() {
  return (
    '<div class="stats-state">' +
    '<div class="empty-spinner" aria-hidden="true"></div>' +
    "<h1>Stats</h1>" +
    "<p>Reading the match ledger…</p>" +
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
