"use strict";

const state = {
  leagues: [],
  week: null,
  activeLeague: "all",
};

const byId = (id) => document.getElementById(id);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatPercent(value) {
  return `${Math.round(Number(value || 0) * 100)}%`;
}

function formatScore(value, projected) {
  if (value === undefined || value === null) return "—";
  return projected ? Number(value).toFixed(1) : String(value);
}

function shortDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(new Date(value));
}

function calendarDate(value) {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(new Date(`${value}T12:00:00`));
}

function gameTime(value) {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const payload = await response.json();
      message = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
    } catch (_error) {
      // Keep the HTTP status when the error body is not JSON.
    }
    throw new Error(message);
  }
  return response.json();
}

async function loadHealth() {
  const pill = byId("health-pill");
  try {
    const health = await api("/api/v1/health");
    pill.classList.add(health.status === "healthy" ? "is-healthy" : "is-error");
    byId("health-text").textContent = health.status === "healthy" ? "System healthy" : "System degraded";
    byId("engine-integrity").textContent =
      health.database?.integrity === "ok" ? "SQLite verified · OK" : "Database degraded";
    byId("ingest-source").textContent =
      health.database?.latest_ingest?.source?.replaceAll("_", " ") || "No ingest recorded";
    byId("remote-writes").textContent = health.remote_writes ? "Enabled" : "Disabled";
  } catch (_error) {
    pill.classList.add("is-error");
    byId("health-text").textContent = "System unavailable";
    byId("engine-integrity").textContent = "Unavailable";
    byId("ingest-source").textContent = "Unavailable";
  }
}

async function loadLeagues() {
  state.leagues = await api("/api/v1/leagues");
  const strip = byId("league-strip");
  for (const league of state.leagues) {
    const button = element("button", "league-chip");
    button.type = "button";
    button.dataset.league = league.league_id;
    button.append(element("span", "", league.short_name));
    const count = element("b", "", "0");
    count.id = `count-${league.league_id}`;
    button.append(count);
    strip.append(button);
  }
  const simLeague = byId("sim-league");
  for (const league of state.leagues) {
    const option = element("option", "", `${league.short_name} · ${league.display_name}`);
    option.value = league.league_id;
    simLeague.append(option);
  }
  simLeague.value = "mlb";
  await loadTeams("mlb");
}

async function loadWeek() {
  byId("schedule-loading").hidden = false;
  byId("schedule-empty").hidden = true;
  byId("schedule-board").replaceChildren();
  try {
    state.week = await api("/api/v1/week?days=7&simulations=2000");
    const projected = state.week.games.filter((row) => row.projection).length;
    byId("games-count").textContent = String(state.week.games.length);
    byId("projection-count").textContent = String(projected);
    byId("live-projection-count").textContent = String(projected);
    byId("week-title").textContent =
      `${calendarDate(state.week.window.start)} — ` +
      calendarDate(state.week.window.end_exclusive);
    byId("updated-text").textContent =
      `Generated ${new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(new Date(state.week.generated_at))}`;
    byId("count-all").textContent = String(state.week.games.length);
    for (const [league, count] of Object.entries(state.week.counts_by_league)) {
      const target = byId(`count-${league}`);
      if (target) target.textContent = String(count);
      const showcase = byId(`league-live-${league}`);
      if (showcase) {
        showcase.textContent = count === 0
          ? "No games in current window"
          : `${count} game${count === 1 ? "" : "s"} in current window`;
      }
    }
    renderSchedule();
  } catch (error) {
    renderScheduleError(error);
  } finally {
    byId("schedule-loading").hidden = true;
  }
}

function renderScheduleError(error) {
  const empty = byId("schedule-empty");
  empty.hidden = false;
  empty.querySelector("h3").textContent = "Schedule unavailable";
  empty.querySelector("p").textContent = error.message;
}

function renderSchedule() {
  const board = byId("schedule-board");
  board.replaceChildren();
  if (!state.week) return;
  const rows = state.week.games.filter(
    (row) => state.activeLeague === "all" || row.game.league === state.activeLeague,
  );
  byId("schedule-empty").hidden = rows.length > 0;
  if (!rows.length) return;
  const grouped = new Map();
  for (const row of rows) {
    const key = row.game.start_time.slice(0, 10);
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(row);
  }
  for (const [day, games] of grouped.entries()) {
    const section = element("section", "day-group");
    section.append(element("h3", "day-heading", shortDate(`${day}T12:00:00Z`)));
    const grid = element("div", "game-grid");
    for (const row of games) grid.append(buildGameCard(row));
    section.append(grid);
    board.append(section);
  }
}

function buildGameCard(row) {
  const game = row.game;
  const projection = row.projection;
  const card = element("article", "game-card");
  const top = element("div", "card-topline");
  const league = state.leagues.find((item) => item.league_id === game.league);
  top.append(element("span", "league-tag", league ? league.short_name : game.league.toUpperCase()));
  top.append(element("span", "", `${gameTime(game.start_time)}${game.neutral_site ? " · Neutral" : ""}`));
  card.append(top);

  const observed = game.status === "final" || game.status === "in_progress";
  const homeScore = observed ? game.home_score : projection?.projected_home_score;
  const awayScore = observed ? game.away_score : projection?.projected_away_score;
  const homeWin = game.status === "final"
    ? Number(game.home_score > game.away_score)
    : projection?.home_win_probability;
  const awayWin = game.status === "final"
    ? Number(game.away_score > game.home_score)
    : projection?.away_win_probability;
  const homeProjectedWinner = Boolean(
    projection && projection.home_win_probability > projection.away_win_probability,
  );
  const awayProjectedWinner = Boolean(
    projection && projection.away_win_probability > projection.home_win_probability,
  );
  card.append(teamRow(
    game.home_name,
    game.home_team_id,
    formatScore(homeScore, Boolean(projection)),
    homeWin,
    "Home",
    homeProjectedWinner,
  ));
  card.append(teamRow(
    game.away_name,
    game.away_team_id,
    formatScore(awayScore, Boolean(projection)),
    awayWin,
    "Away",
    awayProjectedWinner,
  ));

  const meta = element("div", "projection-meta");
  if (game.status === "final") {
    meta.append(element("span", "final-label", "FINAL"));
    meta.append(element("span", "", game.venue || "Venue unavailable"));
  } else if (game.status === "in_progress") {
    meta.append(element("span", "final-label", "LIVE · OBSERVED SCORE"));
    meta.append(element("span", "", "Pregame-only model withheld"));
  } else if (projection) {
    meta.append(element(
      "span",
      "",
      `Total ${formatScore(projection.projected_total, true)} · 80% ${projection.total_interval_80.low}–${projection.total_interval_80.high}`,
    ));
    const badge = element("span", "coverage-badge", projection.confidence_label.replaceAll("_", " "));
    if (projection.confidence_label === "LOW") badge.classList.add("is-low");
    meta.append(badge);
  } else {
    meta.append(element("span", "", "Projection unavailable"));
  }
  card.append(meta);
  return card;
}

function teamRow(name, id, score, probability, side, projectedWinner) {
  const row = element("div", "team-row");
  const team = element("div", "team-name");
  const nameLine = element("strong", "", name);
  if (projectedWinner) {
    const check = element("span", "winner-check", "✓");
    check.title = "Projected winner";
    check.setAttribute("aria-label", "projected winner");
    nameLine.append(" ", check);
  }
  team.append(nameLine);
  team.append(element("small", "", `${side} · ${id}`));
  row.append(team);
  row.append(element("span", "team-win", probability === undefined ? "—" : formatPercent(probability)));
  row.append(element("span", "team-score", score === undefined || score === null ? "—" : String(score)));
  return row;
}

async function loadTeams(league) {
  const home = byId("home-team");
  const away = byId("away-team");
  home.disabled = true;
  away.disabled = true;
  home.replaceChildren(element("option", "", "Loading teams…"));
  away.replaceChildren(element("option", "", "Loading teams…"));
  try {
    const teams = await api(`/api/v1/leagues/${encodeURIComponent(league)}/teams`);
    home.replaceChildren();
    away.replaceChildren();
    if (teams.length < 2) {
      home.append(element("option", "", "Refresh history to load teams"));
      away.append(element("option", "", "Refresh history to load teams"));
      return;
    }
    for (const [index, team] of teams.entries()) {
      const homeOption = element("option", "", `${team.display_name} (${team.team_id})`);
      homeOption.value = team.team_id;
      homeOption.dataset.name = team.display_name;
      home.append(homeOption);
      const awayOption = homeOption.cloneNode(true);
      away.append(awayOption);
      if (index === 1) away.value = team.team_id;
    }
    home.disabled = false;
    away.disabled = false;
  } catch (error) {
    home.replaceChildren(element("option", "", error.message));
    away.replaceChildren(element("option", "", error.message));
  }
}

function renderLabResult(result) {
  const root = byId("lab-result");
  root.replaceChildren();
  const shell = element("div", "result-shell");
  shell.append(element("span", "result-kicker", `${result.league.toUpperCase()} · ${result.simulations.toLocaleString()} simulations`));
  const matchup = element("div", "result-matchup");
  const homeProjectedWinner = result.home_win_probability > result.away_win_probability;
  const awayProjectedWinner = result.away_win_probability > result.home_win_probability;
  matchup.append(resultTeam(
    result.home_team_name,
    result.projected_home_score,
    result.home_score_interval_80,
    homeProjectedWinner,
  ));
  matchup.append(element("span", "result-vs", result.neutral_site ? "NEUTRAL" : "VS"));
  matchup.append(resultTeam(
    result.away_team_name,
    result.projected_away_score,
    result.away_score_interval_80,
    awayProjectedWinner,
  ));
  shell.append(matchup);

  const bar = element("div", "probability-bar");
  const homeBar = element("div", "probability-home");
  const awayBar = element("div", "probability-away");
  const decisive = Math.max(0.0001, result.home_win_probability + result.away_win_probability);
  homeBar.style.width = `${(result.home_win_probability / decisive) * 100}%`;
  awayBar.style.width = `${(result.away_win_probability / decisive) * 100}%`;
  bar.append(homeBar, awayBar);
  shell.append(bar);
  const legend = element("div", "probability-legend");
  legend.append(
    element("span", "", `${formatPercent(result.home_win_probability)} home win`),
    element("span", "", `${formatPercent(result.away_win_probability)} away win`),
  );
  shell.append(legend);

  const stats = element("div", "result-stats");
  stats.append(
    resultStat(formatScore(result.projected_total, true), "Projected total"),
    resultStat(
      `${result.projected_margin > 0 ? "+" : ""}${formatScore(result.projected_margin, true)}`,
      "Home margin",
    ),
    resultStat(result.confidence_label.replaceAll("_", " "), "Data coverage"),
  );
  shell.append(stats);
  shell.append(element(
    "p",
    "result-evidence",
    `${result.evidence_status.replaceAll("_", " ")} · Data through ${result.data_through ? shortDate(result.data_through) : "not available"}. ${result.limitations[0]}`,
  ));
  root.append(shell);
}

function resultTeam(name, score, interval, projectedWinner) {
  const team = element("div", "result-team");
  team.append(element("strong", "", formatScore(score, true)));
  const nameLine = element("span", "", name);
  if (projectedWinner) {
    const check = element("span", "winner-check", "✓");
    check.title = "Projected winner";
    check.setAttribute("aria-label", "projected winner");
    nameLine.append(" ", check);
  }
  team.append(nameLine);
  team.append(element("small", "", `80% range ${interval.low}–${interval.high}`));
  return team;
}

function resultStat(value, label) {
  const node = element("div");
  node.append(element("strong", "", value), element("small", "", label));
  return node;
}

function activateView(viewId) {
  document.querySelectorAll(".mode-tab").forEach((item) => {
    item.classList.toggle("is-active", item.dataset.view === viewId);
  });
  document.querySelectorAll(".view-panel").forEach((panel) => {
    panel.hidden = panel.id !== viewId;
  });
}

function wireEvents() {
  document.querySelectorAll(".mode-tab").forEach((button) => {
    button.addEventListener("click", () => activateView(button.dataset.view));
  });

  document.querySelectorAll("[data-open-view]").forEach((link) => {
    link.addEventListener("click", () => {
      activateView(link.dataset.openView);
    });
  });

  byId("league-strip").addEventListener("click", (event) => {
    const button = event.target.closest(".league-chip");
    if (!button) return;
    document.querySelectorAll(".league-chip").forEach((item) => item.classList.remove("is-active"));
    button.classList.add("is-active");
    state.activeLeague = button.dataset.league;
    renderSchedule();
  });

  byId("sim-league").addEventListener("change", (event) => loadTeams(event.target.value));

  byId("refresh-button").addEventListener("click", async () => {
    const button = byId("refresh-button");
    button.disabled = true;
    button.textContent = "Refreshing…";
    try {
      const result = await api("/api/v1/data/refresh", {
        method: "POST",
        body: JSON.stringify({ days: 7, force: true }),
      });
      button.textContent = result.status === "ok" ? "Data refreshed" : "Partial refresh";
      await loadWeek();
      await loadTeams(byId("sim-league").value);
    } catch (error) {
      button.textContent = `Refresh failed: ${error.message}`;
    } finally {
      setTimeout(() => {
        button.disabled = false;
        button.textContent = "↻ Refresh";
      }, 1800);
    }
  });

  byId("simulator-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = byId("simulate-button");
    const home = byId("home-team");
    const away = byId("away-team");
    if (home.value === away.value) {
      byId("lab-result").replaceChildren(element("div", "lab-placeholder", "Choose two different teams."));
      return;
    }
    button.disabled = true;
    button.textContent = "Running simulations…";
    try {
      const result = await api("/api/v1/simulations/hypothetical", {
        method: "POST",
        body: JSON.stringify({
          league: byId("sim-league").value,
          home_team_id: home.value,
          away_team_id: away.value,
          home_team_name: home.selectedOptions[0]?.dataset.name || home.value,
          away_team_name: away.selectedOptions[0]?.dataset.name || away.value,
          neutral_site: byId("neutral-site").checked,
          simulations: Number(byId("simulations").value),
          seed: Number(byId("seed").value),
        }),
      });
      renderLabResult(result);
    } catch (error) {
      byId("lab-result").replaceChildren(element("div", "lab-placeholder", error.message));
    } finally {
      button.disabled = false;
      button.textContent = "Run matchup simulation";
    }
  });
}

async function start() {
  wireEvents();
  await Promise.all([loadHealth(), loadLeagues()]);
  await loadWeek();
}

start().catch((error) => renderScheduleError(error));
