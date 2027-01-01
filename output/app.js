"use strict";

// Live data comes straight from ESPN in the browser (the daily build can't keep up with a game in progress).
const ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl";
// The site's small server (Cloudflare Worker, worker/ in the repo): Yahoo sign-in and the AI chat. Empty until it's
// deployed; those features stay hidden without it. localStorage "nflprops.worker" overrides it for testing.
// Enable optional Yahoo sign-in and AI chat only after deploying Nick's own Worker.
const WORKER_URL = (() => { try { return JSON.parse(localStorage.getItem("nflprops.worker")) || ""; } catch { return ""; } })() || "";
const ESPN_TO_SLEEPER = { WSH: "WAS" };
const LIVE_MS = 30000;   // scores and box scores while a game is on
const IDLE_MS = 300000;  // scores when nothing is live
const GAME_MS = 8000;    // play-by-play for the game that's open
const META_MS = 60000;   // checks for a new build
const UNAVAILABLE = new Set(["Out", "IR", "PUP", "Suspended", "NA", "Doubtful", "COV", "DNR"]);
const SHORT = {
  pass_yd: "Pass Yds", pass_td: "Pass TD", pass_cmp: "Comp", pass_att: "Pass Att", pass_int: "INT",
  rush_yd: "Rush Yds", rush_att: "Rush Att", rec: "Rec", rec_yd: "Rec Yds", rush_rec_yd: "Rush+Rec",
  anytime_td: "Anytime TD", fpts: "Fantasy Pts",
};
const LINE_FROM = { dk: "DraftKings", sleeper: "Sleeper Picks", ours: "Our estimate" };
const LINE_TAG = { dk: "DK", sleeper: "SLP", ours: "est" };
const INJ_SHORT = { Questionable: "Q", Doubtful: "D", Out: "OUT", IR: "IR", PUP: "PUP", Suspended: "SUS", NA: "NA", COV: "COV", DNR: "DNR" };

const S = {
  data: null, track: null, generatedAt: null,
  maeDisplay: null, maeBodyHash: null, maeRequestBoard: null, maeTargets: new Set(), maeExpiryTimer: null,
  byId: {}, byKey: {},
  games: {},           // game id -> schedule merged with the latest ESPN scoreboard
  propEvents: {},      // Exact ESPN event/athlete evidence; separate from fantasy live stats.
  propSleeper: null,   // Period-bound provisional feed, never a final outcome.
  live: {},            // player id -> stat line from ESPN's box score (Sleeper field names)
  boxLoaded: new Set(),
  boxFinal: new Set(),
  liveAt: null,
  tab: "props",
  f: { pos: "ALL", game: "", cat: "", q: "", hideOut: true, favs: false, sort: "selected_edge" },
  ff: { pos: "FLEX", sort: "proj", desc: true, shown: 60 },
  open: new Set(), lines: {}, shown: 40,
  gameView: null,      // game id when a game's page is open
  gsub: "plays",       // that page's section: plays, box or props
  sum: {},             // game id -> latest ESPN summary
  liveLines: {},       // player id -> {key: DraftKings in-game line}
  slp: {},             // player id -> Sleeper live stats
  liveOdds: {},        // game id -> DraftKings live spread, total and moneylines
  news: null, newsAt: 0, newsView: "headlines", newsMine: false,
  pnews: {},           // player id -> notes and headlines loaded from ESPN
  slpOk: false,
  injNews: {},         // player id -> injury news from ESPN newer than our build
  injAt: {},           // game id -> when its pregame injury news was last checked
  seenPlays: {},       // game id -> play ids already shown
  openDrives: new Set(),
  gs: {},              // game id -> that game page's tab and filters
  viewWeek: null,      // a finished week shown in the scores bar (null = this week)
  weeks: {},           // week -> that finished week's data (data/weeks/)
  pastGames: {},       // game id -> a game from a finished week
  futureGames: {},     // game id -> an upcoming game in a later week (data/teams.json)
  teamsData: null,     // the season schedule and every team's depth chart
  teamView: null,      // Teams tab: the team open (null = all teams)
  favs: new Set(store("favs") || []),
  // Scoring for QB/RB/WR/TE: a preset (Sleeper or ESPN, PPR or half) or a saved Sleeper league's exact settings.
  // Kickers and defenses always use ESPN standard scoring.
  sc: store("scoring") || { mode: "sleeper", half: store("half") === true },
  leagues: store("leagues") || [],      // [{id, name, season, settings}]
  scFound: null, scMsg: "",
  mine: store("mine") || [],
  cmp: store("cmp") || [null, null],    // the two players on the Compare tab
  trade: store("trade") || { give: [], get: [] },
  yahoo: store("yahoo") || null,       // Yahoo tokens (from the Worker's sign-in)
  chat: [], chatBusy: false,
  sync: store("sync") || null,         // the synced Sleeper league: {league_id, user_id, roster_id, name}
  leagueData: null, ideas: null, syncMsg: "", syncFound: null, syncUser: null,   // My Picks: [{pid, key, dir, line, season, week, at}]
};

// ---------------------------------------------------------------- helpers

function store(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem("nflprops." + key));
    localStorage.setItem("nflprops." + key, JSON.stringify(value));
  } catch { return null; }
}
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmt = (v, d = 1) => (v == null || Number.isNaN(v) ? "-" : (Math.round(v * 10 ** d) / 10 ** d).toFixed(d));
// Fantasy points to the hundredth, like Sleeper and ESPN
const fmtPts = (v) => fmt(v, 2);
const fmtStat = (key, v) => (v == null ? "-" : key.endsWith("_yd") || key === "fpts" ? fmt(v, key === "fpts" ? 2 : 0) : fmt(v, Number.isInteger(v) ? 0 : 1));
const teamCode = (abbr) => ESPN_TO_SLEEPER[abbr] || abbr;
const photo = (id) => `https://sleepercdn.com/content/nfl/players/thumb/${id}.jpg`;
const logo = (team) => `https://sleepercdn.com/images/team_logos/nfl/${team.toLowerCase()}.png`;

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}

function normName(name) {
  return name.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[.'’,]/g, "").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim();
}

// Same as ppr_points() in pull/scoring.py (Sleeper's standard PPR)
function observedComponent(s, key) {
  if (!s || typeof s !== "object" || Array.isArray(s)) return null;
  if (!Object.hasOwn(s, key)) return Object.hasOwn(s, "_presence") ? null : 0;
  const value = s[key];
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (s._presence?.kind !== "projection" && !["pts_ppr", "pts_half_ppr"].includes(key)
      && (!Number.isSafeInteger(value) || !key.endsWith("_yd") && value < 0)) return null;
  return value;
}

function ppr(s) {
  let total = 0;
  for (const [k, w] of Object.entries(S.data.scoring)) {
    const value = observedComponent(s, k);
    if (value === null) return null;
    total += w * value;
  }
  const defensive = observedComponent(s, "idp_fum_rec");
  if (defensive === null) return null;
  if (defensive) total -= S.data.scoring.fum_rec_td * observedComponent(s, "fum_rec_td");
  return Math.round(total * 100) / 100;
}

function statValue(key, s) {
  if (key === "rush_rec_yd" || key === "anytime_td") {
    const keys = key === "rush_rec_yd" ? ["rush_yd", "rec_yd"] : ["rush_td", "rec_td"];
    const values = keys.map(k => observedComponent(s, k));
    return values.includes(null) ? null : values.reduce((sum, x) => sum + x, 0);
  }
  if (key === "fpts") return fantasyPts(s, "WR");
  return observedComponent(s, key);
}

function kickoffText(iso) {
  const d = new Date(iso);
  const day = d.toLocaleDateString(undefined, { weekday: "short" });
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return `${day} ${time}`;
}

function gameStatus(g) {
  if (!g) return "Not playing this week";
  if (g.state === "pre") return kickoffText(g.kickoff);
  return g.detail || (g.state === "post" ? "Final" : "Live");
}

// ---------------------------------------------------------------- live data

// A player's stat line this week: ESPN's live box score first, then Sleeper's (from the last build).
// null before kickoff. {none: true} when the game is final and the player never showed up in the box score.
// Live stats: Sleeper's own feed first (what the Sleeper app shows), then ESPN's box score, then the last build.
function current(p) {
  const g = S.games[p.game_id];
  if (!g || g.state === "pre") return null;
  const slp = S.slp[p.id];
  const stats = (slp && slpPlayed(slp) ? slp : null) || S.live[p.id] || p.actual?.stats;
  if (stats) return { stats, none: false };
  if (g.state === "post" && (S.slpOk || S.boxLoaded.has(p.game_id))) return { stats: {}, none: true };
  return { stats: {}, none: false };
}

function slpPlayed(s) {
  return (s.gp || 0) > 0 || (s.off_snp || 0) > 0 || s.pts_ppr != null;
}

function livePPR(p) {
  const c = current(p);
  return c && !c.none ? fantasyPts(c.stats, p.pos) : null;
}

// Same as fantasy_points() in pull/scoring.py: Sleeper PPR or half PPR for skill players, ESPN standard for K and DEF
function fantasyPts(s, pos) {
  const table = (t, x = s) => Object.entries(t).reduce((a, [k, w]) => a + w * (x[k] || 0), 0);
  const tier = (v, tiers) => tiers.find(([most]) => v <= most)[1];
  if (pos === "K") {
    const k = { ...s };
    // Sleeper reports one of the 50-59 / 60+ splits; derive the other (projections have neither: 50-59)
    const fifty = k.fgm_50p || 0;
    if (k.fgm_60p == null) k.fgm_60p = k.fgm_50_59 != null ? fifty - k.fgm_50_59 : 0;
    if (k.fgm_50_59 == null) k.fgm_50_59 = Math.max(0, fifty - k.fgm_60p);
    return Math.round((ppr(s) + table(S.data.scoring_k, k)) * 100) / 100;
  }
  if (pos === "DEF") {
    return Math.round((table(S.data.scoring_def) + tier(s.pts_allow || 0, S.data.def_tiers.pts) + tier(s.yds_allow || 0, S.data.def_tiers.yds)) * 100) / 100;
  }
  return skillPts(s, pos);
}

function currentLeague() {
  return S.sc.mode === "league" ? S.leagues.find((l) => l.id === S.sc.league) : null;
}

// QB/RB/WR/TE points in the chosen scoring
function skillPts(s, pos) {
  const lg = currentLeague();
  if (lg) return scoreWith(lg.settings, s, pos);
  let t = ppr(s);
  if (t === null) return null;
  if (S.sc.mode === "espn") t -= observedComponent(s, "pass_int");  // ESPN takes 2 per interception, Sleeper 1
  if (S.sc.half) t -= 0.5 * observedComponent(s, "rec");
  return Math.round(t * 100) / 100;
}

// Score a stat line with Sleeper league settings: each setting's weight times the matching stat. Bonuses Sleeper
// keeps as their own stats (TE premium, 100-yard games and so on) are derived from the base stats when missing.
function scoreWith(w, s, pos) {
  let t = 0;
  for (const [k, v] of Object.entries(w || {})) {
    if (!v) continue;
    const x = Object.hasOwn(s, k) ? observedComponent(s, k) : derivedStat(k, s, pos);
    if (x === null) return null;
    t += v * x;
  }
  return Math.round(t * 100) / 100;
}

function derivedStat(k, s, pos) {
  const component = field => Object.hasOwn(s, field) ? observedComponent(s, field) : null;
  const threshold = (value, cutoff) => value === null ? null : Number(value >= cutoff);
  let m = k.match(/^bonus_rec_(te|rb|wr|qb)$/);
  if (m) return !pos ? null : pos.toLowerCase() === m[1] ? component("rec") : 0;
  m = k.match(/^bonus_(pass|rush|rec)_yd_(\d+)$/);
  if (m) return threshold(component(m[1] + "_yd"), +m[2]);
  m = k.match(/^bonus_rush_rec_yd_(\d+)$/);
  if (m) {
    const rush = component("rush_yd"), rec = component("rec_yd");
    return rush === null || rec === null ? null : threshold(rush + rec, +m[1]);
  }
  if (k === "bonus_pass_cmp_25") return threshold(component("pass_cmp"), 25);
  if (k === "bonus_rush_att_20") return threshold(component("rush_att"), 20);
  return observedComponent(s, k);
}

const isDefault = () => S.sc.mode === "sleeper";

function projPts(p) {
  if (p.pos === "K" || p.pos === "DEF") return p.proj_ppr;
  if (isDefault()) return S.sc.half ? (Number.isFinite(p.proj_half) ? p.proj_half : null) : p.proj_ppr;
  return p.proj && Object.keys(p.proj).length ? skillPts(p.proj, p.pos) : null;
}

function logPts(p, x) {
  if (isDefault()) return S.sc.half ? x.h : x.pts;
  return x.st ? skillPts(x.st, p.pos) : null;
}

function avgPts(p) {
  if (p.pos === "K" || p.pos === "DEF") return p.avg_ppr;
  if (isDefault()) return S.sc.half ? (Number.isFinite(p.avg_half) ? p.avg_half : null) : p.avg_ppr;
  const pts = (p.log || []).map((x) => logPts(p, x)).filter((v) => v != null);
  return pts.length ? Math.round((pts.reduce((a, b) => a + b, 0) / pts.length) * 100) / 100 : null;
}

function scoringName() {
  const lg = currentLeague();
  if (lg) return lg.name;
  return `${S.sc.mode === "espn" ? "ESPN" : "Sleeper"} ${S.sc.half ? "Half PPR" : "PPR"}`;
}

// The fantasy points prop in the current scoring (half PPR swaps in its own numbers)
function pv(p, prop) {
  if (prop.key !== "fpts" || (isDefault() && !S.sc.half)) return prop;
  if (isDefault()) {
    const values = prop.values.filter(x => Number.isFinite(x.h)).map(x => ({ ...x, v: x.h }));
    const missing = !Number.isFinite(prop.adj_h) || !Number.isFinite(prop.line_h);
    return { ...prop, line: missing ? null : prop.line_h, adj: missing ? null : prop.adj_h,
      proj: Number.isFinite(prop.proj_h) ? prop.proj_h : null, lean: missing ? null : prop.lean,
      over: missing ? 0 : values.filter(x => x.v > prop.line_h).length, n: values.length, values,
      scoring_missing: missing };
  }
  // Any other scoring: re-score his games and his projection, keep the matchup adjustment
  const byWeek = Object.fromEntries((p.log || []).map((x) => [x.w, x]));
  const values = prop.values.map((x) => { const g = byWeek[x.w]; const v = g ? logPts(p, g) : null; return { ...x, v: v ?? x.v }; });
  const proj = projPts(p);
  const adj = proj != null ? Math.round(proj * (prop.mf ?? 1) * 100) / 100 : prop.adj;
  const line = adj != null ? Math.floor(adj) + 0.5 : prop.line;
  return { ...prop, values, proj, adj, line, over: values.filter((x) => x.v > line).length };
}

// Where a prop stands. dir is the side being tracked (a pick or lean), or null.
function propFinal(g) {
  return g?.state === "post" && typeof g.detail === "string" && /^Final(?:\/\d*OT)?$/i.test(g.detail.trim());
}

function propPickBound(m, p, g) {
  const id = x => typeof x === "string" && Boolean(x.trim()) || Number.isSafeInteger(x) && x >= 0;
  return !!(m && p && g && m.schema_version === "mypicks-player-game-v1"
    && [m.pid, p.id, m.gid, p.game_id, g.id].every(id)
    && String(m.pid) === String(p.id) && String(m.gid) === String(p.game_id) && String(m.gid) === String(g.id)
    && m.season === S.data.season && m.week === S.data.week && m.team === p.team
    && (m.espn_id == null || id(m.espn_id) && id(p.espn_id) && String(m.espn_id) === String(p.espn_id))
    && typeof m.kickoff === "string" && Number.isFinite(Date.parse(m.kickoff)) && Date.parse(m.kickoff) === Date.parse(g.kickoff)
    && m.period === "full_game_including_overtime" && m.stat_source === "ESPN_EVENT_BOXSCORE");
}

function propValue(stats, key) {
  const fields = key === "rush_rec_yd" ? ["rush_yd", "rec_yd"] : key === "anytime_td" ? ["rush_td", "rec_td"] : [key];
  if (!["pass_yd", "pass_td", "pass_cmp", "pass_att", "pass_int", "rush_yd", "rush_att", "rec", "rec_yd", "rush_rec_yd", "anytime_td"].includes(key)) return null;
  if (!stats || !fields.every(k => Object.hasOwn(stats, k) && Number.isFinite(stats[k])
    && (k.endsWith("_yd") || Number.isSafeInteger(stats[k]) && stats[k] >= 0))) return null;
  return fields.reduce((sum, k) => sum + stats[k], 0);
}

function recordPropEvidence(id, summary, board) {
  if (board !== S.data) return;
  S.propEvents ||= {};
  delete S.propEvents[id];
  const g = S.games[id], header = summary.header;
  const c = header?.competitions?.find(x => String(x.id) === String(id));
  const week = typeof header?.week === "object" ? header.week?.number : header?.week;
  if (board !== S.data || !g || String(g.id) !== String(id) || String(header?.id) !== String(id) || !c
    || !Number.isSafeInteger(header.season?.year) || header.season.year !== board.season
    || header.season.type !== 2
    || !Number.isSafeInteger(week) || week !== board.week
    || typeof c.date !== "string" || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(c.date)
    || !Number.isFinite(Date.parse(c.date)) || Date.parse(c.date) !== Date.parse(g.kickoff)) return;
  const identities = new Map(), players = {};
  for (const p of board.players || []) if (String(p.game_id) === String(id) && p.espn_id != null) {
    const key = String(p.espn_id);
    identities.set(key, identities.has(key) ? null : p);
  }
  const number = raw => typeof raw === "number" && Number.isFinite(raw) ? raw
    : typeof raw === "string" && /^-?\d+(?:\.\d+)?$/.test(raw.trim()) ? Number(raw) : null;
  for (const team of summary.boxscore?.players || []) {
    const abbr = teamCode(team.team?.abbreviation);
    if (![g.home, g.away].includes(abbr)) continue;
    for (const group of team.statistics || []) for (const athlete of group.athletes || []) {
      const p = identities.get(String(athlete.athlete?.id));
      if (!p || p.team !== abbr) continue; // Never resolve a statistical outcome by name.
      const row = players[p.id] ||= { stats: {}, played: false, dnp: false, conflict: false, espn_id: String(p.espn_id), team: abbr };
      if (athlete.didNotPlay === true) row.dnp = true;
      if (athlete.didNotPlay === false) row.played = true;
      const vals = Object.fromEntries((group.labels || []).map((label, n) => [label, athlete.stats?.[n]]));
      const pairs = group.name === "passing" ? { pass_yd: "YDS", pass_td: "TD", pass_int: "INT" }
        : group.name === "rushing" ? { rush_yd: "YDS", rush_att: "CAR", rush_td: "TD" }
        : group.name === "receiving" ? { rec: "REC", rec_yd: "YDS", rec_td: "TD", rec_tgt: "TGTS" } : {};
      const values = Object.fromEntries(Object.entries(pairs).map(([key, label]) => [key, number(vals[label])]));
      if (group.name === "passing") {
        const parts = typeof vals["C/ATT"] === "string" ? vals["C/ATT"].split("/") : [];
        values.pass_cmp = parts.length === 2 ? number(parts[0]) : null;
        values.pass_att = parts.length === 2 ? number(parts[1]) : null;
      }
      for (const [key, value] of Object.entries(values)) {
        if (Object.hasOwn(row.stats, key) && row.stats[key] !== value) row.conflict = true;
        row.stats[key] = value;
        if (Number.isSafeInteger(value) && (key.endsWith("_yd") ? value !== 0 : value > 0)) row.played = true;
      }
      if (row.dnp && row.played) row.conflict = true;
    }
  }
  S.propEvents[id] = { gid: String(id), kickoff: g.kickoff, season: board.season, week: board.week, players, source: "ESPN_EVENT_BOXSCORE",
    observed_at: new Date().toISOString(), final: propFinal(g) && propFinal({ state: c.status?.type?.state, detail: c.status?.type?.shortDetail })
      && c.status?.type?.completed === true };
}

function propStatus(p, key, line, dir, saved = null) {
  const unknown = reason => ({ v: null, res: "unresolved", final: false, reason });
  const g = p && S.games[p.game_id];
  if (saved && !propPickBound(saved, p, g)) return unknown("Saved player/game/period binding unavailable; stored record retained");
  if (!p || !g || String(g.id) !== String(p.game_id)) return unknown("Player/game identity unavailable");
  if (!Number.isFinite(line) || dir != null && !["over", "under"].includes(dir)) return unknown("Saved line or direction unavailable");
  if (key === "fpts" && saved) return unknown("Saved fantasy-point scoring/source completeness unavailable; stored record retained");
  if (g.state === "pre") return null;
  if (!["in", "post"].includes(g.state)) return unknown("Game status unavailable");
  if (key === "fpts") {
    const c = current(p);
    if (!c || c.none || !c.stats || typeof c.stats !== "object" || Array.isArray(c.stats) || !Object.keys(c.stats).length) {
      return unknown("Provisional fantasy points unavailable; no current player statistic row");
    }
    const v = livePPR(p);
    if (!Number.isFinite(v)) return unknown("Provisional fantasy points unavailable in current scoring");
    // Preserve the existing scoring display, including its uncertified sparse
    // inputs. Neither game finality nor the current scoring settles a saved FPts pick.
    return { v, res: g.state === "in" ? "live" : "pending", final: false,
      reason: "Provisional fantasy points in current scoring; complete source/scoring evidence is not certified" };
  }
  const event = S.propEvents?.[p.game_id];
  const scoped = event?.season === S.data.season && event?.week === S.data.week
    && event.gid === String(p.game_id) && Date.parse(event.kickoff) === Date.parse(g.kickoff) && event.source === "ESPN_EVENT_BOXSCORE";
  const candidate = scoped ? event.players[p.id] : null;
  const row = candidate?.team === p.team && candidate?.espn_id === String(p.espn_id) ? candidate : null;
  if (row?.conflict) return unknown("Conflicting participation or statistical evidence");
  if (row?.dnp && event.final && propFinal(g)) return { v: null, res: "dnp", final: true };
  let v = row?.played ? propValue(row.stats, key) : null;
  if (v == null && g.state === "in" && S.propSleeper?.board === S.data) {
    const stats = S.propSleeper.players[p.id];
    if (stats && (["gp", "off_snp", "pass_att", "rush_att", "rec"].some(k => Number.isSafeInteger(stats[k]) && stats[k] > 0))) v = propValue(stats, key);
  }
  if (v == null) return unknown("Requested statistic or confirmed participation unavailable");
  if (g.state !== "post" || !propFinal(g) || !event?.final) return { v, res: g.state === "in" ? "live" : "pending", final: false };
  const over = v > line;
  return { v, res: v === line ? "push" : dir ? ((dir === "over") === over ? "hit" : "miss") : over ? "over" : "under", final: true };
}

function twoPointScorers(text) {
  let m = text.match(/\(([^()]+?) pass to ([^()]+?) for two-point conversion\)/i);
  if (m) return [["pass_2pt", m[1]], ["rec_2pt", m[2]]];
  m = text.match(/\(([^()]+?) run for two-point conversion\)/i);
  if (m) return [["rush_2pt", m[1]]];
  return [];
}

// Per-player stat lines from an ESPN game summary, in Sleeper's field names (tools/verify.py checks this against
// Sleeper's final numbers)
function liveStatsFromSummary(summary) {
  const out = {};
  const line = (name, team) => (out[`${normName(name)}|${team}`] ??= {});
  for (const team of summary.boxscore?.players || []) {
    const abbr = teamCode(team.team.abbreviation);
    for (const group of team.statistics || []) {
      const labels = group.labels || [];
      for (const a of group.athletes || []) {
        const s = line(a.athlete.displayName, abbr);
        const vals = Object.fromEntries(labels.map((l, i) => [l, a.stats?.[i]]));
        const num = (k) => parseFloat(String(vals[k] ?? "0").replace("--", "0")) || 0;
        if (group.name === "passing") {
          const [cmp, att] = String(vals["C/ATT"] || "0/0").split("/");
          Object.assign(s, { pass_cmp: +cmp || 0, pass_att: +att || 0, pass_yd: num("YDS"), pass_td: num("TD"), pass_int: num("INT") });
        } else if (group.name === "rushing") {
          Object.assign(s, { rush_att: num("CAR"), rush_yd: num("YDS"), rush_td: num("TD") });
        } else if (group.name === "receiving") {
          Object.assign(s, { rec: num("REC"), rec_yd: num("YDS"), rec_td: num("TD"), rec_tgt: num("TGTS") });
        } else if (group.name === "fumbles") {
          Object.assign(s, { fum_lost: num("LOST") });
        } else if (group.name === "kicking") {
          const [fgm, fga] = String(vals.FG || "0/0").split("/").map((x) => +x || 0);
          const [xpm, xpa] = String(vals.XP || "0/0").split("/").map((x) => +x || 0);
          Object.assign(s, { fgm, fga, fgmiss: Math.max(0, fga - fgm), xpm, xpmiss: Math.max(0, xpa - xpm) });
        }
      }
    }
  }
  for (const play of summary.scoringPlays || []) {
    const abbr = teamCode(play.team?.abbreviation || "");
    // Field goal distances decide kicker points: "Chris Boswell 31 Yd Field Goal"
    const fg = (play.text || "").match(/^(.+?) (\d+) Yd Field Goal/i);
    if (fg) {
      const d = +fg[2];
      const bucket = d < 20 ? "fgm_0_19" : d < 30 ? "fgm_20_29" : d < 40 ? "fgm_30_39" : d < 50 ? "fgm_40_49" : "fgm_50p";
      const s = line(fg[1], abbr);
      s[bucket] = (s[bucket] || 0) + 1;
    }
    for (const [field, name] of twoPointScorers(play.text || "")) {
      const s = line(name, abbr);
      s[field] = (s[field] || 0) + 1;
    }
  }
  return out;
}

async function pollScores() {
  const d = await getJSON(`${ESPN}/scoreboard?seasontype=2&week=${S.data.week}&dates=${S.data.season}`);
  if (!Array.isArray(d.events)) throw new Error("Invalid scoreboard response");
  let matched = 0;
  for (const e of d.events) {
    const g = S.games[e.id];
    if (!g) continue;
    matched += 1;
    const c = e.competitions[0];
    const home = c.competitors.find((x) => x.homeAway === "home");
    const away = c.competitors.find((x) => x.homeAway === "away");
    const sit = c.situation || {};
    const possTeam = [home, away].find((x) => x.team.id === sit.possession);
    Object.assign(g, {
      state: e.status.type.state,
      detail: e.status.type.shortDetail,
      home_score: home.score === "" ? null : +home.score,
      away_score: away.score === "" ? null : +away.score,
      poss: possTeam ? teamCode(possTeam.team.abbreviation) : null,
      dd: e.status.type.state === "in" ? sit.shortDownDistanceText || sit.downDistanceText || "" : "",
      period: e.status.period, clockSec: e.status.clock,
      // timeouts (3 per half), the current drive and the ball spot, straight from ESPN's scoreboard
      homeTO: e.status.type.state === "in" ? sit.homeTimeouts ?? null : null,
      awayTO: e.status.type.state === "in" ? sit.awayTimeouts ?? null : null,
      drive: e.status.type.state === "in" ? sit.lastPlay?.drive?.description || "" : "",
      lastPlay: e.status.type.state === "in" && sit.lastPlay?.id ? {
        id: sit.lastPlay.id, text: sit.lastPlay.text, type: sit.lastPlay.type, scoreValue: sit.lastPlay.scoreValue,
        scoringPlay: (sit.lastPlay.scoreValue || 0) > 0, statYardage: sit.lastPlay.statYardage, start: sit.lastPlay.start, end: sit.lastPlay.end,
        period: { number: e.status.period }, clock: { displayValue: e.status.displayClock },
        homeScore: home.score === "" ? null : +home.score, awayScore: away.score === "" ? null : +away.score,
      } : null,
      spot: e.status.type.state === "in" && sit.yardLine != null ? { yardLine: sit.yardLine, down: sit.down, distance: sit.distance, text: sit.downDistanceText, team: sit.possession } : null,
      rz: e.status.type.state === "in" && !!sit.isRedZone,
    });
  }
  return matched;
}

// DraftKings' in-game lines, via ESPN (same markets as pull/books.py)
const CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl";
const DK_MARKETS = {
  "Total Passing Yards (incl. overtime)": "pass_yd", "Total Pass Completions (incl. overtime)": "pass_cmp",
  "Total Passing Attempts (incl. overtime)": "pass_att", "Total Passing Touchdowns (incl. overtime)": "pass_td",
  "Total Passing Interceptions (incl. overtime)": "pass_int", "Total Rushing Yards (incl. overtime)": "rush_yd",
  "Total Carries (incl. overtime)": "rush_att", "Total Receptions (incl. overtime)": "rec",
  "Total Receiving Yards (incl. overtime)": "rec_yd", "Total Rushing Plus Receiving Yards (incl. overtime)": "rush_rec_yd",
};

async function pollLiveLines(ids) {
  await Promise.all(ids.map(async (id) => {
    try {
      const d = await getJSON(`${CORE}/events/${id}/competitions/${id}/odds`);
      const it = (d.items || []).find((x) => x.provider?.id === "200");
      if (it && it.spread != null) S.liveOdds[id] = { spread: +it.spread, total: it.overUnder, ml_home: it.homeTeamOdds?.moneyLine, ml_away: it.awayTeamOdds?.moneyLine };
    } catch { /* live odds are optional */ }
  }));
  await Promise.all(ids.map(async (id) => {
    try {
      const d = await getJSON(`${CORE}/events/${id}/competitions/${id}/odds/200/propBets?limit=1000`);
      for (const item of d.items || []) {
        const key = DK_MARKETS[item.type?.name];
        const espn = (item.athlete?.$ref || "").match(/athletes\/(\d+)/)?.[1];
        const pid = espn && S.byEspn[espn];
        const v = item.current?.target?.value;
        if (key && pid && v != null) (S.liveLines[pid] ??= {})[key] = v;
      }
    } catch (err) {
      console.warn("live lines", id, err);
    }
  }));
}

function liveLineText(p, key, line) {
  const v = S.liveLines[p.id]?.[key];
  if (v == null || S.games[p.game_id]?.state !== "in") return "";
  return ` · <span style="color:var(--amber)">DK live ${v}</span>`;
}

// Every player's live stats in one small request (about 90 KB), keyed by Sleeper id
async function pollSleeper() {
  if (!Object.values(S.games).some((g) => g.state !== "pre")) return;
  const pos = ["QB", "RB", "WR", "TE", "K", "DEF"].map((x) => `position[]=${x}`).join("&");
  const board = S.data;
  try {
    const rows = await getJSON(`https://api.sleeper.app/stats/nfl/${board.season}/${board.week}?season_type=regular&${pos}`);
    if (S.data !== board) return;
    const next = {};
    for (const r of rows || []) if (S.byId[r.player_id] && r.stats) next[r.player_id] = r.stats;
    S.slp = next;
    S.propSleeper = { board, players: next };
    S.slpOk = true;
  } catch (err) {
    if (S.data !== board) return;
    S.propSleeper = null;
    S.slpOk = false;   // fall back to ESPN box scores for every live game
    console.warn("sleeper live", err);
  }
}

// ESPN game summaries: the open game is handled by gameTick. Here: pregame injury news for games kicking off
// soon, and box scores for live games only when Sleeper's feed is down.
async function pollBoxScores() {
  const board = S.data;
  const now = Date.now();
  const soon = (g) => g.state === "pre" && new Date(g.kickoff) - now < 4 * 3600000 && now - (S.injAt[g.id] || 0) > 300000;
  const backup = (g) => g.state === "post" || !S.slpOk && g.state === "in";
  const ids = Object.values(S.games)
    .filter((g) => g.id !== S.gameView && (backup(g) || soon(g)))
    .map((g) => { if (g.state === "pre") S.injAt[g.id] = now; return g.id; });
  await Promise.all(ids.map(async (id) => {
    try {
      const summary = await getJSON(`${ESPN}/summary?event=${id}`);
      applySummary(id, summary, board);
    } catch (err) {
      console.warn("box score", id, err);
    }
  }));
}

function applySummary(id, summary, board = S.data) {
  if (board !== S.data) return;
  recordPropEvidence(id, summary, board);
  S.sum[id] = summary;
  if (!S.games[id]) return;   // a finished week's game: its box score is drawn straight from the summary
  applyInjuries(summary);
  if (!summary.boxscore?.players?.length) return;   // not started yet
  for (const [key, stats] of Object.entries(liveStatsFromSummary(summary))) {
    const pid = S.byKey[key];
    if (pid) S.live[pid] = stats;
  }
  for (const [team, stats] of Object.entries(defenseFromSummary(summary))) {
    if (S.byId[team]) S.live[team] = stats;   // a team defense's Sleeper id is its team code
  }
  S.boxLoaded.add(id);
  if (S.games[id].state === "post") S.boxFinal.add(id);
}

// ESPN lists each team's most recent injury news (game-day inactives included). Anything newer than our last
// build replaces the status shown.
const ESPN_INJ = { "Injured Reserve": "IR", Suspension: "Suspended", "Physically Unable to Perform": "PUP" };
function applyInjuries(summary) {
  for (const team of summary.injuries || []) {
    const abbr = teamCode(team.team?.abbreviation || "");
    for (const i of team.injuries || []) {
      const a = i.athlete || {};
      const pid = S.byEspn[String(a.id)] || S.byKey[`${normName(a.displayName || "")}|${abbr}`];
      if (!pid || !i.date || new Date(i.date) <= new Date(S.generatedAt)) continue;
      const inactive = i.details?.fantasyStatus?.description === "INACTIVE";
      const status = inactive ? "Out" : ESPN_INJ[i.status] || i.status;
      S.injNews[pid] = { status: status === "Active" ? null : status, part: i.details?.type, date: i.date, inactive };
    }
  }
}

function injOf(p) {
  const n = S.injNews[p.id];
  return n ? { status: n.status, part: n.part, news: n } : { status: p.injury, part: p.injury_part, news: null };
}

// Team defense stats from an ESPN summary, in Sleeper's field names (blocked kicks aren't in the feed)
function defenseFromSummary(summary) {
  const comp = summary.header?.competitions?.[0];
  if (!comp) return {};
  const teams = comp.competitors.map((c) => ({ abbr: teamCode(c.team.abbreviation), id: c.team.id, score: +c.score || 0 }));
  const out = {};
  for (const t of teams) out[t.abbr] = { sack: 0, int: 0, fum_rec: 0, ff: 0, def_td: 0, def_st_td: 0, safe: 0 };
  const other = (abbr) => teams.find((t) => t.abbr !== abbr)?.abbr;
  for (const team of summary.boxscore?.players || []) {
    const abbr = teamCode(team.team.abbreviation);
    for (const grp of team.statistics || []) {
      const col = (label) => (grp.labels || []).indexOf(label);
      const sum = (label) => (grp.athletes || []).reduce((a, x) => a + (parseFloat(x.stats?.[col(label)]) || 0), 0);
      if (grp.name === "defensive" && col("SACKS") >= 0) out[abbr].sack += sum("SACKS");
      if (grp.name === "interceptions" && col("INT") >= 0) out[abbr].int += sum("INT");
      if (grp.name === "fumbles") {
        // the other defense recovered what this offense lost
        if (col("LOST") >= 0) out[other(abbr)].fum_rec += sum("LOST");
      }
    }
  }
  for (const play of summary.scoringPlays || []) {
    const abbr = teamCode(play.team?.abbreviation || "");
    const type = play.type?.text || "";
    if (!out[abbr]) continue;
    if (/safety/i.test(type)) out[abbr].safe += 1;
    else if (/(kickoff|punt) return touchdown|blocked (punt|field goal).*touchdown/i.test(type)) out[abbr].def_st_td += 1;
    else if (/(interception|fumble) return touchdown|fumble recovery touchdown/i.test(type)) out[abbr].def_td += 1;
  }
  // Forced fumbles ("FUMBLES (T.Watt)"; unforced ones have no name) and blocked kicks, credited to the team without the ball
  for (const drive of allDrives(summary)) {
    const offense = teamCode(drive.team?.abbreviation || "");
    const defense = other(offense);
    if (!out[defense]) continue;
    for (const play of drive.plays || []) {
      const text = play.text || "";
      if (/no play|reversed/i.test(text)) continue;   // wiped out by a penalty or overturned on review
      out[defense].ff += (text.match(/FUMBLES \([^)]+\)/g) || []).length;
      if (/\bBLOCKED\b/.test(text) && /punt|field goal|extra point|kick/i.test(`${play.type?.text} ${text}`)) out[defense].blk_kick = (out[defense].blk_kick || 0) + 1;
    }
  }
  for (const t of teams) {
    // Points the other team's defense or special teams scored don't count against this defense
    const opp = out[other(t.abbr)];
    const pa = Math.max(0, teams.find((x) => x.abbr !== t.abbr).score - 6 * (opp.def_td + opp.def_st_td));
    const tier = pa === 0 ? "pts_allow_0" : pa <= 6 ? "pts_allow_1_6" : pa <= 13 ? "pts_allow_7_13" : pa <= 20 ? "pts_allow_14_20"
      : pa <= 27 ? "pts_allow_21_27" : pa <= 34 ? "pts_allow_28_34" : "pts_allow_35p";
    Object.assign(out[t.abbr], { pts_allow: pa, [tier]: 1 });
  }
  return out;
}

let liveTimer = null;
// Poll the separate feeds, then redraw. Their update times can differ; only successful scoreboard refreshes advance the score clock.
let ticking = false;
async function liveTick() {
  globalThis.AdditionalProps?.refresh();
  clearTimeout(liveTimer);
  if (ticking) return;
  ticking = true;
  try {
    await pollScores().then((matched) => {
      if (matched > 0) S.liveAt = new Date();  // successful matched scoreboard refresh, not a poll attempt
    }).catch((err) => console.warn("scores", err));
    await pollSleeper();     // first, so the ESPN backup only runs if Sleeper's feed is actually down
    const live = Object.values(S.games).filter((g) => g.state === "in").map((g) => g.id);
    await Promise.all([pollBoxScores(), pollOpenGame(), pollLiveLines(live)]);
  } catch (err) {
    console.warn("live", err);
  }
  ticking = false;
  S.rosKey = null; S.gradeKey = null;     // games may have kicked off: recount rest-of-season points
  updateSub();
  renderScores();
  renderLiveParts();
  const anyLive = Object.values(S.games).some((g) => g.state === "in");
  const soon = Object.values(S.games).some((g) => g.state === "pre" && new Date(g.kickoff) - Date.now() < 10 * 60000);
  const watching = S.gameView && S.games[S.gameView]?.state === "in";
  if (!document.hidden) liveTimer = setTimeout(liveTick, watching ? GAME_MS : anyLive || soon ? LIVE_MS : IDLE_MS);
}

async function pollOpenGame() {
  const board = S.data;
  const id = S.gameView;
  const g = id && gameOf(id);
  if (!g || g.state === "pre" || (g.state === "post" && S.sum[id] && !S.games[id])) return;
  try {
    applySummary(id, await getJSON(`${ESPN}/summary?event=${id}`), board);
    if (S.data === board) syncGameFromSummary(id);
  } catch (err) {
    console.warn("game", id, err);
  }
}

// Opening a game starts a fresh update right away (which then repeats every 15 seconds while it's live)
function gameTick() {
  // a finished week's game only needs its summary once; don't wait for the next live update
  if (S.pastGames[S.gameView] && !S.games[S.gameView]) { pollOpenGame().then(() => { if (S.gameView && S.sum[S.gameView]) renderGame(); }); return; }
  liveTick();
}

// Score and clock from the summary, so the open game is never behind its own play-by-play
function syncGameFromSummary(id) {
  const comp = S.sum[id]?.header?.competitions?.[0];
  if (!comp) return;
  const g = gameOf(id);
  const st = comp.status?.type;
  for (const c of comp.competitors || []) {
    if (c.score != null && c.score !== "") g[c.homeAway === "home" ? "home_score" : "away_score"] = +c.score;
  }
  if (st) Object.assign(g, { state: st.state, detail: st.shortDetail || g.detail });
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && S.data) { refreshMaeDisplayExpiry(); refreshAstraExpiry(); liveTick(); checkMeta(); if (S.tab === "record") renderRecord(); }
});

async function checkMeta() {
  if (S.data) updateSub();
  try {
    const m = await getJSON(`data/meta.json?t=${Date.now()}`);
    if (S.generatedAt && m.generated_at !== S.generatedAt) $("#banner").hidden = false;
  } catch { /* offline or mid-deploy: try again next time */ }
}

// ---------------------------------------------------------------- load

// Optional enhancement starts only AFTER the original R0 render.
function startWeeklyOverlay() {
  const api = globalThis.WeeklyAdaptiveOverlay, board = S.data;
  if (!S.weeklyOverlayReady || !board || typeof api?.load !== "function" || S.weeklyOverlayRequestBoard === board) return;
  S.weeklyOverlayRequestBoard = board;
  const boardHash = S.weeklyOverlayBoardHash;
  Promise.resolve().then(() => api.load(board, boardHash)).then(overlay => {
    if (S.data !== board || S.weeklyOverlayRequestBoard !== board || !S.weeklyOverlayReady) return;
    S.weeklyOverlay = overlay;
    S.weeklyOverlayBoardHash = overlay?.boardHash || null;
    if (overlay && S.gameView) renderGame();
    else if (overlay && S.tab === "props") renderProps();
    if (overlay) {
      startSelectedRankings(board, overlay, api);
      void loadHistoryLinks(board, overlay.boardHash, api);
    }
  }).catch(() => { /* Original R0 remains usable even if the helper fails. */ });
}
// An independently typed display product. Existing selection and probability
// readers below retain their own values, policies and immutable saved rows.
async function startMaeDisplay() {
  const board = S.data, transport = globalThis.WeeklyAdaptiveOverlay, api = globalThis.StatPointMaeV2;
  if (!S.weeklyOverlayReady || !board || !api || typeof transport?.bound !== "function" || S.maeRequestBoard === board) return;
  S.maeRequestBoard = board;
  try {
    const pointer = (await transport.bound("data/weekly-mae-display.json", 16384, fetch, 2000)).value;
    const fields = ["schema_version", "path", "sha256", "bytes", "display_board_sha256", "published_at"].sort();
    if (!pointer || JSON.stringify(Object.keys(pointer).sort()) !== JSON.stringify(fields)
        || pointer.schema_version !== "weekly-mae-display-pointer-v2" || !/^[a-f0-9]{64}$/.test(pointer.sha256)
        || !/^[a-f0-9]{64}$/.test(pointer.display_board_sha256) || pointer.path !== `data/weekly-mae-display/${pointer.sha256}.json`
        || !Number.isInteger(pointer.bytes) || pointer.bytes < 1 || pointer.bytes > 4 * 1024 * 1024 || !Number.isFinite(Date.parse(pointer.published_at))) return;
    const current = await transport.bound("data/week.json", 16 * 1024 * 1024, fetch, 2000);
    if (current.hash !== pointer.display_board_sha256 || JSON.stringify(current.value) !== JSON.stringify(board)) return;
    const saved = await transport.bound(pointer.path, 4 * 1024 * 1024, fetch, 2000);
    if (saved.hash !== pointer.sha256 || saved.bytes !== pointer.bytes || S.data !== board || S.maeRequestBoard !== board || !S.weeklyOverlayReady) return;
    const admitted = api.validate(saved.value);
    // Validate every joined opportunity against the actual board. The helper
    // owns the explicit canonical-to-website identity bridge, never a name join.
    for (const row of admitted.rows) {
      if (row.season !== board.season || row.week !== board.week) throw Error("MAE board period");
      const p = board.players.find(p => String(p.id) === row.sleeper_id && String(p.game_id) === row.website_game_id);
      if (p && !api.matchesPlayer(admitted, p, row.target, board)) throw Error("MAE board identity");
    }
    if (S.data !== board || S.maeRequestBoard !== board) return;
    S.maeDisplay = admitted; S.maeBodyHash = saved.hash;
    S.maeTargets = new Set(admitted.rows.map(row => row.target));
    scheduleMaeDisplayExpiry();
    if (S.gameView) renderGame(); else if (S.tab === "props") renderProps();
  } catch (_) { /* An unavailable new point never invalidates the incumbent. */ }
}

// A display validity timer, not a producer/capture scheduler. Re-check after
// suspended tabs resume; an expired point cannot remain painted until polling.
function scheduleMaeDisplayExpiry() {
  if (S.maeExpiryTimer != null) globalThis.clearTimeout(S.maeExpiryTimer);
  S.maeExpiryTimer = null;
  const api = globalThis.StatPointMaeV2, display = S.maeDisplay, board = S.data;
  const delay = api?.nextExpiryDelay(display, Date.now());
  if (delay == null) return;
  S.maeExpiryTimer = globalThis.setTimeout(() => {
    S.maeExpiryTimer = null;
    if (S.maeDisplay !== display || S.data !== board) return;
    refreshMaeDisplayExpiry();
  }, delay);
}

function refreshMaeDisplayExpiry() {
  if (!S.maeDisplay) return;
  scheduleMaeDisplayExpiry();
  if (S.gameView) renderGame(); else if (S.tab === "props") renderProps();
}

function maeDisplayForecast(p, key, now = Date.now()) {
  try {
    const value = globalThis.StatPointMaeV2?.forPlayer(S.maeDisplay, p, key, S.data, now);
    return value ? { ...value, text: value.value.toFixed(2), meanText: value.expectedMean.toFixed(2) } : null;
  } catch (_) { return null; }
}

function maeDisplayDetails(value) {
  if (!value) return "";
  const row = value.row;
  const stamp = raw => {
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(new Date(raw)); }
    catch (_) { return "Unavailable"; }
  };
  const clocks = [["Information cutoff", row.information_cutoff_utc], ["Issued", row.issued_at], ["Persisted", row.persistence_completed_at], ["Registered deadline", row.issue_deadline_utc], ...(row.expires_at ? [["Display expires", row.expires_at]] : []), ["Kickoff", row.kickoff_utc]];
  return `<details data-mae-display-details><summary>MAE display identity and original clocks</summary>
    <div class="small">${esc(row.method_id)} · ${esc(row.forecast_product)} · ${esc(row.prediction_functional)}${value.frozen ? " · frozen original forecast" : " · provisional"}</div>
    <div class="small">Model <span title="${esc(row.model_version)}">${esc(row.model_version.slice(0, 12))}</span> · Procedure <span title="${esc(row.procedure_version)}">${esc(row.procedure_version.slice(0, 12))}</span></div>
    ${clocks.map(([label, raw]) => `<div class="small" title="${esc(raw)}">${label}: ${esc(stamp(raw))}</div>`).join("")}
    ${row.conditional_on === "observed_statistical_appearance_v1" ? `<div class="small">Conditional on the model's observed statistical-appearance proxy and a known reception statistic. This is not a participation probability or a forecast covering every on-field participant.</div>` : ""}
    <div class="small">The separate mean is from this same model's predictive law; it is not an independently selected lowest-MSE model. Top Picks, ranking leans and probabilities retain their identified selection procedure. The input cutoff is the recorded source snapshot cutoff; upstream publication times are not independently authenticated.</div>
    ${value.fallback ? `<div class="small">Fallback: ${esc(row.fallback_reason)}</div>` : ""}
  </details>`;
}

globalThis.addEventListener("weekly-adaptive-overlay-ready", () => { startWeeklyOverlay(); startOriginalSideRecord(); startMaeDisplay(); });

async function load() {
  S.data = await getJSON(`data/week.json?t=${Date.now()}`);
  S.weeklyOverlay = null; S.weeklyOverlayReady = false;
  S.selectedRankings = null; S.selectedRankingsHash = null;
  S.displayedAttribution = null; S.displayedAttributionRequest = null;
  if (S.displayedAttributionTimer != null) globalThis.clearTimeout(S.displayedAttributionTimer);
  S.displayedAttributionTimer = null;
  if (S.maeExpiryTimer != null) globalThis.clearTimeout(S.maeExpiryTimer);
  S.maeExpiryTimer = null;
  S.maeDisplay = null; S.maeBodyHash = null; S.maeRequestBoard = null; S.maeTargets = new Set();
  S.weeklyOverlayBoardHash = null;
  S.rosKey = null; S.gradeKey = null;
  S.future = null; S.futureLoading = null; S.ideas = null; S.teamWeeksMap = null; S.teamOppsMap = null;
  S.propEvents = {}; S.propSleeper = null;
  S.generatedAt = S.data.generated_at;
  startOriginalSideRecord();
  try { S.track = await getJSON(`data/track_record.json?t=${Date.now()}`); } catch { S.track = null; }
  try { S.dk = await getJSON(`data/dk_backtest.json?t=${Date.now()}`); } catch { S.dk = null; }
  S.byId = {};
  S.byKey = {};
  S.byEspn = {};
  for (const p of S.data.players) {
    S.byId[p.id] = p;
    S.byKey[`${normName(p.name)}|${p.team}`] = p.id;
    if (p.espn_id) S.byEspn[String(p.espn_id)] = p.id;
  }
  for (const g of S.data.games) S.games[g.id] = { ...g, ...(S.games[g.id] || {}) };
  const built = new Date(S.data.generated_at);
  updateSub();
}

// Two clocks: live data (every 15 to 30 seconds) and the last rebuild of lines and projections (daily schedule)
function updateSub() {
  const t = (d, sec) => d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", ...(sec ? { second: "2-digit" } : {}) });
  const built = new Date(S.data.generated_at);
  const day = built.toDateString() === new Date().toDateString() ? "" : `${built.toLocaleDateString(undefined, { weekday: "short" })} `;
  $("#sub").innerHTML = `${S.data.season} Week ${S.data.week}`
    + (S.liveAt ? ` \u00b7 <span class="sub-live" title="Last successful matched scoreboard refresh; other feeds may differ">scores ${t(S.liveAt, true)}</span>` : "")
    + ` \u00b7 <span title="Last build time; individual quote freshness is not verified">build ${day}${t(built)}</span>`;
  const health = $("#build-health");
  if (health && globalThis.NflReliability) {
    const status = NflReliability.buildStatus(S.data.generated_at);
    health.textContent = status.text;
    health.dataset.state = status.state;
  }
}

// ---------------------------------------------------------------- score strip

function renderScores() {
  globalThis.AdditionalProps?.refresh();
  const pastWk = S.viewWeek && S.viewWeek < S.data.week && S.weeks[S.viewWeek];
  const futWk = S.viewWeek && S.viewWeek > S.data.week && S.teamsData ? S.viewWeek : null;
  const games = futWk ? Object.values(S.futureGames).filter((g) => g.futureWeek === futWk).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id))
    : pastWk ? pastWk.games.map((g) => S.pastGames[g.id]).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id))
    : Object.values(S.games).sort((a, b) => {
      const order = { in: 0, pre: 1, post: 2 };
      return order[a.state] - order[b.state] || a.kickoff.localeCompare(b.kickoff);
    });
  const anyLive = !pastWk && games.some((g) => g.state === "in");
  $("#live-dot").hidden = !anyLive;
  $("#scores-status").textContent = futWk ? `Week ${futWk} \u00b7 upcoming` : pastWk ? `Week ${S.viewWeek} \u00b7 final scores`
    : anyLive ? `Live${innerWidth < 560 ? "" : ` · updates every 30s${S.liveAt ? ` · ${S.liveAt.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" })}` : ""}`}`
    : `Week ${S.data.week} \u00b7 scores`;
  renderWeekPick();
  $("#scores-status").insertAdjacentHTML("beforeend", `<span class="hide-sm"> \u00b7 tap a game for play-by-play</span>`);
  $("#strip").innerHTML = games.map((g) => {
    const live = g.state === "in";
    const started = g.state !== "pre";
    const row = (team, score, other) => `
      <div class="row ${g.state === "post" && score < other ? "lose" : ""}">
        <img src="${logo(team)}" alt="" loading="lazy"><span class="abbr ${live && g.poss === team ? "poss" : ""}">${team}${live ? toDots(team === g.home ? g.homeTO : g.awayTO) : ""}</span>
        <span class="sc">${started && score != null ? score : ""}</span>
      </div>`;
    return `<button class="game ${live ? "live" : ""} ${g.rz ? "rz" : ""} ${S.gameView === g.id ? "on" : ""}" data-game="${g.id}">
      ${row(g.away, g.away_score, g.home_score)}${row(g.home, g.home_score, g.away_score)}
      ${(() => { const n = S.sync ? (g.pastWeek ? pastRows(g) : g.futureWeek ? [...mySet()].map((id) => S.byId[id]).filter((p) => p && (p.team === g.home || p.team === g.away)) : S.data.players.filter((p) => p.game_id === g.id)).filter((p) => isMine(p.id)).length : 0; return n ? `<div class="yours-n">${n} of yours</div>` : ""; })()}
      <div class="st"><span class="clock">${esc(gameStatus(g))}</span><span class="dd">${esc(live ? g.dd || "" : g.futureWeek ? g.line || g.tv || "" : g.state === "pre" ? shortLine(g) || g.tv || "" : dayShort(g.kickoff))}</span></div>
    </button>`;
  }).join("");
}

// ---------------------------------------------------------------- shared bits

// Share of the game still to play (0 to 1): regulation is four 15-minute quarters, overtime one 10-minute period
function remaining(g) {
  if (g.state === "pre") return 1;
  if (g.state !== "in" || g.period == null) return 0;
  const clock = g.clockSec ?? 0;
  if (g.period > 4) return Math.max(0, clock) / 3600;
  return Math.max(0, (4 - g.period) * 900 + clock) / 3600;
}

// Ours, live: the score so far plus what's left of our pregame projection for the time remaining
function oursLive(g) {
  const u = g.ours;
  if (!u || g.state !== "in" || g.home_score == null) return null;
  const r = remaining(g);
  const home = g.home_score + u.home_pts * r, away = g.away_score + u.away_pts * r;
  const sd = 13.5 * Math.sqrt(Math.max(r, 0.004));
  const z = (home - away) / sd;
  const pHome = 0.5 * (1 + erf(z / Math.SQRT2));
  return { home_pts: home, away_pts: away, spread: away - home, total: home + away, home_win: pHome };
}

function erf(x) {
  // Abramowitz and Stegun 7.1.26
  const t = 1 / (1 + 0.3275911 * Math.abs(x));
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return x >= 0 ? y : -y;
}

const fairML = (p) => {
  p = Math.min(Math.max(p, 0.01), 0.99);
  if (Math.abs(p - 0.5) < 0.005) return 100;   // a true coin flip is +100 (even money) for both sides
  return Math.round(p > 0.5 ? (-100 * p) / (1 - p) : (100 * (1 - p)) / p);
};

// Timeouts left, as three dots (filled = still has it)
function toDots(n) {
  if (n == null) return "";
  return `<span class="to" title="${n} timeout${n === 1 ? "" : "s"} left">${[0, 1, 2].map((i) => `<i class="${i < n ? "on" : ""}"></i>`).join("")}</span>`;
}

// "DET -3.5 · 51.5"
function shortLine(g) {
  const o = g.odds;
  if (!o) return "";
  const fav = o.spread < 0 ? g.home : g.away;
  return `${o.spread === 0 ? "PK" : `${fav} -${Math.abs(o.spread)}`} \u00b7 ${o.total}`;
}

const ml = (v) => (v == null ? "-" : v > 0 ? `+${v}` : `${v}`);

// A moneyline's implied chance, and a pair of moneylines with the sportsbook's margin taken out
const impliedProb = (v) => (v == null ? null : v > 0 ? 100 / (v + 100) : -v / (-v + 100));
function noVig(mlA, mlB) {
  const a = impliedProb(mlA), b = impliedProb(mlB);
  return a == null || b == null ? [null, null] : [a / (a + b), b / (a + b)];
}

function gameLines(g, teams) {
  const o = g.odds, u = g.ours;
  if (!o && !u) return "";
  const H = teams.home.abbr, A = teams.away.abbr;
  const spreadText = (sp) => (sp == null ? "-" : Math.abs(sp) < 0.05 ? "Pick'em" : `${sp < 0 ? H : A} -${fmt(Math.abs(sp), Math.abs(sp) % 1 ? 1 : 0)}`);
  const pct = (p) => `${Math.round(100 * p)}%`;
  // two teams' chances always add up to 100: round the home team's, the away team gets the rest
  const pair = (pHome) => { const h = Math.round(100 * pHome); return [`${100 - h}%`, `${h}%`]; };
  const lvDK = g.state === "in" ? S.liveOdds[g.id] : null;
  const lvUs = oursLive(g);
  const row = (label, cls, sp, tot, mlText, pts) => `<tr class="${cls}"><th>${label}</th><td>${sp}</td><td>${tot}</td><td>${mlText}</td><td>${pts}</td></tr>`;
  const rows = [];
  const dkML = (mA, mH) => { const [pa, ph] = noVig(mA, mH); const [ta, th] = ph != null ? pair(ph) : ["", ""]; return `${A} ${pa != null ? `${ta} ` : ""}(${ml(mA)}) \u00b7 ${H} ${ph != null ? `${th} ` : ""}(${ml(mH)})`; };
  if (o) rows.push(row("DraftKings", "dk", spreadText(o.spread) + (o.spread_open != null && o.spread_open !== o.spread ? `<span class="opened">opened ${spreadText(o.spread_open)}</span>` : ""),
    o.total, dkML(o.ml_away, o.ml_home), `${A} ${o.away_pts} \u00b7 ${H} ${o.home_pts}`));
  if (u) rows.push(row("Ours", "ours", spreadText(u.spread), fmt(u.total),
    `${A} ${pair(u.home_win)[0]} (${ml(u.ml_away)}) \u00b7 ${H} ${pair(u.home_win)[1]} (${ml(u.ml_home)})`, `${A} ${fmt(u.away_pts)} \u00b7 ${H} ${fmt(u.home_pts)}`));
  const live = [];
  if (lvDK) live.push(row("DraftKings", "dk live", spreadText(lvDK.spread), lvDK.total ?? "-", dkML(lvDK.ml_away, lvDK.ml_home), "-"));
  if (lvUs) live.push(row("Ours", "ours live", spreadText(lvUs.spread), fmt(lvUs.total),
    `${A} ${pair(lvUs.home_win)[0]} (${ml(fairML(1 - lvUs.home_win))}) \u00b7 ${H} ${pair(lvUs.home_win)[1]} (${ml(fairML(lvUs.home_win))})`,
    `${A} ${fmt(lvUs.away_pts)} \u00b7 ${H} ${fmt(lvUs.home_pts)}`));
  // + buttons: add DraftKings' pregame spread, total or moneyline to My Picks
  const gb = (market, side, line, odds, text) => {
    const on = !!mineGame(g.id, market, side);
    return `<button class="add gadd ${on ? "on" : ""}" data-gadd="${g.id}|${market}|${side}|${line ?? ""}|${odds ?? ""}" title="${on ? "Remove from" : "Add to"} My Picks">${on ? "✓" : "+"} ${text}</button>`;
  };
  const sgn = (x) => (x > 0 ? `+${x}` : `${x}`);
  const addRow = o && !g.pastWeek ? `<div class="gl-add">
      <span class="muted">Add to My Picks (change to an alternate line there):</span>
      ${gb("spread", A, -o.spread, null, `${A} ${sgn(-o.spread)}`)}${gb("spread", H, o.spread, null, `${H} ${sgn(o.spread)}`)}
      ${gb("total", "over", o.total, null, `Over ${o.total}`)}${gb("total", "under", o.total, null, `Under ${o.total}`)}
      ${gb("ml", A, null, o.ml_away, `${A} ${ml(o.ml_away)}`)}${gb("ml", H, null, o.ml_home, `${H} ${ml(o.ml_home)}`)}
    </div>` : "";
  const spreadLean = u?.lean_spread && o ? `${u.lean_spread} ${u.lean_spread === H ? (o.spread > 0 ? "+" : "") + o.spread : (o.spread < 0 ? "+" : "") + -o.spread}` : null;
  const leans = [spreadLean, u?.lean_total ? `${u.lean_total} ${o.total}` : null].filter(Boolean);
  return `<div class="glines2">
    <div class="tbl-wrap"><table class="gltab">
      <thead><tr><th></th><th>Spread</th><th>Total</th><th>Moneyline</th><th>Projected score</th></tr></thead>
      <tbody>
        <tr class="sec"><td colspan="5">Pregame${g.state === "pre" ? "" : ", locked at kickoff"}</td></tr>
        ${rows.join("")}
        ${live.length ? `<tr class="sec"><td colspan="5">Live${g.state === "in" ? ` \u00b7 ${esc(gameStatus(g))}` : ""}</td></tr>${live.join("")}` : ""}
      </tbody>
    </table></div>
    ${addRow}
    <div class="gl-foot">
      ${leans.length ? `<span>Our pregame ${leans.length === 1 ? "lean" : "leans"}: ${leans.map((l) => `<span class="glean">${esc(l)}</span>`).join(" ")}</span>` : u ? `<span class="muted">No pregame lean: we're within 2 points of DraftKings' spread and 3 of the total.</span>` : ""}
      ${u || lvUs ? `<span class="muted">Ours pregame: our player projections added up into team scores, locked at kickoff and graded${g.ours_late ? " (this one was first made after kickoff, so it isn't graded)" : ""}. Ours live: the score so far plus what's left of our pregame projection for the time remaining. Percentages are win chances: DraftKings' with their built-in margin taken out, so they compare directly with ours. Our moneylines are fair odds (no margin), which is why ours mirror each other (+163 / -163) and DraftKings' don't (+140 / -166).${lvDK ? " DraftKings' live odds come through ESPN without a timestamp and can lag a play or two, or freeze while betting is suspended." : ""}</span>` : ""}
    </div>
  </div>`;
}

// The player's team total implied by the DraftKings spread and total
function impliedFor(p) {
  const o = S.games[p.game_id]?.odds;
  return o ? (p.home ? o.home_pts : o.away_pts) : null;
}

function avatar(p) {
  if (p.pos === "DEF") return `<div class="av def"><img src="${logo(p.team)}" alt="" loading="lazy"></div>`;
  return `<div class="av"><img src="${photo(p.id)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">${p.freeAgent ? "" : `<img class="tm" src="${logo(p.team)}" alt="" loading="lazy">`}</div>`;
}

function injBadge(p) {
  const inj = injOf(p);
  if (!inj.status) return inj.news ? `<span class="inj ok" title="Cleared (ESPN, ${esc(new Date(inj.news.date).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }))})">ACTIVE</span>` : "";
  const short = inj.news?.inactive ? "INACTIVE" : INJ_SHORT[inj.status] || inj.status;
  const when = inj.news ? `, ESPN ${new Date(inj.news.date).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}` : "";
  const title = (inj.news?.inactive ? "Inactive" : inj.status) + (inj.part ? ` (${inj.part})` : "") + when;
  return `<span class="inj ${short === "Q" ? "Q" : ""} ${inj.news ? "new" : ""}" title="${esc(title)}">${esc(short)}</span>`;
}

function oppText(p) {
  return `${p.home ? "vs" : "@"} ${p.opp}`;
}

// How hard a defense is on a position this season: 1 = allows the fewest fantasy points (toughest), 32 = the most
function defRank(opp, pos) {
  const all = S.data.defense || {};
  const r = all[opp]?.[pos];
  if (!r) return null;
  const n = Object.values(all).filter((t) => t[pos]).length;
  return { rank: n + 1 - r.rank, n, allowed: r.allowed };
}

function rankChip(opp, pos, withOpp = false) {
  if (!opp || !["QB", "RB", "WR", "TE"].includes(pos)) return "";
  const d = defRank(opp, pos);
  if (!d) return withOpp ? `<span class="mrank">vs ${opp}</span>` : "";
  const cls = d.rank <= 8 ? "tough" : d.rank > d.n - 8 ? "easy" : "";
  return `<span class="mrank ${cls}" title="${opp} allows ${d.allowed} fantasy points a game to ${pos}s this season: #${d.rank} of ${d.n} (1 = toughest)">${withOpp ? `vs ${opp} ` : ""}#${d.rank} vs ${pos}</span>`;
}

function matchupText(p) {
  return rankChip(p.opp, p.pos);
}

// The rest of a player's schedule: average defensive rank of his remaining opponents against his position
function scheduleFor(p) {
  if (!S.future || !["QB", "RB", "WR", "TE"].includes(p.pos)) return null;
  const ranks = futureRows(p).map((x) => defRank(x.opp, p.pos)?.rank).filter((x) => x != null);
  if (!ranks.length) return null;
  const avg = ranks.reduce((a, b) => a + b, 0) / ranks.length;
  return { avg, label: avg >= 20 ? "Easy" : avg <= 13 ? "Hard" : "Average" };
}

function scheduleChip(p) {
  const sc = scheduleFor(p);
  if (!sc) return "";
  return `<span class="mrank ${sc.label === "Easy" ? "easy" : sc.label === "Hard" ? "tough" : ""}" title="Average defensive rank of his remaining opponents against ${p.pos}s (1 = toughest): ${fmt(sc.avg)}">${sc.label} schedule</span>`;
}

function favBtn(p) {
  const on = S.favs.has(p.id);
  return `<button class="fav ${on ? "on" : ""}" data-fav="${p.id}" title="${on ? "Remove from" : "Add to"} favorites" aria-label="Favorite">${on ? "★" : "☆"}</button>`;
}

function resBadge(st) {
  if (!st) return "";
  if (st.res === "hit" && st.final) return `<span class="res hit">HIT</span>`;
  if (st.res === "miss" && st.final) return `<span class="res miss">MISS</span>`;
  if (st.res === "dnp") return `<span class="res dnp">DNP</span>`;
  if (st.res === "push") return `<span class="res dnp">PUSH</span>`;
  if (st.res === "unresolved") return `<span class="res dnp" title="${esc(st.reason || "Awaiting evidence")}">UNRESOLVED</span>`;
  if (st.res === "pending") return `<span class="res live" title="${esc(st.reason || "Awaiting final outcome")}">PENDING</span>`;
  if (["above", "below", "equal"].includes(st.res)) return `<span class="res live">CURRENTLY ${st.res.toUpperCase()}</span>`;
  if (st.res === "live") return `<span class="res live">LIVE</span>`;
  return "";
}

function progress(st, line, dir, key) {
  if (!st || st.v == null) return "";
  const pct = Math.min(100, (100 * st.v) / Math.max(line, 0.5));
  // an under that's most of the way to its line is in danger
  const cls = st.res === "hit" ? "hit" : st.res === "miss" ? "miss" : dir === "under" && pct >= 75 ? "warn" : "";
  let note = "";
  if (st.res === "live" && key) {
    const gap = line - st.v;
    note = dir === "under" ? `${fmtStat(key, gap)} to spare` : gap < 0 ? "Above line; game not final" : `needs ${fmtStat(key, Math.max(0, Math.floor(gap) + 1))} more`;
  }
  return `<div class="prog ${cls}"><i style="width:${pct}%"></i></div>${note ? `<div class="prog-note">${note}</div>` : ""}`;
}

// ---------------------------------------------------------------- props tab

// Shared with the serialized writer; fixed descriptive gap policy, no fitting.
function isClassicBaseline(model) {
  return ["sleeper-matchup-classic-fg-identity-v1", "sleeper-matchup-classic-presence-strict-v2", "sleeper-matchup-classic-verified-history-v3"].includes(model);
}

function selectedRankingPolicy(board = S.data) {
  const original = {"version":"selected-projection-gap-v1","top_n":12,"minimum_score":0.35,"minimum_games":2,"minimum_snap_share":0.5,"minimum_projected_ppr":{"QB":10,"RB":6,"WR":6,"TE":6},"projection_line_ratio":[0.4,2.5],"categories":{"pass_yd":{"lean":8,"scale":30,"minimum_line":150.5},"pass_td":{"lean":0.15,"scale":0.6,"minimum_line":0.5},"pass_cmp":{"lean":0.8,"scale":2.5,"minimum_line":12.5},"pass_att":{"lean":1,"scale":3,"minimum_line":20.5},"pass_int":{"lean":0.12,"scale":0.5,"minimum_line":0.5},"rush_yd":{"lean":4,"scale":12,"minimum_line":15.5},"rush_att":{"lean":0.8,"scale":3,"minimum_line":6.5},"rec":{"lean":0.3,"scale":1.2,"minimum_line":1.5},"rec_yd":{"lean":4,"scale":12,"minimum_line":15.5},"rush_rec_yd":{"lean":5,"scale":15,"minimum_line":25.5}},"unavailable":["Out","IR","PUP","Suspended","NA","Doubtful","COV","DNR"],"fallback":"same-opportunity R0 reference; unavailable is never zero","meaning":"descriptive scaled forecast gap, not win probability or EV","tie_order":["absolute_score_desc","game_id","player_id","category"]};
  return isClassicBaseline(board.execution_model?.model) ? {...original,
    version:["sleeper-matchup-classic-presence-strict-v2", "sleeper-matchup-classic-verified-history-v3"].includes(board.execution_model?.model) ? "selected-projection-gap-classic-presence-v2" : "selected-projection-gap-classic-v1",fallback:"same-opportunity reference identified by forecast_source and model_version; unavailable is never zero"} : original;
}

function rankingCanonical(value) {
  if (Array.isArray(value)) return '[' + value.map(rankingCanonical).join(',') + ']';
  if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + rankingCanonical(value[k])).join(',') + '}';
  return JSON.stringify(value);
}

function baselineTdProbability(prop) {
  return Number.isFinite(prop.proj) && prop.proj >= 0 && Number.isFinite(prop.td_chance)
    && prop.td_chance >= 0 && prop.td_chance <= 1 ? prop.td_chance : null;
}

function effectivePropForecast(p, prop, now = Date.now()) {
  const selected = selectedPropForecast(p, prop.key, now);
  if (selected) return { ...selected, source: 'SELECTED' };
  const value = prop.key === 'anytime_td' ? baselineTdProbability(prop) : prop.adj;
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  return { value, source: isClassicBaseline(p.reference_model) ? 'CURRENT_BASELINE' : 'R0_FALLBACK', label: prop.key === 'anytime_td' ? 'TD probability' : 'reference', binary: prop.key === 'anytime_td', text: prop.key === 'anytime_td' ? (100 * value).toFixed(1) + '%' : value.toFixed(2) };
}

function selectedPropGap(p, prop, custom = false) {
  const policy = selectedRankingPolicy(), cat = policy.categories[prop.key];
  if (!cat || !['dk', 'sleeper'].includes(prop.line_from)) return null;
  const forecast = effectivePropForecast(p, prop), line = custom ? S.lines[p.id + '|' + prop.key] ?? prop.line : prop.line;
  if (!forecast || typeof line !== 'number' || !Number.isFinite(line)) return null;
  const gap = forecast.value - line, lean = gap > cat.lean ? 'over' : gap < -cat.lean ? 'under' : null;
  return { ...forecast, line, gap, lean, score: gap / cat.scale };
}

function selectedPlayerGap(p) {
  return Math.max(0, ...p.props.filter(x => !S.f.cat || x.key === S.f.cat).map(x => {
    const g = selectedPropGap(p, x); return g?.lean ? Math.abs(g.score) : 0;
  }));
}

function visibleTopPicks(side) {
  return S.selectedRankings ? S.selectedRankings.picks[side].filter(item => {
    if (item.forecast_source !== 'SELECTED') return true;
    const p = S.data.players.find(p => p.id === item.player_id && p.game_id === item.game_id);
    return p && selectedPropForecast(p, item.key) !== null;
  }) : S.data.picks[side];
}

function topPicksSourceCaption(items) {
  if (!items.length) return 'No eligible picks';
  const selected = items.filter(item => item.forecast_source === 'SELECTED').length;
  if (selected) return selected === items.length ? 'Selected forecasts · provisional' : 'Selected forecasts and reference fallbacks · provisional';
  const classic = isClassicBaseline(S.data.execution_model?.model);
  const current = items.some(item => item.forecast_source === 'CURRENT_BASELINE' || (!item.forecast_source && classic));
  const original = items.some(item => item.forecast_source === 'R0_FALLBACK' || (!item.forecast_source && !classic));
  if (current && original) return 'Current baseline and R0 fallbacks';
  return current ? 'Current baseline fallback' : 'R0 reference fallback';
}

function compareSelectedRankingItems(a, b) {
  const gap = Math.abs(b.score) - Math.abs(a.score);
  if (gap) return gap;
  for (const key of ['game_id', 'player_id', 'key']) {
    if (a[key] < b[key]) return -1;
    if (a[key] > b[key]) return 1;
  }
  return 0;
}

async function validateSelectedRankings(doc, pointer, board, overlay) {
  const policy = selectedRankingPolicy(board), hash = /^[a-f0-9]{64}$/;
  const fields = (value, expected) => value && typeof value === 'object' && !Array.isArray(value)
    && JSON.stringify(Object.keys(value).sort()) === JSON.stringify(expected.split(',').sort());
  const clock = value => {
    if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(value) || !Number.isFinite(Date.parse(value))) throw Error('Ranking clock');
    return Date.parse(value);
  };
  if (!fields(doc,'schema_version,policy,policy_sha256,season,week,display_board_sha256,overlay_sha256,prepared_at,website_source_sha,picks,frozen_proofs,fallback_counts')
      || !fields(pointer,'schema_version,path,sha256,bytes,display_board_sha256,overlay_sha256,published_at')
      || !fields(doc.picks,'over,under') || !fields(doc.fallback_counts,'started_without_selected_record,unavailable_forecast,expired_before_kickoff')
      || Object.values(doc.fallback_counts).some(v=>!Number.isInteger(v)||v<0)
      || !/^[a-f0-9]{40}$/.test(doc.website_source_sha) || !hash.test(pointer.sha256)
      || pointer.path !== 'weekly-selected-rankings/' + pointer.sha256 + '.json'
      || !Number.isInteger(pointer.bytes) || pointer.bytes<1 || pointer.bytes>262144) throw Error('Ranking closed fields');
  const prepared=clock(doc.prepared_at),published=clock(pointer.published_at);
  if (!doc || doc.schema_version !== 'weekly-selected-rankings-v1' || doc.policy_sha256 !== (['sleeper-matchup-classic-presence-strict-v2', 'sleeper-matchup-classic-verified-history-v3'].includes(board.execution_model?.model) ? '551ee07861774ba2c90ad0e8097136c359807f92843dde5cd4b96ecffbe958ed' : isClassicBaseline(board.execution_model?.model) ? 'd56088350b8adf123816e4162e868aaecfd9e5181cd2f0780bb1053bd135e72f' : 'e8cebeadaa5debd04c06cad9c19e72485618c0f43f29a9b4553122cfeeed0696')
      || rankingCanonical(doc.policy) !== rankingCanonical(policy) || doc.season !== board.season || doc.week !== board.week
      || pointer.schema_version !== 'weekly-selected-rankings-pointer-v1' || pointer.display_board_sha256 !== overlay.boardHash
      || doc.display_board_sha256 !== overlay.boardHash || doc.overlay_sha256 !== pointer.overlay_sha256
      || !hash.test(doc.overlay_sha256) || !Array.isArray(doc.frozen_proofs) || !doc.picks
      || published < prepared || doc.frozen_proofs.length>24) throw Error('Invalid selected ranking contract');
  const players = new Map(board.players.map(p => [p.game_id + '|' + p.id, p]));
  const games = new Map(board.games.map(g => [g.id, g]));
  const proofs = new Map(doc.frozen_proofs.map(p => {
    if (!fields(p,'key,receipt_sha256,persisted_at') || !Array.isArray(p.key) || p.key.length!==4 || p.key.some(k=>typeof k!=='string') || !hash.test(p.receipt_sha256)) throw Error('Ranking proof');
    clock(p.persisted_at);return [JSON.stringify(p.key),p];
  }));
  if (proofs.size !== doc.frozen_proofs.length) throw Error('Duplicate ranking proof');
  const usedProofs=new Set();
  for (const side of ['over', 'under']) {
    if (!Array.isArray(doc.picks[side]) || doc.picks[side].length > policy.top_n) throw Error('Ranking size');
    const seen = new Set();let previousItem=null;
    for (const item of doc.picks[side]) {
      if (!fields(item,'player_id,game_id,key,direction,line,line_from,adj,score,over,n,forecast_source,product,model_version,selected_row_sha256,selected_row_canonical,selected_at,kickoff_utc')) throw Error('Ranking item fields');
      const p = players.get(item.game_id + '|' + item.player_id), g = games.get(item.game_id);
      const prop = p?.props.find(x => x.key === item.key), cat = policy.categories[item.key];
      const identity = JSON.stringify([item.game_id, item.player_id, item.key, side]), proof = proofs.get(identity);
      if(proof)usedProofs.add(identity);
      clock(item.selected_at);clock(item.kickoff_utc);
      const completed = Date.parse(proof ? proof.persisted_at : pointer.published_at), kickoff = Date.parse(g?.kickoff);
      if (!p || !g || !prop || !cat || seen.has(p.id) || item.direction !== side || item.kickoff_utc !== g.kickoff
          || item.line !== prop.line || item.line_from !== prop.line_from || !['dk', 'sleeper'].includes(item.line_from)
          || typeof item.adj !== 'number' || !Number.isFinite(item.adj) || !Number.isFinite(item.score)
          || !Number.isInteger(item.over) || !Number.isInteger(item.n) || item.over < 0 || item.over > item.n
          || !(Date.parse(item.selected_at) <= completed && completed < kickoff)
          || proof && !hash.test(proof.receipt_sha256)) throw Error('Ranking source/clock');
      seen.add(p.id);
      const score = (item.adj - item.line) / cat.scale;
      if (Math.abs(score - item.score) > 1e-10 || Math.abs(score) < policy.minimum_score || (side === 'over') !== (score > 0)) throw Error('Ranking score');
      if(previousItem && compareSelectedRankingItems(previousItem,item)>0)throw Error('Ranking order');
      previousItem=item;
      if (item.forecast_source === 'SELECTED') {
        const row = overlay.rows.get(JSON.stringify([item.game_id, item.player_id, item.key]));
        if (!row || row.forecast_value !== item.adj || row.product !== item.product || row.model_version !== item.model_version
            || !hash.test(item.selected_row_sha256) || Date.parse(item.selected_at) >= Date.parse(row.valid_until_utc)
            || completed >= Date.parse(row.valid_until_utc) || proof && Date.parse(row.valid_until_utc)<kickoff) throw Error('Ranking model');
        if (typeof item.selected_row_canonical !== 'string' || item.selected_row_canonical.length > 8192
            || rankingCanonical(JSON.parse(item.selected_row_canonical)) !== rankingCanonical(row)) throw Error('Ranking row binding');
        const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(item.selected_row_canonical)))].map(v => v.toString(16).padStart(2, '0')).join('');
        if (digest !== item.selected_row_sha256) throw Error('Ranking row hash');
      } else if (item.forecast_source !== (isClassicBaseline(p.reference_model) ? 'CURRENT_BASELINE' : 'R0_FALLBACK') || item.adj !== prop.adj || item.product !== 'reference_point'
          || item.model_version !== (isClassicBaseline(p.reference_model) ? p.reference_model : null) || item.selected_row_sha256 !== null || item.selected_row_canonical !== null) throw Error('Ranking fallback');
    }
  }
  if(usedProofs.size!==proofs.size)throw Error('Ranking unused proof');
  return doc;
}

async function startSelectedRankings(board, overlay, api) {
  try {
    const pointer = (await api.bound('data/weekly-selected-rankings.json', 4096, fetch, 2000)).value;
    if (!pointer || !/^[a-f0-9]{64}$/.test(pointer.sha256) || pointer.path !== 'weekly-selected-rankings/' + pointer.sha256 + '.json'
        || !Number.isInteger(pointer.bytes) || pointer.bytes < 1 || pointer.bytes > 262144) return;
    const saved = await api.bound('data/weekly-selected-rankings/' + pointer.sha256 + '.json', 262144, fetch, 2000);
    if (saved.hash !== pointer.sha256 || saved.bytes !== pointer.bytes || S.data !== board || S.weeklyOverlay !== overlay) return;
    const doc = await validateSelectedRankings(saved.value, pointer, board, overlay);
    if (S.data !== board || S.weeklyOverlay !== overlay) return;
    S.selectedRankings = doc; S.selectedRankingsHash = saved.hash;
    // Side ranks are immutable. Only the research Combined view needs the tie key.
    if(typeof astraResolveKeys==="function")void astraResolveKeys(doc).catch(()=>{});
    void loadQualification(board, overlay.boardHash, api);
    if (!S.gameView && S.tab === "research") $("#research-builder")?.refreshSavedLines?.();
    if (S.gameView) renderGame(); else if (S.tab === 'props') renderProps();
    else if (S.tab === 'record' && typeof renderRecord === 'function') renderRecord();
  } catch (_) { /* Explicit R0 Top fallback; selected forecasts remain visible. */ }
}

// Optional provenance. Never amend data, forecast selection or saved decisions.
function historyLinks(board, hash, doc) {
  const m = board.history_admission, hex = /^[a-f0-9]{64}$/;
  if (!m || !hex.test(hash) || doc?.schema !== 1 || doc.board !== hash ||
      doc.feature !== m.feature_input?.sha256 || !hex.test(doc.feature) ||
      doc.bundle !== m.factor_bundle?.sha256 || !hex.test(doc.bundle) ||
      !Number.isFinite(Date.parse(doc.cutoff)) || doc.cutoff !== m.forecast_cutoff_utc ||
      !Array.isArray(doc.factors) || !Array.isArray(doc.supplements) ||
      doc.supplements.length !== (m.admission_states?.SUPPLEMENTAL_KNOWN || 0)) return null;
  const proofs = new Map(), factors = new Map(), ids = new Set();
  for (const [pid,w,team,opp,event,id,attempts] of doc.supplements) {
    const key = pid+"/"+w;
    if (proofs.has(key) || ids.has(id) || !hex.test(id) || !/^\d+$/.test(event) || !team || !opp ||
        !Number.isInteger(attempts) || attempts <= 0 || !Number.isInteger(w) || w<1 || w>=board.week) return null;
    ids.add(id);
    proofs.set(key, {team,opp,attempts,event});
  }
  for (const [key,n] of doc.factors) {
    if (!hex.test(key) || factors.has(key) || !Number.isInteger(n) || n<0) return null;
    factors.set(key,n);
  }
  return {board,proofs,factors};
}

async function loadHistoryLinks(board, hash, api) {
  try {
    const file = await api.bound("data/history-links-v1.json", 524288, fetch, 3500);
    if (board !== S.data || hash !== S.weeklyOverlayBoardHash) return;
    const links = historyLinks(board,hash,file.value);
    if (!links) return;
    historyDisclosure.links = links;
    for (const node of document.querySelectorAll("[data-history-ref]")) {
      const [id,key] = node.dataset.historyRef.split("/");
      const p = S.byId[id];
      if (!p) continue;
      const template = document.createElement("template");
      template.innerHTML = historyDisclosure(board,p,key,node.hasAttribute("data-history-count"));
      const next = template.content.firstElementChild;
      if (!next) continue;
      if (node.open) next.open = true;
      node.replaceWith(next);
    }
  } catch (_) { /* Leave absent supplements unknown and linkage unavailable. */ }
}

// Display only. Conditional on retained same-team logs, never an imputation contract.
function historyDisclosure(board, player, key, compact = false) {
  if (!Array.isArray(player?.log) || !Number.isInteger(board?.week) || !Number.isInteger(board.season)) return "";
  if (key === "fpts") return '<div class="small">Fantasy scoring is provisional. Exact chart PPR history is unavailable.</div>';
  const props = (player.props || []).filter(t => t.key === key);
  if (props.length !== 1 || !player.id || !player.team) return "";
  const history = props[0].values || [];
  const links = historyDisclosure.links?.board === board ? historyDisclosure.links : null;
  const ref = /^\d+$/.test(player.id) && /^[a-z_]+$/.test(key) ? ' data-history-ref="'+player.id+'/'+key+'"' : "";
  const prior = [], current = [], unlinked = [];
  const counts = links?.factors.get(props[0].factor_binding_sha256);
  const weeks = player.log.filter(g => Number.isInteger(g?.w) && g.w > 0 && g.w < board.week);
  const read = (g, k) => {
    const v = g.st[k], meta = g.st._presence;
    return Number.isSafeInteger(v) && v === meta.original_row.stats[k] &&
      !meta.invalid_fields?.includes(k) && (v >= 0 || k.endsWith("_yd")) ? v : null;
  };
  const games = weeks.filter(g => {
    const m = g.st?._presence, r = m?.original_row, s = m?.source_context;
    return weeks.filter(z => z.w === g.w).length === 1 && m?.kind === "actual" &&
      m.version === "nfl-data-presence-strict-v3" && s?.adapter === "sleeper-week-stats-v1" &&
      s?.season === board.season && s.week === g.w && r?.player_id === player.id &&
      r.team === player.team && !!g.opp && r.opponent === g.opp && r.stats &&
      (r.stats.gp === 1 || (Number.isInteger(g.snp) && g.snp > 0 && g.snp === r.stats.off_snp &&
        Number.isInteger(g.tsnp) && g.tsnp === r.stats.tm_off_snp && g.tsnp >= g.snp));
  });
  for (const v of history) {
    if (v.s!==board.season || !Number.isInteger(v.w) || v.w<1 || v.w>=board.week || !Number.isFinite(v.v)) continue;
    const matches = weeks.filter(g=>g.w===v.w && g.opp===v.opp && g.st?._presence?.original_row?.player_id===player.id);
    const team = matches.length===1 ? matches[0].st._presence.original_row.team : null;
    (team===player.team ? current : team ? prior : unlinked).push("W"+v.w+" ("+v.v+")");
  }
  const used = counts === undefined ? (key==="anytime_td" ? "" : "<p>Reference history link unavailable.</p>") :
    "<p>Baseline matchup input · "+current.length+" current team · "+prior.length+" previous team · "+unlinked.length+" team unknown. "+
    counts+" distinct opponent games. "+(props[0].forecast_base_source==="provider_projection" ?
    "The provider supplies the base. Recorded values inform the comparable-player filter." :
    "Recorded values also supply the average used as the base.")+"</p>"+
    (current.length?"<p>Current team · "+current.join(", ")+"</p>":"")+
    (prior.length?"<p>Previous team · "+prior.join(", ")+"</p>":"")+
    (unlinked.length?"<p>Team unlinked · "+unlinked.join(", ")+"</p>":"");
  if (!games.length) return '<div class="small"'+ref+'>No comparable same-team logs on this board.'+(compact?"":used)+'</div>';
  const unknown = [], missing = [], extra = [];
  let partialYes = 0, completeYes = 0, completeNo = 0;
  let zeros = 0, noWork = 0, withWork = 0, dropped = 0;
  const fields = key === "rush_rec_yd" ? ["rush_yd","rec_yd"] : key === "anytime_td" ? ["rush_td","rec_td"] : [key];
  const drivers = fields.length > 1 ? ["rush_att","rec_tgt"] : key.startsWith("pass_") ? ["pass_att"] :
    key.startsWith("rush_") ? ["rush_att"] : ["rec_tgt"];
  for (const g of games) {
    const parts = fields.map(k => read(g,k));
    // A board zero can be a separate historical supplement. Never create one from absence.
    if (key === "anytime_td") {
      if (parts.includes(null)) { if (parts.some(v=>v>0)) partialYes++; }
      else if (parts.some(v=>v>0)) completeYes++;
      else completeNo++;
    }
    const proof = links?.proofs.get(player.id+"/"+g.w);
    const boardZero = proof?.team === player.team && proof.opp === g.opp &&
      proof.attempts === read(g,"pass_att") && key === "pass_int" && g.st.pass_int === 0 &&
      !Object.hasOwn(g.st._presence.original_row.stats, key) &&
      !g.st._presence.invalid_fields?.includes(key);
    if (boardZero) parts[0] = 0;
    const count = drivers.map(k => read(g,k));
    const rows = history.filter(r => r.s === board.season && r.w === g.w);
    const total = parts.includes(null) ? null : parts.reduce((a,b)=>a+b,0);
    const work = count.includes(null) ? null : count.reduce((a,b)=>a+b,0);
    if (work === null) missing.push(g.w);
    const inconsistent = work !== null && ["pass_cmp","pass_td","pass_int","rec"].includes(key) && total > work;
    if (total === null || rows.length !== 1 || rows[0].opp !== g.opp || rows[0].v !== total || inconsistent) {
      unknown.push(g.w);
      continue;
    }
    if (boardZero) extra.push(g.w);
    if (total < 0) dropped++;
    if (total === 0) {
      zeros++;
      if (work === 0) noWork++;
      if (work > 0) withWork++;
    }
  }
  const n = games.length, known = n - unknown.length;
  const title = (key === 'anytime_td' ? 'Complete rush + receiving TD totals · ' : 'Same-team logs · ')+known+'/'+n+' recorded'+(extra.length?' ('+extra.length+' board only)':'')+' · '+unknown.length+' unknown';
  if (compact) return '<div class="small" data-history-count'+ref+'>'+title+'</div>';
  const unit = drivers.length === 2 ? "carries + targets" : {pass_att:"attempts",rush_att:"carries",rec_tgt:"targets"}[drivers[0]];
  const list = a => a.sort((a,b)=>a-b).map(w=>"W"+w).join(", ");
  return '<details class="foot-n" data-history-coverage'+ref+'><summary>'+title+'</summary>'+used+
    (key==="anytime_td"?'<p>Offensive TD events · '+(partialYes+completeYes)+' scored ('+partialYes+' partial totals) · '+completeNo+' confirmed no TD · '+(n-partialYes-completeYes-completeNo)+' unknown. Operator settlement unverified.</p>':'')+
    '<p>'+zeros+' zeros · '+noWork+' with no recorded opportunity · '+withWork+' with opportunity · '+
    (zeros-noWork-withWork)+' with unknown opportunity. Negative results · '+dropped+'.</p>'+
    '<p>Workload ('+unit+') recorded for '+(n-missing.length)+'/'+n+' logs.'+
    (missing.length?' Missing in '+list(missing)+'.':'')+'</p>'+
    (extra.length?'<p>Board-only zeros in '+list(extra)+'. Verified against retained final evidence. The original provider field is absent.</p>':'')+
    (unknown.length?'<p>Missing or conflicting values · '+list(unknown)+'.</p>':'')+
    '<p>Coverage counts use earlier same-team logs only. The baseline may also use prior-team values. '+
    'A blank cannot establish zero or inactivity. Past counts at this line do not predict a win rate.</p></details>';
}

function pickCard(pick, rank) {
  const p = S.byId[pick.player_id];
  if (!p) return "";
  const label = S.data.categories[pick.key].label;
  const st = propStatus(p, pick.key, pick.line, pick.direction);
  const adj = pick.adj ?? null;
  const originalIssue = globalThis.WeeklyAdaptiveOverlay?.issueForPick?.(pick) || "";
  return `<div class="pick" data-open="${p.id}">
    ${avatar(p)}
    <div>
      <div><b>${rank ? "#"+rank+" · " : ""}${esc(p.name)}</b> <span class="pos ${p.pos}">${p.pos}</span>${injBadge(p)}</div>
      <div class="what">${pick.direction === "over" ? "Over" : "Under"} <b class="num">${pick.line}</b> ${label} <span class="muted">${oppText(p)}</span></div>
      <div class="small">${LINE_FROM[pick.line_from] || "Our"} saved pregame line · ${adj != null ? `${pick.forecast_source === "SELECTED" ? `Selected ${pick.product === "point_mean" ? "mean" : "median"}` : pick.forecast_source === "CURRENT_BASELINE" || isClassicBaseline(pick.reference_model) ? "Current baseline fallback" : "R0 reference"} <b class="num">${fmt(adj,2)}</b> · ` : ""}above this line in ${pick.over} of ${pick.n} recorded results${liveLineText(p, pick.key, pick.line)}${originalIssue ? ` · ${esc(originalIssue)}` : ""}</div>
      ${historyDisclosure(S.data,p,pick.key,true)}
      ${progress(st, pick.line, pick.direction, pick.key)}
    </div>
    <div class="side">
      <button class="add mini ${pick.direction} ${minePick(p.id, pick.key, pick.direction, pick.line, pick.line_from) ? "on" : ""}" data-operator="${esc(pick.line_from || "ours")}" data-add="${p.id}|${pick.key}|${pick.direction}|${pick.line}" title="Add to My Picks">${minePick(p.id, pick.key, pick.direction, pick.line, pick.line_from) ? "\u2713" : "+"}</button>
      ${st ? `<div class="big" data-live-pick>${st.v == null ? "-" : fmtStat(pick.key, st.v)}</div>${resBadge(st)}` : `<div class="small">${esc(gameStatus(S.games[p.game_id]))}</div>`}
    </div>
  </div>`;
}

// Display only: eligibility comes from the existing validated overlay reader.
// Original R0 values stay intact; typed selected forecasts supply new prop ranks.
function selectedPropForecast(p, key, now = Date.now()) {
  try {
    const api = globalThis.WeeklyAdaptiveOverlay, overlay = S.weeklyOverlay;
    if (typeof api?.card !== "function" || !api.card(overlay, p, key, now)) return null;
    const row = overlay.rows.get(JSON.stringify([p.game_id, p.id, key]));
    const labels = { point_mean: "mean", point_median: "median", binary_probability: "TD probability" };
    if (!row || !labels[row.product] || !Number.isFinite(row.forecast_value)) return null;
    return { value: row.forecast_value, label: labels[row.product], binary: row.product === "binary_probability",
      text: row.product === "binary_probability" ? `${(100 * row.forecast_value).toFixed(1)}%` : row.forecast_value.toFixed(2),
      frozen: now >= Date.parse(row.kickoff_utc) };
  } catch (_) { return null; }
}

function propChip(p, raw) {
  const prop = pv(p, raw);
  if (prop.scoring_missing) return `<span class="pchip"><span>FPts</span><span class="muted">Half PPR unavailable</span></span>`;
  const referenceTD = baselineTdProbability(prop);
  const selected = selectedPropForecast(p, prop.key);
  const mae = maeDisplayForecast(p, prop.key);
  const customLine = S.lines[`${p.id}|${prop.key}`];
  const edited = customLine != null && customLine !== prop.line;
  const line = customLine ?? prop.line;
  const effectiveGap = selected || edited ? selectedPropGap(p, prop, true) : null;
  const lean = selected || edited ? effectiveGap?.lean : prop.lean;
  const st = propStatus(p, prop.key, line, lean);
  const arrow = prop.key === "anytime_td"
    ? selected ? "" : `<span class="muted"> ${referenceTD == null ? "Probability unavailable" : `${Math.round(100 * referenceTD)}%`}</span>`
    : lean ? `<span class="arrow">${lean === "over" ? "▲" : "▼"}</span>` : "";
  const cls = [lean ? `lean-${lean}` : "", st && lean && (st.res === "hit" || st.res === "miss") ? st.res : ""].join(" ");
  const lineText = prop.key === "anytime_td" ? "" : `<b>${line}</b><span class="src ${edited ? "" : prop.line_from || "ours"}">${edited ? "custom" : LINE_TAG[prop.line_from] || "est"}</span>`;
  const cur = st && st.v != null ? `<span class="cur">${fmtStat(prop.key, st.v)}${prop.key === "fpts" ? `<span class="src">provisional</span>` : ""}</span>` : "";
  if (mae) return `<span class="pchip ${cls}" data-stat-point-mae-v2 title="MAE display point; ranking lean and Top Picks retain the existing selection forecast">${SHORT[prop.key]}<b>${mae.text}</b><span class="src">${mae.frozen ? "frozen" : "provisional"} ${esc(mae.label)}</span>${lineText ? `<span class="muted"> · ${edited ? "Your line" : "book/reference line"}</span>${lineText}` : ""}${arrow ? `<span class="muted"> ranking lean</span>${arrow}` : ""}${cur}</span>`;
  if (selected) return `<span class="pchip ${cls}" data-weekly-primary title="Selected forecast assumes participation; lean is a projection gap, not a win probability">${SHORT[prop.key]}<b>${selected.text}</b><span class="src">${selected.frozen ? "frozen" : "provisional"} ${selected.label}</span>${lineText ? `<span class="muted"> · ${edited ? "Your line" : prop.line_from === "ours" || !prop.line_from ? (isClassicBaseline((p.reference_model || S.data.execution_model?.model)) ? "Baseline line" : "R0 line") : "book line"}</span>${lineText}` : ""}${arrow ? `<span class="muted"> selected lean</span>${arrow}` : ""}${cur}</span>`;
  return `<span class="pchip ${cls}">${SHORT[prop.key]}${lineText}${arrow}${cur}</span>`;
}

function catCard(p, raw) {
  const prop = pv(p, raw);
  const referenceTD = baselineTdProbability(prop);
  if (prop.scoring_missing) return `<div class="card"><h3>Fantasy Points · Half PPR</h3><p class="muted">Half PPR projection and line unavailable.</p></div>`;
  const selected = selectedPropForecast(p, prop.key);
  const mae = maeDisplayForecast(p, prop.key);
  const from = prop.line_from || "ours";
  const ref = isClassicBaseline((p.reference_model || S.data.execution_model?.model)) ? "Current baseline" : "R0";
  const cat = S.data.categories[prop.key];
  const k = `${p.id}|${prop.key}`;
  const line = S.lines[k] ?? prop.line;
  const edited = S.lines[k] != null && S.lines[k] !== prop.line;
  const vals = prop.values;
  const st = propStatus(p, prop.key, line, null);
  const nowV = st && st.v != null ? st.v : null;
  const all = vals.map((x) => x.v).concat(nowV != null ? [nowV] : [], [line]);
  const top = Math.max(...all, 0.5) * 1.25;   // headroom for the value labels
  const over = vals.filter((x) => x.v > line).length;
  const avg = vals.length ? vals.reduce((a, x) => a + x.v, 0) / vals.length : null;

  let lean = prop.lean;
  if (selected && !selected.binary) lean = selectedPropGap(p, prop, true)?.lean ?? null;
  if (edited && prop.adj != null && prop.key !== "anytime_td") {
    const d = (selected?.value ?? prop.adj) - line;
    lean = d > cat.lean ? "over" : d < -cat.lean ? "under" : null;
  }
  const leanPill = prop.key === "anytime_td"
    ? selected ? `<span class="lean none">${selected.text} ${selected.frozen ? "frozen provisional" : "provisional"} TD probability</span>`
      : referenceTD == null ? `<span class="lean none">TD probability unavailable</span>`
        : `<span class="lean ${prop.lean ? "over" : "none"}">${Math.round(100 * referenceTD)}% TD chance</span>`
    : from === "ours"
      ? `<span class="lean none" title="Leans are only called against real sportsbook lines">No book line</span>`
      : `<span class="lean ${lean || "none"}">${mae ? "Ranking forecast: " : selected ? "Selected: " : (isClassicBaseline((p.reference_model || S.data.execution_model?.model)) ? "Current baseline: " : "R0: ")}${lean ? `Lean ${lean}` : "No lean"}</span>`;

  const bars = vals.map((x) => `<div class="b ${x.v > line ? "o" : ""}" title="${x.s} week ${x.w} vs ${x.opp}: ${x.v}"><span>${fmtStat(prop.key, x.v)}</span><i style="height:${(100 * x.v) / top}%"></i></div>`).join("")
    + (nowV != null ? `<div class="b now" title="This week"><span>${fmtStat(prop.key, nowV)}</span><i style="height:${(100 * nowV) / top}%"></i></div>` : "");
  const xs = vals.map((x) => `<span>${x.s !== S.data.season ? "'" + String(x.s).slice(2) + " " : ""}W${x.w}</span>`).join("")
    + (nowV != null ? `<span style="color:var(--cyan)">Now</span>` : "");

  const liveLine = S.liveLines[p.id]?.[prop.key];
  const lineCell = prop.key === "anytime_td"
    ? `<div>Line<span class="n">0.5</span></div>`
    : `<div>${edited ? "Your line" : selected && from === "ours" ? `${ref} reference line` : LINE_FROM[from]}<input type="number" step="1" inputmode="decimal" value="${line}" data-line="${k}" aria-label="${cat.label} line"></div>`
      + (prop.dk_open != null && prop.dk_open !== prop.line ? `<div>DK opened<span class="n">${prop.dk_open}</span></div>` : "")
      + (liveLine != null && S.games[p.game_id]?.state === "in" ? `<div title="DraftKings' in-game line right now">DK live<span class="n" style="color:var(--amber)">${liveLine}</span></div>` : "")
      + (prop.sleeper && from !== "sleeper" ? `<div>Sleeper Picks<span class="n">${prop.sleeper.line}</span></div>` : "")
      ;
  const gamesText = vals.length ? `${vals.length} game${vals.length === 1 ? "" : "s"} this season` : "";
  const mfText = prop.mf_n
    ? ` Matchup vs ${p.opp}: <b>${prop.mf >= 1 ? "+" : ""}${fmt(100 * (prop.mf - 1))}%</b> (${prop.mf_n} comparable ${p.pos} player-game${prop.mf_n === 1 ? "" : "s"} against them, possibly from the same game).`
    : prop.mf != null ? ` No qualifying player-games were available for this matchup. The factor stays neutral.` : "";
  const selectedNote = selected ? ` Selected ${selected.label} assumes the player participates; accuracy is still being evaluated. ${selected.binary ? `${ref} probability is shown separately; TD probabilities are sorted separately from numeric gaps.` : `Leans use the selected forecast. Top Picks use saved sportsbook lines; your custom line changes only your displayed lean. On-pace estimates retain ${ref}. A point forecast does not give a bet-win probability.`}` : "";
  const fantasyNote = prop.key === "fpts" ? " Fantasy-point totals use current scoring and stay provisional, even after Final. Saved FPts settlement is unavailable without verified original scoring and complete statistics." : "";
  const note = prop.key === "anytime_td"
    ? `${vals.length ? `See history for positive events and incomplete totals. Partial logs cannot establish a scoring rate. ` : ""}${referenceTD == null ? "The baseline TD projection is unavailable, so its probability is unavailable." : `${selected ? `${ref} reference probability comes` : "Chance comes"} from Sleeper's projected TDs; calibration is not established.`}`
    : (vals.length ? `Over in <b>${over}</b> of ${gamesText} with recorded results${edited ? ` at your line (the ${LINE_FROM[from]} line is ${prop.line})` : ""}.` : "No recorded results for this statistic yet.")
        + mfText
        + (from === "ours" && prop.key !== "fpts" ? selected ? ` No sportsbook line yet; the editable line is the ${ref} reference estimate.` : " No sportsbook line yet, so this line is our projection." : "")
        + (prop.sleeper?.over ? ` Sleeper Picks pays ${prop.sleeper.over}x over, ${prop.sleeper.under}x under.` : "");

  return `<div class="cat" data-cat="${k}">
    <div class="cat-h"><span>${prop.key === "fpts" ? `Fantasy Points (${scoringName()})` : cat.label}</span>${leanPill}</div>
    ${prop.key !== "anytime_td" ? `<div class="cat-add">${["over", "under"].map((d) => {
      const operator = edited ? "custom" : from;
      const on = minePick(p.id, prop.key, d, line, operator);
      return `<button class="add ${d} ${on ? "on" : ""}" data-operator="${esc(operator)}" data-add="${p.id}|${prop.key}|${d}|${line}" title="${on ? "Remove from" : "Add to"} My Picks">${on ? "\u2713" : "+"} ${d === "over" ? "Over" : "Under"} ${line}</button>`;
    }).join("")}</div>` : ""}
    ${(S.mine || []).filter(m => m.pid === p.id && m.key === prop.key && Number.isFinite(m.line) && propPickBound(m, p, S.games[p.game_id])).map(m =>
      `<div class="small">Saved ${esc(m.dir)} ${m.line} · ${esc(m.venue || "source unknown")} · replace in My Picks</div>`).join("")}
    <div class="cat-nums">
      ${mae ? `<div data-stat-point-mae-v2><b>${mae.frozen ? "Frozen original" : "Provisional"} ${esc(mae.label)}</b><span class="n">${mae.text}</span></div><div title="Expected value of the same predictive law; separate from the selected median">Same-model expected mean<span class="n">${mae.meanText}</span></div>` : ""}
      ${selected ? `<div data-weekly-primary><b>${mae ? "Selection/ranking forecast · " : ""}${selected.frozen ? "Frozen provisional" : "Provisional"} ${selected.label}${selected.binary ? "" : " forecast"}</b><span class="n">${selected.text}</span></div>` : ""}
      ${lineCell}
      ${prop.adj != null && prop.key !== "anytime_td" ? `<div title="Sleeper's projection x the matchup adjustment, made before kickoff">${selected ? `${ref} reference forecast` : `${ref} reference forecast (fallback)`}<span class="n">${prop.key === "fpts" ? fmtPts(prop.adj) : fmt(prop.adj)}</span></div>` : ""}
      ${selected?.binary ? `<div>${ref} reference probability<span class="n">${referenceTD == null ? "Unavailable" : `${(100 * referenceTD).toFixed(1)}%`}</span></div>` : ""}
      ${st && !st.final && st.v != null && prop.adj != null && prop.key !== "anytime_td" ? `<div title="What he has so far plus our pregame projection for the time left">${ref} on pace<span class="n" style="color:var(--amber)">${fmt(st.v + prop.adj * remaining(S.games[p.game_id]), prop.key === "fpts" ? 2 : 1)}</span></div>` : ""}
      ${prop.proj != null ? `<div>Sleeper proj<span class="n">${fmtStat(prop.key, prop.proj)}</span></div>` : ""}
      ${avg != null ? `<div>Recorded avg<span class="n">${fmt(avg)}</span></div>` : ""}
      ${st ? `<div>${prop.key === "fpts" ? "Provisional" : st.final ? "Final" : "Now"}<span class="n" style="color:var(--cyan)">${st.res === "dnp" ? "DNP" : st.v == null ? "Unavailable" : fmtStat(prop.key, st.v)}</span></div>` : ""}
    </div>
    ${vals.length ? `<div class="bars">${bars}<div class="lineat" style="bottom:${(100 * line) / top}%"></div></div><div class="bars-x">${xs}</div>` : ""}
    <div class="foot-n">${note}${selectedNote}${mae ? " The MAE point is an independent display projection. Ranking leans and saved Top Picks retain the selection forecast shown separately; no probability or EV policy changed." : S.maeTargets?.has(prop.key) ? " MAE display unavailable for this opportunity; the identified incumbent remains in use." : ""}${fantasyNote}</div>
    ${historyDisclosure(S.data,p,prop.key)}
    ${maeDisplayDetails(mae)}
    ${selected ? globalThis.WeeklyAdaptiveOverlay?.detailsFor?.(S.weeklyOverlay, p, prop.key) || "" : ""}
  </div>`;
}

function displayedProps(p) {
  const props = p.props.filter((x) => !S.f.cat || x.key === S.f.cat);
  if (S.tab === "props" && !S.gameView && S.f.sort === "selected_edge") return props.map((prop, index) => {
    const gap = selectedPropGap(p, prop);
    return {prop, index, score: gap?.lean ? Math.abs(gap.score) : -1};
  }).sort((a, b) => b.score - a.score || (a.prop.key < b.prop.key ? -1 : a.prop.key > b.prop.key ? 1 : a.index - b.index)).map(x => x.prop);
  if (S.tab !== "props" || S.gameView || S.f.sort !== "edge") return props;
  // Presentation only: mirror the existing Biggest lean score, retaining saved props.
  return props.map((prop, index) => ({ prop, index,
    eligible: !!(prop.lean && prop.adj != null),
    score: Math.abs(prop.adj - prop.line) / Math.max(1, prop.line),
  })).sort((a, b) => Number(b.eligible) - Number(a.eligible)
    || (a.eligible ? b.score - a.score : 0) || a.index - b.index)
    .map((item) => item.prop);
}

function playerCard(p) {
  const open = S.open.has(p.id);
  const g = S.games[p.game_id];
  const live = livePPR(p);
  const c = current(p);
  const props = displayedProps(p);
  const out = UNAVAILABLE.has(injOf(p).status);
  return `<div class="player ${out ? "out" : ""} ${isMine(p.id) ? "is-mine" : ""}" data-player="${p.id}">
    <div class="phead" data-toggle="${p.id}">
      ${avatar(p)}
      <div>
        <div class="pname">${esc(p.name)}${injBadge(p)}${mineTag(p)}</div>
        <div class="pmeta"><span class="pos ${p.pos}">${p.pos}</span> ${p.team} ${oppText(p)} ${matchupText(p)} <span>· ${esc(gameStatus(g))}</span>${impliedFor(p) != null ? `<span class="muted" title="${p.team}'s points implied by the DraftKings spread and total">· ${p.team} ${impliedFor(p)} pts</span>` : ""}</div>
      </div>
      <div class="pts"><div class="lbl">${isClassicBaseline((p.reference_model || S.data.execution_model?.model)) ? "Current baseline points" : "R0 points"}</div><div class="v">${fmtPts(projPts(p))}</div></div>
      <div class="pts"><div class="lbl">${g?.state === "post" ? "Final" : g?.state === "in" ? "Live" : "Avg"}</div>
        <div class="v ${c ? "live" : ""}" data-live-ppr="${p.id}">${c ? (c.none ? "Unknown" : fmtPts(live)) : fmtPts(avgPts(p))}</div></div>
    </div>
    <div class="props-row" data-chips="${p.id}">${props.map((x) => propChip(p, x)).join("")}</div>
    ${open ? `<div class="pbody">${latestBlock(p)}${gameLog(p)}${props.map((x) => catCard(p, x)).join("")}
      <div class="note" style="grid-column:1/-1">${favBtn(p)} <button class="tbtn" data-cmp-add="${p.id}">Compare</button> ${p.depth ? `Depth chart: ${p.pos}${p.depth}. ` : ""}${p.late ? "These lines were first built after kickoff, so they aren't graded." : ""}</div></div>` : ""}
  </div>`;
}

function filteredPlayers() {
  const f = S.f;
  const q = normName(f.q);
  let list = S.data.players.filter((p) =>
    posMatch(p.pos, f.pos)
    && (!f.game || p.game_id === f.game)
    && (!f.cat || p.props.some((x) => x.key === f.cat))
    && (!q || normName(p.name).includes(q) || p.team.toLowerCase() === q)
    && (!f.hideOut || !UNAVAILABLE.has(injOf(p).status))
    && p.props.length
    && (!f.favs || S.favs.has(p.id)));
  const hasSelectedValues = f.sort === "selected_value" && f.cat
    && list.some(p => maeDisplayForecast(p, f.cat) || selectedPropForecast(p, f.cat));
  const key = {
    proj: (p) => -(projPts(p) ?? -1),
    live: (p) => -(livePPR(p) ?? -1),
    name: (p) => p.name,
    edge: (p) => -Math.max(0, ...p.props.filter((x) => x.lean && x.adj != null && (!f.cat || x.key === f.cat))
      .map((x) => Math.abs(x.adj - x.line) / Math.max(1, x.line))),
    selected_edge: (p) => -selectedPlayerGap(p),
    selected_value: !hasSelectedValues ? (p) => -selectedPlayerGap(p) : (p) => {
      const selected = f.cat ? (maeDisplayForecast(p, f.cat) || selectedPropForecast(p, f.cat)) : null;
      return selected ? -selected.value : Infinity;
    },
  }[f.sort];
  list.sort((a, b) => { const ka = key(a), kb = key(b); return ka < kb ? -1 : ka > kb ? 1 : f.sort.startsWith("selected_") ? a.id.localeCompare(b.id) : 0; });
  return list;
}

// No admitted price/probability product in this build. Keep manual examples isolated.
function breakEvenDemo(over, under) {
  const implied = price => {
    const s = String(price).trim().replace(/^−/, "-");
    if (!/^[+-]?\d{3,6}$/.test(s)) return null;
    const a = Number(s);
    if (Math.abs(a) < 100) return null;
    return a > 0 ? 100/(100+a) : -a/(100-a);
  };
  const o = implied(over), u = implied(under);
  if (o === null || u === null) return null;
  return {over:o, under:u, fairOver:o/(o+u), fairUnder:u/(o+u)};
}

function mountPriceDemo() {
  const form = $("#price-demo");
  const pct = p => (p*100).toFixed(2)+"%";
  form.addEventListener("input", () => {
    const x = breakEvenDemo($("#demo-over").value, $("#demo-under").value);
    $("#demo-answer").textContent = !x ? "Enter both American prices, such as −110 and −110, using a minus sign for favorites." :
      "Break-even · Over "+pct(x.over)+" / Under "+pct(x.under)+
      "\nMarket estimate after removing margin · Over "+pct(x.fairOver)+" / Under "+pct(x.fairUnder);
  });
}

// Only reports verified for the loaded board are visible. Never read selection
// state from local storage, rankings, a query parameter or the price demo.
const qualificationReports = new WeakMap();

function qualificationSummary() {
  const state = typeof S !== "undefined" ? S : {};
  const board = state.data;
  const report = typeof qualificationReports === "object" && qualificationReports.get(board);
  const linked = report && report.hash === state.weeklyOverlayBoardHash;
  const expired = linked && report.until <= Date.now();
  const status = !linked ? "disabled" : expired ? "stale" : report.status;
  const complete = status === "evaluated_empty" || status === "evaluated_with_output";
  const messages = {
    disabled:"Qualification system in development", unavailable:"Assessment unavailable",
    failed:"Report failed verification", stale:"Assessment expired",
    partial:"Incomplete price coverage", unverified:"Unverified observations",
    identity_conflict:"Offer identity conflict", evaluated_empty:"Evaluated · No offers qualified",
    evaluated_with_output:"Verified qualification report"
  };
  const escape = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const when = ms => new Date(ms).toISOString().replace("T"," ").slice(0,19) + " UTC";
  const list = side => typeof visibleTopPicks === "function" && board?.picks ? visibleTopPicks(side) : [];
  const labels = board?.picks && list("over").length && list("under").length ? ` · ${list("over").length} Overs / ${list("under").length} Unders` : "";
  const historical = linked && Number.isFinite(report.success);
  const rows = complete ? report.rows : [];
  return `<section class="rr-decision" data-qualification-state="${status}" aria-labelledby="rr-verdict">
    <small>QUALIFIED TOP PICKS</small>
    <h3 id="rr-verdict">${messages[status] || messages.failed}</h3>
    ${complete && !rows.length ? "<p><b>Pass · No verified edge</b></p>" : ""}
    ${status === "disabled" ? "<p>Verified current sportsbook prices and independently validated probabilities are unavailable. Qualification is disabled.</p>"
      : !complete ? "<p>No current verified evaluation is available. Saved lines alone cannot establish an edge.</p>" : ""}
    ${complete ? `<p>Assessed ${when(report.assessed)} · Valid until ${when(report.until)}</p>
      <p>Evaluated ${report.evaluated} of ${report.expected} offers · Valid price pairs ${report.priced} of ${report.expected}</p>
      <p>Excluded ${report.excluded} · Qualified ${rows.length}</p>
      ${report.reasons.length ? `<details><summary>Why offers were excluded</summary>
          <p>One offer may fail several checks.</p><ul>${report.reasons.map(r=>`<li>${escape(r)}</li>`).join("")}</ul></details>` : ""}` : ""}
    ${historical ? `<p>Last verified evaluation · ${when(report.success)}</p>` : ""}
    ${rows.map(x => `<p><b>${escape(x.name)}</b> · ${escape(x.market)} · ${x.side} ${x.line} · DraftKings @ ${x.price}</p>`).join("")}
    ${state.tab === "research" ? "<p>Explore upcoming projections below. Research rankings are separate.</p>" :
       `<p><a href="#/research" data-goto="research">Astra · Parlay builder and rankings${labels}</a></p>`}
    <details><summary>What would qualify?</summary>
      <p>We need an exact pregame offer, a reliable workload forecast and an independently tested probability that clears the price even after allowing for uncertainty. The rule must also show an advantage in later games.</p>
      <p>Agreement across matchup strengths shares one underlying projection. A harder line tests sensitivity only.</p>
    </details>
  </section>`;
}

// This transport accepts a separately reviewed display summary. A private
// receipt contains rejected proposals and must never be published here.
function validateQualification(d, board, hash, now) {
  const required = ok => { if (!ok) throw Error("Invalid qualification report"); };
  const digest = h => typeof h === "string" && /^[a-f0-9]{64}$/.test(h);
  const count = n => Number.isSafeInteger(n) && n >= 0 && n <= 100000;
  const clock = value => {
    required(typeof value === "string" && /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(value));
    const ms = Date.parse(value); required(Number.isFinite(ms)); return ms;
  };
  required(d.schema === "qualification-display-v1" && d.board === hash && digest(hash)
    && digest(d.receipt) && d.season === board.season && d.week === board.week
    && Array.isArray(d.qualified) && d.qualified.length <= 1000);
  const status = d.state, success = d.last_success === null ? null : clock(d.last_success);
  required(success === null || success <= now);
  if (["disabled","unavailable","failed","partial","identity_conflict","unverified","stale"].includes(status)) {
    required(!d.qualified.length);
    return {hash,status,success};
  }
  const assessed = clock(d.decision), cutoff = clock(d.cutoff), until = clock(d.expires);
  const persisted = clock(d.persisted), deadline = clock(d.deadline), read = clock(d.read_at);
  const first = clock(d.first_kick), generated = clock(board.generated_at);
  required(generated <= cutoff && assessed - generated <= 900000 && cutoff <= assessed
    && assessed <= clock(d.issue_time) && clock(d.issue_time) <= persisted && persisted <= deadline
    && deadline < first && persisted <= read && read <= now && read === success && read < until
    && until <= first && until <= assessed + 300000);
  const {expected, evaluated, priced, excluded} = d;
  required(count(expected) && expected === evaluated && priced === expected && count(excluded)
    && excluded + d.qualified.length === evaluated
    && status === (d.qualified.length ? "evaluated_with_output" : "evaluated_empty"));
  const labels = {eligible:"Eligibility", role:"Role", participation:"Participation", consensus:"Market comparison",
    executable:"Price availability", terms:"Settlement terms", LOWER_BOUND:"Insufficient margin",
    NO_INDEPENDENT_ADMISSION:"Awaiting independent validation"};
  let failures = 0;
  const reasons = Object.entries(d.exclusions).map(([key,n]) => {
    required(Object.hasOwn(labels,key) && count(n) && n && n <= excluded);
    failures += n;
    return labels[key] + " · " + n + " (" + key + ")";
  });
  required(failures >= excluded);
  const unique = new Set();
  const rows = d.qualified.map(q => {
    const p = board.players.find(x => x.id === q.athlete && x.game_id === q.event);
    const game = board.games.find(g => g.id === q.event);
    const observed = clock(q.observed);
    const key = JSON.stringify([q.event,q.athlete,q.market]);
    required(digest(d.review) && digest(q.offer_binding) && !unique.has(key)
      && p && p.team === q.team && p.opp === q.opponent && q.team !== q.opponent
      && game && first <= clock(game.kickoff) && q.operator === "DraftKings"
      && q.product === "ordinary_single" && q.period === "full_game_ot"
      && p.props?.some(x => x.key === q.market && x.line_from === "dk" && x.line === q.line)
      && Number.isFinite(q.line) && q.line % 1 === .5 && ["over","under"].includes(q.side)
      && Number.isFinite(q.price) && q.price > 1 && Number.isFinite(q.lower)
      && q.lower <= 1 && q.lower * q.price > 1 + 1e-12
      && observed <= cutoff && until <= observed + 300000);
    unique.add(key);
    return {name:p.name, market:board.categories[q.market].label, side:q.side, line:q.line, price:q.price};
  });
  return {hash,status,success,until,assessed,expected,evaluated,priced,excluded,reasons,rows};
}

async function loadQualification(board, hash, api) {
  // No admissions in this candidate. A release must approve the exact public
  // bytes and bind them to the actual board digest via the existing trusted reader.
  const releases = Object.freeze({});
  const digest = releases[hash];
  if (!digest || !/^[0-9a-f]{64}$/.test(digest)) return;
  let report = {hash, status:"failed"};
  try {
    const file = await api.bound("data/qualification/" + digest + ".json", 262144, fetch, 2000);
    if (file.hash !== digest) throw Error("Wrong qualification digest");
    report = validateQualification(file.value, board, hash, Date.now());
  } catch { /* Keep failed state */ }
  if (S.data !== board || S.weeklyOverlayBoardHash !== hash) return;
  qualificationReports.set(board, report);
  const refresh = () => {
    if (S.data === board && qualificationReports.get(board) === report)
      document.querySelectorAll(".rr-decision").forEach(el => { el.outerHTML = qualificationSummary(); });
  };
  refresh();
  if (report.until > Date.now()) setTimeout(refresh, report.until - Date.now() + 1);
}

// RS1 is a projection diagnostic. It never supplies qualification or a saved bet.
function screenPass(board, pick, now) {
  if (!Array.isArray(board?.games) || !Array.isArray(board.players) || board.execution_model?.matchup_strength !== 1) return false;
  const games = board.games.filter(g => g.id === pick.game_id);
  if (games.length !== 1) return false;
  const game = games[0];
  if (!game || game.state !== "pre" || game.completed || !(Date.parse(game.kickoff) > now)
      || !["dk","sleeper"].includes(pick.line_from) || pick.line % 1 !== .5
      || !["over","under"].includes(pick.direction)
      || (pick.forecast_source && pick.forecast_source !== "CURRENT_BASELINE")) return false;
  const row = { id:pick.player_id, game:pick.game_id, category:pick.key, book:pick.line_from,
    line:pick.line, point:pick.adj, side:pick.direction };
  if ((pick.model_version ?? pick.reference_model) !== board.execution_model.model) return false;
  const player = board.players.find(p => p.id === row.id && p.game_id === row.game);
  const prop = player?.props?.find(x => x.key === row.category);
  if (player?.late || !prop || prop.proj !== prop.forecast_base || !Array.isArray(prop.values)) return false;
  const view = researchLens(board, row);
  if (!view || view.source !== "Provider" || view.n < 3) return false;
  const sign = row.side === "over" ? 1 : -1;
  const margin = board.categories[row.category].lean;
  return view.points.every(p => sign * (p.value - (row.line + sign)) > margin);
}

function candidateScreen(overs, unders) {
  const board = S.data, now = Date.now();
  const matches = [...overs, ...unders].filter(p => {
    const live = S.games?.[p.game_id];
    if (live && (live.state !== "pre" || live.completed || !(Date.parse(live.kickoff) > now))) return false;
    const list = (S.selectedRankings || board).picks?.[p.direction];
    if (!Array.isArray(list) || !list.includes(p) || list.length > 12 ||
        list.filter(x => x.player_id === p.player_id && x.game_id === p.game_id && x.key === p.key).length !== 1) return false;
    return screenPass(board, p, now);
  });
  return `<details class="saved-ranks rs1"${S.rs1Open ? " open" : ""}>
    <summary>Research candidates · ${matches.length} <small>Experimental</small></summary>
    <p class="rank-context">RS1 · ${overs.length + unders.length} displayed rows screened. Upcoming provider projections with 3+ prior results that keep their margin at all three strengths, one unit harder. Saved lines only. No validated probability or profit estimate.</p>
    ${matches.length ? matches.map(p => {
      const rank = (S.selectedRankings || board).picks[p.direction].indexOf(p) + 1;
      return `<div class="rs-row"><b>#${rank} · ${esc(S.byId[p.player_id]?.name || p.player_id)}</b>
        <div>${p.direction === "under" ? "Under" : "Over"} ${p.line} ${esc(board.categories[p.key].label)} · ${esc(LINE_FROM[p.line_from])}</div>
        <div class="small">Provider base · Full projection ${fmt(p.adj,2)}</div></div>`;
    }).join("") : "<p>No displayed picks passed this screen.</p>"}
  </details>`;
}

function renderProps() {
  const d = S.data;
  const f = S.f;
  const gameOpts = Object.values(S.games).sort((a, b) => a.kickoff.localeCompare(b.kickoff))
    .map((g) => `<option value="${g.id}" ${f.game === g.id ? "selected" : ""}>${g.away} @ ${g.home}</option>`).join("");
  const catOpts = Object.entries(d.categories).map(([k, v]) => `<option value="${k}" ${f.cat === k ? "selected" : ""}>${v.label}</option>`).join("");
  const list = filteredPlayers();
  const reference = isClassicBaseline(d.execution_model?.model) ? "Current baseline" : "R0";
  const hasSelection = list.some(p => p.props.some(prop => (!f.cat || prop.key === f.cat) && selectedPropForecast(p, prop.key)));
  const hasGapValues = list.some(p => p.props.some(prop => (!f.cat || prop.key === f.cat) && selectedPropGap(p, prop)));
  const hasSelectedGaps = list.some(p => p.props.some(prop => (!f.cat || prop.key === f.cat) && selectedPropGap(p, prop)?.source === 'SELECTED'));
  const hasDisplayValues = f.cat && f.cat !== "fpts"
    && list.some(p => maeDisplayForecast(p, f.cat) || selectedPropForecast(p, f.cat));
  // Presentation only. Reuse the exact published order and the existing visibility gate.
  const picksFor = side => visibleTopPicks(side).filter(x =>
    (!f.game || x.game_id === f.game) && (!f.cat || x.key === f.cat));
  const overs = picksFor("over"), unders = picksFor("under");
  const rankColumn = (side, rows) => {
    const title = side === "over" ? "Overs" : "Unders";
    const preview = 2;
    const source = (S.selectedRankings || d).picks[side];
    const cards = rows.map(pick => pickCard(pick, source.indexOf(pick) + 1) +
      (S.byId?.[pick.player_id] ? astraProof(d,S.byId[pick.player_id],pick,selectedRankingPolicy(d).version,"Published order · historical conditions not independently rechecked") : ""));
    const rest = cards.slice(preview);
    const more = rest.length ? `<details class="rank-more" data-rank-side="${side}"${S.moreRanks?.[side] ? " open" : ""}>
        <summary><span class="rank-expand">Show ${rest.length} more ${title}</span><span class="rank-fold">Show fewer ${title}</span></summary>
        ${rest.join("")}
      </details>` : "";
    return `<section class="picks" data-rank-column="${side}" aria-label="Projection rankings · ${title}">
      <h3>${title} <span class="tag ${side}">${rows.length}</span></h3>
      ${rows.length ? `<div class="small">${topPicksSourceCaption(rows)}</div>
      ${cards.slice(0,preview).join("")}${more}` :
      `<p class="note">No ${title} in ${f.cat || f.game ? "this filtered view" : "the saved rankings"}.</p>`}
    </section>`;
  };

  const promo = !S.sync && !store("syncPromoHidden")
    ? `<div class="sync-promo"><div><b>Sync your league</b> <span class="muted">Sleeper username or ESPN league ID: see your best lineup, weak spots and trade ideas with every team. Your league's scoring applies everywhere.</span></div>
        <div class="sync-promo-btns"><button class="tbtn on" data-go-sync>Sync league</button><button class="rm" data-hide-promo title="Hide" aria-label="Hide">\u00d7</button></div></div>`
    : "";
  $("#main").innerHTML = promo + `
    ${qualificationSummary()}
    ${astraCompareBox()}
    <div class="filters rank-controls">
      <select id="rank-game" aria-label="Filter rankings by game"><option value="">All games</option>${gameOpts}</select>
      <select id="rank-cat" aria-label="Filter rankings by prop"><option value="">All props</option>${catOpts}</select>
    </div>
    <details id="additional-panel" class="extra-panel">
      <summary>Additional props · Research <small>11 categories</small></summary>
      <p class="note">Experimental means, sorted by amount. Confidence and financial qualification are unavailable. Estimates require the stated action. Players with missing role or history support are withheld.</p>
      <p class="note"><a href="https://github.com/NickNicky19/NFL-matchup-context-lab/tree/37e3337e8f754fb9f21d8ce061af467f7a5a1eba/releases/weekly-play-issues/2026/w17">Matchup Lab</a> · <a href="https://nflverse.nflverse.com/">nflverse</a> · Weeks 1–16, 2026</p>
    </details>
    ${candidateScreen(overs, unders)}
    <details id="saved-ranks" class="saved-ranks"${S.showSavedRanks === false ? "" : " open"}>
      <summary>Projection rankings · ${overs.length} Overs / ${unders.length} Unders</summary>
      <p class="rank-context">${S.selectedRankings ? "Saved order" : "Baseline order while selected rankings are unverified"} by scaled projection gap · Saved lines for research only.${f.game || f.cat ? " Game and prop filters apply." : ""}</p>
      <div class="picks-wrap">${rankColumn("over", overs)}${rankColumn("under", unders)}</div>
      <details class="rank-method"><summary>How these rankings work</summary>
    <p class="note">Projection rankings use saved selected forecasts where available, with individually labeled ${isClassicBaseline(S.data.execution_model?.model) ? "current baseline" : "R0"} fallbacks. They rank forecast-minus-sportsbook-line gaps using fixed category scales, for eligible players with established roles. Selections and lines are saved before kickoff and frozen afterward. These gaps are not win probabilities or expected returns. Without a validated new selection snapshot, the lists explicitly fall back to ${isClassicBaseline(S.data.execution_model?.model) ? "the current baseline picks" : "the original R0 picks"}. <a href="#" data-goto="about">How it works</a></p>

      </details>
    </details>
    <details class="rank-method"><summary>Forecast sources and limits</summary>
    <p class="note" data-selected-product-status>${hasSelection ? "Selected forecasts are provisional and assume participation. Original forecast issue times remain visible; a website refresh is not new model inference. Selected forecast gaps are descriptive, not win probabilities. Highest-forecast mode uses available selected or independently typed display values; anytime TD uses its selected probability." : `No approved selected forecasts are available for the filtered players. Player leans use the individually identified ${reference} forecasts. Top Picks retain the sources labeled on each card. Gap sorting uses those same baseline values; it is not a research-model or probability ranking. Selected-value sorting is unavailable without compatible values.`} Fantasy points, on-pace estimates, game forecasts and the historical Record ${isClassicBaseline(S.data.execution_model?.model) ? "remain separate from selected forecasts. Current baseline projections use the corrected classic engine; historical results are not its performance record" : "remain explicitly on R0"}.</p>
    ${S.maeDisplay ? `<p class="note" data-mae-display-status>MAE display points are available for ${[...S.maeTargets].map(key => S.data.categories[key]?.label || key).map(esc).join(", ")}. Their separate same-model means are shown in player details. Highest-forecast display sorting uses these points where available; Biggest gap, Top Picks and probabilities keep the existing selection procedure and forecast. Display sorting is not a recorded selection strategy.</p>` : ""}
    </details>
    <h2>Players <small>${list.length} shown</small></h2>
    <div class="filters">
      <div class="chips">${withFlex(["ALL", "QB", "RB", "WR", "TE"]).map((x) => `<button class="chip ${f.pos === x ? "on" : ""}" data-pos="${x}">${x === "ALL" ? "All" : x}</button>`).join("")}</div>
      <select id="f-game" aria-label="Game"><option value="">All games</option>${gameOpts}</select>
      <select id="f-cat" aria-label="Prop"><option value="">All props</option>${catOpts}</select>
      <select id="f-sort" aria-label="Sort">
        <option value="selected_edge" ${f.sort === "selected_edge" ? "selected" : ""} ${!hasGapValues ? "disabled" : ""}>Sort: ${!hasGapValues ? "Forecast gap unavailable" : hasSelectedGaps ? "Selected forecasts with labeled fallbacks: biggest gap" : `${reference}: forecast gap`}</option>
        <option value="selected_value" ${f.sort === "selected_value" ? "selected" : ""} ${!hasDisplayValues ? "disabled" : ""}>${!f.cat ? "Sort: Selected/display forecast: highest (choose prop)" : !hasDisplayValues ? "Sort: Selected/display forecast unavailable" : f.cat === "anytime_td" ? "Sort: Selected TD probability: highest" : "Sort: Selected/display forecast: highest"}</option>
        <option value="proj" ${f.sort === "proj" ? "selected" : ""}>Sort: ${isClassicBaseline(S.data.execution_model?.model) ? "Current baseline" : "R0"} projected points</option>
        <option value="live" ${f.sort === "live" ? "selected" : ""}>Sort: Live points</option>
        <option value="edge" ${f.sort === "edge" ? "selected" : ""}>Sort: ${isClassicBaseline(S.data.execution_model?.model) ? "Current baseline" : "R0"} biggest lean</option>
        <option value="name" ${f.sort === "name" ? "selected" : ""}>Sort: Name</option>
      </select>
      <input type="search" id="f-q" placeholder="Search player or team" value="${esc(f.q)}">
      <label><input type="checkbox" id="f-out" ${f.hideOut ? "checked" : ""}> Hide out/IR</label>
      <label><input type="checkbox" id="f-favs" ${f.favs ? "checked" : ""}> ★ Favorites</label>
    </div>
    <div class="plist">${list.slice(0, S.shown).map(playerCard).join("") || `<div class="empty">No players match.</div>`}</div>
    ${list.length > S.shown ? `<button class="more" data-more>Show more (${list.length - S.shown})</button>` : ""}`;
  astraShowComparison($("#a14-picks"));
  globalThis.AdditionalProps?.mount($("#additional-panel"), d, S);
  const savedRanks = $("#saved-ranks");
  savedRanks.addEventListener("toggle", () => {
    if (savedRanks.isConnected) S.showSavedRanks = savedRanks.open;
  });
  for (const group of savedRanks.querySelectorAll("[data-rank-side]")) {
    group.addEventListener("toggle", () => {
      if (!group.isConnected) return;
      S.moreRanks ??= {};
      S.moreRanks[group.dataset.rankSide] = group.open;
    });
  }
}

// ---------------------------------------------------------------- fantasy tab

function pprCoverage() {
  const logs = S.data.players.filter(p => ["QB","RB","WR","TE"].includes(p.pos)).flatMap(p => p.log || []);
  const computed = logs.filter(x => Number.isFinite(x.pts)).length;
  const direct = logs.filter(x => Number.isFinite(x.st?._presence?.original_row?.stats?.pts_ppr)).length;
  return `<p class="note" data-ppr-coverage>Skill-player history · computed PPR ${computed}/${logs.length} · reported PPR fields ${direct}/${logs.length}. Reported fields are separate from component totals. Missing totals are unknown.${Object.keys(S.data.defense || {}).length ? "" : " Defensive ranks unavailable."}</p>`;
}

function renderFantasy() {
  const ff = S.ff;
  if (ff.view === "ros") return renderRos();
  if (!posOk(ff.pos)) ff.pos = "FLEX";
  const pos = ff.pos === "FLEX" ? flexPositions() : ff.pos === "ALL" ? usePositions(["QB", "RB", "WR", "TE", "K", "DEF"]) : [ff.pos];
  const rows = S.data.players.filter((p) => pos.includes(p.pos) && projPts(p) != null && projPts(p) >= 0.5)
    .map((p) => {
      const live = livePPR(p);
      return { p, proj: projPts(p), live, diff: live != null ? live - projPts(p) : null, avg: avgPts(p), name: p.name, snap: p.snap_share ?? null };
    });
  const projRank = new Map([...rows].sort((a, b) => b.proj - a.proj).map((r, i) => [r.p.id, i + 1]));
  const dir = ff.desc ? -1 : 1;
  rows.sort((a, b) => {
    const x = a[ff.sort], y = b[ff.sort];
    if (x == null && y == null) return b.proj - a.proj;
    if (x == null) return 1;
    if (y == null) return -1;
    return (x < y ? -1 : x > y ? 1 : 0) * dir;
  });
  const th = (key, label, cls = "") => `<th class="${cls} ${ff.sort === key ? "sorted" : ""}" data-sort="${key}">${label}${ff.sort === key ? (ff.desc ? " ↓" : " ↑") : ""}</th>`;
  $("#main").innerHTML = `
    ${pprCoverage()}
    <h2>Fantasy rankings <small>${esc(scoringName())} \u00b7 K and DEF on ESPN standard scoring</small></h2>
    <div class="filters">${seg("data-fview", ff.view || "week", [["week", "This week"], ["ros", "Rest of season"]], "View")}<div class="chips">${usePositions(["QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "ALL"]).map((x) => `<button class="chip ${ff.pos === x ? "on" : ""}" data-fpos="${x}">${x === "ALL" ? "All" : x}</button>`).join("")}</div></div>
    <div class="tbl-wrap"><table class="tbl">
      <thead><tr><th class="l">#</th>${th("name", "Player", "l")}<th class="l hide-sm">Game</th>${th("proj", "Proj")}${th("live", "Live")}${th("diff", "+/-", "hide-sm")}${th("avg", "Avg", "hide-sm")}${th("snap", "Snap %", "hide-sm")}</tr></thead>
      <tbody>${rows.slice(0, ff.shown).map((r) => {
        const p = r.p;
        const g = S.games[p.game_id];
        const c = current(p);
        return `<tr data-open="${p.id}" class="${isMine(p.id) ? "is-mine" : ""}">
          <td class="rk">${projRank.get(p.id)}</td>
          <td class="l"><div class="who">${avatar(p)}<div><div><b>${esc(p.name)}</b>${injBadge(p)}</div>
            <div class="pmeta"><span class="pos ${p.pos}">${p.pos}</span> ${p.team} ${oppText(p)} ${matchupText(p)}</div></div></div></td>
          <td class="l hide-sm muted">${esc(gameStatus(g))}</td>
          <td class="big">${fmtPts(r.proj)}</td>
          <td class="big" style="color:var(--cyan)">${c ? (c.none ? "Unknown" : fmtPts(r.live)) : "-"}</td>
          <td class="hide-sm ${r.diff > 0 ? "up" : r.diff < 0 ? "down" : ""}">${r.diff == null ? "-" : (r.diff > 0 ? "+" : "") + fmtPts(r.diff)}</td>
          <td class="hide-sm muted">${fmtPts(r.avg)}</td>
          <td class="hide-sm muted">${r.snap != null ? `${Math.round(100 * r.snap)}%` : "-"}</td>
        </tr>`;
      }).join("")}</tbody>
    </table></div>
    ${rows.length > ff.shown ? `<button class="more" data-fmore>Show more (${rows.length - ff.shown})</button>` : ""}
    <p class="note">Proj is Sleeper's projection for this week. Live comes from ESPN's box score every 30 seconds and matches Sleeper's final scoring, except rare plays the box score doesn't show (special teams fumble recoveries and blocked kicks), which catch up at the next website rebuild. Kickers score 3 per field goal under 40 yards, 4 from 40 to 49, 5 from 50+, 1 per extra point and -1 per miss. Defenses score for sacks, takeaways, touchdowns, safeties and points allowed. Avg is this season's average.</p>`;
}

function renderRos() {
  const ff = S.ff;
  const head = `<h2>Rest of season <small>${esc(scoringName())} · Sleeper's weekly projections</small></h2>
    <div class="filters">${seg("data-fview", "ros", [["week", "This week"], ["ros", "Rest of season"]], "View")}<div class="chips">${usePositions(["QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "ALL"]).map((x) => `<button class="chip ${ff.pos === x ? "on" : ""}" data-fpos="${x}">${x === "ALL" ? "All" : x}</button>`).join("")}</div></div>`;
  if (!S.future) {
    $("#main").innerHTML = head + `<div class="empty">Loading projections for the rest of the season...</div>`;
    loadFuture().then(() => { if (S.tab === "fantasy" && S.ff.view === "ros") renderRos(); });
    return;
  }
  if (!posOk(ff.pos)) ff.pos = "FLEX";
  const pos = ff.pos === "FLEX" ? flexPositions() : ff.pos === "ALL" ? usePositions(["QB", "RB", "WR", "TE", "K", "DEF"]) : [ff.pos];
  const nextWeeks = [];
  for (let w = S.data.week + 1; w <= S.data.week + 4 && w <= 18; w++) nextWeeks.push(w);
  const rows = rosPool().filter((p) => pos.includes(p.pos)).map((p) => {
    const fut = futureRows(p);
    const n = rosGames(p);
    const ros = rosPts(p);
    return { p, ros, per: n ? ros / n : 0, n, fut };
  }).filter((r) => r.ros >= 5).sort((a, b) => b.ros - a.ros).slice(0, ff.shown);
  $("#main").innerHTML = head + `<div class="tbl-wrap"><table class="tbl">
    <thead><tr><th class="l">#</th><th class="l">Player</th><th title="Position rank and projected points per game when he plays">Rank, per game</th><th>Season total</th>${nextWeeks.map((w) => `<th class="hide-sm">Wk ${w}</th>`).join("")}<th class="hide-sm">Bye</th></tr></thead>
    <tbody>${rows.map((r, i) => `<tr data-open="${r.p.id}">
      <td class="rk">${i + 1}</td>
      <td class="l"><div class="who">${avatar(r.p)}<div><div><b>${esc(r.p.name)}</b>${injBadge(r.p)}</div><div class="pmeta"><span class="pos ${r.p.pos}">${r.p.pos}</span> ${r.p.team}</div></div></div></td>
      <td class="big">${gradeChip(r.p)} ${fmtPts(rosPerGame(r.p))}</td>
      <td class="muted">${fmtPts(r.ros)}</td>
      ${nextWeeks.map((w) => { const x = r.fut.find((y) => y.w === w); return `<td class="hide-sm">${x ? `${fmtPts(x.pts)}<div class="muted small">${x.opp}</div>` : byesLeft(r.p).includes(w) ? `<span class="muted">BYE</span>` : "-"}</td>`; }).join("")}
      <td class="hide-sm muted">${byesLeft(r.p).join(", ") || "-"}</td>
    </tr>`).join("")}</tbody></table></div>
    <button class="more" data-fmore>Show more</button>
    <p class="note">Rest of season adds up this week (if his game hasn't started) and every remaining week of Sleeper's projections, scored in ${esc(scoringName())}. Kickers and defenses use ESPN standard scoring.</p>`;
}

// ---------------------------------------------------------------- trade

// How many starters a league uses at each position (default: 12 teams, QB, 2 RB, 2 WR, TE, FLEX, K, DEF).
// FLEX spots are split the way they're usually filled.
function leagueShape() {
  const lg = currentLeague();
  const teams = lg?.teams || 12;
  const slots = lg?.roster_positions || ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"];
  const n = { QB: 0, RB: 0, WR: 0, TE: 0, K: 0, DEF: 0 };
  for (const s2 of slots) {
    if (n[s2] != null) n[s2] += 1;
    else if (s2 === "FLEX") { n.RB += 0.45; n.WR += 0.45; n.TE += 0.1; }
    else if (s2 === "WRRB_FLEX") { n.RB += 0.5; n.WR += 0.5; }
    else if (s2 === "REC_FLEX") { n.WR += 0.8; n.TE += 0.2; }
    else if (s2 === "SUPER_FLEX") { n.QB += 0.8; n.RB += 0.1; n.WR += 0.1; }
  }
  // Bench spots get filled mostly with running backs and receivers
  const bench = lg?.roster_positions ? slots.filter((x) => x === "BN").length : 6;
  const share = { QB: 0.1, RB: 0.38, WR: 0.38, TE: 0.1, K: 0.02, DEF: 0.02 };
  const rostered = Object.fromEntries(Object.entries(n).map(([k, v]) => [k, Math.round((v + bench * share[k]) * teams)]));
  return { teams, bench, starters: Object.fromEntries(Object.entries(n).map(([k, v]) => [k, Math.round(v * teams)])), rostered, name: lg?.name };
}

// Replacement level: the best player at each position likely to be on waivers once every team has filled its
// starters and bench. A player's value is how many rest-of-season points he adds over that.
function replacementLevels() {
  const shape = leagueShape();
  const out = {};
  for (const pos of Object.keys(shape.rostered)) {
    const pts = rosPool().filter((p) => p.pos === pos).map(rosPts).sort((a, b) => b - a);
    out[pos] = pts[shape.rostered[pos]] ?? pts[pts.length - 1] ?? 0;
  }
  return out;
}

// ---- syncing a Sleeper league

const SLOT_ELIG = {
  QB: ["QB"], RB: ["RB"], WR: ["WR"], TE: ["TE"], K: ["K"], DEF: ["DEF"],
  FLEX: ["RB", "WR", "TE"], WRRB_FLEX: ["RB", "WR"], REC_FLEX: ["WR", "TE"], SUPER_FLEX: ["QB", "RB", "WR", "TE"],
};

async function syncFindUser(name) {
  S.syncMsg = "Looking...";
  S.syncFound = null;
  rerenderLeagueViews();
  try {
    const q = name.trim();
    if (/^\d{8,}$/.test(q)) {
      const l = await getJSON(`https://api.sleeper.app/v1/league/${q}`);
      S.syncFound = l?.league_id ? [l] : [];
      S.syncUser = null;
    } else {
      const u = await getJSON(`https://api.sleeper.app/v1/user/${encodeURIComponent(q)}`);
      if (!u?.user_id) throw new Error("no user");
      S.syncUser = { id: u.user_id, name: u.display_name };
      S.syncFound = ((await getJSON(`https://api.sleeper.app/v1/user/${u.user_id}/leagues/nfl/${S.data.season}`)) || []);
    }
    S.syncMsg = S.syncFound.length ? "" : "No leagues found for that.";
  } catch {
    S.syncMsg = "Couldn't find that Sleeper user or league.";
  }
  rerenderLeagueViews();
}

async function syncLeague(leagueId, userId, source = "sleeper") {
  S.syncMsg = "Loading rosters...";
  rerenderLeagueViews();
  try {
    let league, rosters, users;
    let yMine = null;
    if (source === "espn") ({ league, rosters, users } = await espnLeague(leagueId));
    else if (source === "yahoo") ({ league, rosters, users, mine: yMine } = await yahooLeague(leagueId));
    else [league, rosters, users] = await Promise.all([
      getJSON(`https://api.sleeper.app/v1/league/${leagueId}`),
      getJSON(`https://api.sleeper.app/v1/league/${leagueId}/rosters`),
      getJSON(`https://api.sleeper.app/v1/league/${leagueId}/users`),
    ]);
    const fresh = S.sync?.league_id !== leagueId;
    const mine = yMine != null ? rosters.find((r) => r.roster_id === yMine) : rosters.find((r) => r.owner_id === userId || (r.co_owners || []).includes(userId));
    const keep = S.sync?.league_id === leagueId ? S.sync.roster_id : null;
    S.sync = { league_id: leagueId, user_id: userId || null, roster_id: keep ?? mine?.roster_id ?? null, name: league.name, source, slots: league.roster_positions };
    S.leagueData = { league, rosters, users };
    store("sync", S.sync);
    // the league's scoring and lineup become the site's
    if (!S.leagues.some((l) => l.id === leagueId)) {
      S.leagues.push({ id: leagueId, name: league.name, season: league.season, settings: league.scoring_settings, teams: league.total_rosters, roster_positions: league.roster_positions });
      store("leagues", S.leagues);
    }
    if (fresh || !S.sc.mode || S.sc.mode === "league") {
      S.sc = { mode: "league", league: leagueId, half: false };
      store("scoring", S.sc);
      $("#sc-btn").textContent = `${scoringName()} ▾`;
    }
    S.syncFound = null;
    S.syncMsg = "";
    S.ideas = null;
  } catch (err) {
    S.syncMsg = source === "yahoo" ? `Couldn't load that Yahoo league (${err.message}).` : source === "espn"
      ? err.message === "private"
        ? "That ESPN league is private. In Chrome, sign in to espn.com in this browser and try again, or make the league viewable to the public in its ESPN settings."
        : "Couldn't find that ESPN league. Check the leagueId in your league's ESPN address."
      : "Couldn't load that league from Sleeper.";
  }
  rerenderLeagueViews();
  updateSyncBtn();
}

function rerenderLeagueViews() {
  if (S.gameView) return;
  if (S.tab === "league") renderLeagueTab();
  else if (S.tab === "trade") renderTrade();
}

// ---- ESPN leagues: read with the browser's own ESPN login (ESPN allows this site to ask), then reshaped to look
// like a Sleeper league so the lineup and trade finder work the same way

const ESPN_FF = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons";
const ESPN_POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "DEF" };
// ESPN lineup slot ids -> Sleeper slot names
const ESPN_SLOT = { 0: "QB", 2: "RB", 4: "WR", 6: "TE", 23: "FLEX", 7: "SUPER_FLEX", 3: "WRRB_FLEX", 5: "REC_FLEX", 16: "DEF", 17: "K", 20: "BN" };
// ESPN scoring stat ids -> Sleeper stat names (the offensive ones that matter for skill players)
const ESPN_STAT = { 3: "pass_yd", 4: "pass_td", 19: "pass_2pt", 20: "pass_int", 24: "rush_yd", 25: "rush_td", 26: "rush_2pt",
  42: "rec_yd", 43: "rec_td", 44: "rec_2pt", 53: "rec", 72: "fum_lost" };

// ESPN team ids (fixed; ESPN's team list doesn't allow browser requests)
const ESPN_TEAM_IDS = {"1":"ATL","2":"BUF","3":"CHI","4":"CIN","5":"CLE","6":"DAL","7":"DEN","8":"DET","9":"GB","10":"TEN","11":"IND","12":"KC","13":"LV","14":"LAR","15":"MIA","16":"MIN","17":"NE","18":"NO","19":"NYG","20":"NYJ","21":"PHI","22":"ARI","23":"PIT","24":"LAC","25":"SF","26":"SEA","27":"TB","28":"WAS","29":"CAR","30":"JAX","33":"BAL","34":"HOU"};

async function espnTeamCodes() {
  return ESPN_TEAM_IDS;
}

async function espnLeague(leagueId) {
  await loadFuture();
  const url = `${ESPN_FF}/${S.data.season}/segments/0/leagues/${leagueId}?view=mTeam&view=mRoster&view=mSettings`;
  const r = await fetch(url, { credentials: "include" });
  if (r.status === 401 || r.status === 403) throw new Error("private");
  if (!r.ok) throw new Error("missing");
  const d = await r.json();
  const teams = await espnTeamCodes();
  const byName = {};
  for (const p of rosPool()) byName[`${normName(p.name)}|${p.team}`] = p.id;
  const toSleeper = (pl) => {
    const pos = ESPN_POS[pl.defaultPositionId];
    const team = teams[pl.proTeamId];
    if (pos === "DEF") return team && S.byId[team] ? team : null;
    return S.byEspn[String(pl.id)] || byName[`${normName(pl.fullName || "")}|${team}`] || null;
  };
  const counts = d.settings?.rosterSettings?.lineupSlotCounts || {};
  const roster_positions = Object.entries(counts).flatMap(([slot, n]) => (ESPN_SLOT[slot] ? Array(n).fill(ESPN_SLOT[slot]) : []));
  const scoring_settings = {};
  for (const item of d.settings?.scoringSettings?.scoringItems || []) {
    const k = ESPN_STAT[item.statId];
    if (k) scoring_settings[k] = item.points;
  }
  const members = Object.fromEntries((d.members || []).map((m) => [m.id, m.displayName]));
  return {
    league: { league_id: String(leagueId), name: d.settings?.name || `ESPN league ${leagueId}`, season: String(S.data.season), total_rosters: d.teams.length, roster_positions, scoring_settings, source: "espn" },
    rosters: d.teams.map((t) => ({ roster_id: t.id, owner_id: t.primaryOwner || (t.owners || [])[0],
      settings: { wins: t.record?.overall?.wins, losses: t.record?.overall?.losses, ties: t.record?.overall?.ties, fpts: t.record?.overall?.pointsFor, fpts_against: t.record?.overall?.pointsAgainst },
      players: (t.roster?.entries || []).map((e) => toSleeper(e.playerPoolEntry?.player || {})).filter(Boolean) })),
    users: d.teams.map((t) => ({ user_id: t.primaryOwner || (t.owners || [])[0], display_name: members[t.primaryOwner] || "", metadata: { team_name: t.name || [t.location, t.nickname].filter(Boolean).join(" ") || t.abbrev } })),
  };
}

// ---- Yahoo leagues, through the site's Worker (Yahoo's API doesn't allow requests from web pages)

const YAHOO_SLOT = { QB: "QB", RB: "RB", WR: "WR", TE: "TE", K: "K", DEF: "DEF", "W/R/T": "FLEX", "W/R": "WRRB_FLEX", "W/T": "REC_FLEX", "Q/W/R/T": "SUPER_FLEX", BN: "BN", IR: "IR" };
// Yahoo scoring stat ids -> Sleeper stat names
const YAHOO_STAT = { 4: ["pass_yd"], 5: ["pass_td"], 6: ["pass_int"], 9: ["rush_yd"], 10: ["rush_td"], 11: ["rec"], 12: ["rec_yd"], 13: ["rec_td"], 16: ["pass_2pt", "rush_2pt", "rec_2pt"], 18: ["fum_lost"] };
const YAHOO_TEAM = { JAC: "JAX", WSH: "WAS", LA: "LAR" };

// Yahoo's JSON: lists come as {"0": {...}, "1": {...}, count} and records as arrays of small objects to merge
const yList = (x, key) => (x ? Object.keys(x).filter((k) => /^\d+$/.test(k)).map((k) => x[k][key]) : []);
const yObj = (x) => (Array.isArray(x) ? x.reduce((a, v) => Object.assign(a, Array.isArray(v) ? yObj(v) : v && typeof v === "object" ? v : {}), {}) : x || {});

async function yahooFetch(path) {
  let tok = S.yahoo;
  if (!tok) throw new Error("not signed in");
  if (tok.expires_at - Date.now() < 60000) {
    const r = await fetch(`${WORKER_URL}/yahoo/refresh`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: tok.refresh_token }) });
    if (!r.ok) { S.yahoo = null; store("yahoo", null); throw new Error("Yahoo sign-in expired"); }
    tok = { ...(await r.json()) };
    tok.refresh_token ||= S.yahoo.refresh_token;
    S.yahoo = tok;
    store("yahoo", tok);
  }
  const r = await fetch(`${WORKER_URL}/yahoo/api?path=${encodeURIComponent(path)}`, { headers: { Authorization: `Bearer ${tok.access_token}` } });
  if (!r.ok) throw new Error(`Yahoo ${r.status}`);
  return (await r.json()).fantasy_content;
}

async function yahooLeagues() {
  const fc = await yahooFetch("users;use_login=1/games;game_keys=nfl/leagues");
  const user = fc.users?.["0"]?.user || [];
  const games = yList(yObj(user).games, "game");
  return games.flatMap((g) => yList(yObj(g).leagues, "league").map(yObj)).filter((l) => String(l.season) === String(S.data.season));
}

async function yahooLeague(key) {
  await loadFuture();
  const [settingsFc, rostersFc, standingsFc] = await Promise.all([
    yahooFetch(`league/${key}/settings`), yahooFetch(`league/${key}/teams/roster`), yahooFetch(`league/${key}/standings`),
  ]);
  const meta = yObj(settingsFc.league);
  const settings = (meta.settings || [])[0] || meta.settings || {};
  const roster_positions = (settings.roster_positions || []).flatMap((x) => {
    const r = x.roster_position || {};
    return YAHOO_SLOT[r.position] ? Array(+r.count || 1).fill(YAHOO_SLOT[r.position]) : [];
  });
  const scoring_settings = {};
  for (const x of settings.stat_modifiers?.stats || []) for (const k of YAHOO_STAT[x.stat?.stat_id] || []) scoring_settings[k] = +x.stat.value;
  const byName = {};
  for (const p of rosPool()) byName[`${normName(p.name)}|${p.team}`] = p.id;
  const toSleeper = (pl) => {
    const team = YAHOO_TEAM[String(pl.editorial_team_abbr || "").toUpperCase()] || String(pl.editorial_team_abbr || "").toUpperCase();
    if ((pl.display_position || pl.primary_position) === "DEF") return S.byId[team] ? team : null;
    return byName[`${normName(pl.name?.full || "")}|${team}`] || null;
  };
  const teams = yList(yObj(rostersFc.league).teams, "team");
  const standing = {};
  const stl = yObj(standingsFc.league).standings;
  for (const t of yList((Array.isArray(stl) ? stl[0] : stl)?.teams, "team")) {
    const o = yObj(t);
    standing[o.team_id] = { wins: +o.team_standings?.outcome_totals?.wins || 0, losses: +o.team_standings?.outcome_totals?.losses || 0, ties: +o.team_standings?.outcome_totals?.ties || 0, fpts: +o.team_standings?.points_for || 0, fpts_against: +o.team_standings?.points_against || 0 };
  }
  let mine = null;
  const rosters = teams.map((t) => {
    const info = yObj(Array.isArray(t) ? t[0] : t);
    const roster = (Array.isArray(t) ? t[1] : t)?.roster || {};
    const players = yList(roster["0"]?.players || roster.players, "player").map((pl) => toSleeper(yObj(pl))).filter(Boolean);
    if (+info.is_owned_by_current_login === 1) mine = +info.team_id;
    return { roster_id: +info.team_id, owner_id: `y${info.team_id}`, players, settings: standing[info.team_id] || {}, _name: info.name };
  });
  return {
    league: { league_id: key, name: meta.name || "Yahoo league", season: String(meta.season || S.data.season), total_rosters: rosters.length, roster_positions, scoring_settings, source: "yahoo" },
    rosters,
    users: rosters.map((r) => ({ user_id: r.owner_id, display_name: r._name, metadata: { team_name: r._name } })),
    mine,
  };
}

// Back from Yahoo's sign-in page: the Worker put the tokens in the address fragment
function takeYahooTokens() {
  const m = location.hash.match(/[?&]yahoo=([\w-]+)/);
  const err = location.hash.match(/[?&]yahoo_error=([^&]+)/);
  if (m) {
    try {
      S.yahoo = JSON.parse(decodeURIComponent(escape(atob(m[1].replace(/-/g, "+").replace(/_/g, "/")))));
      store("yahoo", S.yahoo);
      S.syncApp = "yahoo";
    } catch { /* bad token string */ }
  }
  if (err) { S.syncApp = "yahoo"; S.syncMsg = decodeURIComponent(err[1]); }
  if (m || err) history.replaceState(null, "", "#/league");
}

async function yahooFind() {
  S.syncMsg = "Loading your Yahoo leagues...";
  rerenderLeagueViews();
  try {
    S.yahooLeagues = await yahooLeagues();
    S.syncMsg = S.yahooLeagues.length ? "" : `No Yahoo NFL leagues for ${S.data.season} on this account.`;
  } catch (err) {
    S.syncMsg = `Couldn't read your Yahoo leagues (${err.message}). Try signing in again.`;
  }
  rerenderLeagueViews();
}

function teamName(rosterId) {
  const ld = S.leagueData;
  const r = ld.rosters.find((x) => x.roster_id === rosterId);
  const u = ld.users.find((x) => x.user_id === r?.owner_id);
  return u?.metadata?.team_name || u?.display_name || `Team ${rosterId}`;
}

// Best lineup from a set of players by rest-of-season points, filling the strictest slots first
function bestLineup(ids, slots, value = rosPts) {
  const pool = ids.map((id) => S.byId[id]).filter(Boolean).map((p) => ({ p, v: value(p) || 0 })).sort((a, b) => b.v - a.v);
  const used = new Set();
  const order = slots.map((slot, i) => ({ slot, i })).sort((a, b) => (SLOT_ELIG[a.slot]?.length ?? 9) - (SLOT_ELIG[b.slot]?.length ?? 9));
  const starters = new Array(slots.length);
  let total = 0;
  for (const { slot, i } of order) {
    const pick = pool.find((x) => !used.has(x.p.id) && (SLOT_ELIG[slot] || []).includes(x.p.pos));
    if (pick) { used.add(pick.p.id); total += pick.v; }
    starters[i] = { slot, pick };
  }
  return { total, starters, bench: pool.filter((x) => !used.has(x.p.id)) };
}

// Trades that make your starting lineup better: 1-for-1, 2-for-1 and 1-for-2 with every other team.
// "They gain" says whether their lineup improves too (a deal they'd plausibly take).
// Each team's rank at each position (1 = best starters there), from its best rest-of-season lineup
function positionRanks() {
  const ld = S.leagueData, slots = leagueSlots();
  const totals = ld.rosters.map((r) => {
    const t = {};
    for (const s2 of bestLineup(r.players || [], slots).starters) if (s2.pick) t[s2.pick.p.pos] = (t[s2.pick.p.pos] || 0) + s2.pick.v;
    return { id: r.roster_id, t };
  });
  const out = {};
  for (const x of totals) {
    out[x.id] = {};
    for (const pos of ["QB", "RB", "WR", "TE"]) out[x.id][pos] = 1 + totals.filter((y) => (y.t[pos] || 0) > (x.t[pos] || 0)).length;
  }
  return out;
}

const STAR_POWER = 1.3;

// Trades another manager could plausibly accept. A deal counts as fair when:
//  - the trade values (rest-of-season points over a waiver player) are within about 15% of each other, or up to
//    about 30% when the deal fills a position they're weak at and takes from one where they're deep (people pay
//    a little extra to fix a hole);
//  - their best lineup doesn't get meaningfully worse.
// Ideas are ranked by your lineup gain, their lineup gain and how well the deal fits both teams' needs.
// Starting spots a roster couldn't fill (["QB"] if it has no quarterback left)
const lineupHoles = (ids) => bestLineup(ids || [], leagueSlots()).starters.filter((x) => !x.pick).map((x) => x.slot);
const posCounts = (ids) => { const c = {}; for (const id of ids || []) { const p = S.byId[id]; if (p) c[p.pos] = (c[p.pos] || 0) + 1; } return c; };

function findTradeIdeas() {
  const ld = S.leagueData;
  const slots = leagueSlots();
  const me = myRoster();
  const n = ld.rosters.length;
  const usable = (ids) => (ids || []).filter((id) => S.byId[id] && rosPts(S.byId[id]) >= 15);
  const myIds = me.players || [];
  const baseMeLu = bestLineup(myIds, slots);
  const baseMe = baseMeLu.total, baseMeWeek = weeklyPts(baseMeLu);
  const mineC = usable(myIds);
  const pairs = (xs) => xs.flatMap((a, i) => xs.slice(i + 1).map((b) => [a, b]));
  const repl = replacementLevels();
  const tv = (id) => { const p = S.byId[id]; return p ? Math.max(0, rosPts(p) - (repl[p.pos] ?? 0)) : 0; };
  const sumTv = (ids) => ids.reduce((a, id) => a + tv(id), 0);
  const ranks = positionRanks();
  // For fairness, values are raised to a power above 1, so the best player in a deal counts extra: two good
  // players don't add up to one great one (the side taking two also has to cut someone)
  const starSum = (ids) => ids.reduce((a, id) => a + Math.pow(tv(id), STAR_POWER), 0);
  // + when a team receives players at positions it's weak (rank near n) and gives from positions it's deep
  const needFit = (rid, incoming, outgoing) => {
    const r = ranks[rid] || {};
    const w = (id) => { const pos = S.byId[id]?.pos; return r[pos] ? (r[pos] - 1) / Math.max(1, n - 1) : 0.5; };
    const inn = incoming.length ? incoming.reduce((a, id) => a + w(id), 0) / incoming.length : 0.5;
    const out = outgoing.length ? outgoing.reduce((a, id) => a + w(id), 0) / outgoing.length : 0.5;
    return inn - out;   // -1 .. 1
  };
  const wantPos = S.ideaGet || "ANY", givePos = S.ideaGive || "ANY";
  const okPos = (ids, want) => want === "ANY" || ids.some((id) => posMatch(S.byId[id]?.pos, want));
  const ideas = [];
  for (const r of ld.rosters) {
    if (r.roster_id === me.roster_id) continue;
    const theirIds = r.players || [];
    const baseThemLu = bestLineup(theirIds, slots);
    const baseThem = baseThemLu.total, baseThemWeek = weeklyPts(baseThemLu);
    const theirC = usable(theirIds);
    const deals = [
      ...mineC.flatMap((g) => theirC.map((t) => [[g], [t]])),
      ...pairs(mineC).flatMap((g) => theirC.map((t) => [g, [t]])),
      ...mineC.flatMap((g) => pairs(theirC).map((t) => [[g], t])),
    ];
    for (const [give, get] of deals) {
      if (!okPos(get, wantPos) || !okPos(give, givePos)) continue;
      const vGive = sumTv(give), vGet = sumTv(get);
      const sGive = starSum(give), sGet = starSum(get);
      const edge = (sGet - sGive) / Math.max(sGive, sGet, Math.pow(25, STAR_POWER));   // how much more you'd get, as a share
      const theirFit = needFit(r.roster_id, give, get);   // they receive what you give
      const allowed = 0.15 + Math.max(0, theirFit) * 0.2; // up to about 30% when it fixes a hole for them
      if (edge > allowed || edge < -0.3) continue;        // too lopsided either way
      const newMine = myIds.filter((id) => !give.includes(id)).concat(get);
      // never leave either team unable to fill a starting spot (giving away your only QB, say)
      if (lineupHoles(newMine).length > lineupHoles(myIds).length) continue;
      if (lineupHoles(theirIds.filter((id) => !get.includes(id)).concat(give)).length > lineupHoles(theirIds).length) continue;
      const luMe = bestLineup(newMine, slots);
      const dMe = luMe.total - baseMe;
      if (dMe < 8) continue;
      const wMe = weeklyPts(luMe) - baseMeWeek;     // points a week, what actually matters each Sunday
      if (wMe < 1) continue;
      const newThem = theirIds.filter((id) => !get.includes(id)).concat(give);
      const luThem = bestLineup(newThem, slots);
      const dThem = luThem.total - baseThem;
      const wThem = weeklyPts(luThem) - baseThemWeek;
      if (wThem < -0.2) continue;
      if (dThem < -2) continue;                           // nobody accepts a deal that makes their starters worse
      if (dThem < 0 && edge > -0.1) continue;
      const myFit = needFit(me.roster_id, get, give);
      const score = wMe + 0.6 * Math.max(-1, wThem) + 1.2 * theirFit + 0.8 * myFit - 3 * Math.max(0, edge);
      ideas.push({ roster: r.roster_id, give, get, dMe, dThem, wMe, wThem, vGive, vGet, edge, theirFit, myFit, score });
    }
  }
  // Drop deals padded with a throw-in that doesn't help either side
  const key = (x) => `${x.roster}|${[...x.give].sort().join(",")}|${[...x.get].sort().join(",")}`;
  const byKey = new Map(ideas.map((x) => [key(x), x]));
  const subsets = (x) => [
    ...(x.give.length > 1 ? x.give.map((g) => ({ ...x, give: [g] })) : []),
    ...(x.get.length > 1 ? x.get.map((g) => ({ ...x, get: [g] })) : []),
  ];
  const lean = ideas.filter((x) => !subsets(x).some((sub) => {
    const y = byKey.get(key(sub));
    return y && x.dMe <= y.dMe + 2 && x.dThem <= y.dThem + 2;
  }));
  lean.sort((a, b) => b.score - a.score);
  const perTeam = {}, perTarget = {};
  return lean.filter((x) => {
    const tk = x.get.join("+");
    if ((perTeam[x.roster] || 0) >= 3 || (perTarget[tk] || 0) >= 1) return false;
    perTeam[x.roster] = (perTeam[x.roster] || 0) + 1;
    perTarget[tk] = (perTarget[tk] || 0) + 1;
    return true;
  }).slice(0, 15);
}

// Why the other manager might say yes, in words
// How a trade changes a lineup in a normal week (starters' points per game when they play)
function weeklyChange(rid, give, get) {
  const ld = S.leagueData, slots = leagueSlots();
  const r = ld.rosters.find((x) => x.roster_id === rid);
  const before = r.players || [];
  const after = before.filter((id) => !give.includes(id)).concat(get);
  return weeklyPts(bestLineup(after, slots)) - weeklyPts(bestLineup(before, slots));
}

function tradeSummary(x) {
  const me = x.wMe ?? weeklyChange(S.sync.roster_id, x.give, x.get);
  const them = x.wThem ?? weeklyChange(x.roster, x.get, x.give);
  const word = (v) => (v >= 0.05 ? `<b class="up">+${fmt(v)} points a week</b>` : v <= -0.05 ? `<b class="down">${fmt(v)} points a week</b>` : `<b>no change</b>`);
  const verdict = me >= 0.05 && them >= 0.05 ? "Fair for both" : me >= 0.05 && Math.abs(x.edge) < 0.1 ? "Good for you, fair for them" : me >= 0.05 ? "Good for you" : me <= -0.05 ? "Worse for you" : "Even";
  return `<div class="trade-sum"><span class="verdict-tag">${verdict}</span> Your starters: ${word(me)} · Their starters: ${word(them)}</div>`;
}

function fairText(x) {
  const ranks = positionRanks(), n = S.leagueData.rosters.length;
  const posList = (ids) => [...new Set(ids.map((id) => S.byId[id]?.pos).filter(Boolean))];
  const rk = (rid, pos) => ranks[rid]?.[pos];
  const ord = (k) => `${k}${["th", "st", "nd", "rd"][(k % 100 - 20) % 10] || ["th", "st", "nd", "rd"][k % 100] || "th"}`;
  const needs = posList(x.give).filter((pos) => rk(x.roster, pos) > n / 2).map((pos) => `a ${pos} (they're ${ord(rk(x.roster, pos))} of ${n})`);
  const depth = posList(x.get).filter((pos) => rk(x.roster, pos) <= n / 2).map((pos) => `${pos} depth (${ord(rk(x.roster, pos))} of ${n})`);
  const parts = [needs.length ? `They need ${needs.join(" and ")}` : "", depth.length ? `${needs.length ? "and have" : "They have"} ${depth.join(" and ")}` : ""].filter(Boolean);
  const balance = Math.abs(x.edge) < 0.05 ? "Even trade value." : x.edge > 0 ? "Slightly in your favor on value." : "Slightly in their favor on value.";
  return `${parts.length ? parts.join(" ") + ". " : ""}${balance}`;
}

// "Bhayshul Tuten: RB24 rest of season, 11.2 a game, bye week 9"
function whyLine(id) {
  const p = S.byId[id];
  if (!p) return "";
  const bye = byesLeft(p);
  const sc = scheduleFor(p);
  const bits = [gradeOf(p) ? `${ordinal(gradeOf(p).rank)}-best ${POS_WORD[p.pos] || p.pos}` : "", `${fmt(rosPerGame(p))} points a game`, sc ? `${sc.label.toLowerCase()} schedule` : "", bye.length ? `bye week ${bye.join(", ")}` : "", injOf(p).status || ""].filter(Boolean);
  return `<span class="why">${esc(p.name)}: ${bits.join(" · ")}</span>`;
}

// The sync box, or the league's loading / pick-your-team states. Returns null once the league is ready.
function leagueGate(intro) {
  const ld = S.leagueData;
  if (!S.sync) {
    const app = S.syncApp || "sleeper";
    const body = app === "sleeper"
      ? `<p class="note">Just your Sleeper username: we'll find your leagues and your team.</p>
        <div class="sc-find"><input id="sync-q" placeholder="Sleeper username (or a league ID)" autocomplete="off" autocapitalize="off" spellcheck="false"><button class="tbtn" data-sync-find>Find</button></div>`
      : app === "espn"
      ? `<p class="note">Paste your ESPN league ID: it's the number after <code>leagueId=</code> in your league's address on espn.com. Private leagues work in Chrome when you're signed in to espn.com in this browser; otherwise make the league viewable to the public in its settings.</p>
        <div class="sc-find"><input id="espn-q" placeholder="ESPN league ID" inputmode="numeric" autocomplete="off"><button class="tbtn" data-espn-find>Sync</button></div>`
      : !WORKER_URL
      ? `<p class="note">Yahoo sign-in is coming soon. You can still add your players to the trade calculator by name.</p>`
      : !S.yahoo
      ? `<p class="note">Sign in with your Yahoo account; the site only asks for read access to your fantasy leagues.</p><p><a class="tbtn on" href="${WORKER_URL}/yahoo/login">Sign in with Yahoo</a></p>`
      : `<p class="note">Signed in to Yahoo. <button class="tbtn" data-yahoo-find>Show my leagues</button> <button class="tbtn" data-yahoo-out>Sign out</button></p>
        ${(S.yahooLeagues || []).map((l) => `<div class="sc-lg"><span><b>${esc(l.name)}</b> <span class="muted">${l.num_teams} teams</span></span><button class="tbtn" data-yahoo-pick="${esc(l.league_key)}">Sync</button></div>`).join("")}`;
    return `<div class="card league-sync">
      <b>Sync your league</b>
      <p class="note">${intro}</p>
      ${seg("data-sync-app", app, [["sleeper", "Sleeper"], ["espn", "ESPN"], ["yahoo", "Yahoo"]], "App")}
      ${body}
      ${S.syncMsg ? `<p class="note">${esc(S.syncMsg)}</p>` : ""}
      ${app === "sleeper" ? (S.syncFound || []).map((l) => `<div class="sc-lg"><span><b>${esc(l.name)}</b> <span class="muted">${l.total_rosters} teams · ${leagueSummary(l.scoring_settings)}</span></span><button class="tbtn" data-sync-pick="${l.league_id}">Sync</button></div>`).join("") : ""}
    </div>`;
  }
  if (!ld) {
    if (!S.syncMsg) syncLeague(S.sync.league_id, S.sync.user_id, S.sync.source || "sleeper");
    return `<div class="card league-sync"><p class="note">${esc(S.syncMsg || "Loading your league...")}</p></div>`;
  }
  if (S.sync.roster_id == null) {
    return `<div class="card league-sync"><b>${esc(ld.league.name)}</b><p class="note">Which team is yours?</p>
      <div class="chips">${ld.rosters.map((r) => `<button class="chip" data-sync-team="${r.roster_id}">${esc(teamName(r.roster_id))}</button>`).join("")}</div>
      <p><button class="tbtn" data-sync-clear>Use a different league</button></p></div>`;
  }
  return null;
}

const leagueSlots = () => S.leagueData.league.roster_positions.filter((x) => SLOT_ELIG[x]);
const myRoster = () => S.leagueData.rosters.find((r) => r.roster_id === S.sync.roster_id);
const slotLabel = (x) => x.replace("SUPER_FLEX", "SF").replace("WRRB_FLEX", "W/R").replace("REC_FLEX", "W/T");

// "QB, 2 RB, 2 WR, TE, 2 FLEX, K, DEF, 6 bench"
function lineupSummary() {
  const rp = S.leagueData.league.roster_positions || [];
  const counts = {};
  for (const x of rp) counts[x] = (counts[x] || 0) + 1;
  const order = ["QB", "RB", "WR", "TE", "FLEX", "WRRB_FLEX", "REC_FLEX", "SUPER_FLEX", "K", "DEF", "BN", "IR", "TAXI"];
  const names = { WRRB_FLEX: "RB/WR flex", REC_FLEX: "WR/TE flex", SUPER_FLEX: "superflex", BN: "bench", IR: "IR", TAXI: "taxi" };
  return order.filter((k) => counts[k]).map((k) => `${counts[k] > 1 ? `${counts[k]} ` : ""}${names[k] || k}`).join(", ");
}

function leagueHead() {
  const ld = S.leagueData;
  return `<div class="league-h"><div><b>${esc(ld.league.name)}</b> <span class="muted">· ${esc(teamName(S.sync.roster_id))} · ${ld.rosters.length} teams · ${{ espn: "ESPN", yahoo: "Yahoo" }[S.sync.source] || "Sleeper"}</span>
      <div class="league-set">Lineup: ${esc(lineupSummary())} · scoring: ${esc(leagueSummary(ld.league.scoring_settings))}</div></div>
    <div><button class="tbtn" data-sync-refresh>Refresh</button> <button class="tbtn" data-sync-clear>Change</button></div></div>`;
}

// Each team's starters at each position, ranked against the league (rest-of-season points)
function needsBar() {
  const ld = S.leagueData, slots = leagueSlots(), n = ld.rosters.length;
  const posTotals = (ids) => {
    const t = {};
    for (const s2 of bestLineup(ids || [], slots).starters) if (s2.pick) t[s2.pick.p.pos] = (t[s2.pick.p.pos] || 0) + s2.pick.v;
    return t;
  };
  const all = ld.rosters.map((r) => ({ id: r.roster_id, t: posTotals(r.players) }));
  const mine = all.find((y) => y.id === S.sync.roster_id).t;
  const positions = ["QB", "RB", "WR", "TE"].filter((x) => slots.some((s2) => (SLOT_ELIG[s2] || []).includes(x)));
  const rankOf = (pos) => 1 + all.filter((x) => (x.t[pos] || 0) > (mine[pos] || 0)).length;
  return `<div class="needs">${positions.map((pos) => { const r = rankOf(pos); return `<span class="need ${r > n * 0.66 ? "weak" : r <= n * 0.33 ? "strong" : ""}">${pos} <b>${r}</b>/${n}</span>`; }).join("")}
    <span class="note">your starters' rank by rest-of-season points (1 = best)</span></div>`;
}

// A lineup's expected points in a normal week: each starter's points per game when he plays
const weeklyPts = (lu) => lu.starters.reduce((a, s2) => a + (s2.pick ? rosPerGame(s2.pick.p) : 0), 0);

function lineupHtml(ids, title, changed) {
  const lu = bestLineup(ids || [], leagueSlots());
  return `<h3>${title}</h3>${lu.starters.map((s2) => `<div class="lu ${changed && s2.pick && changed.has(s2.pick.p.id) ? "new" : ""}"><span class="slot">${slotLabel(s2.slot)}</span>${s2.pick ? `<span data-open="${s2.pick.p.id}" class="lu-p">${esc(s2.pick.p.name)} <span class="muted">${s2.pick.p.pos} ${s2.pick.p.team}</span>${injBadge(s2.pick.p)}</span><span class="lu-g">${gradeChip(s2.pick.p)} <span class="num">${fmtPts(rosPerGame(s2.pick.p))}</span></span>` : `<span class="muted">empty</span><span></span>`}</div>`).join("")}
    <div class="lu tot"><span></span><span>About this many points a week</span><span class="num">${fmtPts(weeklyPts(lu))}</span></div>
    ${lu.bench.length ? `<p class="note">Bench: ${lu.bench.map((x) => `${esc(x.p.name)} ${gradeOf(x.p)?.letter || ""}`).join(", ")}</p>` : ""}
    <p class="note">WR14 means the 14th-best receiver by projected points per game for the rest of the season (bye weeks and games he's expected to miss don't count against him). Green: a starter in a 12-team league. Blue: solid. Yellow: flex or backup. Gray: deep bench.</p>`;
}

// ---- League tab: my team, matchups, standings, every team, free agents

// ---- Everything else Sleeper has on the league: every week's results, transactions, the draft, playoffs, and
// how many Sleeper users added or dropped each player in the last day

const SLEEPER = "https://api.sleeper.app/v1";

async function loadTrending() {
  if (S.trend) return S.trend;
  const [adds, drops] = await Promise.all(["add", "drop"].map((k) => getJSON(`${SLEEPER}/players/nfl/trending/${k}?lookback_hours=24&limit=500`).catch(() => [])));
  S.trend = { add: Object.fromEntries(adds.map((r) => [r.player_id, r.count])), drop: Object.fromEntries(drops.map((r) => [r.player_id, r.count])) };
  return S.trend;
}

function loadLeagueExtras() {
  const ld = S.leagueData;
  if (!ld) return Promise.resolve();
  if (ld.extrasLoading) return ld.extrasLoading;
  const id = ld.league.league_id;
  const safe = (u, d = []) => getJSON(u).catch(() => d);
  const weeks = Array.from({ length: S.data.week }, (_, i) => i + 1);
  if (S.sync.source && S.sync.source !== "sleeper") {
    ld.extrasLoading = loadTrending().then(() => { ld.extras = true; });
    return ld.extrasLoading;
  }
  ld.extrasLoading = Promise.all([
    Promise.all(weeks.map((w) => safe(`${SLEEPER}/league/${id}/matchups/${w}`))),
    Promise.all(weeks.map((w) => safe(`${SLEEPER}/league/${id}/transactions/${w}`))),
    safe(`${SLEEPER}/league/${id}/drafts`),
    safe(`${SLEEPER}/league/${id}/traded_picks`),
    safe(`${SLEEPER}/league/${id}/winners_bracket`),
    loadTrending(),
  ]).then(async ([mw, tw, drafts, traded, bracket]) => {
    ld.weekly = { ...(ld.weekly || {}), ...Object.fromEntries(weeks.map((w, i) => [w, mw[i] || []])) };   // keep future weeks already loaded
    ld.tx = tw.flat().filter((t) => t && t.status === "complete").sort((a, b) => (b.created || 0) - (a.created || 0));
    ld.traded = traded || [];
    ld.bracket = bracket || [];
    const d = (drafts || []).sort((a, b) => (b.start_time || 0) - (a.start_time || 0))[0];
    ld.draft = d ? { ...d, picks: await safe(`${SLEEPER}/draft/${d.draft_id}/picks`) } : null;
    ld.names = {};
    for (const pk of ld.draft?.picks || []) if (pk.metadata) ld.names[pk.player_id] = `${pk.metadata.first_name || ""} ${pk.metadata.last_name || ""}`.trim();
    ld.extras = true;
  });
  return ld.extrasLoading;
}

// Make sure the synced league is loaded (with projections and the extras), whichever tab you're on
async function ensureLeague() {
  if (!S.sync) return false;
  await loadFuture();
  if (!S.leagueData) await syncLeague(S.sync.league_id, S.sync.user_id, S.sync.source || "sleeper");
  if (!S.leagueData) return false;
  await Promise.all([loadLeagueExtras(), loadTeams()]);
  if (S.sync.source === "sleeper" || !S.sync.source) await Promise.all(Array.from({ length: 4 }, (_, i) => S.data.week + 1 + i).filter((w) => w <= 17).map(loadLeagueWeek));
  return true;
}

const pname = (id) => S.byId[id]?.name || S.leagueData?.names?.[id] || (/^[A-Z]{2,3}$/.test(id) ? `${id} defense` : "a player");
const ppos = (id) => S.byId[id]?.pos || "";
const rosterPts = (st, k) => (st?.[k] || 0) + (st?.[`${k}_decimal`] || 0) / 100;
const isFaab = () => S.leagueData?.league.settings?.waiver_type === 2;
// weeks whose results are final
const doneWeeks = () => Object.keys(S.leagueData?.weekly || {}).map(Number).filter((w) => w < S.data.week).sort((a, b) => a - b);

// Standings rows with everything Sleeper keeps, plus each team's all-play record (its score against every other
// team every week) and best possible lineup points
function standingsRows() {
  const ld = S.leagueData;
  const allPlay = {};
  for (const w of doneWeeks()) {
    const pts = (ld.weekly[w] || []).map((m) => [m.roster_id, m.points || 0]);
    for (const [rid, v] of pts) {
      const a = (allPlay[rid] ??= { w: 0, l: 0, t: 0 });
      for (const [rid2, v2] of pts) if (rid2 !== rid) { if (v > v2) a.w++; else if (v < v2) a.l++; else a.t++; }
    }
  }
  const rows = ld.rosters.map((r) => {
    const st = r.settings || {};
    const games = (st.wins || 0) + (st.losses || 0) + (st.ties || 0);
    return {
      r, id: r.roster_id, w: st.wins || 0, l: st.losses || 0, t: st.ties || 0, games,
      pf: rosterPts(st, "fpts"), pa: rosterPts(st, "fpts_against"), max: st.ppts != null ? rosterPts(st, "ppts") : null,
      streak: r.metadata?.streak || "", last: (r.metadata?.record || "").slice(-5),
      allPlay: allPlay[r.roster_id] || null, waiver: st.waiver_position, faabLeft: isFaab() ? (ld.league.settings.waiver_budget || 0) - (st.waiver_budget_used || 0) : null,
      moves: st.total_moves, ros: bestLineup(r.players || [], leagueSlots()).total,
    };
  }).sort((a, b) => b.w - a.w || a.l - b.l || b.pf - a.pf);
  rows.forEach((x, i) => { x.place = i + 1; });
  const byPf = [...rows].sort((a, b) => b.pf - a.pf);
  rows.forEach((x) => { x.pfRank = byPf.indexOf(x) + 1; });
  return rows;
}

const recText = (x) => `${x.w}-${x.l}${x.t ? `-${x.t}` : ""}`;
const streakText = (s) => (!s ? "" : s.endsWith("W") ? `won ${s.slice(0, -1)} in a row` : s.endsWith("L") ? `lost ${s.slice(0, -1)} in a row` : s);

function leagueStandings() {
  const ld = S.leagueData;
  if (!ld.extras) { loadLeagueExtras().then(() => S.tab === "league" && renderLeagueTab()); }
  const rows = standingsRows();
  const cut = ld.league.settings?.playoff_teams;
  const rosRank = new Map([...rows].sort((a, b) => b.ros - a.ros).map((x, i) => [x.id, i + 1]));
  const hasMax = rows.some((x) => x.max != null);
  return `<div class="tbl-wrap"><table class="tbl stand">
    <thead><tr><th class="l">#</th><th class="l">Team</th><th>Record</th><th>Points for</th><th>Against</th>${hasMax ? `<th class="hide-sm" title="Points if the best possible lineup had started every week">Max</th>` : ""}<th class="hide-sm" title="Record if you played every team every week">All-play</th><th class="hide-sm">Streak</th>${isFaab() ? `<th class="hide-sm">Budget left</th>` : `<th class="hide-sm">Waiver</th>`}<th class="hide-sm" title="Rank of each team's best lineup for the rest of the season">Rest of season</th></tr></thead>
    <tbody>${rows.map((x) => `<tr class="${x.id === S.sync.roster_id ? "me" : ""} ${cut && x.place === cut ? "cutline" : ""}">
      <td class="rk">${x.place}</td>
      <td class="l"><b>${esc(teamName(x.id))}</b><div class="small muted">${esc(managerName(x.id))}</div></td>
      <td>${recText(x)}</td>
      <td>${fmtPts(x.pf)}<div class="small muted">${ordinal(x.pfRank)}</div></td>
      <td>${fmtPts(x.pa)}</td>
      ${hasMax ? `<td class="hide-sm">${x.max != null ? fmtPts(x.max) : "-"}</td>` : ""}
      <td class="hide-sm">${x.allPlay ? recText(x.allPlay) : "-"}</td>
      <td class="hide-sm">${esc(x.streak || "-")}</td>
      <td class="hide-sm">${isFaab() ? `$${x.faabLeft}` : x.waiver ?? "-"}</td>
      <td class="hide-sm">#${rosRank.get(x.id)}</td>
    </tr>`).join("")}</tbody>
  </table></div>
  <p class="note">From ${S.sync.source === "espn" ? "ESPN" : "Sleeper"}.${cut ? ` The top ${cut} make the playoffs${ld.league.settings?.playoff_week_start ? ` (starting week ${ld.league.settings.playoff_week_start})` : ""}: the line is under ${ordinal(cut)} place.` : ""} All-play is your record if you'd played every team every week, which takes schedule luck out. Rest of season ranks each team's best lineup by projected points the rest of the way. On a phone, turn sideways for every column.</p>`;
}

function managerName(rosterId) {
  const ld = S.leagueData;
  const r = ld.rosters.find((x) => x.roster_id === rosterId);
  return ld.users.find((x) => x.user_id === r?.owner_id)?.display_name || "";
}

// Past weeks' results (Sleeper's final scores) or this week's live matchups
function leagueMatchups() {
  const ld = S.leagueData;
  if (S.sync.source === "espn" || S.sync.source === "yahoo") return `<p class="note">Weekly matchups are available for Sleeper leagues for now.</p>`;
  const wk = S.muWeek || S.data.week;
  if (!S.teamsData) loadTeams().then(() => S.tab === "league" && renderLeagueTab());
  const pick = `<div class="gtool"><label class="wk-l">Week <select data-mu-week>${Array.from({ length: Math.min(lastWeek(), 17) }, (_, i) => i + 1).map((w) => `<option value="${w}" ${w === wk ? "selected" : ""}>${w}${w === S.data.week ? " (now)" : ""}</option>`).join("")}</select></label></div>`;
  if (wk > S.data.week) return futureMatchups(wk, pick);
  if (wk !== S.data.week) {
    if (!ld.extras) { loadLeagueExtras().then(() => S.tab === "league" && renderLeagueTab()); return pick + `<div class="empty">Loading week ${wk}...</div>`; }
    const groups = {};
    for (const m of ld.weekly[wk] || []) if (m.matchup_id != null) (groups[m.matchup_id] ??= []).push(m);
    const cards = Object.values(groups).filter((g) => g.length === 2).sort((a, b) => (b.some((x) => x.roster_id === S.sync.roster_id)) - (a.some((x) => x.roster_id === S.sync.roster_id)));
    if (!cards.length) return pick + `<p class="note">No matchups in week ${wk}.</p>`;
    return pick + cards.map(([a, b]) => {
      const col = (x, o) => {
        const pts = x.starters_points || [];
        return `<div class="mu-side ${x.roster_id === S.sync.roster_id ? "me" : ""}">
          <div class="mu-name">${esc(teamName(x.roster_id))}</div>
          <div class="mu-pts num ${(x.points || 0) > (o.points || 0) ? "lead" : ""}">${fmtPts(x.points || 0)}</div>
          <div class="muted small">${(x.points || 0) > (o.points || 0) ? "Won" : (x.points || 0) < (o.points || 0) ? "Lost" : "Tied"}</div>
          ${(x.starters || []).map((id, i) => id && id !== "0" ? `<div class="mu-row" ${S.byId[id] ? `data-open="${id}"` : ""}><span>${ppos(id) ? `<span class="pos ${ppos(id)}">${ppos(id)}</span> ` : ""}${esc(pname(id))}</span><span class="num">${fmtPts(pts[i] || 0)}</span></div>` : "").join("")}
        </div>`;
      };
      return `<div class="mu-card">${col(a, b)}${col(b, a)}</div>`;
    }).join("") + `<p class="note">Week ${wk} final scores from Sleeper.</p>`;
  }
  if (!ld.matchups) {
    getJSON(`${SLEEPER}/league/${ld.league.league_id}/matchups/${S.data.week}`)
      .then((m) => { ld.matchups = m || []; if (S.tab === "league") renderLeagueTab(); })
      .catch(() => { ld.matchups = []; if (S.tab === "league") renderLeagueTab(); });
    return pick + `<div class="empty">Loading this week's matchups...</div>`;
  }
  return pick + liveMatchups();
}

// Free agents: who on waivers beats the players you have, by projected points per game for the rest of the
// season, and how many Sleeper users added each one in the last day
function leagueFreeAgents() {
  const ld = S.leagueData;
  if (!S.trend) loadTrending().then(() => S.tab === "league" && renderLeagueTab());
  const rostered = new Set(ld.rosters.flatMap((r) => [...(r.players || []), ...(r.reserve || []), ...(r.taxi || [])]));
  const okPos = usePositions(["QB", "RB", "WR", "TE", "K", "DEF"]).filter((x) => leagueSlots().some((s2) => (SLOT_ELIG[s2] || []).includes(x)));
  const flexPos = [...new Set(leagueSlots().filter((x) => x.includes("FLEX") && x !== "SUPER_FLEX").flatMap((x) => SLOT_ELIG[x] || []))].filter((x) => okPos.includes(x));
  const pos = okPos.includes(S.faPos) || (S.faPos === "FLEX" && flexPos.length) ? S.faPos : "ALL";
  const sort = S.faSort || "fit";
  // your players expected to play (someone out for the year or without a team isn't a fair comparison)
  const mineAt = (ps) => (myRoster().players || []).map((id) => S.byId[id]).filter((q) => q && q.pos === ps && rosPerGame(q) >= 1).sort((a, b) => rosPerGame(a) - rosPerGame(b));
  const adds = (id) => S.trend?.add[id] || 0;
  const pool = rosPool().filter((p) => !rostered.has(p.id) && okPos.includes(p.pos) && (pos === "ALL" || p.pos === pos || (pos === "FLEX" && flexPos.includes(p.pos))) && (rosPts(p) >= 5 || adds(p.id) > 0));
  // the weakest player of yours he beats: at his position, or (FLEX) among all your flex players
  const mineFlex = flexPos.flatMap(mineAt).sort((a, b) => rosPerGame(a) - rosPerGame(b));
  const beats = (p) => (pos === "FLEX" ? mineFlex : mineAt(p.pos)).find((q) => rosPerGame(p) > rosPerGame(q) + 0.5) || null;
  const rows = pool.map((p) => ({ p, beat: beats(p), add: adds(p.id), pg: rosPerGame(p) }))
    .sort(sort === "adds" ? (a, b) => b.add - a.add : sort === "proj" ? (a, b) => b.pg - a.pg
      : (a, b) => (!!b.beat - !!a.beat) || (b.beat ? (b.pg - rosPerGame(b.beat)) - (a.pg - rosPerGame(a.beat)) : 0) || b.pg - a.pg)
    .slice(0, 40);
  const ups = rows.filter((x) => x.beat);
  const nextWeeks = [];
  for (let w = S.data.week + 1; w <= Math.min(18, S.data.week + 3); w++) nextWeeks.push(w);
  const addsText = (n) => (n >= 1000 ? `${fmt(n / 1000, n >= 10000 ? 0 : 1)}K` : `${n}`);
  return `${ups.length ? `<div class="fa-ups"><b>${ups.length} free agent${ups.length === 1 ? " is" : "s are"} projected to score more than someone on your team</b>
      <ul>${ups.slice(0, 5).map((x) => `<li><span data-open="${x.p.id}" class="linkish">${esc(x.p.name)}</span> (${x.p.pos}, ${fmt(x.pg, 1)} a game) over your <span data-open="${x.beat.id}" class="linkish">${esc(x.beat.name)}</span> (${fmt(rosPerGame(x.beat), 1)} a game)${x.add ? `, added by ${addsText(x.add)} Sleeper users today` : ""}</li>`).join("")}</ul></div>`
      : `<div class="fa-ups none">No free agent is projected to score more than the players you have at ${pos === "ALL" ? "any position" : `${pos}`}.</div>`}
    <div class="gtool">${seg("data-fa-pos", pos, ["ALL", ...okPos, ...(flexPos.length ? ["FLEX"] : [])].map((x) => [x, x === "ALL" ? "All" : x === "FLEX" ? `FLEX (${flexPos.join("/")})` : x]), "Position")}
      ${seg("data-fa-sort", sort, [["fit", "Best for you"], ["proj", "Projection"], ["adds", "Most added"]], "Sort")}</div>
    <div class="fa-list">${rows.map(({ p, beat, add, pg }) => {
      const fut = futureRows(p);
      const g = S.games[p.game_id];
      const week = g && g.state === "pre" ? `wk ${S.data.week} proj ${fmtPts(projPts(p))}` : g ? `wk ${S.data.week} ${current(p) && !current(p).none ? fmtPts(livePPR(p)) : g.state === "post" ? "did not play" : "0.00"}${g.state === "in" ? " so far" : ""}` : `wk ${S.data.week} bye`;
      return `<div class="fa-row ${beat ? "up" : ""}" data-open="${p.id}">
        ${avatar(p)}
        <div class="fa-main"><div><b>${esc(p.name)}</b>${injBadge(p)} <span class="muted small">${p.pos} ${p.freeAgent ? "free agent" : p.team}${byesLeft(p).length ? ` · bye ${byesLeft(p).join(", ")}` : ""}</span></div>
          <div class="small muted">${week}${nextWeeks.map((wk) => { const x = fut.find((y) => y.w === wk); return ` · wk ${wk} ${x ? fmtPts(x.pts) : byesLeft(p).includes(wk) ? "bye" : "-"}`; }).join("")}</div>
          ${beat ? `<div class="fa-beat">Better than your ${esc(beat.name)} by ${fmt(pg - rosPerGame(beat), 1)} a game</div>` : ""}</div>
        <div class="fa-side">${gradeChip(p)}<b class="num">${fmt(pg, 1)}</b><span class="small muted">a game</span>${add ? `<span class="fa-add">${addsText(add)} adds</span>` : ""}</div>
      </div>`;
    }).join("") || `<div class="empty">No free agents with real projections here.</div>`}</div>
    <p class="note">Players on no roster in your league. "Better than" is the weakest player of yours at his position he's projected to outscore (points per game for the rest of the season, so byes and injuries don't skew it). Adds today: how many Sleeper users added him in the last 24 hours, across all Sleeper leagues.</p>`;
}

// Trades, waiver claims and free agent pickups, newest first
function leagueActivity() {
  const ld = S.leagueData;
  if (S.sync.source && S.sync.source !== "sleeper") return `<p class="note">League activity is available for Sleeper leagues for now.</p>`;
  if (!ld.extras) { loadLeagueExtras().then(() => S.tab === "league" && renderLeagueTab()); return `<div class="empty">Loading league activity...</div>`; }
  const kind = S.txKind || "all";
  const list = ld.tx.filter((t) => kind === "all" || t.type === kind || (kind === "waiver" && t.type === "free_agent"));
  const who = (rid) => `<b>${esc(teamName(rid))}</b>`;
  const plist = (ids) => ids.map((id) => `<span ${S.byId[id] ? `data-open="${id}" class="linkish"` : ""}>${esc(pname(id))}</span>${ppos(id) ? ` <span class="muted">${ppos(id)}</span>` : ""}`).join(", ");
  const when = (ms) => (ms ? new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");
  const item = (t) => {
    const adds = Object.entries(t.adds || {}), drops = Object.entries(t.drops || {});
    if (t.type === "trade") {
      const sides = t.roster_ids.map((rid) => {
        const got = adds.filter(([, r]) => r === rid).map(([id]) => id);
        const picks = (t.draft_picks || []).filter((pk) => pk.owner_id === rid).map((pk) => `${pk.season} round ${pk.round} pick${pk.roster_id !== rid ? ` (${esc(teamName(pk.roster_id))}'s)` : ""}`);
        const faab = (t.waiver_budget || []).filter((x) => x.receiver === rid).map((x) => `$${x.amount} of budget`);
        return `<div>${who(rid)} gets ${[plist(got), ...picks, ...faab].filter(Boolean).join(", ") || "nothing"}</div>`;
      }).join("");
      return `<div class="tx trade"><span class="tx-k">Trade</span><div>${sides}</div><span class="muted small">Wk ${t.leg} · ${when(t.created)}</span></div>`;
    }
    const rid = t.roster_ids?.[0];
    const bid = t.settings?.waiver_bid;
    return `<div class="tx"><span class="tx-k ${t.type}">${t.type === "waiver" ? "Waiver" : "Free agent"}</span>
      <div>${who(rid)} ${adds.length ? `added ${plist(adds.map(([id]) => id))}${bid != null && isFaab() ? ` for $${bid}` : ""}` : ""}${adds.length && drops.length ? " and " : ""}${drops.length ? `dropped ${plist(drops.map(([id]) => id))}` : ""}</div>
      <span class="muted small">Wk ${t.leg} · ${when(t.created)}</span></div>`;
  };
  return `<div class="gtool">${seg("data-tx-kind", kind, [["all", "All"], ["trade", "Trades"], ["waiver", "Pickups"]], "Type")}</div>
    <div class="tx-list">${list.slice(0, 80).map(item).join("") || `<div class="empty">No ${kind === "trade" ? "trades" : kind === "waiver" ? "pickups" : "moves"} yet this season.</div>`}</div>`;
}

// The draft board, with how each pick is projected now
function leagueDraft() {
  const ld = S.leagueData;
  if (S.sync.source && S.sync.source !== "sleeper") return `<p class="note">The draft board is available for Sleeper leagues for now.</p>`;
  if (!ld.extras) { loadLeagueExtras().then(() => S.tab === "league" && renderLeagueTab()); return `<div class="empty">Loading the draft...</div>`; }
  const d = ld.draft;
  if (!d || !(d.picks || []).length) return `<p class="note">No draft results found for this league.</p>`;
  const teams = d.settings?.teams || ld.rosters.length;
  const mineOnly = !!S.draftMine;
  const picks = d.picks.filter((pk) => !mineOnly || pk.roster_id === S.sync.roster_id);
  const rounds = {};
  for (const pk of picks) (rounds[pk.round] ??= []).push(pk);
  return `<div class="gtool"><button class="tbtn ${mineOnly ? "on" : ""}" data-draft-mine aria-pressed="${mineOnly}">My picks</button>
      <span class="note">${esc({ snake: "Snake", linear: "Linear", auction: "Auction" }[d.type] || d.type || "")} draft · ${d.settings?.rounds || Object.keys(rounds).length} rounds${d.start_time ? ` · ${new Date(d.start_time).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}` : ""}</span></div>
    ${Object.entries(rounds).map(([rd, list]) => `<div class="draft-rd"><h3>Round ${rd}</h3>${list.sort((a, b) => a.pick_no - b.pick_no).map((pk) => {
      const p = S.byId[pk.player_id];
      const m = pk.metadata || {};
      const slot = ((pk.pick_no - 1) % teams) + 1;
      return `<div class="dp ${pk.roster_id === S.sync.roster_id ? "me" : ""}" ${p ? `data-open="${p.id}"` : ""}>
        <span class="num muted">${rd}.${String(slot).padStart(2, "0")}</span>
        <span><b>${esc(p?.name || `${m.first_name || ""} ${m.last_name || ""}`.trim())}</b> <span class="muted">${esc(m.position || p?.pos || "")} ${esc(m.team || p?.team || "")}</span>${m.amount ? ` <span class="muted">$${esc(m.amount)}</span>` : ""}${pk.is_keeper ? ` <span class="muted">keeper</span>` : ""}</span>
        <span class="small muted">${esc(teamName(pk.roster_id))}</span>
        <span>${p ? gradeChip(p) : ""}</span></div>`;
    }).join("")}</div>`).join("")}
    <p class="note">The colored rank is where each player is projected now (points per game for the rest of the season at his position), so you can see which picks are paying off.</p>`;
}

// Every setting worth knowing
const SCORE_NAMES = {
  pass_yd: "Passing yard", pass_td: "Passing TD", pass_int: "Interception thrown", pass_2pt: "2-pt pass", pass_cmp: "Completion", pass_inc: "Incompletion", pass_sack: "Sacked", pass_fd: "Passing first down",
  rush_yd: "Rushing yard", rush_td: "Rushing TD", rush_2pt: "2-pt run", rush_att: "Carry", rush_fd: "Rushing first down",
  rec: "Reception", rec_yd: "Receiving yard", rec_td: "Receiving TD", rec_2pt: "2-pt catch", rec_fd: "Receiving first down",
  bonus_rec_te: "Bonus per TE catch", bonus_rec_rb: "Bonus per RB catch", bonus_rec_wr: "Bonus per WR catch",
  fum_lost: "Fumble lost", fum: "Fumble", fum_rec_td: "Fumble recovery TD", st_td: "Special teams TD",
  bonus_pass_yd_300: "300+ passing yards", bonus_pass_yd_400: "400+ passing yards", bonus_rush_yd_100: "100+ rushing yards", bonus_rush_yd_200: "200+ rushing yards",
  bonus_rec_yd_100: "100+ receiving yards", bonus_rec_yd_200: "200+ receiving yards", bonus_pass_td_50p: "50+ yard TD pass", bonus_rush_td_40p: "40+ yard TD run", bonus_rec_td_40p: "40+ yard TD catch",
};
function leagueSettings() {
  const ld = S.leagueData, L = ld.league, st = L.settings || {};
  const wt = { 0: "Rolling waivers", 1: "Reverse standings waivers", 2: "FAAB (blind bidding)" }[st.waiver_type];
  const type = { 0: "Redraft", 1: "Keeper", 2: "Dynasty" }[st.type];
  const slots = (L.roster_positions || []);
  const count = (x) => slots.filter((y) => y === x).length;
  const facts = [
    ["Format", [type, `${L.total_rosters || ld.rosters.length} teams`, L.season ? `${L.season} season` : ""].filter(Boolean).join(" · ")],
    ["Lineup", lineupSummary()],
    count("IR") || st.reserve_slots ? ["IR spots", String(st.reserve_slots ?? count("IR"))] : null,
    st.taxi_slots ? ["Taxi squad", String(st.taxi_slots)] : null,
    ["Scoring", leagueSummary(L.scoring_settings)],
    wt ? ["Waivers", `${wt}${st.waiver_type === 2 ? `, $${st.waiver_budget} budget` : ""}${st.waiver_clear_days != null ? `, players clear after ${st.waiver_clear_days} day${st.waiver_clear_days === 1 ? "" : "s"}` : ""}${st.daily_waivers ? ", processed daily" : ""}`] : null,
    st.trade_deadline ? ["Trade deadline", st.trade_deadline >= 99 ? "None" : `Week ${st.trade_deadline}`] : null,
    st.playoff_teams ? ["Playoffs", `${st.playoff_teams} teams, starting week ${st.playoff_week_start || "?"}${st.playoff_round_type === 1 ? ", two-week championship" : ""}`] : null,
    ld.draft ? ["Draft", `${{ snake: "Snake", linear: "Linear", auction: "Auction" }[ld.draft.type] || ld.draft.type}, ${ld.draft.settings?.rounds || "?"} rounds`] : null,
    st.max_keepers ? ["Keepers", `Up to ${st.max_keepers}`] : null,
    st.disable_trades ? ["Trades", "Turned off"] : null,
  ].filter(Boolean);
  const scoring = Object.entries(L.scoring_settings || {}).filter(([, v]) => v);
  const named = scoring.filter(([k]) => SCORE_NAMES[k]), rest = scoring.filter(([k]) => !SCORE_NAMES[k]);
  const num = (v) => String(+(+v).toFixed(2));
  const val = (k, v) => (k.endsWith("_yd") ? `1 point per ${num(1 / v)} yards` : `${v > 0 ? "+" : ""}${num(v)}`);
  return `<div class="set-grid">${facts.map(([k, v]) => `<div class="set-f"><span class="muted">${k}</span><b>${esc(v)}</b></div>`).join("")}</div>
    <h3>Scoring</h3>
    <div class="set-sc">${named.map(([k, v]) => `<div><span>${SCORE_NAMES[k]}</span><b class="num">${esc(val(k, v))}</b></div>`).join("")}</div>
    ${rest.length ? `<details class="set-more"><summary>All ${rest.length} other scoring settings</summary><div class="set-sc">${rest.map(([k, v]) => `<div><span>${esc(k.replace(/_/g, " "))}</span><b class="num">${esc(String(v))}</b></div>`).join("")}</div></details>` : ""}`;
}

// The top of My team: your record, place, scoring rank and this week's opponent
function myTeamSummary() {
  const ld = S.leagueData;
  const rows = standingsRows();
  const me = rows.find((x) => x.id === S.sync.roster_id);
  if (!me) return "";
  const cur = (ld.matchups || ld.weekly?.[S.data.week] || []);
  const mine = cur.find((m) => m.roster_id === S.sync.roster_id);
  const opp = mine && cur.find((m) => m.matchup_id === mine.matchup_id && m.roster_id !== mine.roster_id);
  const cut = ld.league.settings?.playoff_teams;
  return `<div class="my-sum">
    <div><span class="muted">Record</span><b>${recText(me)}</b><span class="small muted">${ordinal(me.place)} of ${rows.length}${cut ? me.place <= cut ? ", in a playoff spot" : `, ${ordinal(cut)} makes the playoffs` : ""}</span></div>
    <div><span class="muted">Points for</span><b>${fmtPts(me.pf)}</b><span class="small muted">${ordinal(me.pfRank)} in the league${me.games ? ` · ${fmt(me.pf / me.games, 1)} a week` : ""}</span></div>
    <div><span class="muted">Points against</span><b>${fmtPts(me.pa)}</b>${me.allPlay ? `<span class="small muted">All-play ${recText(me.allPlay)}</span>` : ""}</div>
    ${me.streak ? `<div><span class="muted">Streak</span><b>${esc(me.streak)}</b><span class="small muted">${esc(streakText(me.streak))}</span></div>` : ""}
    ${opp ? `<div><span class="muted">This week</span><b>vs ${esc(teamName(opp.roster_id))}</b><span class="small muted">${esc(recText(rows.find((x) => x.id === opp.roster_id) || { w: 0, l: 0, t: 0 }))}</span></div>` : ""}
    ${isFaab() ? `<div><span class="muted">Budget left</span><b>$${me.faabLeft}</b><span class="small muted">of $${ld.league.settings.waiver_budget}</span></div>` : me.waiver != null ? `<div><span class="muted">Waiver order</span><b>${ordinal(me.waiver)}</b></div>` : ""}
  </div>`;
}

function renderLeagueTab() {
  const gate = leagueGate("Sync your Sleeper league with just your username, or an ESPN league by its ID, to see your team, this week's matchups, standings, every roster, the best free agents and trade ideas.");
  if (gate) { $("#main").innerHTML = `<h2>League</h2>${gate}`; return; }
  if (!S.future) { $("#main").innerHTML = `<h2>League</h2><div class="empty">Loading projections...</div>`; loadFuture().then(() => { if (S.tab === "league") renderLeagueTab(); }); return; }
  const view = S.leagueView || "team";
  const body = { team: leagueMyTeam, matchups: leagueMatchups, standings: leagueStandings, teams: leagueTeams, fa: leagueFreeAgents, activity: leagueActivity, draft: leagueDraft, settings: leagueSettings }[view]();
  $("#main").innerHTML = `<h2>League <small>${esc(scoringName())}</small></h2><div class="card league">${leagueHead()}
    <div class="lv-scroll">${seg("data-league-view", view, [["team", "My team"], ["matchups", "Matchups"], ["standings", "Standings"], ["teams", "Teams"], ["fa", "Free agents"], ["activity", "Activity"], ["draft", "Draft"], ["settings", "Settings"]], "View")}</div>
    <div class="league-body">${body}</div></div>`;
}

// This week's points for start/sit: our pregame projection (Sleeper's, adjusted for the matchup) for games not
// started, live points plus what's left for games in progress, final points after; 0 on a bye
function weekPts(p) {
  const g = S.games[p.game_id];
  if (!g) return 0;
  if (g.state === "pre") return ourProj(p) || 0;
  const live = current(p) && !current(p).none ? livePPR(p) || 0 : 0;
  return g.state === "in" ? live + (ourProj(p) || 0) * remaining(g) : live;
}

// This week's best lineup, respecting locks: a player whose game has started stays where your league has him
// (Sleeper lists starters in slot order). Only players who haven't played yet can move.
function weekLineup(r) {
  const slots = leagueSlots();
  const set = r.starters || [];
  const started = (id) => { const p = S.byId[id]; const g = p && S.games[p.game_id]; return !!g && g.state !== "pre"; };
  const fixed = new Array(slots.length).fill(null);
  const knowsSlots = set.length === slots.length;
  if (knowsSlots) set.forEach((id, i) => { if (id && id !== "0" && S.byId[id] && started(id)) fixed[i] = id; });
  const lockedBench = knowsSlots ? (r.players || []).filter((id) => started(id) && !set.includes(id)) : [];
  const taken = new Set([...fixed.filter(Boolean), ...lockedBench]);
  const pool = (r.players || []).filter((id) => !taken.has(id) && S.byId[id]).map((id) => ({ p: S.byId[id], v: weekPts(S.byId[id]) })).sort((a, b) => b.v - a.v);
  const used = new Set();
  const starters = slots.map((slot, i) => (fixed[i] ? { slot, pick: { p: S.byId[fixed[i]], v: weekPts(S.byId[fixed[i]]), locked: true } } : { slot, pick: null }));
  const order = starters.map((x, i) => ({ x, i })).filter(({ x }) => !x.pick).sort((a, b) => (SLOT_ELIG[a.x.slot]?.length ?? 9) - (SLOT_ELIG[b.x.slot]?.length ?? 9));
  for (const { x } of order) {
    const pick = pool.find((c) => !used.has(c.p.id) && (SLOT_ELIG[x.slot] || []).includes(c.p.pos));
    if (pick) { used.add(pick.p.id); x.pick = pick; }
  }
  const bench = [...pool.filter((c) => !used.has(c.p.id)), ...lockedBench.map((id) => ({ p: S.byId[id], v: weekPts(S.byId[id]), locked: true }))].sort((a, b) => b.v - a.v);
  return { starters, bench, total: starters.reduce((a, x) => a + (x.pick?.v || 0), 0), knowsSlots };
}

function startSit() {
  const r = myRoster(), slots = leagueSlots();
  const lu = weekLineup(r);
  const row = (x, slot) => {
    const p = x.p, g = S.games[p.game_id];
    return `<div class="lu"><span class="slot">${slot ? slotLabel(slot) : "BN"}</span>
      <span data-open="${p.id}" class="lu-p">${esc(p.name)} <span class="muted">${p.pos} ${p.team}</span>${injBadge(p)}
        <span class="lu-sub">${g ? `${p.home ? "vs" : "@"} ${p.opp} ${rankChip(p.opp, p.pos)} · ${esc(gameStatus(g))}` : `<span class="muted">bye or not playing</span>`}</span></span>
      <span class="num">${x.locked ? `<span class="lock" title="His game has started: locked">\u{1F512}\uFE0E</span> ` : ""}${fmtPts(x.v)}</span></div>`;
  };
  // close calls: the weakest starter each bench player could replace
  const calls = [];
  for (const b of lu.bench.filter((x) => !x.locked).slice(0, 6)) {
    const swaps = lu.starters.filter((s2) => s2.pick && !s2.pick.locked && (SLOT_ELIG[s2.slot] || []).includes(b.p.pos));
    if (!swaps.length) continue;
    const weakest = swaps.reduce((a, c) => (c.pick.v < a.pick.v ? c : a));
    const gap = weakest.pick.v - b.v;
    if (gap < 2.5) calls.push(`<li><b>${esc(weakest.pick.p.name)}</b> over <b>${esc(b.p.name)}</b> is close: ${fmtPts(weakest.pick.v)} vs ${fmtPts(b.v)} projected.</li>`);
  }
  // compare with the lineup set in Sleeper
  let diff = "";
  if (r.starters?.length) {
    const set = new Set(r.starters.filter((id) => id && id !== "0"));
    const ours = new Set(lu.starters.filter((s2) => s2.pick).map((s2) => s2.pick.p.id));
    const out = [...set].filter((id) => !ours.has(id) && S.byId[id]), inn = [...ours].filter((id) => !set.has(id));
    const setTotal = [...set].reduce((a, id) => a + (S.byId[id] ? weekPts(S.byId[id]) : 0), 0);
    diff = out.length || inn.length
      ? `<div class="verdict">Your Sleeper lineup differs: start ${inn.map((id) => `<b>${esc(S.byId[id].name)}</b>`).join(", ")} instead of ${out.map((id) => `<b>${esc(S.byId[id].name)}</b>`).join(", ")} for about <b>+${fmtPts(lu.total - setTotal)}</b> projected points.</div>`
      : `<div class="verdict even">Your Sleeper lineup matches ours.</div>`;
  }
  return `<h3>Start / sit, week ${S.data.week}</h3>${diff}
    ${lu.starters.map((s2) => (s2.pick ? row(s2.pick, s2.slot) : `<div class="lu"><span class="slot">${slotLabel(s2.slot)}</span><span class="muted">empty</span><span></span></div>`)).join("")}
    <div class="lu tot"><span></span><span>Projected this week</span><span class="num">${fmtPts(lu.total)}</span></div>
    ${lu.bench.length ? `<div class="bench-h">Bench</div>${lu.bench.map((x) => row(x, null)).join("")}` : ""}
    ${calls.length ? `<h3>Close calls</h3><ul class="calls">${calls.join("")}</ul>` : ""}
    <p class="note">${lu.knowsSlots ? "Players whose games have started are locked where your league has them; only the rest can move. " : ""}This week's numbers are our pregame projections (Sleeper's, adjusted for the matchup), live points plus what's left once a game starts, and final points after. Matchup ranks: #1 is the defense that allows the fewest fantasy points to that position this season.</p>`;
}

function leagueMyTeam() {
  if (!S.leagueData.extras) loadLeagueExtras().then(() => S.tab === "league" && (S.leagueView || "team") === "team" && renderLeagueTab());
  return myTeamSummary() + needsBar() + `<div class="league-grid"><div>${startSit()}</div>
    <div>${lineupHtml(myRoster().players, "Best lineup, rest of season")}
      <p class="note">See <a href="#" data-go-trade>trade ideas and top targets</a> for your weak spots, or the <a href="#" data-league-view="fa">best free agents</a>.</p>
      ${myScheduleHtml()}</div></div>`;
}


function leagueTeams() {
  const ld = S.leagueData;
  return ld.rosters.map((r) => `<details class="team-d" ${r.roster_id === S.sync.roster_id ? "open" : ""}>
      <summary><b>${esc(teamName(r.roster_id))}</b> <span class="muted">${esc(managerName(r.roster_id))} · ${(r.settings?.wins ?? 0)}-${(r.settings?.losses ?? 0)}${r.settings?.ties ? `-${r.settings.ties}` : ""} · ${fmtPts(rosterPts(r.settings, "fpts"))} points for</span></summary>
      ${lineupHtml(r.players, "Best lineup")}
    </details>`).join("");
}


// This week's matchups (Sleeper leagues): each side's starters scored live in the league's scoring, plus what's
// left of their projections for the rest of their games
function liveMatchups() {
  const ld = S.leagueData;
  const side = (m) => {
    let live = 0, proj = 0;
    const rows = (m.starters || []).filter((id) => id && id !== "0").map((id) => {
      const p = S.byId[id];
      if (!p) return { id, name: id, live: 0, left: 0 };
      const g = S.games[p.game_id];
      const pts = current(p) ? livePPR(p) || 0 : 0;
      const left = !g ? 0 : g.state === "pre" ? projPts(p) || 0 : g.state === "in" ? (projPts(p) || 0) * remaining(g) : 0;
      live += pts; proj += pts + left;
      return { p, pts, left, g };
    });
    return { m, rows, live, proj };
  };
  const groups = {};
  for (const m of ld.matchups) if (m.matchup_id != null) (groups[m.matchup_id] ??= []).push(side(m));
  const cards = Object.values(groups).filter((g) => g.length === 2).sort((a, b) => (b.some((x) => x.m.roster_id === S.sync.roster_id)) - (a.some((x) => x.m.roster_id === S.sync.roster_id)));
  if (!cards.length) return `<p class="note">No matchups this week (bye week, playoffs or a league without head-to-head games).</p>`;
  return cards.map(([a, b]) => {
    const col = (x, other) => `<div class="mu-side ${x.m.roster_id === S.sync.roster_id ? "me" : ""}">
      <div class="mu-name">${esc(teamName(x.m.roster_id))}</div>
      <div class="mu-pts num ${x.live > other.live ? "lead" : ""}">${fmtPts(x.live)}</div>
      <div class="muted small">projected ${fmtPts(x.proj)}</div>
      ${x.rows.map((r) => r.p ? `<div class="mu-row" data-open="${r.p.id}"><span><span class="pos ${r.p.pos}">${r.p.pos}</span> ${esc(r.p.name)}</span><span class="num">${r.g && r.g.state !== "pre" ? fmtPts(r.pts) : `<span class="muted">${fmtPts(r.left)}</span>`}</span></div>` : "").join("")}
    </div>`;
    return `<div class="mu-card">${col(a, b)}${col(b, a)}</div>`;
  }).join("") + `<p class="note">Live points use this site's live stats in your league's scoring. Projected adds each starter's projection for the time left in his game (all of it if he hasn't played yet). Sleeper's own numbers can differ slightly until stats are final.</p>`;
}

// Players on other teams who'd add the most to your best lineup for the rest of the season, at the positions you
// need. "Fair price" is his trade value (rest-of-season points over a waiver player).
function topTargets() {
  const ld = S.leagueData, slots = leagueSlots(), me = myRoster();
  const base = bestLineup(me.players || [], slots).total;
  const repl = replacementLevels();
  const want = S.ideaGet && S.ideaGet !== "ANY" ? S.ideaGet : null;
  const out = [];
  for (const r of ld.rosters) {
    if (r.roster_id === me.roster_id) continue;
    for (const id of r.players || []) {
      const p = S.byId[id];
      if (!p || !["QB", "RB", "WR", "TE"].includes(p.pos) || (want && !posMatch(p.pos, want))) continue;
      const gain = bestLineup([...(me.players || []), id], slots).total - base;
      if (gain >= 10) out.push({ p, r, gain, week: weeklyPts(bestLineup([...(me.players || []), id], slots)) - weeklyPts(bestLineup(me.players || [], slots)), price: Math.max(0, rosPts(p) - (repl[p.pos] ?? 0)) });
    }
  }
  return out.sort((a, b) => b.gain - a.gain).slice(0, 8);
}

// Your team (and theirs, when the players come from one roster) before and after the trade on the calculator
function afterTradeHtml() {
  const ld = S.leagueData;
  if (!ld || S.sync?.roster_id == null || !S.trade.give.length || !S.trade.get.length) return "";
  const slots = leagueSlots();
  const me = myRoster();
  const myAfter = (me.players || []).filter((id) => !S.trade.give.includes(id)).concat(S.trade.get);
  const other = ld.rosters.find((r) => r.roster_id !== me.roster_id && S.trade.get.every((id) => (r.players || []).includes(id)));
  const ranksWith = (rid, ids) => {
    const saved = ld.rosters.find((r) => r.roster_id === rid).players;
    ld.rosters.find((r) => r.roster_id === rid).players = ids;
    const r = positionRanks()[rid];
    ld.rosters.find((x) => x.roster_id === rid).players = saved;
    return r;
  };
  const side = (rid, beforeIds, afterIds, label) => {
    const b = bestLineup(beforeIds, slots), a = bestLineup(afterIds, slots);
    const wb = weeklyPts(b), wa = weeklyPts(a);
    const rb = positionRanks()[rid] || {}, ra = ranksWith(rid, afterIds) || {};
    const incoming = new Set(afterIds.filter((id) => !beforeIds.includes(id)));
    const n = ld.rosters.length;
    return `<div class="card after">
      <h3>${label}</h3>
      <div class="after-sum"><span>About <b class="num">${fmtPts(wb)}</b> a week now</span><span class="${wa >= wb ? "up" : "down"}">→ <b class="num">${fmtPts(wa)}</b> after (${wa >= wb ? "+" : ""}${fmtPts(wa - wb)})</span></div>
      <div class="needs">${["QB", "RB", "WR", "TE"].filter((x) => rb[x]).map((pos) => `<span class="need ${ra[pos] < rb[pos] ? "strong" : ra[pos] > rb[pos] ? "weak" : ""}">${pos} ${rb[pos]}→<b>${ra[pos]}</b>/${n}</span>`).join("")}</div>
      ${lineupHtml(afterIds, "Lineup after the trade", incoming)}
    </div>`;
  };
  // a trade that empties one of your starting spots (your only QB, say) gets a plain warning first
  const holes = lineupHoles(myAfter).filter((x, k, a) => a.indexOf(x) === k && !lineupHoles(me.players).includes(x));
  const warn = holes.length ? `<div class="verdict bad">This trade leaves you without a starting ${holes.map(slotLabel).join(" or ")}. You'd need to pick one up or get one back in the deal.</div>` : "";
  return warn + `<h2>After the trade</h2><div class="after-grid">
    ${side(me.roster_id, me.players || [], myAfter, `Your team (${esc(teamName(me.roster_id))})`)}
    ${other ? side(other.roster_id, other.players || [], (other.players || []).filter((id) => !S.trade.get.includes(id)).concat(S.trade.give), esc(teamName(other.roster_id))) : ""}
  </div><p class="note">New starters are highlighted. Position ranks show where each team would stand in your league (1 = best). Weekly points are each starter's projected points per game when he plays.</p>`;
}

// ---- AI trade builder: Gemini proposes, the site's own numbers check every proposal

async function buildAiTrades() {
  const ld = S.leagueData;
  const slots = leagueSlots(), me = myRoster(), n = ld.rosters.length;
  const ranks = positionRanks();
  const repl = replacementLevels();
  const tv = (p) => Math.max(0, rosPts(p) - (repl[p.pos] ?? 0));
  const line = (id) => { const p = S.byId[id]; return p && ["QB", "RB", "WR", "TE"].includes(p.pos) ? `${p.name} (${p.pos} ${p.team}, ${gradeOf(p)?.label || "unranked"}, ${fmtPts(rosPerGame(p))}/g, value ${fmtPts(tv(p))}${injOf(p).status ? `, ${injOf(p).status}` : ""})` : null; };
  const want = $("#ai-want")?.value?.trim() || "";
  const pos = S.ideaGet && S.ideaGet !== "ANY" ? S.ideaGet : "";
  const context = [
    `Fantasy league: ${n} teams, lineup ${lineupSummary()}, scoring ${scoringName()}. Week ${S.data.week} of ${S.data.season}.`,
    `Trade value = rest-of-season points over a waiver player (the higher, the more valuable). A rank like WR14 means the 14th-best receiver by projected points per game.`,
    `MY TEAM (${teamName(me.roster_id)}), my position ranks (1 = best of ${n}): ${Object.entries(ranks[me.roster_id] || {}).map(([k, v]) => `${k} ${v}`).join(", ")}.`,
    `My players: ${(me.players || []).map(line).filter(Boolean).join("; ")}`,
    `My roster counts: ${Object.entries(posCounts(me.players)).map(([k, v]) => `${v} ${k}`).join(", ")}. Starting spots: ${lineupSummary()}.`,
    ...ld.rosters.filter((r) => r.roster_id !== me.roster_id).map((r) => `TEAM "${teamName(r.roster_id)}" ranks: ${Object.entries(ranks[r.roster_id] || {}).map(([k, v]) => `${k} ${v}`).join(", ")}. Players: ${(r.players || []).map(line).filter(Boolean).join("; ")}`),
  ].join("\n");
  const ask = `Propose 4 realistic trades for MY TEAM${pos ? ` that bring back ${pos === "FLEX" ? `a flex player (${flexPositions().join(", ")})` : `a ${pos}`}` : ""}${want ? `. What I want: ${want}` : ""}.
Rules: each trade is with one other team; 1-for-1 or 2-for-1 (either way); the trade values on both sides should be within about 15% (a bit more is fine if it fills a position where the other team ranks poorly); help my weakest positions without creating a new hole; never leave either team without enough players to fill its starting lineup (for example, don't trade away my only QB or TE unless one comes back); my starting lineup must get better; only use players listed for those teams, spelled exactly.
Reply with JSON only: {"trades":[{"team":"<team name exactly>","give":["<my player>"],"get":["<their player>"],"why":"<one or two sentences>"}]}`;
  S.aiBusy = true; S.aiTrades = null; S.aiMsg = "";
  renderTrade();
  try {
    const r = await fetch(`${WORKER_URL}/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ json: true, messages: [{ role: "user", text: ask }], context }) });
    const d = await r.json();
    if (!d.text) throw new Error(d.error || "no answer");
    const raw = d.text.slice(d.text.indexOf("{"), d.text.lastIndexOf("}") + 1);
    const proposals = JSON.parse(raw).trades || [];
    // match names to players on the right rosters, then grade each deal with the site's own numbers
    const findOn = (ids, name) => ids.find((id) => S.byId[id] && normName(S.byId[id].name) === normName(name));
    const baseMe = bestLineup(me.players || [], slots).total;
    S.aiTrades = proposals.map((t) => {
      const r = ld.rosters.find((x) => normName(teamName(x.roster_id)) === normName(t.team || ""));
      if (!r) return null;
      const give = (t.give || []).map((nm) => findOn(me.players || [], nm)), get = (t.get || []).map((nm) => findOn(r.players || [], nm));
      if (!give.length || !get.length || give.includes(undefined) || get.includes(undefined)) return null;
      const vGive = give.reduce((a, id) => a + tv(S.byId[id]), 0), vGet = get.reduce((a, id) => a + tv(S.byId[id]), 0);
      const sGive = give.reduce((a, id) => a + Math.pow(tv(S.byId[id]), STAR_POWER), 0), sGet = get.reduce((a, id) => a + Math.pow(tv(S.byId[id]), STAR_POWER), 0);
      const edge = (sGet - sGive) / Math.max(sGive, sGet, Math.pow(25, STAR_POWER));
      const dMe = bestLineup((me.players || []).filter((id) => !give.includes(id)).concat(get), slots).total - baseMe;
      const dThem = bestLineup((r.players || []).filter((id) => !get.includes(id)).concat(give), slots).total - bestLineup(r.players || [], slots).total;
      const fair = edge <= 0.25 && edge >= -0.3 && dThem >= -2 && (dThem >= 0 || edge < -0.1);
      const myAfter = (me.players || []).filter((id) => !give.includes(id)).concat(get);
      const theirAfter = (r.players || []).filter((id) => !get.includes(id)).concat(give);
      const holes = lineupHoles(myAfter).length > lineupHoles(me.players).length || lineupHoles(theirAfter).length > lineupHoles(r.players).length;
      return { roster: r.roster_id, give, get, why: t.why, vGive, vGet, edge, dMe, dThem, fair, holes, theirFit: 0 };
    }).filter(Boolean);
    // the site has the last word: no deal that leaves a starting spot empty or makes your lineup worse
    const kept = S.aiTrades.filter((x) => !x.holes && x.dMe > 0).sort((a, b) => b.fair - a.fair || b.dMe - a.dMe);
    const dropped = S.aiTrades.length - kept.length;
    S.aiTrades = kept;
    if (!kept.length) S.aiMsg = dropped ? `The AI's ${dropped} idea${dropped === 1 ? "" : "s"} would have left a starting spot empty or made your lineup worse, so they're hidden. Try again.` : "The AI's suggestions didn't match players in your league. Try again.";
    else if (dropped) S.aiMsg = `${dropped} more idea${dropped === 1 ? " was" : "s were"} hidden: ${dropped === 1 ? "it" : "they"} would have left a starting spot empty or made your lineup worse.`;
  } catch (err) {
    S.aiMsg = `Couldn't build trades right now (${err.message}).`;
  }
  S.aiBusy = false;
  renderTrade();
}

function aiTradesHtml() {
  if (!WORKER_URL) return "";
  const nameList = (ids) => ids.map((id) => `<b>${esc(S.byId[id]?.name || id)}</b> <span class="pos ${S.byId[id]?.pos}">${S.byId[id]?.pos}</span>`).join(" + ");
  return `<h3>AI trade builder</h3>
    <div class="ai-build"><input id="ai-want" placeholder="Optional: what you want (e.g. upgrade my RB2 without giving up Puka Nacua)" autocomplete="off">
      <button class="tbtn on" data-ai-build ${S.aiBusy ? "disabled" : ""}>${S.aiBusy ? "Thinking..." : "Build trades with AI"}</button></div>
    ${S.aiMsg ? `<p class="note">${esc(S.aiMsg)}</p>` : ""}
    ${(S.aiTrades || []).map((x, i) => `<div class="idea">
      <div class="idea-team">${esc(teamName(x.roster))} ${x.fair ? `<span class="glean">checks out</span>` : `<span class="res miss">lopsided</span>`}</div>
      <div>You give ${nameList(x.give)}</div><div>You get ${nameList(x.get)}</div>
      ${tradeSummary(x)}
      ${x.why ? `<div class="idea-why"><b>AI:</b> ${esc(x.why)}</div>` : ""}
      <div class="idea-why">${fairText(x)}</div>
      <div class="idea-btns"><button class="tbtn" data-ai-idea="${i}">Open in calculator</button></div>
    </div>`).join("")}
    <p class="note">Gemini suggests trades from every roster and need in your league; the site then checks each one with its own numbers (both lineups and trade value) and flags any that are lopsided.</p>`;
}

// ---- trade ideas (Trade tab)

function tradeIdeasSection() {
  const gate = leagueGate("Sync your league to get trade ideas built for your roster: fair deals with every team that improve your starting lineup.");
  if (gate) return gate;
  if (!S.ideas) S.ideas = findTradeIdeas();
  setTimeout(() => { const w = $("#ai-want"); if (w && S.aiWant != null) w.value = S.aiWant; }, 0);
  const nameList = (ids) => ids.map((id) => `<b>${esc(S.byId[id]?.name || id)}</b> <span class="pos ${S.byId[id]?.pos}">${S.byId[id]?.pos}</span>`).join(" + ");
  return `<div class="card league">${leagueHead()}${needsBar()}
    <h3>Top targets</h3>
    <div class="targets">${topTargets().map((x) => `<div class="target">
      <div class="who">${avatar(x.p)}<div><div><b>${esc(x.p.name)}</b> <span class="pos ${x.p.pos}">${x.p.pos}</span>${injBadge(x.p)}</div>
        <div class="pmeta">${x.p.team} · on ${esc(teamName(x.r.roster_id))} · ${rosText(x.p)} ${scheduleChip(x.p)}</div></div></div>
      <div class="t-num"><span class="up">+${fmt(x.week)}</span><span class="small muted">a week for you</span></div>
      <div class="t-num"><span>${Math.round(x.price)}</span><span class="small muted">trade value</span></div>
      <button class="tbtn" data-target="${x.p.id}">Build a deal</button>
    </div>`).join("") || `<p class="note">No one on other rosters would add 10+ points to your lineup${S.ideaGet && S.ideaGet !== "ANY" ? ` at ${S.ideaGet}` : ""}.</p>`}</div>
    <p class="note">How many more points a week your starting lineup would score with him. Trade value is what he's worth in a deal; send back about that much.</p>
    ${aiTradesHtml()}
    <h3>Trade ideas</h3>
    <div class="gtool idea-filters"><span class="muted">I want</span>${seg("data-idea-get", S.ideaGet || "ANY", withFlex(["ANY", "QB", "RB", "WR", "TE"]).map((x) => [x, x === "ANY" ? "Any" : x]), "Want")}
      <span class="muted">I'll give</span>${seg("data-idea-give", S.ideaGive || "ANY", withFlex(["ANY", "QB", "RB", "WR", "TE"]).map((x) => [x, x === "ANY" ? "Any" : x]), "Give")}</div>
    <div class="ideas">${S.ideas.length ? S.ideas.map((x, i) => `<div class="idea">
      <div class="idea-team">${esc(teamName(x.roster))}</div>
      <div>You give ${nameList(x.give)}</div>
      <div>You get ${nameList(x.get)}</div>
      ${tradeSummary(x)}
      <div class="idea-why">${fairText(x)} ${x.get.map((id) => whyLine(id)).join(" ")}</div>
      <div class="idea-btns"><button class="tbtn" data-idea="${i}">Open in calculator</button> <button class="tbtn" data-ask-idea="${i}">Ask AI about it</button></div>
    </div>`).join("") : `<p class="note">No fair trades found that improve your starters${S.ideaGet && S.ideaGet !== "ANY" ? ` with a ${S.ideaGet} coming back` : ""}. Try another position, or the calculator below.</p>`}</div>
    <p class="note">"Points a week" is how much each team's starting lineup would score in a normal week after the trade, compared with now. Ideas are trades the other manager could plausibly accept: the values (rest-of-season points over a waiver player) are within about 15% of each other, or up to about 30% when the deal fills a position they're weak at and comes from one where they're deep. Their best lineup can't get meaningfully worse unless they get clearly more value. "Both teams gain" means their lineup improves too. Ranked by your lineup gain, theirs, and how well it fits both teams' needs. Built for your league's lineup (${esc(lineupSummary())}). Everything comes from Sleeper's projections for the remaining weeks, not last week's box score.</p>
  </div>`;
}

// ---- asking an AI: the whole trade, rosters and projections written out, opened in Claude or ChatGPT

function aiPrompt(give, get, rosterId) {
  const ld = S.leagueData;
  // full detail for the players in the trade; a short line for everyone else, so the link stays short enough
  const brief = (id) => { const p = S.byId[id]; return `${p.name} (${p.pos}) ${fmtPts(rosPts(p))}${injOf(p).status ? `, ${injOf(p).status}` : ""}`; };
  const keep = (ids) => (ids || []).filter((id) => S.byId[id] && rosPts(S.byId[id]) >= 20).sort((a, b) => rosPts(S.byId[b]) - rosPts(S.byId[a]));
  const fmtP = (id) => {
    const p = S.byId[id];
    if (!p) return id;
    const n = rosGames(p);
    const inj = injOf(p).status;
    const note = p.inj_report?.short;
    return `${p.name} (${p.pos}, ${p.team}): ${fmtPts(rosPts(p))} projected points over ${n} games left (${fmtPts(n ? rosPts(p) / n : 0)} a game)${byesLeft(p).length ? `, bye week ${byesLeft(p).join(", ")}` : ""}${inj ? `, ${inj}` : ""}${note ? `. Latest: ${note}` : ""}`;
  };
  const lines = [`I play in a ${ld ? `${ld.rosters.length}-team ` : ""}fantasy football league (${scoringName()} scoring${ld ? `, lineup: ${leagueSlots().join(", ")}` : ""}). It's ${S.data.season} week ${S.data.week}. Should I make this trade?`, "",
    "I give:", ...give.map((id) => `- ${fmtP(id)}`), "", "I get:", ...get.map((id) => `- ${fmtP(id)}`)];
  if (ld && S.sync?.roster_id != null) {
    lines.push("", "My roster (rest-of-season points):", keep(myRoster().players).map(brief).join("; "));
    if (rosterId != null) {
      const r = ld.rosters.find((x) => x.roster_id === rosterId);
      lines.push("", `Their roster, ${teamName(rosterId)} (rest-of-season points):`, keep(r.players).map(brief).join("; "));
    }
  }
  lines.push("", "Projections are Sleeper's for each remaining week. Please weigh my positional needs, injuries, bye weeks and the fantasy playoff weeks (usually 15 to 17), say whether the other manager would likely accept, and suggest a better counteroffer if there is one.");
  return lines.join("\n");
}

// What the chat knows: the scoring, your synced league and roster, the trade on the calculator, the week
// Everything about the synced league, written out for the chat
function leagueContext() {
  const ld = S.leagueData, L = ld.league, st = L.settings || {};
  const out = [];
  const one = (p) => {
    const g = gradeOf(p), inj = injOf(p).status, gm = S.games[p.game_id];
    const wk = gm ? gm.state === "pre" ? `proj ${fmt(projPts(p) || 0, 1)} this week vs ${p.opp}` : `${fmt(livePPR(p) || 0, 1)} so far this week` : "no game this week";
    const form = recentForm(p), role = depthRole(p), d = gm && p.opp ? defRank(p.opp, p.pos) : null;
    const note = p.inj_report?.short;
    return `${p.name} ${p.pos} ${p.team}${g ? ` (${g.label})` : ""}${role ? `, ${role} on depth chart` : ""}: ${fmt(rosPerGame(p), 1)} pts a game rest of season, ${wk}`
      + `${d ? ` (opponent #${d.rank} of ${d.n} toughest vs ${p.pos})` : ""}${form?.pts != null ? `, last ${form.n} games ${fmt(form.pts, 1)} a game` : ""}${form?.snap != null ? `, ${Math.round(100 * form.snap)}% of snaps` : ""}`
      + `${byesLeft(p).length ? `, bye wk ${byesLeft(p).join("/")}` : ""}${inj ? `, ${inj}` : ""}${note ? ` (${note.slice(0, 140)})` : ""}`;
  };
  out.push(`MY LEAGUE: "${L.name}" on ${{ espn: "ESPN", yahoo: "Yahoo" }[S.sync.source] || "Sleeper"}, ${ld.rosters.length} teams, ${{ 0: "redraft", 1: "keeper", 2: "dynasty" }[st.type] || "redraft"}. Lineup: ${lineupSummary()}. Scoring: ${leagueSummary(L.scoring_settings)}.`
    + `${st.waiver_type != null ? ` Waivers: ${{ 0: "rolling", 1: "reverse standings", 2: `FAAB, $${st.waiver_budget} budget` }[st.waiver_type]}.` : ""}${st.trade_deadline && st.trade_deadline < 99 ? ` Trade deadline: week ${st.trade_deadline}.` : ""}${st.playoff_teams ? ` Playoffs: top ${st.playoff_teams}, starting week ${st.playoff_week_start}.` : ""}`);
  out.push(`I am "${teamName(S.sync.roster_id)}" (manager ${managerName(S.sync.roster_id)}).`);
  const rows = standingsRows();
  out.push("STANDINGS (place. team (manager): record, points for, points against, max points, all-play record, streak" + (isFaab() ? ", budget left" : ", waiver order") + "):");
  for (const x of rows) out.push(`${x.place}. ${teamName(x.id)} (${managerName(x.id)}): ${recText(x)}, PF ${fmt(x.pf, 1)}, PA ${fmt(x.pa, 1)}${x.max != null ? `, max ${fmt(x.max, 1)}` : ""}${x.allPlay ? `, all-play ${recText(x.allPlay)}` : ""}${x.streak ? `, streak ${x.streak}` : ""}${isFaab() ? `, $${x.faabLeft} left` : x.waiver != null ? `, waiver #${x.waiver}` : ""}`);
  try { out.push(`MY STARTERS' RANK IN THE LEAGUE BY POSITION (1 = best of ${ld.rosters.length}): ${Object.entries(positionRanks()[S.sync.roster_id] || {}).map(([k, v]) => `${k} ${v}`).join(", ")}.`); } catch { /* needs projections */ }
  // my roster in detail, with this week's best lineup
  const lu = weekLineup(myRoster());
  out.push(`MY ROSTER. Best lineup this week (${fmt(lu.total, 1)} projected):`);
  for (const x of lu.starters) if (x.pick) out.push(`- ${slotLabel(x.slot)}: ${one(x.pick.p)}`);
  out.push("My bench:");
  for (const x of lu.bench) out.push(`- ${one(x.p)}`);
  const unknown = (myRoster().players || []).filter((id) => !S.byId[id]);
  if (unknown.length) out.push(`Also on my roster: ${unknown.map(pname).join(", ")}.`);
  // everyone else's roster, shorter
  out.push("OTHER TEAMS' ROSTERS (rank at position, points a game rest of season):");
  for (const r of ld.rosters) {
    if (r.roster_id === S.sync.roster_id) continue;
    const ps = (r.players || []).map((id) => S.byId[id]).filter(Boolean).sort((a, b) => rosPerGame(b) - rosPerGame(a));
    out.push(`${teamName(r.roster_id)}: ${ps.map((p) => `${p.name} ${p.pos} ${p.team} ${gradeOf(p)?.label || ""} ${fmt(rosPerGame(p), 1)}${injOf(p).status ? ` ${injOf(p).status}` : ""}`).join("; ")}`);
  }
  // this week's matchups and last week's results
  const groups = (list) => { const g = {}; for (const m of list || []) if (m.matchup_id != null) (g[m.matchup_id] ??= []).push(m); return Object.values(g).filter((x) => x.length === 2); };
  const cur = groups(ld.matchups || ld.weekly?.[S.data.week]);
  if (cur.length) out.push(`WEEK ${S.data.week} MATCHUPS (Sleeper points so far): ${cur.map(([a, b]) => `${teamName(a.roster_id)} ${fmt(a.points || 0, 1)} vs ${teamName(b.roster_id)} ${fmt(b.points || 0, 1)}`).join("; ")}.`);
  for (const w of doneWeeks().slice(-3).reverse()) {
    const res = groups(ld.weekly[w]);
    if (res.length) out.push(`WEEK ${w} RESULTS: ${res.map(([a, b]) => `${teamName(a.roster_id)} ${fmt(a.points || 0, 1)} - ${teamName(b.roster_id)} ${fmt(b.points || 0, 1)}`).join("; ")}.`);
  }
  // recent moves
  if (ld.tx?.length) {
    out.push("RECENT LEAGUE MOVES (newest first):");
    for (const t of ld.tx.slice(0, 20)) {
      const adds = Object.entries(t.adds || {}), drops = Object.entries(t.drops || {});
      if (t.type === "trade") out.push(`- Week ${t.leg} trade: ${t.roster_ids.map((rid) => `${teamName(rid)} got ${adds.filter(([, r]) => r === rid).map(([id]) => pname(id)).join(", ") || "picks/nothing"}`).join("; ")}`);
      else out.push(`- Week ${t.leg} ${t.type === "waiver" ? "waiver" : "free agent"}: ${teamName(t.roster_ids?.[0])} added ${adds.map(([id]) => pname(id)).join(", ") || "nobody"}${drops.length ? `, dropped ${drops.map(([id]) => pname(id)).join(", ")}` : ""}${t.settings?.waiver_bid != null && isFaab() ? ` ($${t.settings.waiver_bid})` : ""}`);
    }
  }
  // the best free agents at each position the league uses
  const rostered = new Set(ld.rosters.flatMap((r) => [...(r.players || []), ...(r.reserve || []), ...(r.taxi || [])]));
  const fa = rosPool().filter((p) => !rostered.has(p.id) && posOk(p.pos) && leagueSlots().some((s2) => (SLOT_ELIG[s2] || []).includes(p.pos)));
  out.push("BEST FREE AGENTS (not on any roster; adds = Sleeper users who added him in the last 24 hours):");
  for (const pos of ["QB", "RB", "WR", "TE", "K", "DEF"]) {
    const list = fa.filter((p) => p.pos === pos).sort((a, b) => rosPerGame(b) - rosPerGame(a)).slice(0, 6);
    if (list.length) out.push(`${pos}: ${list.map((p) => `${one(p)}${S.trend?.add[p.id] ? `, ${S.trend.add[p.id]} adds` : ""}`).join("; ")}`);
  }
  // the rest of my fantasy schedule, with projected lineups
  const me = myRoster(), sched = [];
  for (let w = S.data.week + 1; w <= S.data.week + 4; w++) {
    const mine = ld.weekly?.[w]?.find((m) => m.roster_id === me.roster_id);
    const opp = mine && ld.weekly[w].find((m) => m.matchup_id === mine.matchup_id && m.roster_id !== me.roster_id);
    if (opp) sched.push(`week ${w} vs ${teamName(opp.roster_id)}: me ${fmt(projLineup(me, w).total, 1)} projected, them ${fmt(projLineup(ld.rosters.find((r) => r.roster_id === opp.roster_id), w).total, 1)}`);
  }
  if (sched.length) out.push(`MY UPCOMING MATCHUPS: ${sched.join("; ")}.`);
  if (ld.draft?.picks?.length) out.push(`MY DRAFT PICKS: ${ld.draft.picks.filter((pk) => pk.roster_id === S.sync.roster_id).map((pk) => `round ${pk.round} ${pname(pk.player_id)}`).join(", ")}.`);
  return out.join("\n");
}

function chatContext() {
  const bits = [`Season ${S.data.season}, week ${S.data.week}. Scoring: ${scoringName()} (kickers and defenses on ESPN standard).`];
  const ld = S.leagueData;
  if (ld && S.sync?.roster_id != null && S.future) bits.push(leagueContext());
  if (S.trade.give.length || S.trade.get.length) bits.push(`Trade on the calculator: give ${S.trade.give.map((id) => S.byId[id]?.name).join(", ") || "nothing"}; get ${S.trade.get.map((id) => S.byId[id]?.name).join(", ") || "nothing"}.`);
  // this week's top picks and game leans, so "best bet?" questions have something to go on
  const pickLine = (x) => {
    const p = S.byId[x.player_id], g = S.games[x.game_id];
    if (!p || !g || g.state !== "pre") return null;
    return `${p.name} (${p.pos} ${p.team}) ${x.direction} ${x.line} ${S.data.categories[x.key]?.label || x.key} (${x.line_from === "dk" ? "DraftKings" : x.line_from === "sleeper" ? "Sleeper Picks" : "our"} line; we project ${fmt(x.adj ?? x.proj, 1)})`;
  };
  const picks = [...visibleTopPicks("over"), ...visibleTopPicks("under")].sort((a, b) => Math.abs(b.score) - Math.abs(a.score)).map(pickLine).filter(Boolean).slice(0, 8);
  if (picks.length) bits.push(`Our top prop picks for games not started yet, best first: ${picks.join("; ")}.`);
  const leans = Object.values(S.games).filter((g) => g.state === "pre" && g.ours && g.odds && (g.ours.lean_spread || g.ours.lean_total))
    .map((g) => `${g.away} @ ${g.home}: ${[g.ours.lean_spread ? `${g.ours.lean_spread} against the spread (DraftKings ${g.odds.details})` : "", g.ours.lean_total ? `${g.ours.lean_total} ${g.odds.total} (we project ${fmt(g.ours.total, 1)})` : ""].filter(Boolean).join(", ")}`);
  if (leans.length) bits.push(`Our game leans: ${leans.join("; ")}.`);
  if (S.chatExtra) bits.push(`Details for the trade being discussed:\n${S.chatExtra}`);
  if (S.gameView && gameOf(S.gameView)) { const g = gameOf(S.gameView); bits.push(`Looking at ${g.away} @ ${g.home}, ${gameStatus(g)}${g.home_score != null ? `, score ${g.away} ${g.away_score} - ${g.home} ${g.home_score}` : ""}.`); }
  return bits.join("\n");
}

function renderChat() {
  const box = $("#chat");
  if (!box) return;
  // light formatting: **bold** and "- " bullets, the rest as plain text
  const fmtMsg = (t) => {
    const out = [];
    let list = [];
    const flush = () => { if (list.length) out.push(`<ul>${list.map((x) => `<li>${x}</li>`).join("")}</ul>`); list = []; };
    for (const raw of esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").split("\n")) {
      const m = raw.match(/^\s*(?:[-*\u2022]|\d+\.) +(.*)/);
      if (m) list.push(m[1]);
      else { flush(); if (raw.trim()) out.push(`<p>${raw}</p>`); }
    }
    flush();
    return out.join("");
  };
  const hello = S.sync ? "Hey! Ask me anything about your team." : "Hey! Ask me anything about fantasy or props. Sync your league and I can see your team too.";
  const ideas = S.sync ? ["Who should I start this week?", "Any good trades for me?", "Who should I pick up?", "How's my team looking?"]
    : ["Best prop bet this week?", "Who's a sleeper this week?", "Which injuries matter most?"];
  box.querySelector(".chat-msgs").innerHTML = (S.chat.length ? S.chat.map((m) => `<div class="msg ${m.role}">${fmtMsg(m.text)}</div>`).join("")
    : `<div class="msg model">${esc(hello)}</div><div class="chat-ideas">${ideas.map((q) => `<button class="tbtn" data-chat-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>`)
    + (S.chatBusy ? `<div class="msg model busy">Thinking...</div>` : "");
  const list = box.querySelector(".chat-msgs");
  list.scrollTop = list.scrollHeight;
}

function openChat(first) {
  if (!$("#chat")) {
    document.body.insertAdjacentHTML("beforeend", `<div id="chat" class="chat" role="dialog" aria-label="AI chat">
      <div class="chat-h"><b>Ask AI</b><button class="tbtn" data-chat-clear>New chat</button><button class="rm" data-chat-close aria-label="Close">×</button></div>
      <div class="chat-msgs"></div>
      <form class="chat-in"><textarea rows="1" placeholder="Ask anything..."></textarea><button class="tbtn on">Send</button></form>
      <div class="chat-note">Google Gemini, using this site's numbers. It can be wrong.</div>
    </div>`);
  }
  $("#chat").hidden = false;
  document.body.classList.add("chat-open");
  fitChat();
  renderChat();
  if (first) sendChat(first);
  else $("#chat textarea").focus();
}

// On phones the chat fills the screen above the keyboard (visualViewport shrinks when the keyboard opens)
function fitChat() {
  const vv = window.visualViewport;
  if (vv) document.documentElement.style.setProperty("--vvh", `${Math.round(vv.height)}px`);
}
window.visualViewport?.addEventListener("resize", fitChat);

async function sendChat(text) {
  text = text.trim();
  if (!text || S.chatBusy) return;
  S.chat.push({ role: "user", text });
  S.chatBusy = true;
  renderChat();
  try {
    if (S.sync) await ensureLeague().catch(() => false);
    const r = await fetch(`${WORKER_URL}/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: S.chat, context: chatContext() }) });
    const d = await r.json();
    S.chat.push({ role: "model", text: d.text || `Sorry: ${d.error || "something went wrong"}${r.status === 429 ? " (the free daily limit may be used up; try again later)" : ""}.` });
  } catch {
    S.chat.push({ role: "model", text: "Sorry, I couldn't reach the chat right now." });
  }
  S.chatBusy = false;
  renderChat();
}

// "Ask AI" on a trade: the on-screen chat asks in plain words; the rosters and numbers go along as context
function askAboutTrade(give, get, rosterId) {
  const names = (ids) => ids.map((id) => S.byId[id]?.name).filter(Boolean).join(" and ");
  if (!WORKER_URL) { showAsk(aiPrompt(give, get, rosterId)); return; }
  S.chatExtra = aiPrompt(give, get, rosterId);
  openChat(`Should I trade ${names(give)} for ${names(get)}? Is it fair, and would they accept?`);
}

function showAsk(text) {
  const q = encodeURIComponent(text);
  $("#ask-box")?.remove();
  document.body.insertAdjacentHTML("beforeend", `<div id="ask-box" class="ask-box" role="dialog" aria-label="Ask AI">
    <div class="ask-card">
      <div class="ask-h"><b>Ask AI about this trade</b><button class="rm" data-ask-close aria-label="Close">×</button></div>
      <p class="note">This opens a chat with everything filled in: both rosters, projections, byes and injury notes. You can keep asking follow-ups there.</p>
      <textarea readonly>${esc(text)}</textarea>
      <div class="idea-btns">
        ${WORKER_URL ? `<button class="tbtn on" data-chat-here>Chat here</button>` : ""}
        <a class="tbtn ${WORKER_URL ? "" : "on"}" href="https://claude.ai/new?q=${q}" target="_blank" rel="noopener">Open in Claude</a>
        <a class="tbtn" href="https://chatgpt.com/?q=${q}" target="_blank" rel="noopener">Open in ChatGPT</a>
        <button class="tbtn" data-ask-copy>Copy</button>
      </div>
    </div></div>`);
}

function renderTrade() {
  const head = `<h2>Trade <small>${esc(scoringName())} · rest of season</small></h2>`;
  if (!S.future) {
    $("#main").innerHTML = head + `<div class="empty">Loading projections for the rest of the season...</div>`;
    loadFuture().then(() => { if (S.tab === "trade") renderTrade(); });
    return;
  }
  const repl = replacementLevels();
  const shape = leagueShape();
  // position ranks by rest-of-season points
  const ranks = {};
  for (const pos of Object.keys(repl)) {
    rosPool().filter((p) => p.pos === pos).map((p) => [p.id, rosPts(p)]).sort((a, b) => b[1] - a[1]).forEach(([id], i) => { ranks[id] = i + 1; });
  }
  const value = (p) => {
    const ros = rosPts(p);
    return { ros, vor: ros - (repl[p.pos] ?? 0), n: rosGames(p), rank: ranks[p.id] };
  };
  const options = rosPool().filter((p) => rosPts(p) >= 5 && posOk(p.pos)).sort((a, b) => rosPts(b) - rosPts(a))
    .map((p) => `<option value="${esc(playerLabel(p))}"></option>`).join("");
  const side = (k, title) => {
    const ids = S.trade[k].filter((id) => S.byId[id]);
    const rows = ids.map((id) => { const p = S.byId[id]; return { p, ...value(p) }; });
    const total = rows.reduce((a, r) => a + Math.max(0, r.vor), 0);
    const pts = rows.reduce((a, r) => a + r.ros, 0);
    return { total, pts, html: `<div class="trade-side card">
      <h3>${title}</h3>
      ${rows.map((r) => `<div class="trade-row">
        ${avatar(r.p)}
        <div><div><b>${esc(r.p.name)}</b> <span class="pos ${r.p.pos}">${r.p.pos}</span>${injBadge(r.p)}</div>
          <div class="pmeta">${r.p.team} · ${rosText(r.p)}${byesLeft(r.p).length ? ` · bye wk ${byesLeft(r.p).join(", ")}` : ""}</div></div>
        <div class="side"><div class="num ${r.vor > 0 ? "" : "muted"}">${Math.round(Math.max(0, r.vor))}</div><div class="small">trade value</div>
          <button class="rm" data-trade-rm="${k}|${r.p.id}" title="Remove" aria-label="Remove">×</button></div>
      </div>`).join("") || `<p class="note">Add players below.</p>`}
      <div class="trade-add"><input list="trade-list" data-trade-side="${k}" placeholder="Add a player" autocomplete="off"></div>
      <div class="trade-tot"><span>Trade value</span><b class="num">${Math.round(total)}</b></div>
    </div>` };
  };
  const give = side("give", "You give"), get = side("get", "You get");
  let verdict = "";
  if (S.trade.give.length && S.trade.get.length) {
    const d = get.total - give.total;
    const big = Math.max(give.total, get.total, 1);
    verdict = Math.abs(d) / big < 0.08
      ? `<div class="verdict even">Fair trade: about even value (${Math.round(give.total)} vs ${Math.round(get.total)}).</div>`
      : d > 0 ? `<div class="verdict">You win this trade on value: ${Math.round(get.total)} coming in vs ${Math.round(give.total)} going out.</div>`
      : `<div class="verdict lose">You lose this trade on value: ${Math.round(get.total)} coming in vs ${Math.round(give.total)} going out.</div>`;
  }
  const replText = Object.entries(repl).map(([pos, v]) => `${pos} ${fmtPts(v)}`).join(" · ");
  const after = afterTradeHtml();
  $("#main").innerHTML = head + tradeIdeasSection() + `<h2 id="calc">Trade calculator</h2><datalist id="trade-list">${options}</datalist>
    ${verdict}
    <div class="trade-grid">${give.html}${get.html}</div>
    ${after}
    <div class="gtool" style="margin-top:10px"><button class="tbtn" data-trade-clear>Clear trade</button>${S.trade.give.length && S.trade.get.length ? ` <button class="tbtn on" data-ask-trade>Ask AI about this trade</button>` : ""}</div>
    <p class="note"><b>Value</b> is how many rest-of-season points a player adds over the best player you could likely pick up at his position (<b>replacement level</b>: once every team in ${shape.name ? `<b>${esc(shape.name)}</b>` : "a 12-team league (QB, 2 RB, 2 WR, TE, FLEX, K, DEF, 6 bench spots)"} has filled its starters and bench). That's why a quarterback's big point total isn't automatically worth more: there are good quarterbacks on waivers. Rostered per position: ${Object.entries(shape.rostered).map(([k, v]) => `${k} ${v}`).join(", ")}. Replacement level now (rest-of-season points): ${replText}. A player below it counts as zero. Projections are Sleeper's for each remaining week, scored in ${esc(scoringName())}${shape.name ? "" : "; pick one of your Sleeper leagues in the scoring menu to use its size and lineup"}.</p>`;
}

// ---------------------------------------------------------------- track record tab

function pctText(t) {
  return t && t.pct != null ? `${fmt(t.pct)}%` : "-";
}

function dkSection(c) {
  const b = S.dk;
  const dl = c.dk_leans || {};
  const leanStat = (side) => `<div class="card stat"><div class="k">Leans ${side} the real line</div><div class="v">${pctText(dl[side])}</div><div class="d">${dl[side] ? `${dl[side].hit}-${dl[side].miss}` : "0-0"}, DraftKings or Sleeper Picks lines</div></div>`;
  return `<h2>Against real lines</h2>
    <div class="stats">${leanStat("over")}${leanStat("under")}</div>
    ${b ? `<h2>Historical-average proxy vs DraftKings <small>${b.season} weeks ${b.weeks[0]}-${b.weeks[b.weeks.length - 1]}, ${b.props.toLocaleString()} props</small></h2>
    <p class="note">This reconstructs a historical-average comparison, not the current website forecasts or original issued research selections. Quote timing is unverified. ${b.coverage ? `${b.coverage.scored} of ${b.coverage.rows} candidate rows have supported proxy values and outcomes; ${b.coverage.unresolved_actual} outcomes remain unresolved.` : "This retained legacy report has no complete source/coverage receipt."}</p>
    <div class="stats">
      ${b.our_side != null ? `<div class="card stat"><div class="k">When we disagreed with DraftKings</div><div class="v">${fmt(b.our_side)}%</div><div class="d">of the time the result landed on our side (${b.our_side_n.toLocaleString()} props; 50% is a coin flip)</div></div>` : ""}
      <div class="card stat"><div class="k">DraftKings closer to the result</div><div class="v">${fmt(b.dk_closer)}%</div><div class="d">vs the matchup-adjusted season average</div></div>
      <div class="card stat"><div class="k">Unders at DraftKings' line</div><div class="v">${fmt(b.dk_under)}%</div><div class="d">a fair line would be 50%</div></div>
      <div class="card stat"><div class="k">Ours well below DK: under hit</div><div class="v">${fmt(b.below_under)}%</div><div class="d">${b.below_n} props</div></div>
      <div class="card stat"><div class="k">Ours well above DK: over hit</div><div class="v">${fmt(b.above_over)}%</div><div class="d">${b.above_n} props</div></div>
    </div>
    <div class="tbl-wrap"><table class="tbl">
      <thead><tr><th class="l">Category</th><th>Props</th><th>Ours minus DK</th><th>Unders at DK</th><th>DK closer</th></tr></thead>
      <tbody>${b.categories.filter((x) => x.dk_under != null).map((x) => `<tr><td class="l">${S.data.categories[x.key].label}</td><td>${x.n}</td><td>${x.gap > 0 ? "+" : ""}${fmt(x.gap)}</td><td>${fmt(x.dk_under)}%</td><td>${x.dk_closer != null ? fmt(x.dk_closer) + "%" : "-"}</td></tr>`).join("")}</tbody>
    </table></div>
    <p class="note">DraftKings' closing lines, via ESPN, for every finished game this season, compared with each player's average so far this season adjusted for the matchup, using only earlier games (tools/compare_lines.py). Players need 2+ earlier games, so week 1 and 2 have few props. Sleeper's projections can't be tested on past weeks (Sleeper revises them after the games), so this tests the matchup adjustment on its own.</p>` : ""}`;
}

function startOriginalSideRecord() {
  const api = globalThis.NflOriginalSideRecord;
  if (typeof api?.load !== "function" || typeof globalThis.WeeklyAdaptiveOverlay?.bound !== "function" || S.originalSideRecordRequest) return;
  S.originalSideRecordRequest = true;
  Promise.resolve().then(() => api.load()).then(report => {
    S.originalSideRecord = report;
    if (S.tab === "record" && !S.gameView) renderRecord();
  }).catch(() => { S.originalSideRecord = null; });
}

function mountOriginalSideRecord() {
  S.originalSideRecordDispose?.(); S.originalSideRecordDispose = null;
  const host = document.createElement("div");
  host.id = "original-recorded-side-history";
  $("#main").append(host);
  if (S.originalSideRecord && globalThis.NflOriginalSideRecord) {
    try { S.originalSideRecordDispose = globalThis.NflOriginalSideRecord.mount(host, S.originalSideRecord); }
    catch { host.textContent = "Original category-by-side history is unavailable: its reporting contract did not validate."; }
  } else host.textContent = "Original category-by-side archive history is unavailable. Existing recorded results retain their original labels.";
}

// Grading evidence is shown only for the exact validated typed display list.
// This reader never changes the archive, forecasts, rankings or grade records.
function displayedSelectionAttributionContext() {
  if (!S.data || !S.selectedRankings || !S.selectedRankingsHash || !S.weeklyOverlayBoardHash) return null;
  return {board:S.data, ranking:S.selectedRankings, boardHash:S.weeklyOverlayBoardHash,
    rankingHash:S.selectedRankingsHash, policyHash:S.selectedRankings.policy_sha256,
    visible:{over:visibleTopPicks("over"), under:visibleTopPicks("under")}, now:Date.now()};
}

function startDisplayedSelectionAttribution() {
  const api = globalThis.DisplayedSelectionAttributionV1, transport = globalThis.WeeklyAdaptiveOverlay;
  const context = displayedSelectionAttributionContext();
  if (S.tab !== "record" || !context || typeof api?.loadRecord !== "function" || typeof transport?.bound !== "function") return;
  const board = context.board, ranking = context.ranking, hash = context.rankingHash;
  const request = S.displayedAttributionRequest;
  if (request?.board === board && request.ranking === ranking && request.hash === hash) return;
  S.displayedAttributionRequest = {board, ranking, hash}; S.displayedAttribution = null;
  api.loadRecord(context, transport, fetch).then(saved => {
    if (S.data !== board || S.selectedRankings !== ranking || S.selectedRankingsHash !== hash
      || S.weeklyOverlayBoardHash !== context.boardHash || S.displayedAttributionRequest?.ranking !== ranking) return;
    S.displayedAttribution = saved;
    if (S.tab === "record") renderRecord();
  }).catch(() => { /* Missing or mismatched evidence leaves the archived record usable. */ });
}

function displayedSelectionAttributionHtml() {
  const api = globalThis.DisplayedSelectionAttributionV1, saved = S.displayedAttribution;
  const context = displayedSelectionAttributionContext();
  if (!saved || !context || typeof api?.validate !== "function" || typeof api?.render !== "function") return "";
  try {
    if (saved.historicalView) {
      const view = saved.historicalView;
      if (view.mode !== "HISTORICAL_SNAPSHOT" || view.current_season !== context.board.season || view.current_week !== context.board.week
        || !(view.season < context.board.season || view.season === context.board.season && view.week < context.board.week)) return "";
      return api.render(view);
    }
    const view = api.validate(saved.report, saved.pointer, context);
    if (S.displayedAttributionTimer != null) globalThis.clearTimeout(S.displayedAttributionTimer);
    const delay = api.nextExpiryDelay(context.ranking, context.now);
    S.displayedAttributionTimer = delay === null ? null : globalThis.setTimeout(() => {
      if (S.data === context.board && S.selectedRankings === context.ranking && S.tab === "record") renderRecord();
    }, delay);
    return api.render(view);
  } catch (_) { return ""; }
}

function renderRecord() {
  if (typeof startDisplayedSelectionAttribution === "function") startDisplayedSelectionAttribution();
  const displayed = typeof displayedSelectionAttributionHtml === "function" ? displayedSelectionAttributionHtml() : "";
  const t = S.track;
  if (!t || !t.weeks.length) {
    $("#main").innerHTML = `${displayed}<h2>Archived track record</h2><div class="card note">Nothing graded yet.</div>`;
    mountOriginalSideRecord();
    return;
  }
  const c = t.cumulative;
  const graded = (x) => x.hit + x.miss;
  const stat = (k, tally, d) => `<div class="card stat"><div class="k">${k}</div><div class="v">${pctText(tally)}</div><div class="d">${d}</div></div>`;
  const cats = Object.entries(c.leans.by_category);
  const extras = (tally) => globalThis.NflReliability?.tallyDetails(tally) || "";
  const weeks = t.weeks.map((w) => {
    const picks = [...w.top_over.picks, ...w.top_under.picks];
    return `<details class="card week" ${w === t.weeks[0] ? "open" : ""}>
      <summary>${w.season} Week ${w.week} <span class="muted">${w.games_complete === true ? "Games final" : w.games_complete === false ? "Games pending" : "Game status unknown"} · ${w.complete === true ? "Grading complete" : "Grading incomplete"}</span>
        <span class="muted" style="font-weight:500"> · Overs ${w.top_over.hit}-${w.top_over.miss} · Unders ${w.top_under.hit}-${w.top_under.miss} · Leans ${w.leans.hit}-${w.leans.miss}</span></summary>
      ${picks.length ? `<div class="glist">${picks.map((x) => `<div class="g"><span>${esc(x.name)} ${x.direction === "over" ? "o" : "u"}${x.line} ${SHORT[x.key]}</span><span><span class="num">${x.actual ?? "-"}</span> <span class="res ${x.result}">${x.result.toUpperCase()}</span></span></div>`).join("")}</div>` : `<p class="note">No picks graded yet this week (they're graded when each game goes final).</p>`}
      <p class="note">${esc([extras(w.top_over), extras(w.top_under)].filter(Boolean).join(" · "))}</p>
      ${picks.length && t.grading_version ? `<details><summary>Projection used for each saved selection</summary><div class="glist">${picks.map((x) => `<div class="g"><span>${esc(x.name)} · ${esc(SHORT[x.key])}</span><span>Raw ${fmt(x.proj, 2)} · Adjusted ${fmt(x.adj, 2)}</span></div>`).join("")}</div></details>` : ""}
      ${w.ppr.n ? `<p class="note">PPR projection error: Sleeper ${w.ppr.proj_mae} pts per player, ours (matchup-adjusted) ${w.ppr.average_mae} (${w.ppr.n} players).</p>` : ""}
    </details>`;
  }).join("");
  const nothing = graded(c.top_over) + graded(c.top_under) + graded(c.leans) === 0;
  $("#main").innerHTML = `${displayed}
    <section class="card" data-archive-revision="v8">
      <h3>Corrected statistical record · 2026 Weeks 4–16</h3>
      <p>2,844 hits · 2,536 misses · 48 statistical DNPs · 4 unresolved</p>
      <p>Original Top Overs 77–71 · 3 DNPs · 5 unfilled<br>Original Top Unders 93–56 · 7 unfilled</p>
      <small>Fixed December 29 review · Original ranks retained. Four Jawhar Jordan results lack participation evidence. Statistical grades only. The original weekly reports below retain their earlier grading.</small>
    </section>
    <h2>Earlier recorded forecasts <small>${c.weeks} week${c.weeks === 1 ? "" : "s"}</small></h2><p class="note">Earlier saved forecasts are graded under their recorded statistical contract, with original issued reports preserved. This section grades archived list membership, which may differ from the typed list displayed in Props. Historical attribution comes from each saved record; missing model or policy identities remain unknown. These totals are not the performance record of the current baseline or newly selected methods.</p>
    <p class="note">${t.grading_version ? `Statistical grading ${esc(t.grading_version)}: unresolved data and pushes are excluded from hit-rate denominators. Historical regrading is not new prospective evidence.` : "Legacy grading snapshot: these totals have not yet been rebuilt by the upgraded grader."} ${t.grading_version === "statistical-presence-strict-v5-20261106" ? "Unknown or absent required statistics remain unresolved. Older compacted source rows cannot prove whether an omitted value was zero or missing. Prior published reports and forecasts are preserved; a grading correction is not a forecasting improvement." : ""} ${t.grading_version === "statistical-presence-verified-int-v6-20261112" ? 'Interception outcomes for 2026 Weeks 5–9 use independently checked final passing box scores, including explicitly reported zeros. The original selections are unchanged; this is an outcome/denominator correction, not a forecasting improvement. <a href="data/verified-int-v1/index.json" target="_blank" rel="noopener">Case ledger and source versions</a>. Earlier grades remain preserved.' : ""} ${t.grading_version === "statistical-presence-verified-int-v7-20261112" ? 'Interception outcomes for 2026 Weeks 4–9 use independently checked final passing box scores and explicit zeros. Week 4 adds two losses; the Week 5–9 record remains 47–39/86. These are stored leans, with coverage reported separately, not full-board or prospective accuracy. Original selections and earlier grades are preserved; this corrects measurement, not forecasting. <a href="data/verified-int-v1/index-v2.json" target="_blank" rel="noopener">Versioned case ledger</a> · <a href="data/verified-int-v1/README.md" target="_blank" rel="noopener">Evidence and coverage</a>.' : ""} This is not a sportsbook-settled profit record.</p>
    <p class="note">Historical picks and results from before this edition was created came from <a href="https://github.com/joshuam0y/joshua-moy-expert-nfl-picks" target="_blank" rel="noopener">Joshua Moy's original project</a>. The forecasting code is retained as the original benchmark; statistical grading is versioned separately. Inherited historical picks are not new prospective forecasts from this edition.</p>
    ${nothing ? `<div class="card note" style="margin-bottom:10px">Grading started with week ${t.weeks[t.weeks.length - 1].week} of ${t.weeks[t.weeks.length - 1].season}. Only picks and leans saved before kickoff count, so this fills in as games go final. There's no backfill: Sleeper updates past weeks' projections after the games, so grading old weeks would look far better than it really is.</div>` : ""}
    <div class="stats">
      ${stat("Top Overs", c.top_over, `${c.top_over.hit}-${c.top_over.miss}${c.top_over.dnp ? `, ${c.top_over.dnp} DNP` : ""}`)}
      ${stat("Top Unders", c.top_under, `${c.top_under.hit}-${c.top_under.miss}${c.top_under.dnp ? `, ${c.top_under.dnp} DNP` : ""}`)}
      ${stat("Every lean", c.leans, `${c.leans.hit}-${c.leans.miss}, all categories`)}
      <div class="card stat"><div class="k">PPR projection error</div><div class="v">${c.ppr.proj_mae ?? "-"}</div><div class="d">${c.ppr.n ? `pts per player for Sleeper, ${c.ppr.average_mae} for ours (${c.ppr.n} players)` : "graded once games go final"}</div></div>
    </div>
    <p class="note">Other lean outcomes: ${esc(extras(c.leans) || "none recorded")}</p>
    ${c.by_venue ? `<h2>Statistical results by line source</h2><div class="glist">${Object.entries(c.by_venue).map(([key, tally]) => `<div class="g"><span>${esc(LINE_FROM[key] || key)}</span><span>${tally.hit}-${tally.miss} · ${pctText(tally)} · ${esc(extras(tally))}</span></div>`).join("")}</div>` : ""}
    ${cats.length ? `<h2>Leans by category</h2><div class="glist">${cats.map(([k, v]) => `<div class="g"><span>${S.data.categories[k].label}</span><span class="num">${v.hit}-${v.miss} · ${pctText(v)} · ${graded(v)} decided${extras(v) ? ` · ${esc(extras(v))}` : ""}</span></div>`).join("")}</div>` : ""}
    ${c.games ? `<h2>Game leans vs DraftKings</h2><div class="stats">
      <div class="card stat"><div class="k">Against the spread</div><div class="v">${pctText(c.games.spread)}</div><div class="d">${c.games.spread.hit}-${c.games.spread.miss}, when our spread is 2+ points off DraftKings'</div></div>
      <div class="card stat"><div class="k">Totals</div><div class="v">${pctText(c.games.total)}</div><div class="d">${c.games.total.hit}-${c.games.total.miss}, when our total is 3+ points off DraftKings'</div></div>
    </div>` : ""}
    ${dkSection(c)}
    <h2>By week</h2>${weeks}
    <p class="note">A hit requires a result strictly over or under the saved line. In the recorded statistical grading contract, equality is a push; a missing participation record is unresolved, not confirmed DNP. Actual venue void, injury, and payout rules still require verification. Lines first built after kickoff are excluded. My Picks and live progress retain their original tracking behavior; they are not venue settlement.</p>`;
  mountOriginalSideRecord();
}

// ---------------------------------------------------------------- how it works tab

// Research v1. Static, aggregate-only review. Each side stores cumulative
// [wins, losses, unknown, pending, pushes, statistical DNP] at 3, 6 and 12.
const RESEARCH_RESULTS = {
  "10": {"full":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,4,0,0,0,1]]},"fullrisk":{"over":[[1,2,0,0,0,0],[4,2,0,0,0,0],[6,6,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[9,3,0,0,0,0]]},"gate":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"half":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[8,3,0,0,0,1]]},"pool":{"over":[[2,1,0,0,0,0],[2,4,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[3,2,0,0,0,1],[6,5,0,0,0,1]]},"raw":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]],"under":[[1,2,0,0,0,0],[3,3,0,0,0,0],[6,5,0,0,0,1]]},"role":{"over":[[2,1,0,0,0,0],[2,4,0,0,0,0],[6,6,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,5,0,0,0,1]]},"trackrisk":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[5,7,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]}},
  "11": {"full":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]},"fullrisk":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[2,4,0,0,0,0],[3,5,0,0,0,0]]},"gate":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[5,7,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,6,0,0,0,0]]},"half":{"over":[[1,2,0,0,0,0],[4,2,0,0,0,0],[5,7,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,6,0,0,0,0]]},"pool":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]],"under":[[2,1,0,0,0,0],[3,3,0,0,0,0],[5,7,0,0,0,0]]},"raw":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[4,8,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,6,0,0,0,0]]},"role":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[3,3,0,0,0,0],[7,5,0,0,0,0]]},"trackrisk":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[5,4,0,0,0,0]],"under":[[1,2,0,0,0,0],[2,4,0,0,0,0],[4,5,0,0,0,0]]}},
  "12": {"full":{"over":[[2,1,0,0,0,0],[3,3,0,0,0,0],[5,5,0,0,0,2]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,0,0,0,0,1]]},"fullrisk":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[4,8,0,0,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[10,1,0,0,0,1]]},"gate":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[9,2,0,0,0,1]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]},"half":{"over":[[2,1,0,0,0,0],[3,2,0,0,0,1],[6,5,0,0,0,1]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[12,0,0,0,0,0]]},"pool":{"over":[[2,1,0,0,0,0],[3,3,0,0,0,0],[5,5,0,0,0,2]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,0,0,0,0,1]]},"raw":{"over":[[3,0,0,0,0,0],[4,2,0,0,0,0],[9,2,0,0,0,1]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]},"role":{"over":[[2,1,0,0,0,0],[2,4,0,0,0,0],[5,5,0,0,0,2]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,0,0,0,0,1]]},"trackrisk":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[4,8,0,0,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[10,1,0,0,0,1]]}},
  "13": {"full":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[4,7,0,0,0,1]],"under":[[1,2,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]]},"fullrisk":{"over":[[0,3,0,0,0,0],[1,5,0,0,0,0],[3,9,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"gate":{"over":[[0,3,0,0,0,0],[1,4,0,0,0,1],[4,7,0,0,0,1]],"under":[[0,3,0,0,0,0],[3,3,0,0,0,0],[9,3,0,0,0,0]]},"half":{"over":[[0,2,0,0,0,1],[2,3,0,0,0,1],[5,6,0,0,0,1]],"under":[[2,1,0,0,0,0],[3,3,0,0,0,0],[9,3,0,0,0,0]]},"pool":{"over":[[1,2,0,0,0,0],[1,5,0,0,0,0],[2,9,0,0,0,1]],"under":[[1,2,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]]},"raw":{"over":[[1,1,0,0,0,1],[3,2,0,0,0,1],[4,7,0,0,0,1]],"under":[[1,2,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]},"role":{"over":[[0,3,0,0,0,0],[2,4,0,0,0,0],[3,8,0,0,0,1]],"under":[[1,2,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]]},"trackrisk":{"over":[[0,3,0,0,0,0],[1,5,0,0,0,0],[2,10,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]}},
  "14": {"full":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[3,3,0,0,0,0],[7,5,0,0,0,0]]},"fullrisk":{"over":[[1,2,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[7,5,0,0,0,0]]},"gate":{"over":[[2,1,0,0,0,0],[3,3,0,0,0,0],[5,7,0,0,0,0]],"under":[[1,2,0,0,0,0],[4,2,0,0,0,0],[9,3,0,0,0,0]]},"half":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[5,1,0,0,0,0],[8,4,0,0,0,0]]},"pool":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[6,6,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"raw":{"over":[[1,2,0,0,0,0],[3,3,0,0,0,0],[5,7,0,0,0,0]],"under":[[2,1,0,0,0,0],[5,1,0,0,0,0],[10,2,0,0,0,0]]},"role":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[1,2,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]},"trackrisk":{"over":[[2,1,0,0,0,0],[2,4,0,0,0,0],[7,5,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]}},
  "15": {"full":{"over":[[1,2,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"fullrisk":{"over":[[0,3,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]},"gate":{"over":[[3,0,0,0,0,0],[5,1,0,0,0,0],[8,4,0,0,0,0]],"under":[[2,1,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]]},"half":{"over":[[2,1,0,0,0,0],[4,2,0,0,0,0],[9,3,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"pool":{"over":[[1,2,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"raw":{"over":[[2,1,0,0,0,0],[5,1,0,0,0,0],[9,3,0,0,0,0]],"under":[[2,1,0,0,0,0],[5,1,0,0,0,0],[7,5,0,0,0,0]]},"role":{"over":[[1,2,0,0,0,0],[3,3,0,0,0,0],[7,5,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[7,5,0,0,0,0]]},"trackrisk":{"over":[[0,3,0,0,0,0],[3,3,0,0,0,0],[8,4,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]}},
  "9": {"full":{"over":[[1,2,0,0,0,0],[2,3,0,0,0,1],[5,6,0,0,0,1]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[11,1,0,0,0,0]]},"fullrisk":{"over":[[1,2,0,0,0,0],[1,5,0,0,0,0],[2,10,0,0,0,0]],"under":[[3,0,0,0,0,0],[4,2,0,0,0,0],[8,4,0,0,0,0]]},"gate":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[6,6,0,0,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[10,2,0,0,0,0]]},"half":{"over":[[1,2,0,0,0,0],[3,3,0,0,0,0],[5,6,0,0,0,1]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[10,2,0,0,0,0]]},"pool":{"over":[[1,1,0,0,0,1],[2,3,0,0,0,1],[5,6,0,0,0,1]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[11,1,0,0,0,0]]},"raw":{"over":[[1,2,0,0,0,0],[2,4,0,0,0,0],[6,6,0,0,0,0]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[10,2,0,0,0,0]]},"role":{"over":[[1,2,0,0,0,0],[1,4,0,0,0,1],[4,7,0,0,0,1]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[11,1,0,0,0,0]]},"trackrisk":{"over":[[1,2,0,0,0,0],[1,5,0,0,0,0],[2,10,0,0,0,0]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[8,4,0,0,0,0]]}},
  "early": {"full":{"over":[[2,1,0,0,0,0],[2,3,1,0,0,0],[4,5,1,2,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]},"fullrisk":{"over":[[3,0,0,0,0,0],[4,1,0,1,0,0],[9,2,0,1,0,0]],"under":[[2,1,0,0,0,0],[5,1,0,0,0,0],[11,1,0,0,0,0]]},"gate":{"over":[[1,1,1,0,0,0],[2,3,1,0,0,0],[7,4,1,0,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]},"half":{"over":[[2,1,0,0,0,0],[3,3,0,0,0,0],[5,5,0,2,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[9,2,1,0,0,0]]},"pool":{"over":[[2,1,0,0,0,0],[2,3,1,0,0,0],[4,5,1,2,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[12,0,0,0,0,0]]},"raw":{"over":[[2,1,0,0,0,0],[3,3,0,0,0,0],[7,4,0,1,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[9,2,1,0,0,0]]},"role":{"over":[[0,3,0,0,0,0],[2,3,1,0,0,0],[5,4,1,2,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]},"trackrisk":{"over":[[2,1,0,0,0,0],[4,1,0,1,0,0],[8,3,0,1,0,0]],"under":[[2,1,0,0,0,0],[5,1,0,0,0,0],[11,1,0,0,0,0]]}},
  "remaining": {"full":{"over":[[2,1,0,0,0,0],[2,2,1,1,0,0],[5,5,1,1,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[9,2,0,1,0,0]]},"gate":{"over":[[1,1,1,0,0,0],[4,1,1,0,0,0],[6,4,1,1,0,0]],"under":[[2,1,0,0,0,0],[4,2,0,0,0,0],[7,3,0,2,0,0]]},"half":{"over":[[2,1,0,0,0,0],[4,1,0,1,0,0],[7,4,0,1,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[12,0,0,0,0,0]]},"pool":{"over":[[2,1,0,0,0,0],[2,2,1,1,0,0],[5,5,1,1,0,0]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[8,3,0,1,0,0]]},"raw":{"over":[[3,0,0,0,0,0],[5,1,0,0,0,0],[7,3,1,1,0,0]],"under":[[1,1,0,1,0,0],[4,1,0,1,0,0],[7,4,0,1,0,0]]},"role":{"over":[[1,1,1,0,0,0],[2,2,1,1,0,0],[5,5,1,1,0,0]],"under":[[3,0,0,0,0,0],[5,1,0,0,0,0],[8,3,0,1,0,0]]}},
  "served": {"served":{"over":[[1,2,0,0,0,0],[2,2,1,1,0,0],[4,5,2,1,0,0]],"under":[[3,0,0,0,0,0],[6,0,0,0,0,0],[11,1,0,0,0,0]]}}
};
const RESEARCH_NAMES = {
  full: "Full adjustment", raw: "No adjustment", half: "Half adjustment",
  gate: "Matchup gate", role: "Role weighted", pool: "Comparable pool",
  fullrisk: "Full probability", trackrisk: "Tracking probability", served: "Published Website"
};
const RESEARCH_WINDOWS = {
  common: ["W9–12 · common pre-slate", ["9","10","11","12"], "Same pre-slate boards. Each method selects its own players."],
  late: ["W13–15 · late snapshots", ["13","14","15"], "These boards missed the registered primary timing. Shown separately."],
  early: ["W16 · early replay", ["early"], "Older Thursday inputs. Supplemental replay with 15 games final."],
  remaining: ["W16 · remaining games", ["remaining"], "Ten games remained on the Saturday board. Earlier games are excluded."],
  served: ["W16 · published ranking", ["served"], "The actual Website list with started games frozen. Includes multiple selection times."]
};

function researchSummary(rows, cap) {
  const totals = [0,0,0,0,0,0];
  let perfect = 0, failed = 0, open = 0, short = 0;
  for (const row of rows) {
    row.forEach((v,i) => { totals[i] += v; });
    if (row.reduce((a,b) => a + b) < cap) short++;
    else if (row[1]) failed++;
    else if (row[0] === cap) perfect++;
    else open++;
  }
  const [wins, losses] = totals;
  const rate = wins + losses ? (100 * wins / (wins + losses)).toFixed(1) + "%" : "—";
  return { totals, wins, losses, rate, perfect, failed, open, short,
    count: totals.reduce((a,b) => a + b), capacity: cap * rows.length };
}

function researchComparison(period, side, cap) {
  const [, weeks, note] = RESEARCH_WINDOWS[period];
  const index = [3,6,12].indexOf(cap);
  const methods = Object.keys(RESEARCH_NAMES).filter(m => weeks.every(w => RESEARCH_RESULTS[w][m]));
  const line = (name, rows) => {
    const r = researchSummary(rows, cap);
    const [, , unknown, pending, push, dnp] = r.totals;
    return `<tr><th scope="row">${name}</th><td><b>${r.wins}–${r.losses}</b></td><td>${r.rate}</td>
      <td>${r.count}/${r.capacity}</td><td>${r.perfect}/${rows.length}</td><td>${r.failed}</td>
      <td>${r.open}</td><td>${r.short}</td><td>${unknown}</td><td>${pending}</td><td>${push}</td><td>${dnp}</td></tr>`;
  };
  const table = (title, body) => `<div class="rs-scroll" tabindex="0" role="region" aria-label="${title}">
    <table><caption>${title}</caption><thead><tr><th scope="col">Method</th>
    ${["W–L","Hit rate","Filled","All hit","Failed","Open","Short","Unknown","Pending","Push","DNP"].map(x => `<th scope="col">${x}</th>`).join("")}
    </tr></thead><tbody>${body}</tbody></table></div>`;
  const block = (title, origins) => table(title, methods.map(m =>
    line(RESEARCH_NAMES[m], origins.map(w => RESEARCH_RESULTS[w][m][side][index]))).join(""));
  return `<p>${note}</p>${block("First " + cap + (side === "under" ? " Unders" : " Overs") + " · " + weeks.length + (weeks.length > 1 ? " weeks" : " snapshot"), weeks)}
    <p>Scroll across for unresolved outcomes. Hit rate uses wins and losses only. Filled shows selections against capacity.</p>
    ${weeks.length > 1 ? "<details><summary>Results by week</summary>" + weeks.map(w => block("Week " + w, [w])).join("") + "</details>" : ""}`;
}

// Private to the open page. No edits to My Picks, live line settings or rankings.
let researchDraft;
function builderRows(board, games, rankings, now, injury) {
  const stats = new Set(["pass_yd","pass_cmp","pass_att","pass_td","pass_int","rec","rec_yd","rush_yd","rush_att","rush_rec_yd"]);
  const result = [], seen = new Set();
  const add = (p, prop, side, rank, kickoff) => {
    const game = games[p.game_id];
    const origin = board.games.find(g => g.id === p.game_id);
    if (!origin || !game || game.id !== origin.id || !p.id || !stats.has(prop.key)
        || !["dk","sleeper"].includes(prop.line_from) || !Number.isFinite(prop.line)
        || !Number.isFinite(prop.adj) || !["over","under"].includes(side)) return;
    const key = JSON.stringify([p.game_id, p.id, prop.key, side, prop.line_from, prop.line]);
    if (seen.has(key)) return;
    seen.add(key);
    const status = injury(p);
    const time = Date.parse(origin.kickoff);
    const pre = origin.state === "pre" && game.state === "pre" && !game.completed
      && time === Date.parse(game.kickoff) && time === Date.parse(kickoff) && time > now;
    const unavailable = status.news?.inactive || /^(out|inactive|ir|injured reserve|suspended|pup)$/i.test(status.status || "");
    result.push({ key, id: p.id, game: p.game_id, name: p.name, team: p.team, opp: p.opp,
      category: prop.key, stat: board.categories[prop.key].label, line: prop.line, book: prop.line_from, point: prop.adj,
      side, rank, kickoff: origin.kickoff, status: status.news?.inactive ? "Inactive" : status.status,
      eligible: Boolean(pre && !unavailable) });
  };
  for (const side of ["over","under"]) {
    (rankings[side] || []).forEach((pick,i) => {
      const p = board.players.find(x => x.id === pick.player_id && x.game_id === pick.game_id);
      if (p && pick.direction === side && (!pick.product || pick.product === "reference_point")) {
        add(p, pick, side, i+1, pick.kickoff_utc);
      }
    });
  }
  for (const p of board.players) {
    for (const prop of p.props || []) {
      if (prop.lean === "over" || prop.lean === "under") add(p, prop, prop.lean, null, board.games.find(g => g.id === p.game_id)?.kickoff);
    }
  }
  return result;
}

function builderSummary(legs, size, mode, available) {
  const games = new Set(legs.map(r => r.game)).size;
  const sides = new Set(legs.map(r => r.side));
  const issues = [];
  if (legs.length > size) issues.push("Remove " + (legs.length - size) + " to fit this size.");
  if (legs.some(r => !available.has(r.key))) issues.push("A saved leg is no longer eligible in this view. Remove it to continue.");
  if (mode === "mixed" && sides.size < 2) issues.push("Mixed needs both an Over and an Under.");
  if (mode !== "mixed" && legs.some(r => r.side !== mode)) issues.push("Remove legs from the other side or choose Mixed.");
  if (new Set(legs.map(r => r.id)).size !== legs.length) issues.push("Use each player once.");
  return { games, issues, complete: !issues.length && legs.length === size };
}

// A descriptive view of a single saved offer. Never modify rankings or drafts.
function researchRound(value, digits) {
  // toFixed handles binary approximations, but exact decimal midpoints need ties to even.
  const abs = Math.abs(value), scale = 10 ** digits;
  let rounded = Number(abs.toFixed(digits));
  if (Number.isInteger(abs * 2 ** (digits + 1)) && !Number.isInteger(abs * 2 ** digits)
      && Math.round(rounded * scale) % 2) rounded = (Math.round(rounded * scale) - 1) / scale;
  return Math.sign(value) * rounded;
}
function researchLens(board, row) {
  const players = board.players.filter(p => p.id === row.id && p.game_id === row.game);
  if (players.length !== 1 || board.execution_model?.matchup_strength !== 1 ||
      board.execution_model.model !== "sleeper-matchup-classic-verified-history-v3") return null;
  const p = players[0], props = p.props || [];
  const match = props.filter(x => x.key === row.category);
  if (match.length !== 1) return null;
  const x = match[0], base = x.forecast_base, margin = board.categories[x.key]?.lean;
  if (x.line !== row.line || x.line_from !== row.book || x.adj !== row.point || x.lean !== row.side ||
      ![row.line, x.adj, base, x.mf, margin].every(Number.isFinite) || x.mf < .75 || x.mf > 1.25 ||
      !["provider_projection","qualified_history_average"].includes(x.forecast_base_source) ||
      researchRound(base * x.mf, 2) !== x.adj) return null;
  const points = [0,.5,1].map(alpha => {
    const value = researchRound(base * researchRound(1 + alpha * (x.mf - 1), 3), 2);
    return { value, lean: Math.abs(value-row.line) <= margin ? "Pass" : value > row.line ? "Over" : "Under" };
  });
  const history = prop => {
    const values = new Map();
    for (const v of prop?.values || []) {
      if (v.s !== board.season || !Number.isInteger(v.w) || v.w < 1 || v.w >= board.week ||
          !v.opp || !Number.isFinite(v.v)) continue;
      if (values.has(v.w)) return new Map();
      values.set(v.w, v);
    }
    return values;
  };
  const h = history(x), stats = [...h.values()];
  const view = { points, source: x.forecast_base_source === "provider_projection" ? "Provider" : "History",
    n: h.size, above: stats.filter(v => v.v > row.line).length, below: stats.filter(v => v.v < row.line).length,
    peers: Number.isInteger(x.mf_n) && x.mf_n >= 0 ? x.mf_n : null, factor: x.mf };
  const key = ({pass_cmp:"pass_att", pass_yd:"pass_att", rush_yd:"rush_att", rec_yd:"rec"})[x.key];
  const labels = {pass_att:"pass attempts", rush_att:"carries", rec:"catches"};
  if (Object.hasOwn(labels,x.key)) {
    view.volume = {direct:true, label:labels[x.key], threshold:Math.floor(row.line)+1,
      samples:stats.filter(v => Number.isInteger(v.v) && v.v >= 0)
        .map(v => ({week:v.w, opp:v.opp, count:v.v, actual:v.v}))};
  }
  if (!key) return view;
  view.volume = {direct:false, label:labels[key], threshold:null, samples:[]};
  const drivers = props.filter(v => v.key === key);
  if (drivers.length !== 1) return view;
  const driver = drivers[0], dh = history(driver);
  let count = 0, total = 0, volume = 0;
  for (const v of stats) {
    const a = dh.get(v.w);
    if (!a || a.opp !== v.opp || !Number.isInteger(a.v) || a.v < 0 ||
        (a.v === 0 && v.v !== 0) || (x.key === "pass_cmp" && (v.v < 0 || v.v > a.v))) continue;
    if (Number.isInteger(v.v)) view.volume.samples.push({week:v.w, opp:v.opp, count:a.v, actual:v.v});
    total += v.v;
    volume += a.v;
    count++;
  }
  if (count < 3 || volume <= 0 || total <= 0) return view;
  const rate = total / volume, target = Math.floor(row.line) + 1;
  view.load = { count, target, rate, avg: volume/count, required: Math.ceil(target * volume / total),
    unit: key === "pass_att" ? "passes" : key === "rush_att" ? "carries" : "catches",
    provider: driver.forecast_base_source === "provider_projection" && Number.isFinite(driver.forecast_base) ? driver.forecast_base : null };
  if (view.volume.samples.length === count) view.volume.threshold = view.load.required;
  return view;
}
// Descriptive replay of observed counts only. Never rank by these frequencies.
function volumeHistory(view, row) {
  const a = view.volume;
  if (!a) return "";
  if (a.samples.length < 3) return "<small>Fewer than three comparable workload observations. No workload chart.</small>";
  const recent = a.samples.slice().sort((x,y) => x.week-y.week).slice(-5);
  const peak = Math.max(1,...recent.map(v => v.count));
  const above = recent.filter(v => v.actual > row.line).length;
  const reached = recent.filter(v => v.count >= a.threshold).length;
  const scale = Math.max(peak,a.threshold || 0);
  const prompt = a.direct ? "Count needed to clear the saved line" : "Volume at the prior rate";
  return `<section class="rh-volume" aria-label="Recent workload">
    <div><b>Recent ${a.label}</b><small>Last ${recent.length} known · oldest first</small></div>
    ${a.threshold != null ? `<p>${prompt} · <b>${a.threshold}</b></p>` : ""}
    <div class="rh-chart">${recent.map(v => `<div class="rh-week">
      <span>W${v.week} · ${esc(v.opp)}</span>
      <span class="rh-track" aria-hidden="true"><i style="width:${100*v.count/scale}%"></i>${a.threshold != null ? `<em style="left:${100*a.threshold/scale}%"></em>` : ""}</span>
      <b>${v.count}</b></div>`).join("")}</div>
    <p>${!a.direct && a.threshold != null ? `Reached the volume marker in <b>${reached}/${recent.length}</b> games. ` : ""}Finished above ${row.line} ${esc(row.stat.toLowerCase())} in <b>${above}/${recent.length}</b>.</p>
    <small>${a.label === "catches" ? "Catches exclude incomplete targets. " : ""}These are past counts. Win probability is unverified.</small>
  </section>`;
}

function researchComparisonCard(board, r) {
  if (!r) return "";
  const v = researchLens(board,r);
  if (!v) return "<p>Matching forecast inputs unavailable for this saved selection.</p>";
  const a = v.load;
  const player = board.players.find(p => p.id === r.id && p.game_id === r.game);
  const prop = player.props.find(x => x.key === r.category);
  return `<p><b>${esc(r.name)} · ${r.side === "under" ? "Under" : "Over"} ${esc(r.line)} ${esc(r.stat)}</b><small>${esc(r.team)} vs ${esc(r.opp)} · ${esc(LINE_FROM[r.book])} · ${r.eligible ? "Saved pregame line" : "Replay only"}</small></p>
    <div class="rl-grid">${v.points.map((t,i) => `<div><small>${[v.source,"Half","Full"][i]}</small><b>${t.value.toFixed(2)}</b>${t.lean}</div>`).join("")}</div>
    <small>Matchup ×${v.factor.toFixed(3)} · ${v.peers === null ? "Peer count unknown" : v.peers === 0 ? "No peer observations" : v.peers + " peer observations"}</small>
    <p>${v.n ? `At this line in ${v.n} prior games with known stats · ${v.above} above, ${v.below} below, ${v.n-v.above-v.below} equal.` : "No qualified prior games."}</p>
    ${a ? `<div class="rl-load"><b>What would clear the line?</b><p>At the prior rate, ${a.target} ${esc(r.stat.toLowerCase())} would take about <b>${a.required} ${a.unit}</b>.</p>
      <small>Prior average ${a.avg.toFixed(1)} ${a.unit} · Provider ${a.provider == null ? "unavailable" : a.provider.toFixed(2)}</small>
      <small>${a.count} paired games · ${r.category === "pass_cmp" ? (100*a.rate).toFixed(1)+"% completions" : a.rate.toFixed(2)+" yards per "+(a.unit === "catches" ? "catch" : a.unit === "passes" ? "pass attempt" : "carry")}</small></div>` : ""}
    ${pointSupportCard(board,player,prop,v,2)}
    ${evidenceStrip(board,r,v)}
    ${volumeHistory(v,r)}
    <small>Same saved line and margins at three matchup strengths. Only Full powers the current board. Prior rates are descriptive. Actual volume and efficiency can change.</small>`;
}

// Snapshot comparison only. Never carries started slots or changes the published ranking.
// Astra uses the existing research eligibility and public board only.
function astraGroups(rows, size, count, cap, gameCap=cap) {
  const groups = [], players = new Map(), games = new Map();
  const hits = (m,k) => m.get(k) || 0;
  function visit(start, legs) {
    if (legs.length === size) {
      groups.push(legs);
      for (const r of legs) {
        players.set(r.player_id,hits(players,r.player_id)+1);
        games.set(r.game_id,hits(games,r.game_id)+1);
      }
      return;
    }
    for (let i=start; i<=rows.length-size+legs.length && groups.length<count; i++) {
      const r = rows[i];
      if (legs.some(x => x.player_id===r.player_id || x.game_id===r.game_id)) continue;
      const next = [...legs,r];
      if (next.every(x => hits(players,x.player_id)<cap && hits(games,x.game_id)<gameCap)) visit(i+1,next);
    }
  }
  visit(0,[]);
  return {groups,players,games};
}

// Astra v1 • public aggregate results only. No live residual pool is inferred.
function astraArchive() {
  return [{"C01":"Passing attempts","C02":"Completions","C03":"Passing yards","C04":"Passing touchdowns","C05":"Interceptions","C06":"Completion percentage","C07":"Passer rating","C08":"QB sacks taken","C09":"Longest completion","C10":"Rushing attempts","C11":"Rushing yards","C12":"First rush yards","C13":"First five rush yards","C14":"Longest rush","C15":"Receptions","C16":"Receiving yards","C17":"Rush + receiving yards","C18":"Anytime offensive TD","C19":"Individual punts","C20":"Punts inside 20","C21":"Field goals made","C22":"Kicking points","C23":"Exact-chart PPR","A01":"Historical evidence preservation","A02":"Scientific transparency","A03":"Chronological leakage safeguards","A04":"Historical statistical reconstruction","A05":"Reproducibility infrastructure","A06":"Automated regression testing","A07":"Historical grading accuracy","A08":"Player identity matching","A09":"Game-environment forecasting","A10":"RB workload forecasting","A11":"Receiving workload forecasting","A12":"Opportunity allocation","A13":"Defensive matchup modeling","A14":"Player efficiency forecasting","A15":"Injury and absence intelligence","A16":"News availability and timing","A17":"Weather intelligence","A18":"Offensive-line intelligence","A19":"Coaching and playcalling changes","A20":"Individual statistical distributions","A21":"Exact-threshold probability calibration","A22":"High-confidence Over identification","A23":"High-confidence Under identification","A24":"Identifying strongest three picks","A25":"Identifying strongest six picks","A26":"Failure prediction","A27":"Correlated outcome modeling","A28":"Automatic parlay construction","A29":"PrizePicks-specific integration","A30":"Market price intelligence","A31":"Verified positive expected value","A32":"Verified long-term profitability","A33":"Website and GitHub operations","A34":"Storage and continuity"},[["pass_att","Team volume and passer share","5946","6838","8.727800201816347","8.375638963207184","9.415329092587951","8.758549075709942"],["pass_cmp","Completion conversion","5946","6838","5.955516313488059","5.717288907745503","6.571639778256397","6.028889868852809"],["pass_yd","Passing yard output","5946","6838","70.9282711066263","68.52916259890995","78.40761373754337","72.3148563439425"],["pass_td","Passing touchdowns","5946","6838","0.8857214934409687","0.8933994231168387","0.9805834142517039","0.9184462017095754"],["pass_int","Interceptions thrown","5946","6838","0.6715438950554995","0.7010236387692621","0.7108431931990927","0.679145498932897"],["cmp_pct","Completion percentage","1820","2317","9.44278902163184","9.5001403978739","9.13617752651735","9.390492011083255"],["rating","Passer rating","1555","1959","21.62832797427653","21.040983668959854","21.019834488901914","21.605505018829007"],["sacks","QB sacks taken","1826","2325","1.3696604600219058","1.3658766918957246","1.3755133162886637","1.3752644565234267"],["long_cmp","Longest QB completion","1724","2207","12.29292343387471","12.217263370684242","11.920560053123525","12.391669294005249"],["rush_att","Credited carries","12667","14738","4.049064498302676","3.8953758300892627","5.861075147412472","4.1981042714953745"],["rush_yd","Rushing yard output","18611","21574","18.769383697813122","18.644460724170706","24.181001021583153","19.360334497013298"],["first","First rush yards","5851","8047","3.7276533925824644","3.932224682141825","3.667327073240776","3.745406219978216"],["five","First five rushing yards","2459","3204","9.612037413582756","9.921829224059499","9.410577219769166","9.604954756714966"],["long_rush","Longest rush","5851","8047","6.756280977610665","7.158581297868481","7.230276985588442","6.873368375371379"],["rec","Catches","45474","52528","1.392455029247482","1.3871252701589243","1.7959567942725376","1.44731734297567"],["rec_yd","Receiving yard output","45466","52520","18.099140016715786","18.29375910397012","22.735681296490036","18.837108586599985"],["rush_rec_yd","Combined production","34230","39559","24.8962459830558","24.79030962483727","31.739532916633372","25.8590334379969"],["anytime_td","Offensive rush or receiving TD occurrence","45474","52528","0.16505326833147657","0.1629982396203285","0.16566785277912857","0.16573711618283662"],["punts","Named punts","1704","1950","1.4421948356807512","1.4243684321396894","1.4133237490995987","1.4477831978608926"],["inside20","Punts inside 20","1704","1950","0.9589201877934272","0.9700716109918318","0.9670915769256834","0.9545900670131076"],["fg","Field goals made","1703","1994","1.034351145038168","1.027823002936046","0.9926063831394157","1.0246559905159658"],["kicking_points","Kicking points","1703","1994","3.1732237228420432","3.060585039194248","2.9487818903149963","3.13095318065834"],["fpts","Exact PPR under specified chart","0","0","","","",""]],{"native":[[16,8,0,19,24,8],[[[],[[2,0,0],[1,1,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[1,1,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[2,0,0],[1,1,0],[2,0,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[0,2,0],[1,1,0],[0,2,0],[1,1,0]],[[1,1,0],[2,0,0],[2,0,0],[1,1,0],[1,1,0]],[[2,0,0],[1,1,0],[2,0,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]]],[[],[[2,1,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[1,2,0],[2,1,0],[2,1,0],[2,1,0],[1,2,0]],[[2,1,0],[1,2,0],[2,1,0],[2,1,0],[1,2,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[1,2,0],[2,1,0],[1,2,0],[2,1,0],[2,1,0]],[[2,1,0],[2,1,0],[1,2,0],[1,2,0],[1,2,0]],[[2,1,0],[3,0,0],[3,0,0],[2,1,0],[3,0,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]]],[[],[[3,1,0],[3,1,0],[3,1,0],[3,1,0],[3,1,0]],[[2,2,0],[2,2,0],[2,2,0],[1,3,0],[1,2,1]],[[2,2,0],[3,1,0],[3,1,0],[2,2,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]],[[2,2,0],[1,3,0],[2,2,0],[2,2,0],[2,2,0]],[[3,1,0],[2,2,0],[2,2,0],[2,2,0],[2,2,0]],[[3,1,0],[3,1,0],[2,2,0],[3,1,0],[2,2,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]]],[[],[[4,1,0],[4,1,0],[4,1,0],[4,1,0],[4,1,0]],[[3,2,0],[2,3,0],[2,2,1],[2,3,0],[3,2,0]],[[3,2,0],[3,2,0],[2,3,0],[3,2,0],[2,3,0]],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[2,3,0],[3,2,0],[3,2,0],[2,3,0],[2,3,0]],[[3,2,0],[3,2,0],[3,2,0],[3,2,0],[4,1,0]],[[4,1,0],[4,1,0],[3,2,0],[3,2,0],[4,1,0]],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[4,1,0]]],[[],[[5,1,0],[5,1,0],[5,1,0],[5,1,0],[5,1,0]],[[3,3,0],[3,2,1],[3,3,0],[4,2,0],[2,3,1]],[[4,2,0],[3,3,0],[4,2,0],[3,3,0],[3,3,0]],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[6,0,0]],[[3,3,0],[3,3,0],[4,2,0],[3,3,0],[4,2,0]],[[3,3,0],[3,3,0],[3,3,0],[4,2,0],[4,2,0]],[[5,1,0],[4,2,0],[4,2,0],[4,2,0],[3,3,0]],[[6,0,0],[6,0,0],[6,0,0],[5,1,0],[6,0,0]]]]],"rank_half":[[19,5,0,18,24,8],[[[],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[1,1,0],[1,1,0],[0,2,0],[1,1,0]],[[2,0,0],[1,1,0],[1,1,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[0,2,0],[1,1,0],[1,1,0],[0,2,0],[0,2,0]],[[2,0,0],[2,0,0],[2,0,0],[1,1,0],[1,1,0]],[[2,0,0],[1,1,0],[2,0,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]]],[[],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[2,1,0]],[[2,1,0],[2,1,0],[1,2,0],[2,1,0],[1,2,0]],[[2,1,0],[2,1,0],[2,1,0],[3,0,0],[3,0,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[1,2,0],[1,2,0],[0,3,0],[0,3,0],[1,2,0]],[[3,0,0],[3,0,0],[2,1,0],[2,1,0],[3,0,0]],[[2,1,0],[3,0,0],[2,1,0],[3,0,0],[3,0,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[2,1,0]]],[[],[[4,0,0],[4,0,0],[4,0,0],[3,1,0],[4,0,0]],[[3,1,0],[2,2,0],[3,1,0],[2,2,0],[2,1,1]],[[2,2,0],[2,2,0],[3,1,0],[3,1,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]],[[2,2,0],[1,3,0],[1,3,0],[2,2,0],[2,2,0]],[[4,0,0],[3,1,0],[3,1,0],[4,0,0],[3,1,0]],[[3,1,0],[2,2,0],[3,1,0],[3,1,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[3,1,0],[4,0,0]]],[[],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[3,2,0],[3,2,0],[3,1,1],[4,1,0],[3,2,0]],[[2,3,0],[3,2,0],[3,2,0],[2,3,0],[3,2,0]],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[2,3,0],[2,3,0],[3,2,0],[3,2,0],[2,3,0]],[[4,1,0],[4,1,0],[5,0,0],[4,1,0],[4,1,0]],[[3,2,0],[4,1,0],[4,1,0],[3,2,0],[3,2,0]],[[5,0,0],[5,0,0],[4,1,0],[5,0,0],[5,0,0]]],[[],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[6,0,0]],[[3,3,0],[3,2,1],[4,2,0],[3,3,0],[3,2,1]],[[3,3,0],[3,3,0],[2,4,0],[3,3,0],[3,3,0]],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[6,0,0]],[[3,3,0],[3,3,0],[3,3,0],[3,3,0],[4,2,0]],[[4,2,0],[5,1,0],[4,2,0],[4,2,0],[4,2,0]],[[4,2,0],[4,2,0],[5,1,0],[4,2,0],[5,1,0]],[[6,0,0],[5,1,0],[6,0,0],[6,0,0],[5,1,0]]]]],"rank_full":[[20,4,0,19,24,8],[[[],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[1,1,0],[1,1,0],[0,2,0],[1,1,0]],[[1,1,0],[2,0,0],[1,1,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[0,2,0],[1,1,0],[0,2,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[1,1,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[1,1,0]]],[[],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[2,1,0],[2,1,0],[1,2,0],[2,1,0],[1,2,0]],[[2,1,0],[1,2,0],[1,2,0],[2,1,0],[2,1,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[1,2,0],[0,3,0],[1,2,0],[1,2,0],[1,2,0]],[[3,0,0],[2,1,0],[2,1,0],[2,1,0],[3,0,0]],[[3,0,0],[2,1,0],[2,1,0],[3,0,0],[3,0,0]],[[3,0,0],[3,0,0],[3,0,0],[2,1,0],[3,0,0]]],[[],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]],[[3,1,0],[2,2,0],[2,2,0],[2,1,1],[3,1,0]],[[2,2,0],[2,2,0],[3,1,0],[3,1,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]],[[1,3,0],[2,2,0],[2,2,0],[2,2,0],[1,3,0]],[[3,1,0],[3,1,0],[3,1,0],[4,0,0],[4,0,0]],[[3,1,0],[3,1,0],[4,0,0],[4,0,0],[2,2,0]],[[4,0,0],[4,0,0],[3,1,0],[4,0,0],[4,0,0]]],[[],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[4,1,0]],[[3,2,0],[3,2,0],[3,1,1],[4,1,0],[3,2,0]],[[2,3,0],[3,2,0],[3,2,0],[3,2,0],[2,3,0]],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[2,3,0],[2,3,0],[2,3,0],[3,2,0],[3,2,0]],[[3,2,0],[3,2,0],[4,1,0],[4,1,0],[3,2,0]],[[3,2,0],[4,1,0],[4,1,0],[4,1,0],[4,1,0]],[[4,1,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]]],[[],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[6,0,0]],[[3,3,0],[3,2,1],[4,2,0],[3,3,0],[3,2,1]],[[3,3,0],[3,3,0],[3,3,0],[2,4,0],[4,2,0]],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[6,0,0]],[[3,3,0],[3,3,0],[3,3,0],[4,2,0],[3,3,0]],[[3,3,0],[4,2,0],[4,2,0],[3,3,0],[4,2,0]],[[4,2,0],[4,2,0],[5,1,0],[5,1,0],[4,2,0]],[[5,1,0],[5,1,0],[5,1,0],[5,1,0],[6,0,0]]]]],"raw_strict":[[21,3,0,19,24,8],[[[[1,1,0],[1,1,0],[1,1,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[1,1,0]],[[1,1,0],[1,1,0],[0,2,0],[0,2,0],[0,1,1]],[[2,0,0],[2,0,0],[1,1,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[1,1,0],[0,2,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[1,1,0],[2,0,0]],[[2,0,0],[1,1,0],[1,1,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]]],[[],[[3,0,0],[3,0,0],[3,0,0],[2,1,0],[3,0,0]],[[2,1,0],[1,2,0],[1,2,0],[1,1,1],[2,1,0]],[[3,0,0],[2,1,0],[2,1,0],[3,0,0],[2,1,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[2,1,0],[1,2,0],[2,1,0],[2,1,0],[1,2,0]],[[3,0,0],[3,0,0],[2,1,0],[3,0,0],[3,0,0]],[[2,1,0],[2,1,0],[2,1,0],[3,0,0],[2,1,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[2,1,0]]],[[],[[4,0,0],[4,0,0],[3,1,0],[4,0,0],[3,1,0]],[[2,2,0],[2,2,0],[2,1,1],[3,1,0],[2,2,0]],[[3,1,0],[3,1,0],[4,0,0],[3,1,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[3,1,0]],[[2,2,0],[3,1,0],[3,1,0],[2,2,0],[3,1,0]],[[4,0,0],[3,1,0],[4,0,0],[4,0,0],[4,0,0]],[[2,2,0],[2,2,0],[3,1,0],[2,2,0],[3,1,0]],[[4,0,0],[3,1,0],[4,0,0],[4,0,0],[3,1,0]]],[[],[[5,0,0],[5,0,0],[4,1,0],[5,0,0],[5,0,0]],[[2,3,0],[2,2,1],[3,2,0],[2,3,0],[3,2,0]],[],[[5,0,0],[4,1,0],[5,0,0],[5,0,0],[4,1,0]],[[3,2,0],[3,2,0],[2,3,0],[3,2,0],[4,1,0]],[[4,1,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[2,3,0],[3,2,0],[3,2,0],[2,3,0],[3,2,0]],[[4,1,0],[5,0,0],[4,1,0],[4,1,0],[4,1,0]]],[[],[],[[2,3,1],[3,3,0],[2,4,0],[3,3,0],[3,2,1]],[],[],[],[[5,1,0],[5,1,0],[5,1,0],[4,2,0],[6,0,0]],[[3,3,0],[3,3,0],[2,4,0],[3,3,0],[4,2,0]],[[5,1,0],[4,2,0],[5,1,0],[5,1,0],[4,2,0]]]]],"free":[[22,2,0,19,22,8],[[[[1,1,0],[1,1,0],[2,0,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[1,1,0]],[[1,1,0],[1,1,0],[0,2,0],[0,2,0],[0,1,1]],[[2,0,0],[2,0,0],[1,1,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]],[[1,1,0],[1,1,0],[0,2,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[1,1,0],[2,0,0]],[[2,0,0],[2,0,0],[1,1,0],[1,1,0],[1,1,0]],[[2,0,0],[2,0,0],[2,0,0],[2,0,0],[2,0,0]]],[[],[[3,0,0],[3,0,0],[3,0,0],[2,1,0],[3,0,0]],[[2,1,0],[1,2,0],[1,2,0],[1,1,1],[2,1,0]],[[3,0,0],[2,1,0],[2,1,0],[3,0,0],[2,1,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]],[[2,1,0],[1,2,0],[2,1,0],[2,1,0],[2,1,0]],[[3,0,0],[3,0,0],[2,1,0],[3,0,0],[3,0,0]],[[3,0,0],[2,1,0],[2,1,0],[2,1,0],[3,0,0]],[[3,0,0],[3,0,0],[3,0,0],[3,0,0],[3,0,0]]],[[],[[4,0,0],[4,0,0],[3,1,0],[4,0,0],[3,1,0]],[[2,2,0],[2,2,0],[2,1,1],[3,1,0],[2,2,0]],[[3,1,0],[3,1,0],[4,0,0],[3,1,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[4,0,0]],[[2,2,0],[3,1,0],[3,1,0],[3,1,0],[2,2,0]],[[4,0,0],[3,1,0],[4,0,0],[4,0,0],[4,0,0]],[[3,1,0],[3,1,0],[3,1,0],[4,0,0],[3,1,0]],[[4,0,0],[4,0,0],[4,0,0],[4,0,0],[3,1,0]]],[[],[[5,0,0],[4,1,0],[5,0,0],[4,1,0],[5,0,0]],[[2,3,0],[2,2,1],[3,2,0],[2,3,0],[3,2,0]],[],[[5,0,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[3,2,0],[3,2,0],[3,2,0],[2,3,0],[3,2,0]],[[4,1,0],[5,0,0],[5,0,0],[5,0,0],[5,0,0]],[[3,2,0],[3,2,0],[4,1,0],[3,2,0],[4,1,0]],[[5,0,0],[5,0,0],[5,0,0],[4,1,0],[5,0,0]]],[[],[[5,1,0],[6,0,0],[5,1,0],[6,0,0],[6,0,0]],[[2,3,1],[3,3,0],[2,4,0],[3,3,0],[2,4,0]],[],[[6,0,0],[6,0,0],[6,0,0],[6,0,0],[5,1,0]],[[4,2,0],[4,2,0],[3,3,0],[4,2,0],[4,2,0]],[[5,1,0],[5,1,0],[5,1,0],[5,1,0],[5,1,0]],[[3,3,0],[4,2,0],[3,3,0],[4,2,0],[3,3,0]],[[6,0,0],[6,0,0],[5,1,0],[6,0,0],[6,0,0]]]]]}];
}

function astraEvidenceValid(board, prop) {
  const counts = ["pass_att","pass_cmp","pass_td","pass_int","rush_att","rec"];
  if (!Number.isInteger(board?.week) || board.week<1 || board.week>18 || !Number.isInteger(board.season) || !Array.isArray(prop?.values) || !prop.n || prop.values.length !== prop.n) return false;
  const weeks = new Set();
  let over = 0;
  for (const v of prop.values) {
    if (!v || v.dnp || v.s !== board.season || !Number.isInteger(v.w) ||
        v.w < 1 || v.w >= board.week || !v.opp || !Number.isFinite(v.v) ||
        weeks.has(v.w) || (["rush_yd","pass_yd","rec_yd","rush_rec_yd"].includes(prop.key) && !Number.isInteger(v.v)) || (counts.includes(prop.key) && (!Number.isInteger(v.v) || v.v < 0))) return false;
    weeks.add(v.w);
    if (v.v > prop.line) over++;
  }
  return !Number.isFinite(prop.line) || over === prop.over;
}

// Display scope only. Legacy RS1 and saved manual comparisons still use researchLens directly.
function astraDisplayLens(board,row) {
  const matches = board.players.filter(p => p.id===row.id && p.game_id===row.game);
  if (matches.length!==1 || !Array.isArray(matches[0].props)) return null;
  const player = matches[0];
  const driver = ({pass_cmp:"pass_att", pass_yd:"pass_att", rush_yd:"rush_att", rec_yd:"rec"})[row.category];
  const props = player.props.map(x => {
    if (!x || (x.key!==row.category && x.key!==driver)) return x;
    // Legacy arithmetic-only rows have no count metadata. Do not use them as workload samples.
    if (!astraEvidenceValid(board,x)) return {...x,values:[]};
    return x;
  });
  if (props.some(x=>!x)) return null;
  return researchLens({...board,players:[{...player,props}]},row);
}

function astraProof(board,p,r,algorithm,condition) {
  if(!p)return "<small>Missing player identity · withheld</small>";
  const key=r.category||r.key, side=r.side||r.direction, book=r.book||r.line_from;
  const props=(p.props||[]).filter(x=>x.key===key && x.line===r.line && x.line_from===book);
  if(props.length!==1 || !["over","under"].includes(side)) return "<small>Historical binding unavailable · withheld</small>";
  const x=props[0], sign=side==="over"?1:-1;
  if (!astraSourceCheck(board,p,x)) return "<small>Conflicting or unavailable projection, role or direction · withheld</small>";
  const lens=astraDisplayLens(board,{id:p.id,game:p.game_id,category:key,point:x.adj,side:x.lean,line:x.line,book});
  const past=(Array.isArray(x.values)?x.values:[]).filter(v=>v && !v.dnp && v.s===board.season && Number.isInteger(v.w) &&
    v.w>0 && v.w<board.week && v.opp && Number.isFinite(v.v)).sort((a,b)=>a.w-b.w);
  const complete=astraEvidenceValid(board,x) && x.values.length===x.n && past.length===x.n && new Set(past.map(v=>v.w)).size===past.length &&
    past.filter(v=>v.v>r.line).length===x.over;
  const h=complete?astraHistory(past,board.season,board.week,key):null;
  const tally=l=>[1,-1,0].map(s=>past.filter(v=>Math.sign((v.v-l)*sign)===s).length).join("/");
  const pts=lens?.points.map(t=>t.value);
  const warnings=[];
  if(!complete || past.length<5) warnings.push("Limited or inconsistent history");
  if(pts && (pts[0]-r.line)*sign<=0) warnings.push("Baseline does not back this side");
  if(pts && pts.some(t=>(t-r.line)*sign<=1)) warnings.push("At least one strength fails a one-unit stress");
  if(complete && past.length>=3 && (past.slice(-3).reduce((s,v)=>s+v.v,0)/3-r.line)*sign<0)
    warnings.push("Last three recorded results lean the other way");
  const age=Date.now()-Date.parse(board.generated_at);
  const stamp=age>=0&&age<129600000?"Saved snapshot":"Stale or unknown clock";
  const status=r.status||p.injury||"No status supplied";
  const policy=selectedRankingPolicy(board);
  const rule=policy.categories[key];
  return `<details class="astra-proof"><summary>Method & evidence · ${warnings.length} flags</summary>
    <p>${esc(board.categories[key]?.label||key)} · ${esc(side)} ${esc(r.line)} · ${esc(LINE_FROM[book]||book||"Internal")} · ${esc(p.name)}</p>
    <p>${esc(algorithm)} · ${esc(condition)}<br>${esc(board.execution_model?.model||"Unknown execution")}
    · ${esc(r.model_version||r.forecast_source||"Board baseline")}</p>
    <p>Provider ${x.forecast_base_source==="provider_projection"?esc(x.forecast_base):"unavailable"} · ${esc(lens?.source||"Unbound")} base / half / full ${pts?pts.join(" / "):"unavailable"} · display ${esc(r.point??r.adj??"unknown")}</p>
    <p>Season-only controls · ${h?"median "+h.median.toFixed(2)+" (last "+Math.min(h.n,10)+"), weighted "+h.recent.toFixed(2)+" (n="+h.n+")":"insufficient history"}. Multi-season, position and same-team forecasts require a separate history feed.</p>
    <p>Past hits / misses / ties at this line · ${complete&&past.length?tally(r.line)+" · 1 player, "+past.length+" weeks, distinct game IDs unverified. At −1: "+tally(r.line-1)+" · +1: "+tally(r.line+1):"unavailable"}. These were not prior selections. Decision accuracy and unique method populations unavailable for this exact pick.</p>
    <p>Role · ${esc(p.games_this_season??"?")} games · snap share ${esc(p.snap_share??"?")} · ${esc(status)}. Participation unconfirmed.
    ${rule?`<br>Gap policy · ${esc(policy.version)}. Minimums: ${policy.minimum_games} games, snap share ${policy.minimum_snap_share}, projected PPR ${policy.minimum_projected_ppr[p.pos]}, line ${rule.minimum_line}. Gap must exceed ${rule.lean} and reach ${policy.minimum_score} after dividing by ${rule.scale}. Projection / line within ${policy.projection_line_ratio.join("–")}. Manual drafts need not pass.`:"Gap rule unavailable."}</p>
    <p>${esc(stamp)} · ${esc(board.generated_at||"undated")} · provider quote clock unavailable.</p>
    <p>Diagnostics only · ${warnings.join(" · ")||"No tested contradiction"}. No validated veto, live price, prospective confirmation or independent qualification. Specialized membership unverified.</p></details>`;
}

function astraBenchmarks(key) {
  const record = {"rec":[833,809,156,131,1.6788381,1.7126082,1.6768232,1.6788381],"rec_yd":[758,734,146,131,25.7860763,25.4673025,25.4132698,25.4673025],"pass_yd":[232,231,44,130,59.2686147,58.0411255,58.1267316,60.3655844],"pass_td":[232,231,44,130,0.9741991,1.0194805,0.9880519,0.9741991],"pass_cmp":[231,230,44,130,4.7233043,4.6652174,4.6593043,4.6652174],"pass_att":[231,230,44,130,6.5276087,6.4695652,6.4594565,6.4695652],"pass_int":[212,212,44,122,0.7311792,0.75,0.7350236,0.7311792],"rush_yd":[278,274,54,125,24.4739051,22.8978102,23.4565511,22.8978102],"rush_att":[193,190,34,119,4.4201579,4.0736842,4.1454474,4.0736842],"rush_rec_yd":[189,185,40,111,31.5756216,30.7756757,30.9842432,30.7756757]}[key];
  if (!record) return "";
  const [listed, graded, players, games, provider, line, midpoint, earlier] = record;
  const values = [["Provider",provider],["Archived line",line],["Midpoint",midpoint],["Earlier leader",earlier]];
  return `<div class="astra-line-check"><strong>At archived lines · 2026 W8–16</strong>
    <p>${graded} of ${listed} eligible graded, ${listed-graded} unresolved · ${players} players, ${games} games.</p>
    <p>Mean absolute error in stat units. Lower is better.</p>
    <dl>${values.map(([name,value])=>`<dt>${name}</dt><dd>${value.toFixed(3)}</dd>`).join("")}</dl>
    <small>The earlier leader uses the lower cumulative error through the previous week, starting with W5. Ties use the midpoint. Matching the line gives no direction. No weekly selection rule cleared the comparison tests. Source timing is unverified. Historical research only.</small></div>`;
}

function astraSourceCheck(board,p,x) {
  if (!p || !x || !Number.isInteger(board.season) || !Number.isInteger(board.week) ||
      board.week<1 || board.week>18 || !Number.isFinite(p.snap_share) || p.snap_share<0 || p.snap_share>1) return false;
  const margin=board.categories?.[x.key]?.lean;
  if (!Number.isFinite(margin) || margin<0 || !Number.isFinite(x.adj) || !Number.isFinite(x.line)) return false;
  const diff=x.adj-x.line;
  if (x.lean !== (diff>margin ? "over" : diff < -margin ? "under" : null)) return false;
  if (x.forecast_base_source==="provider_projection") {
    return Number.isFinite(x.proj) && x.proj===x.forecast_base;
  }
  return x.forecast_base_source==="qualified_history_average" && x.proj===null &&
    astraEvidenceValid(board,x) && x.n>=2 &&
    Math.abs(x.values.reduce((sum,v)=>sum+v.v,0)/x.n - x.forecast_base)<1e-9;
}

function astraReview() {
  const [areas,rows]=astraArchive();
  return `<details class="rl-card" id="astra-results"><summary>Historical Builder · compare methods</summary>
  <p>DraftKings Unders · 2026 W8–16 · exposed research. W8 coverage varies by method and size. The matched window is W9–16. Late sources in W13–15 and stale W16 limit interpretation. Overlapping groups share outcomes. Statistical grades only.</p>
  <div class="rb-controls"><label>Ranking<select id="ar-method"><option value="native">Original Builder</option><option value="rank_half">Half probability</option><option value="rank_full">Full probability</option><option value="raw_strict">Strict · distinct games</option><option value="free">Strict · shared games allowed</option></select></label>
  ${["Legs","Groups"].map((x,i)=>`<label>${x}<select id="ar-${i}">${[1,2,3,4,5].map(j=>`<option>${i?j:j+1}</option>`).join("")}</select></label>`).join("")}</div>
  <div id="ar-output" aria-live="polite"></div>
  <p>Replay v1 · Original uses saved eligible ranks. Half and full reorder that pool by earlier same-stat residual probability on the saved side. Use known same-stat outcomes from W5 through the prior week across both books, including excluded rows. In 1/200 units, count residuals strictly above (line − forecast). Over probability = (count + 0.5) / (sample + 1). Under uses the complement. Strict starts below the line with up to 12 distinct players by absolute scaled raw gap, keeping input order on ties. It orders by full probability, breaking ties by term key. It skips unsupported later groups and withholds if the first compatible group fails support (each above 50% and absolute raw gap above 1). No repeated player per group. Only unrestricted permits shared games. Half matchup changes a point estimate. Probability reordering changes rank. Confidence shrinkage moves probabilities toward 50%. None is activated for current groups.</p></details>
  <details class="rl-card" id="astra-controls"><summary>23 categories · historical forecast errors</summary>
  <p>2016–26 chronological development · play and special teams extensions have shorter histories starting in 2023. Lower error is better. At least five earlier observations and position support. Matched sample / historical rows. Last ten median, last five mean, exponential ×0.85 up to 32 appearances, prior position mean and same-team last ten median (position fallback below five). Offensive TD uses means and Brier. Others use absolute error in stat units. These are historical comparisons, with no claim of provider superiority or verified historical publication times.</p>
  ${rows.map(([k,contract,n,total,...scores],i)=>`<details><summary>${esc(Object.values(areas)[i])} · ${n}/${total}</summary>
    <p>${esc(contract)} · ${+n?["Typical","Weighted","Position","Same team"].map((t,j)=>t+" "+Number(scores[j]).toFixed(4)).join(" · "):"Unsupported scoring contract"}</p>
    ${+n ? "<p>Mean of last five · "+({"pass_yd":70.32885974,"rush_att":3.95841162,"pass_cmp":5.87349479,"anytime_td":0.17811673,"rush_yd":19.10391704,"pass_att":8.58886646,"rec":1.42351673,"five":10.3298902,"rating":22.00810289,"long_cmp":12.69617169,"kicking_points":3.22207868,"pass_int":0.71490077,"punts":1.47535211,"cmp_pct":9.93682585,"fg":1.07386964,"first":4.12148351,"sacks":1.41336254,"rush_rec_yd":25.49336255,"pass_td":0.91913892,"inside20":1.00809859,"long_rush":7.4124765,"rec_yd":18.83892579})[k].toFixed(4)+"</p>" : ""}
    ${astraBenchmarks(k)}
    ${k==="five"?"<p>Probability of reaching five carries unavailable. Yards are conditional on reaching five. Short sequences are not zeros.</p>":""}</details>`).join("")}</details>
  <details class="rl-card" id="astra-areas"><summary>Qualification · 57 areas</summary><p>Archived master definitions · independent review pending for every area. Financial qualification disabled.</p>
  ${Object.entries(areas).map(([id,name])=>`<p>${id} · ${esc(name)}</p>`).join("")}</details>`;
}
function mountAstraReview() {
  const el=document.getElementById("astra-results");
  if(!el)return;
  function show(){
    const method=el.querySelector("#ar-method").value, n=+el.querySelector("#ar-0").value, q=+el.querySelector("#ar-1").value;
    const [[w,l,u,p,g,t],sizes]=astraArchive()[2][method];
    let any=0,wins=0,count=0,missing=0,first=0,firstWins=0;
    const weeks=sizes[n-2].map((xs,i)=>{
      const a=xs.slice(0,q),hits=a.filter(x=>x[0]===n).length, unknown=a.filter(x=>x[2]).length;
      if (i===0) {first=a.length;firstWins=hits;}
      any+=Number(hits>0);wins+=hits;count+=a.length;missing+=unknown;
      return `<p>W${8+i} · ${a.length?hits+"/"+a.length+" complete winners · "+unknown+" incomplete":"No groups"} · ${q-a.length} unfilled</p>`;
    });
    el.querySelector("#ar-output").innerHTML=`<p><b>W9–16 · ${count>first ? (wins-firstWins)+"/"+(count-first)+" complete winners" : "No groups"}</b> · ${any-Number(firstWins>0)}/8 weeks with a winner</p>
    <p>W8 · ${first ? firstWins+"/"+first+" complete winners" : "No groups"}. All nine weeks · ${count ? wins+"/"+count+" complete winners" : "No groups"} · ${missing} incomplete · ${9*q-count} unfilled requests.</p>
    <small>Separate first-triple comparison (fixed regardless of filters) · ${w} correct, ${l} unsuccessful, ${u} missing · ${p} players, ${g} games, ${t} contributing weeks</small>${weeks.join("")}`;
  }
  el.addEventListener("change",show);show();
}

function astraHistory(values, season, week, key) {
  const prior = (values || []).filter(v => v.s===season && Number.isInteger(v.w) &&
    v.w>0 && v.w<week && v.opp && Number.isFinite(v.v)).sort((a,b)=>b.w-a.w).slice(0,32);
  if (prior.length<5 || new Set(prior.map(v=>v.w)).size!==prior.length) return null;
  const weights = prior.map((_,i)=>.85**i);
  const recent = prior.reduce((sum,v,i)=>sum+weights[i]*v.v,0)/weights.reduce((a,b)=>a+b);
  const m = prior.slice(0,10).map(v=>v.v).sort((a,b)=>a-b);
  const median = (m[Math.floor(m.length/2)]+m[Math.floor((m.length-1)/2)])/2;
  return {recent,median,n:prior.length,method:["pass_td","pass_int","rec_yd"].includes(key) ? "median" : "recent"};
}

function astraPractice(board, games, now, injury, size, count, cap, book, method, side, gameCap=cap) {
  const built = Date.parse(board.generated_at);
  if (!(built<=now && now-built<36*3600000)) return "No groups · missing, future or stale board. A refresh is required.";
  const study=studyRanks(board,games,now,injury,book,true);
  const rows = study.lists[method].filter(r =>
    (side==="mixed" || r.side===side) && Number.isInteger(r.line-.5) && r.n>=3 &&
    board.players.some(p=>p.id===r.player_id && p.game_id===r.game_id && !board.games.find(g=>g.id===p.game_id)?.completed && !p.late && !p.injury && !r.status && !injury(p)?.news?.inactive &&
      p.props.some(x=>x.key===r.key && x.n===r.n && Array.isArray(x.values) && x.values.length===r.n &&
        x.line===r.line && x.line_from===book && x.values.every(v=>v && !v.dnp && Number.isFinite(v.v) &&
          Number.isInteger(v.w) && v.w>0 && v.opp && (v.s<board.season || (v.s===board.season && v.w<board.week))) &&
        new Set(x.values.map(v=>v.s+"-"+v.w)).size===x.n && x.values.filter(v=>v.v>x.line).length===x.over)));
  const seen = new Set();
  const pool = rows.filter(r=>!seen.has(r.player_id) && seen.add(r.player_id)).slice(0,12);
  const {groups,players, games:exposure} = astraGroups(pool,size,count,cap,gameCap);
  const summary = `<p>${groups.length}/${count} groups · ${pool.length} ranked players · ${esc(new Date(built).toUTCString())}</p>
    <small>Practice v1 · ${study.games} upcoming games · ${study.unverified} unverified · ${study.duplicates} duplicate identities withheld. Research only. No verified price, entry eligibility or payout.</small>`;
  if (!groups.length) return summary+"No compatible group. Check kickoff, duplicate identities, role, injury, prior sample and exposure limits. Held selections are never replaced to fill a request.";
  const peak = m => Math.max(...m.values())+"/"+groups.length;
  const shared=groups.length>1 && [...exposure.values()].includes(groups.length);
  return summary+`<p>Most repeated player ${peak(players)} · Most repeated game ${peak(exposure)}</p>${shared?"<p role=\"status\">Every group depends on the same game. A shared disruption could affect all groups.</p>":""}`+
    groups.map((g,i)=>`<div class="rl-card"><strong>GROUP ${i+1} · ${esc(LINE_FROM[book])}</strong>`+
      `<details><summary>Group verification</summary><p>Practice v1 · first compatible subset in scaled-gap order · ${size} distinct players and games. Player limit ${cap}, game limit ${gameCap}. Passed current practice checks. Built from ${pool.length} ranked players on ${esc(new Date(built).toUTCString())}. The historical Builder and strict reorders used different selection pools. Cross-group overlap possible. Historical record for this exact membership, prospective confirmation, operator acceptance and payout unavailable. Unqualified.</p></details>`+
      g.map(r=>{
        const p = board.players.find(x=>x.id===r.player_id && x.game_id===r.game_id);
        const h = astraHistory(p.props.find(x=>x.key===r.key).values,board.season,board.week,r.key);
        return `<div><p><b>${esc(r.name)}</b> · ${esc(p.team)} vs ${esc(p.opp)}<br>${r.side==="under"?"Under":"Over"} ${r.line} ${esc(board.categories[r.key].label)}
          <small>${esc(r.source)} based forecast ${r.point} · Used ${players.get(r.player_id)}/${groups.length} times</small>
          ${h?`<small>Season comparison · ${h.method==="recent"?"Weighted":"Median"} ${h[h.method].toFixed(2)} · ${h.method==="recent"?h.n:Math.min(10,h.n)} games</small>`:""}</p>${astraProof(board,p,r,"Practice v1 · "+["raw","half","full"][method]+" gap","Practice checks passed · upcoming, half-point line, ≥3 reconciled values, role and injury filters")}</div>`;
      }).join("")+"</div>").join("");
}

function studyRanks(board, games, now, injury, onlyBook = null, requireSamples = false, observer = null) {
  const policy = selectedRankingPolicy(board), lists = [[],[],[]], skips = new Set();
  const active = new Set(), unverified = new Set();
  let offers = 0, accepted = 0;
  const built = Date.parse(board.generated_at);
  if (!(built <= now && now - built < 36*3600000))
    return {lists, games:0, offers, accepted, unverified:0, duplicates:0, stale:true};
  for (const g of board.games) {
    const live = games[g.id], kickoff = Date.parse(g.kickoff);
    if (g.state !== "pre" || g.completed || kickoff <= now) continue;
    if (live?.id === g.id && live.state === "pre" && !live.completed && kickoff === Date.parse(live.kickoff)
        && built <= now && now < kickoff) active.add(g.id);
    else if (!live || live.state === "pre") unverified.add(g.id);
  }
  const seen = new Set();
  for (const p of board.players) {
    if (!active.has(p.game_id) || !p.id) continue;
    if (seen.has(p.id)) skips.add(p.id);
    seen.add(p.id);
  }
  for (const p of board.players) {
    if (!active.has(p.game_id) || !p.id || skips.has(p.id)) continue;
    const minimum = policy.minimum_projected_ppr[p.pos], status = injury(p);
    if (![minimum,p.games_this_season,p.snap_share,p.proj_ppr].every(Number.isFinite) ||
        p.games_this_season < policy.minimum_games || p.snap_share < policy.minimum_snap_share ||
        p.proj_ppr < minimum || policy.unavailable.includes(p.injury) || status.news?.inactive ||
        policy.unavailable.includes(status.status) || /^(inactive|injured reserve|out)$/i.test(status.status || "")) continue;
    const best = [{},{},{}];
    for (const x of p.props || []) {
      if (onlyBook && x.line_from !== onlyBook) continue;
      // The C10 event adapter receives separately bound 4.5-carry offers only.
      // Never relax the minimum line for gap-ranked points.
      if (observer?.carry && p.pos==="RB" && x.key==="rush_att" && x.line===4.5 &&
          ["dk","sleeper"].includes(x.line_from) && astraEvidenceValid(board,x) &&
          p.props.filter(q=>q.key==="rush_att").length===1) observer.carry(p,x,status);
      const cat = policy.categories[x.key];
      if (!cat || !["sleeper","dk"].includes(x.line_from) || !Number.isFinite(x.line) || x.line < cat.minimum_line ||
          !Number.isInteger(x.n) || !Number.isInteger(x.over) || x.over < 0 || x.over > x.n) continue;
      offers++;
      if ((requireSamples || x.values !== undefined) && (!astraEvidenceValid(board,x) || !astraSourceCheck(board,p,x))) continue;
      const v = astraDisplayLens(board,{id:p.id,game:p.game_id,category:x.key,point:x.adj,
        side:x.lean,line:x.line,book:x.line_from});
      if (!v || v.points[2].value !== x.adj || board.categories[x.key]?.lean !== cat.lean) continue;
      accepted++;
      observer?.(p,x,v,status);
      v.points.forEach(({value},a) => {
        const gap = value - x.line, score = gap / cat.scale, ratio = value / x.line;
        if (ratio < policy.projection_line_ratio[0] || ratio > policy.projection_line_ratio[1] ||
            Math.abs(gap) <= cat.lean || Math.abs(score) < policy.minimum_score) return;
        const side = gap > 0 ? "over" : "under";
        const row = {score,side,player_id:p.id,game_id:p.game_id,key:x.key,name:p.name,team:p.team,
          book:x.line_from,line:x.line,point:value,source:v.source,peers:v.peers,n:v.n,status:status.status,
          stress:lineReview(v.points.map(t => t.value),side,x.line,cat.lean)};
        if (!best[a][side] || compareSelectedRankingItems(row,best[a][side]) < 0) best[a][side] = row;
      });
    }
    best.forEach((rows,a) => lists[a].push(...Object.values(rows)));
  }
  return {lists:lists.map(rows => rows.sort(compareSelectedRankingItems)),games:active.size,
    unverified:unverified.size,duplicates:skips.size,offers,accepted};
}

// Descriptive only. Compare today's thresholds in common, earlier team games.
function priorTeamEvidence(board,p) {
  const prior = (Array.isArray(p.log) ? p.log : []).filter(g => Number.isInteger(g?.w) &&
    g.w > 0 && g.w < board.week);
  const actual = (a, g) => {
    const rows = (Array.isArray(a.values) ? a.values : []).filter(v => v?.s === board.season && v.w === g.w);
    if (rows[0]?.dnp || (["pass_att","pass_cmp","pass_td","pass_int","rush_att","rec"].includes(a.key) && rows[0]?.v < 0)) return null;
    if (rows.length !== 1 || rows[0].opp !== g.opp || !Number.isInteger(rows[0].v)) return null;
    const keys = a.key === "rush_rec_yd" ? ["rush_yd","rec_yd"] : [a.key];
    if (!keys.every(k => Number.isInteger(g.st[k]))) return null;
    const result = keys.reduce((s,k) => s + g.st[k], 0);
    return result === rows[0].v ? result : null;
  };
  const hit = (value,line,d) => d === "over" ? value > line : value < line;
  const games = prior.filter(g => {
    const meta = g.st?._presence, o = meta?.original_row, src = meta?.source_context;
    return prior.filter(z => z.w === g.w).length === 1 && meta?.kind === "actual" &&
      src?.season === board.season && src.week === g.w && String(o?.player_id) === p.id &&
      p.team && o.team === p.team && g.opp && o.opponent === g.opp &&
      (o.stats?.gp === 1 || (Number.isFinite(g.snp) && Number.isFinite(g.tsnp) && g.snp > 0 && g.snp <= g.tsnp));
  });
  return {games,actual,hit};
}

// The denominator is observed participation on this team, never scheduled games.
// A sensitivity check for the displayed point. Never supplies a probability or a ranking.
function pointSupport(view, line, margin, strength) {
  if (!Number.isFinite(line) || line <= 0 || !Number.isFinite(margin) || margin < 0 ||
      ![0,1,2].includes(strength) || view?.points?.length !== 3) return null;
  const [base] = view.points, picked = view.points[strength];
  if (!view.points.every(t => Number.isFinite(t.value))) return null;
  const d = picked.lean === "Over" ? 1 : picked.lean === "Under" ? -1 : 0;
  if (!d || d * (picked.value - line) <= margin) return null;
  const gap = d * (picked.value - line), baseGap = d * (base.value - line);
  const shared = view.points.filter(t => t.lean === picked.lean).length;
  const label = base.lean === "Pass" ? "Base passes" : base.lean !== picked.lean ?
    "Base leans the other way" : gap - baseGap > gap / 2 ?
    "Matchup adds most of the gap" : "Base supports the lean";
  const harder = line + d;
  return { label, shared, gap, shift:picked.value-base.value, room:gap-margin,
    harder:harder > 0 ? harder : null, survives:harder > 0 && d*(picked.value-harder)>margin };
}

function pointSupportCard(board, player, prop, view, strength) {
  const x = pointSupport(view,prop.line,board.categories[prop.key]?.lean,strength);
  if (!x) return "";
  const name = ["Base","Half","Full"][strength];
  const side = view.points[strength].lean;
  const move = x.shift === 0 ? "No change from base" :
    (x.shift > 0 ? "+" : "") + x.shift.toFixed(2) + " from base";
  const fmt = a => a > 0 && a < .005 ? "<0.01" : a.toFixed(2);
  const {games,actual} = priorTeamEvidence(board,player);
  const key = {pass_cmp:"pass_att",pass_yd:"pass_att",pass_td:"pass_att",
    pass_int:"pass_att",rush_yd:"rush_att",rec_yd:"rec"}[prop.key];
  const drivers = key ? player.props.filter(t=>t.key===key) : [];
  let detail = "";
  if (drivers.length === 1) {
    const pairs = games.map(g=>[actual(drivers[0],g),actual(prop,g)])
      .filter(([n,y])=>n !== null && n>=0 && y !== null && (n>0 || y===0) &&
        (!["pass_cmp","pass_td","pass_int"].includes(prop.key) || y>=0 && y<=n));
    const positive = pairs.filter(([n])=>n>0);
    const unit = {pass_att:"attempts",rush_att:"carries",rec:"catches"}[key];
    const range = a => Math.min(...a)+"–"+Math.max(...a);
    const rates = positive.map(([n,y])=>y/n);
    const pct = ["pass_cmp","pass_td","pass_int"].includes(prop.key);
    const rate = v => pct ? (100*v).toFixed(1)+"%" : v.toFixed(2);
    detail = pairs.length ? `<small>Workload · ${range(pairs.map(([n])=>n))} ${unit} in ${pairs.length} paired games</small>
      <small>Per ${{pass_att:"attempt",rush_att:"carry",rec:"catch"}[key]} · ${rates.length>=3 ?
        rate(Math.min(...rates))+" to "+rate(Math.max(...rates))+" in "+rates.length+" games with volume" :
        "fewer than three games with volume"}</small>
      <small>Earlier same-team ranges only. Zero volume has no per-unit rate.</small>` :
      "<small>Paired workload history unavailable.</small>";
  }
  return `<section class="rs-check" aria-label="Point sensitivity">
    <small>${name} · ${side} ${prop.line} · ${x.shared}/3 leans agree</small>
    <b>${x.label}</b>
    <div><span>${move}</span><span>${esc(fmt(x.room))} past margin</span></div>
    ${x.harder === null ? "" : `<p>At ${x.harder} the ${side} lean ${x.survives ? "holds" : "drops out"}. Hypothetical line only.</p>`}
    ${detail}
    <small>These are point differences. Win probability and market odds are unavailable here.</small>
  </section>`;
}

function evidenceStrip(board,row,view) {
  const p = board.players.find(z => z.id === row.id && z.game_id === row.game);
  const x = p?.props?.find(a => a.key === row.category);
  if (!x) return "";
  const {games,actual} = priorTeamEvidence(board,p);
  const results = games.map(g => ({week:g.w,value:actual(x,g)})).sort((a,b) => a.week-b.week);
  const missing = results.filter(a => a.value === null).length;
  const zeros = results.filter(a => a.value === 0).length;
  const [base,half,full] = view.points.map(t => t.lean);
  const message = base === full && half === full ?
    (full === "Pass" ? "All three strengths pass" : "Same lean at all strengths") :
    base === "Pass" ? "Only the adjustment creates a lean" :
    full === "Pass" ? "Full strength removes the lean" : "Full strength reverses the lean";
  const cell = r => {
    const label = r.value === null ? "Unknown" : r.value > x.line ? "Above" : r.value < x.line ? "Below" : "Equal";
    return `<span class="ec-game ec-${label}" title="Week ${r.week} · ${label}"><small>W${r.week}</small><b>${r.value ?? "?"}</b></span>`;
  };
  return `<section class="ec-panel" aria-label="Evidence check">
    <b>${message}</b>
    <small>${view.source} ${base} → Full ${full} · These estimates share one base.</small>
    ${results.length ? `<div class="ec-games">${results.map(cell).join("")}</div>
      <small>Same team · ${results.length - missing}/${results.length} logged appearances with recorded values · ${zeros} zero${zeros === 1 ? "" : "s"} · ${missing} unknown</small>
      <small>Values above ${x.line} in teal, below in violet. ? means unknown and never counts as zero.</small>` :
      "<small>No eligible same-team appearances on this board.</small>"}
    ${view.peers === 0 ? "<small>No qualifying peer observations.</small>" : ""}
  </section>`;
}

function linkedEvidence(board, p, x, side, strength) {
  const props = p.props || [];
  const pairs = [];
  const {games,actual,hit} = priorTeamEvidence(board,p);
  const usable = prop => prop && Array.isArray(prop.values) &&
    ((prop.n === undefined && prop.over === undefined) || astraEvidenceValid(board,prop));
  if (!usable(x)) return pairs;
  for (const a of props) {
    if (!usable(a)) continue;
    if (a.key === x.key || a.line_from !== x.line_from || !["dk","sleeper"].includes(a.line_from) ||
        !Number.isFinite(a.line) || a.line % 1 !== .5 || x.line % 1 !== .5) continue;
    const view = astraDisplayLens(board,{id:p.id,game:p.game_id,category:a.key,point:a.adj,
      side:a.lean,line:a.line,book:a.line_from});
    const other = view?.points[strength]?.lean.toLowerCase();
    if (!["under","over"].includes(other)) continue;
    let n = 0, both = 0;
    for (const g of games) {
      const u = actual(x,g), v = actual(a,g);
      if (u === null || v === null) continue;
      n++;
      if (hit(u,x.line,side) && hit(v,a.line,other)) both++;
    }
    pairs.push({key:a.key, line:a.line, side:other, n, both});
  }
  return pairs;
}

function rankEvidence(board, r, strength, opened) {
  const p = board.players.find(p => p.id === r.player_id && p.game_id === r.game_id);
  const x = p?.props.find(a => a.key === r.key);
  if (!x) return "";
  const v = astraDisplayLens(board,{id:p.id,game:p.game_id,category:x.key,point:x.adj,
    side:x.lean,line:x.line,book:x.line_from});
  if (!v || v.points[strength].value !== r.point) return "";
  const pairs = linkedEvidence(board,p,x,r.side,strength);
  const gap = r.point - r.line;
  const same = v.points.filter(t => t.lean.toLowerCase() === r.side).length;
  const hits = r.side === "over" ? v.above : v.below;
  const id = [r.player_id,r.game_id,r.key,r.book,r.side,r.line,strength].join("|");
  return `<details class="rr-proof" data-offer="${esc(id)}"${opened.has(id) ? " open" : ""}>
    <summary>Why this rank? · ${same}/3 strengths lean ${r.side === "over" ? "Over" : "Under"}</summary>
    <div class="rr-evidence">
      ${astraProof(board,p,r,"Study v1 · "+["raw","half","full"][strength]+" gap","Passed study rank filters only")}
      <small>Forecast minus line <b>${gap > 0 ? "+" : ""}${gap.toFixed(2)}</b> · Scaled gap <b>${Math.abs(r.score).toFixed(2)}</b></small>
      <div class="rl-grid">${v.points.map((t,i) => `<div class="${i === strength ? "rr-focus" : ""}">${esc([v.source,"Half","Full"][i])}<b>${t.value.toFixed(2)}</b>${t.lean}</div>`).join("")}</div>
      <small>${v.n ? `This side cleared in <b>${hits} of ${v.n}</b> prior games with known stats at this threshold.` : "No qualified history for this threshold."} These strengths share one base.</small>
      ${historyDisclosure(board,p,x.key)}
    ${pointSupportCard(board,p,x,v,strength)}
      ${evidenceStrip(board,{id:p.id,game:p.game_id,category:x.key},v)}
      ${pairs.length ? `<h4>How often did both clear?</h4><small>Same player · same book · today's lines applied to prior games with this team</small>
        ${pairs.map(z => `<div class="rr-pair"><div>${z.side === "over" ? "Over" : "Under"} ${z.line} ${esc(board.categories[z.key].label)}</div><b>${z.n ? z.both+" / "+z.n : "Unknown"}</b></div>`).join("")}
        <small>Only games with both stats verified. Other leans may fall outside the rankings. These counts are not parlay odds.</small>` : ""}
      ${volumeHistory(v,{stat:board.categories[r.key].label,line:r.line})}
    </div>
  </details>`;
}

// Descriptive line stress only. No selection, repricing, or replacement beyond the chosen depth.
function lineReview(points, side, line, margin) {
  const d = side === "over" ? 1 : side === "under" ? -1 : 0;
  if (!d || !Number.isFinite(line) || line <= 0 || !Number.isFinite(margin) || margin < 0 ||
      !Array.isArray(points) || points.length !== 3 || !points.every(Number.isFinite))
    return {holds:false, reason:"Evidence unavailable"};
  const gap = Math.min(...points.map(v => d*(v-line)));
  if (gap <= margin) return {holds:false, reason:"Strengths disagree or pass"};
  const harder = line + d;
  if (harder <= 0) return {holds:false, reason:"No positive stress line"};
  const holds = points.every(v => d*(v-harder) > margin);
  return {holds, reason:holds ? "All three hold at "+harder : "Margin lost at "+harder};
}

function reviewDepth(rows, cap, only) {
  const original = rows.slice(0,cap).map((row,i) => ({row, rank:i+1}));
  const stable = original.filter(x => x.row.stress.holds);
  return {shown:only ? stable : original, count:stable.length};
}

function astraRegistry() {
  return {classic:"Classic V3",raw:"Raw Provider",half:"Half Adjustment",under:"Astra Under Research",
    workload:"Astra Workload",consensus:"Astra Consensus",qualified:"Astra Qualified"};
}
function astraTerm(r) {
  return JSON.stringify([r.player_id,r.game_id,r.key,r.book,r.line]);
}
function astraMethods(board,games,now,injury,options={}) {
  const {sealed=null,book=null,side="mixed",builder=false,size=2,count=1,cap=5,gameCap=5,workload=null,termKeys={}}=options;
  const policy=selectedRankingPolicy(board), result={}, terms=[], originals=new Map();
  const all=Object.keys(astraRegistry());
  for(const id of all) result[id]={version:id==="classic"?"classic-v3":id+"-v1",state:"unavailable",reason:"No verified source",pool:[],groups:[],players:new Map(),games:new Map()};
  const hold=(id,state,reason)=>Object.assign(result[id],{state,reason});
  hold("qualified","disabled","No authorized allowlist. Independent, price, probability, timing and settlement gates pending.");
  hold("workload","unavailable","Verified same-board Lab feature release required");
  const reject=(state,why)=>{
    for(const id of all) if(id!=="qualified")hold(id,state,why);
    return result;
  };
  if(!Number.isFinite(now)||!Number.isFinite(Date.parse(board.generated_at)))return reject("unavailable","Unknown board clock");
  if(!["over","under","mixed"].includes(side)||(book!==null&&!["dk","sleeper"].includes(book))||
    builder&&(!book||![size,count,cap,gameCap].every(Number.isInteger)||size<2||size>6||[count,cap,gameCap].some(n=>n<1||n>5)))
    return reject("failed","Invalid request");
  const observe=(p,x,v,status)=>{
    terms.push({player_id:p.id,game_id:p.game_id,key:x.key,name:p.name,team:p.team,
      book:x.line_from,line:x.line,source:v.source,peers:v.peers,n:v.n,status:status.status,
      held:!!(p.late||p.injury||status.status),original:x.adj,raw:v.source==="Provider"?v.points[0].value:null,
      half:v.points[1].value,kickoff:games[p.game_id].kickoff});
  };
  const events=[];
  if(workload)observe.carry=(p,x,status)=>{
    const r={player_id:p.id,game_id:p.game_id,key:x.key,name:p.name,team:p.team,book:x.line_from,line:x.line,
      source:"Lab C10",n:x.n,status:status.status,held:!!(p.late||p.injury||status.status),
      original:null,raw:null,kickoff:games[p.game_id].kickoff};
    const key=termKeys[astraTerm(r)], w=workload[key],q=w?.probability;
    if(!key||!w||w.version!=="forecast-cp42-1"||w.point!==null||!["4.5",4.5].includes(w.line)||
      w.book!==r.book||Date.parse(w.cutoff)!==now||!Number.isFinite(q)||q<0||q>1||q===.5||
      w.side!==(q>.5?"over":"under")||w.uncertainty==null)return;
    events.push({...r,point:null,side:w.side,score:q-.5,probability:q,algorithm:w.version,uncertainty:w.uncertainty});
  };
  const study=studyRanks(board,games,now,injury,null,true,observe);
  if(study.stale)return reject("stale","Future or stale board");
  if(board.execution_model?.model!=="sleeper-matchup-classic-verified-history-v3"||board.execution_model.matchup_strength!==1)
    return reject("unsupported","Classic V3 required");
  const sealedOK=Array.isArray(sealed)&&sealed.every(r=>r&&["under","over"].includes(r.side)&&Number.isInteger(r.rank)&&r.rank>0&&r.rank<=12&&
    Number.isFinite(r.line)&&Number.isFinite(r.point)&&r.player_id&&r.game_id&&r.key&&["dk","sleeper"].includes(r.book))&&
    new Set(sealed.map(r=>r.side+r.rank)).size===sealed.length&&new Set(sealed.map(astraTerm)).size===sealed.length;
  if(sealedOK)for(const r of sealed)originals.set(astraTerm(r),r);
  const lanes={classic:[],raw:[],half:[],consensus:[],under:[],workload:events};
  const asPoint=(r,point)=>{
    const cat=policy.categories[r.key],gap=point-r.line,score=gap/cat.scale;
    if(!Number.isFinite(point)||Math.abs(gap)<=cat.lean||Math.abs(score)<policy.minimum_score||
      point/r.line<policy.projection_line_ratio[0]||point/r.line>policy.projection_line_ratio[1])return null;
    return {...r,point,score,side:score>0?"over":"under"};
  };
  let conflict=0;
  for(const r of terms){
    const k=astraTerm(r), old=originals.get(k);
    if(old)r.originalRank=old.rank;
    const raw=asPoint(r,r.raw), half=asPoint(r,r.half), full=asPoint(r,r.original);
    if(raw)lanes.raw.push(raw);
    if(half)lanes.half.push(half);
    if(full)lanes.classic.push(full);
    if(full&&half&&raw&&full.side===half.side&&full.side===raw.side)
      lanes.consensus.push({...full,score:Math.sign(full.score)*Math.min(...[full,half,raw].map(x=>Math.abs(x.score)))});
    if(old?.side==="under"&&["rec","pass_att"].includes(r.key)){
      if(old.point===r.original&&full?.side==="under")
        lanes.under.push({...full,rawAgreement:raw?.side==="under"});
      else conflict++;
    }
  }
  for(const id of Object.keys(lanes)){
    if(id==="workload"&&!lanes.workload.length)continue;
    if(id==="under"){
      if(side==="over"){hold(id,"unsupported","Under-only filter");continue}
      if(!sealedOK){hold(id,sealed===null?"unavailable":"conflicting","Original sealed Classic Top 12 required");continue}
    }
    const seen=new Set(), unique=new Set();
    const byRank=(a,b)=>id==="under"?a.originalRank-b.originalRank:compareSelectedRankingItems(a,b);
    let pool=lanes[id].filter(r=>(!book||r.book===book)&&(side==="mixed"||side===r.side))
      .sort(byRank).filter(r=>{
        const key=JSON.stringify([r.side,r.player_id]);
        if(seen.has(key))return false;
        seen.add(key);return true;
      });
    if(id==="classic"&&!builder&&sealedOK)pool=pool.filter(r=>{
      const old=originals.get(astraTerm(r));
      if(!old)return false;
      if(old.point!==r.point||old.side!==r.side){conflict++;return false}
      return true;
    }).sort((a,b)=>side==="mixed"?byRank(a,b):a.originalRank-b.originalRank);
    if(builder)pool=pool.filter(r=>{
      if(r.held||!Number.isInteger(r.line-.5)||r.n<3||unique.has(r.player_id))return false;
      unique.add(r.player_id);return true;
    }).slice(0,12);
    pool=pool.map((r,i)=>({...r,methodRank:id==="under"||id==="classic"&&!builder&&side!=="mixed"&&sealedOK?r.originalRank:i+1}));
    const partial=(id==="under"||id==="classic"&&!builder)&&conflict>0;
    const state=partial?(pool.length?"partial":"conflicting"):pool.length?"evaluated-with-output":"evaluated-empty";
    const reason=partial?"Original selection differs from verified Classic":id==="classic"?builder?"Practice full gap · additional filters":sealedOK?"Original Classic ranks · upcoming only":"Reconstructed full gap · original ranks unavailable":
      id==="raw"?"Provider only · history fallback excluded":id==="under"?"Original Top 12 Unders · receptions and pass attempts":
      id==="consensus"?"Three eligible same-side points · weakest standardized gap · Classic point shown":id==="workload"?"RB 4.5 carries · P(5+ | recorded appearance) · no yardage forecast":"Half defensive adjustment";
    Object.assign(result[id],{pool,state,reason},builder?astraGroups(pool,size,count,cap,gameCap):{});
  }
  return result;
}

function mountStudyRanks(panel) {
  const board = S.data, field = id => panel.querySelector("#rr-" + id);
  function draw() {
    if (!panel.open) return;
    const opened = new Set([...panel.querySelectorAll(".rr-proof[open]")].map(el => el.dataset.offer));
    const result = studyRanks(board,S.games,Date.now(),injOf,null,true);
    if (result.stale) {
      field("out").textContent = "Research rankings withheld. The saved board is stale or its timestamp is invalid. Refresh to check for a current board.";
      return;
    }
    const side = field("side").value, cap = Number(field("size").value);
    const lists = result.lists.map(rows => rows.filter(r => r.side === side).slice(0,cap));
    const rows = lists[Number(field("method").value)];
    const only = field("stable").checked;
    const {shown, count} = reviewDepth(rows, cap, only);
    const stamp = Date.parse(board.generated_at);
    const shared = r => lists.every(list => list.some(q => q.player_id === r.player_id && q.game_id === r.game_id &&
      q.key === r.key && q.book === r.book && q.line === r.line));
    field("out").innerHTML = `<p><b>${rows.length} of ${cap} slots · ${rows.filter(shared).length} shared by all three</b><br>
      ${result.games} upcoming game${result.games === 1 ? "" : "s"} · ${result.accepted}/${result.offers} screened lines with verified point arithmetic
      ${result.unverified ? " · " + result.unverified + " games missing timing checks" : ""}
      ${result.duplicates ? " · " + result.duplicates + " duplicate players excluded" : ""}</p>
      <div class="rr-screen"><b>${count} of ${rows.length} hold at a harder line</b>
        <small>Base, half and full must all still clear the lean margin if the line moves ${side==="under"?"down":"up"} one stat unit. Hypothetical only. Shared inputs mean these are related forecasts.</small>
        <small>Original ranks stay fixed. No replacements. These rankings are research only.</small></div>
      ${shown.map(({row:r,rank}) => `<div class="rr-row"><strong>${rank}</strong><div><b>${esc(r.name)} · ${esc(r.team)}</b>
        <br>${side === "under" ? "Under" : "Over"} ${r.line} ${esc(board.categories[r.key].label)} · ${esc(LINE_FROM[r.book])}
        <small>${esc(r.source)} base · ${r.n} prior results · ${r.peers ?? "?"} peer player-games${r.status ? " · "+esc(r.status) : ""}</small>
        <small class="rr-stress">${esc(r.stress.reason)}</small>
        <small>Research only · Price and probability unverified</small>
        ${shared(r) ? "<small class='rr-match'>All three lists</small>" : ""}</div>
        <span>Point<b>${r.point.toFixed(2)}</b></span></div>${rankEvidence(board,r,Number(field("method").value),opened)}`).join("") || (rows.length ? "<p>No rows hold at the harder line. Leave the list empty.</p>" : "<p>No qualifying upcoming selections.</p>")}
      <small>Saved board · ${Number.isFinite(stamp) ? esc(new Date(stamp).toLocaleString()) : "time unknown"}. Prices and quote times unverified.</small>`;
  }
  panel.addEventListener("toggle",draw);
  panel.addEventListener("change",draw);
  return draw;
}

let astraExpiryTimer;
function refreshAstraExpiry() {
  if (!S.gameView && S.tab === "research") $("#research-builder")?.refreshSavedLines?.();
}
globalThis.addEventListener?.("pageshow", refreshAstraExpiry);
function armAstraExpiry(panel,board) {
  clearTimeout(astraExpiryTimer);
  const now=Date.now(), deadline=Date.parse(board.generated_at)+36*3600000;
  if (!(deadline>now && deadline-now<=36*3600000)) return;
  const next=Math.min(deadline,...board.games.map(g=>Date.parse(g.kickoff)).filter(t=>t>now));
  astraExpiryTimer=setTimeout(()=>{
    if (panel.isConnected && board===S.data) refreshAstraExpiry();
  },next-now);
}

// Structural consistency only. Verify release identity separately.
function astraCheckForward(d,methods){
 const check=ok=>{if(!ok)throw Error('Inconsistent weekly catalog')};
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const sides=['mixed','under','over'],books=['dk','sleeper'],weeks=new Set();
 check(d.schema==='astra-score-1'&&Array.isArray(d.weeks)&&d.weeks.length&&methods.length===7);
 for(const w of d.weeks){
  const k=w.season+'-'+w.week;
  check(Number.isInteger(w.season)&&w.season>2026&&Number.isInteger(w.week)&&w.week>=1&&w.week<=18&&!weeks.has(k));
  weeks.add(k);
  if(w.state!=='research'){
   check(['waiting','missing','missed'].includes(w.state)&&!w.lists&&!w.requests&&!w.versions);
   continue;
  }
  const digest=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
  check(digest(w.hash)&&digest(w.board_sha256)&&Date.parse(w.cutoff)<=Date.parse(w.computed));
  const players=new Set(w.players.map(p=>JSON.stringify([p.game_id,p.id])));
  check(players.size===w.players.length);
  const ids=new Set(),lists=new Set(),requests=new Set();
  function term(id,q){
   const a=JSON.parse(id);
   check(Array.isArray(a)&&a.length===6&&players.has(JSON.stringify(a.slice(0,2)))&&books.includes(a[3])&&Number.isFinite(a[4])&&['over','under'].includes(a[5]));
   check((q.side==='mixed'||q.side===a[5])&&(q.id!=='under'||a[5]==='under')&&q.id!=='qualified');
   ids.add(id);return a;
  }
  for(const l of w.lists){
   const label=l.id+'|'+l.side;
   check(methods.includes(l.id)&&sides.includes(l.side)&&!lists.has(label));lists.add(label);
   check(l.eligible===l.all.length&&same(l.rows,l.all.slice(0,12)));
   const keys=l.all.map(r=>{term(r.id,l);return r.id});
   check(new Set(keys).size===keys.length);
   check(same(l.prefixes.map(p=>p.k),[1,2,3,5,6,10,12]));
   for(const p of l.prefixes)check(same(keys.slice(0,p.k),p.keys)&&p.unfilled===Math.max(0,p.k-keys.length));
  }
  check(lists.size===21);
  for(const q of w.requests){
   const label=[q.id,q.side,q.book,q.size].join('|');
   check(methods.includes(q.id)&&sides.includes(q.side)&&books.includes(q.book)&&Number.isInteger(q.size)&&q.size>=2&&q.size<=6&&!requests.has(label));
   requests.add(label);
   check(q.ordered.length<=1&&q.unfilled===1-q.ordered.length);
   for(const g of q.ordered){
    const a=g.map(id=>term(id,q));
    check(a.length===q.size&&a.every(x=>x[3]===q.book)&&[0,1].every(i=>new Set(a.map(x=>x[i])).size===q.size));
   }
  }
  check(requests.size===210);
  const seen=new Set();
  for(const v of w.versions){
   check(digest(v.hash)&&!seen.has(v.hash)&&Number.isFinite(Date.parse(v.graded)));seen.add(v.hash);
   check(Object.keys(v.values).length===ids.size&&v.groups.length===210);
   const observations=new Map();
   for(const id of ids){
    const a=JSON.parse(id),[,player,stat,,line,side]=a;
    const pair=v.values[id];check(Array.isArray(pair)&&pair.length===2);
    const [n,s]=pair;
    if(n===null)check(['pending','void','dnp','unknown'].includes(s));
    else{
     check(Number.isFinite(n)&&s===(n===line?'push':(n>line)===(side==='over')?'hit':'miss'));
     const key=JSON.stringify([a[0],player,stat]);
     check(!observations.has(key)||observations.get(key)===n);observations.set(key,n);
    }
   }
   w.requests.forEach((q,i)=>{
    const expected=q.ordered.map(g=>{
     const states=g.map(id=>v.values[id][1]);
     if(states.includes('void'))return 'void';
     const lost=states.includes('miss');
     if(states.some(s=>s!=='hit'&&s!=='miss'))return lost?'known-miss-incomplete':'incomplete';
     return lost?'miss':'all-correct';
    });
    check(same(expected,v.groups[i]));
   });
  }
 }
}
function astraForwardSummary(weeks,opt){
  const rows=[],groups=[],coverage=[],stats={hit:0,miss:0,pending:0,push:0,void:0,dnp:0,unknown:0};
  let eligible=0,short=0,gained=0,spoiled=0,shared=0,added=0,removed=0,err=0,n=0;
  for(const w of weeks){
    if(w.season!==opt.season||w.week<opt.start||w.week>opt.end)continue;
    if(w.state!=="research"){coverage.push([w.week,w.state]);continue}
    const grade=opt.original?w.versions[0]:w.versions.at(-1);
    const at=id=>w.lists.find(x=>x.id===id&&x.side===opt.side);
    const list=at(opt.method),classic=at("classic");
    if(!list||!classic)throw Error("incomplete method matrix");
    coverage.push([w.week,list.version,list.state,list.reason,w.cutoff,grade?.graded||"pending",w.versions.length]);
    function subset(x){
      return x.rows.slice(opt.lo-1,opt.k).filter(r=>{
        const a=JSON.parse(r.id);return (!opt.stat||opt.stat===a[2])&&(!opt.book||a[3]===opt.book);
      });
    }
    const key=r=>JSON.stringify(JSON.parse(r.id).slice(0,-1)),ref=new Map(subset(classic).map(r=>[key(r),r]));
    const comparable=[list,classic].every(x=>["evaluated-with-output","evaluated-empty","partial"].includes(x.state));
    eligible+=list.eligible;
    if(["evaluated-with-output","evaluated-empty","partial"].includes(list.state))short+=Math.max(0,opt.k-list.rows.length);
    for(const r of subset(list)){
      const [game,id,cat,book,line,side]=JSON.parse(r.id);
      const actor=w.players.find(p=>p.id===id&&p.game_id===game);
      const [v,s]=grade?grade.values[r.id]:[null,"pending"];
      if(!Object.hasOwn(stats,s))throw Error("unknown status");
      stats[s]++;
      const other=ref.get(key(r)),prior=other&&grade?.values[other.id]?.[1];
      if(comparable){
        if(other){shared++;ref.delete(key(r))}else added++;
        gained+=+(prior==="miss"&&s==="hit");spoiled+=+(prior==="hit"&&s==="miss");
      }
      if(Number.isFinite(r.point)&&Number.isFinite(v)){err+=Math.abs(r.point-v);n++}
      rows.push([w.week,r.rank,id,actor.team,actor.opp,cat,book,line,side,r.point??"—",v??"—",s,comparable?(other?prior||"pending":"added"):"unavailable"]);
    }
    if(comparable)removed+=ref.size;
    for(const [i,q]of w.requests.entries())if(q.id===opt.method&&q.side===opt.side&&q.size===opt.size&&(!opt.book||q.book===opt.book)){
      groups.push([w.week,q.book,q.state,q.unfilled?"unfilled":grade?grade.groups[i][0]:"pending",q.ordered.flat().join(" / ")]);
    }
  }
  return {rows,coverage,groups,stats,eligible,short,gained,spoiled,shared,added,removed,mae:n?err/n:null,n};
}
async function astraForwardMount(){
 const el=document.getElementById("a14-forward");
 if(!el)return;
 try{
  const res=await fetch("data/astra-weekly-v1/index.json",{cache:"no-store"});
  if(!res.ok)throw Error("missing");
  const d=await res.json(),w=d.weeks;
  astraCheckForward(d,Object.keys(astraRegistry()));
  if(d.schema!=="astra-score-1"||!w.length||w.some(x=>x.season<=2026)||new Set(w.map(x=>x.season+"-"+x.week)).size!==w.length)throw Error("scope");
  const options=(key,items)=>'<label>'+key+' <select data-filter="'+key+'">'+items.map(x=>'<option>'+esc(x)+'</option>').join("")+'</select></label>';
  const markets=new Set(w.flatMap(x=>x.lists?.flatMap(l=>l.rows.map(r=>r.id).map(r=>JSON.parse(r)[2]))||[]));
  const weeks=Array.from({length:18},(_,i)=>i+1);
  el.innerHTML='<summary>Weekly research issues · full game</summary><p>Statistical results only. Witness and settlement unverified. Mixed permits either side. Market and rank filters apply to singles after ranking. Groups keep original settings.</p>'+
    options("season",[...new Set(w.map(x=>x.season))].sort().reverse())+
    options("start",weeks)+options("end",weeks.slice().reverse())+
    options("method",Object.keys(astraRegistry()))+options("side",["mixed","under","over"])+
    options("book",["all","dk","sleeper"])+options("stat",["all",...markets])+
    options("lo",weeks.slice(0,12))+options("k",[12,10,6,5,3,2,1])+
    options("size",[2,3,4,5,6])+options("edition",["latest","first"])+'<div aria-live="polite"></div>';
  function draw(){
   const out=el.querySelector("div");
   try{
    const o=Object.fromEntries(Array.from(el.querySelectorAll("select"),s=>[s.dataset.filter,s.value==="all"?null:s.value]));
    for(const k of ["start","end","season","lo","k","size"])o[k]=Number(o[k]);
    if(o.start>o.end||o.lo>o.k){out.textContent="Choose an ascending range.";return}
    const a=astraForwardSummary(w,{...o,original:o.edition==="first"}),s=a.stats,n=s.hit+s.miss;
    const list=(title,items)=>'<details><summary>'+title+'</summary>'+items.map(row=>'<p>'+row.map(esc).join(" · ")+'</p>').join("")+'</details>';
    out.innerHTML='<p>'+Object.entries(s).map(([k,v])=>k+' '+v).join(" · ")+'</p><p>Accuracy '+(n?(100*s.hit/n).toFixed(1)+'%':'undefined')+
      ' · MAE '+(o.stat&&a.n?a.mae.toFixed(2)+' ('+a.n+')':'select a single supported market')+
      '</p><p>Before post-filters · eligible '+a.eligible+' · short slots '+a.short+'</p><p>Compared with available Classic lists · shared '+a.shared+' · added '+a.added+' · removed '+a.removed+' · corrected '+a.gained+' · spoiled '+a.spoiled+'</p>'+
      list("Issues, cutoffs and grade editions",a.coverage)+list("Week · rank · player ID · team · opponent · stat · book · line · side · point · actual · grade · Classic",a.rows)+
      list("Weekly groups · research only",a.groups);
   }catch{out.textContent="Inconsistent weekly data. Results withheld."}
  }
  el.addEventListener("change",draw);draw();
 }catch{el.textContent="Forward comparisons unavailable. No verified weekly feed loaded."}
}

function astraScoreboard() {
  const select=(id,label,values)=>`<label>${label}<select id="a14-${id}" style="max-width:100%">${values.map(x=>`<option>${x}</option>`).join("")}</select></label>`;
  return `<details id="a14-history" style="overflow-wrap:anywhere"><summary>Historical replay · Top Picks & groups</summary>
    <p>2026, weeks 4–16 · Website simulations only. Original Classic lists include earlier models through Week 12. Weeks 6–12 use a historical compatibility calculation. Week 4 has two partial snapshots but no complete pregame origin. Week 5 was old, 13–15 were late and 16 was stale. Missing weeks cannot count as successful weeks.</p>
    <div class="rr-fields">${select("side","Side",["Combined","Overs","Unders"])}${select("k","Top Picks",[1,2,3,5,6,10,12])}
    ${select("size","Group legs",[2,3,4,5,6])}${select("book","Groups only",["DraftKings","Sleeper"])}
    ${select("from","First week",Array.from({length:13},(_,i)=>i+4))}${select("to","Last week",Array.from({length:13},(_,i)=>16-i))}</div>
    <p>Combined takes K total. Original side ranks interleave by rank then stable identifier. Under Research Combined repeats its Under list. Singles use the saved board across books. Groups request one per week, player and game limits five, distinct players and games per group. No simultaneous book availability or settlement assumed.</p>
    <div id="a14-issued"></div>
    <div id="a14-scores" aria-live="polite"></div>
    <small>Hit rate uses wins and losses only. All 105 primary rules and 42 supplementary rules are exposed historical comparisons. Small, overlapping samples cannot verify future accuracy. Individual replay bindings are withheld for private audit.</small>
  </details>`;
}
function astraMountScores() {
  const [states,grades,data]=[["disabled","evaluated-empty","evaluated-with-output","missing-origin","stale","unavailable","unsupported"],["all-correct","incomplete","incomplete-loss","miss","unfilled"],{"classic":[[[[[3,0,0,0,0,0,0],[2,1,1,0,0,0,1],[2,1,1,0,0,0,0],[2,1,0,1,0,0,1],[2,1,0,1,0,0,0],[2,1,1,0,0,0,1],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1]],[[3,0,0,0,0,0,0],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,0,2,0,0,1],[2,2,2,0,0,0,1],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,2,0,0,0,1],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1]],[[3,0,0,0,0,0,0],[2,3,1,2,0,0,2],[2,3,1,2,0,0,2],[2,3,2,1,0,0,2],[2,3,0,3,0,0,2],[2,3,3,0,0,0,1],[2,3,2,1,0,0,1],[2,3,2,1,0,0,2],[2,3,2,1,0,0,2],[2,3,1,2,0,0,2],[2,3,1,2,0,0,1],[2,3,1,2,0,0,2],[2,3,2,1,0,0,2]],[[3,0,0,0,0,0,0],[2,5,3,2,0,0,3],[2,5,3,2,0,0,3],[2,5,2,3,0,0,2],[2,5,2,3,0,0,3],[2,5,4,1,0,0,2],[2,5,2,3,0,0,2],[2,5,3,2,0,0,3],[2,5,4,1,0,0,3],[2,5,2,3,0,0,3],[2,5,3,2,0,0,3],[2,5,3,2,0,0,3],[2,5,4,1,0,0,3]],[[3,0,0,0,0,0,0],[2,6,3,3,0,0,3],[2,6,3,3,0,0,3],[2,6,3,3,0,0,3],[2,6,3,3,0,0,3],[2,6,4,2,0,0,3],[2,6,3,3,0,0,3],[2,6,4,2,0,0,3],[2,6,5,1,0,0,3],[2,6,2,4,0,0,3],[2,6,4,2,0,0,3],[2,6,3,3,0,0,3],[2,6,5,1,0,0,3]],[[3,0,0,0,0,0,0],[2,10,5,5,0,0,5],[2,10,4,6,0,0,5],[2,10,5,4,0,1,5],[2,10,4,6,0,0,5],[2,10,5,4,0,1,5],[2,10,5,5,0,0,5],[2,10,6,4,0,0,5],[2,10,8,2,0,0,5],[2,10,5,5,0,0,5],[2,10,7,3,0,0,5],[2,10,6,4,0,0,5],[2,10,7,3,0,0,5]],[[3,0,0,0,0,0,0],[2,12,6,6,0,0,6],[2,12,6,6,0,0,6],[2,12,6,5,0,1,6],[2,12,5,7,0,0,6],[2,12,7,4,0,1,6],[2,12,6,6,0,0,6],[2,12,8,4,0,0,6],[2,12,9,3,0,0,6],[2,12,5,7,0,0,6],[2,12,7,5,0,0,6],[2,12,8,4,0,0,6],[2,12,8,4,0,0,6]]],[[[3,0,0,0,0,0,0],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1]],[[3,0,0,0,0,0,0],[2,2,1,1,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2]],[[3,0,0,0,0,0,0],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3]],[[3,0,0,0,0,0,0],[2,5,3,2,0,0,5],[2,5,1,4,0,0,5],[2,5,4,1,0,0,5],[2,5,1,4,0,0,5],[2,5,1,3,0,1,5],[2,5,2,3,0,0,5],[2,5,3,2,0,0,5],[2,5,3,2,0,0,5],[2,5,2,3,0,0,5],[2,5,4,1,0,0,5],[2,5,3,2,0,0,5],[2,5,2,3,0,0,5]],[[3,0,0,0,0,0,0],[2,6,3,3,0,0,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,1,5,0,0,6],[2,6,2,3,0,1,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,3,3,0,0,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,4,2,0,0,6],[2,6,2,4,0,0,6]],[[3,0,0,0,0,0,0],[2,10,7,3,0,0,10],[2,10,3,7,0,0,10],[2,10,7,3,0,0,10],[2,10,3,7,0,0,10],[2,10,4,5,0,1,10],[2,10,5,5,0,0,10],[2,10,5,5,0,0,10],[2,10,4,5,0,1,10],[2,10,3,6,0,1,10],[2,10,6,4,0,0,10],[2,10,6,4,0,0,10],[2,10,4,6,0,0,10]],[[3,0,0,0,0,0,0],[2,12,9,3,0,0,12],[2,12,4,8,0,0,12],[2,12,7,5,0,0,12],[2,12,4,8,0,0,12],[2,12,5,6,0,1,12],[2,12,7,5,0,0,12],[2,12,6,6,0,0,12],[2,12,5,5,0,2,12],[2,12,4,7,0,1,12],[2,12,7,5,0,0,12],[2,12,7,5,0,0,12],[2,12,4,8,0,0,12]]],[[[3,0,0,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[2,5,2,3,0,0,0],[2,5,3,2,0,0,0],[2,5,1,3,0,1,0],[2,5,3,2,0,0,0],[2,5,4,1,0,0,0],[2,5,3,2,0,0,0],[2,5,3,2,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,5,3,2,0,0,0],[2,5,3,2,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[2,6,3,3,0,0,0],[2,6,4,2,0,0,0],[2,6,2,3,0,1,0],[2,6,4,2,0,0,0],[2,6,5,1,0,0,0],[2,6,4,2,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0],[2,6,3,3,0,0,0],[2,6,3,3,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[2,10,5,5,0,0,0],[2,10,7,3,0,0,0],[2,10,5,4,0,1,0],[2,10,5,5,0,0,0],[2,10,9,1,0,0,0],[2,10,6,3,0,1,0],[2,10,7,3,0,0,0],[2,10,9,0,0,1,0],[2,10,7,3,0,0,0],[2,10,5,5,0,0,0],[2,10,6,4,0,0,0],[2,10,10,0,0,0,0]],[[3,0,0,0,0,0,0],[2,12,5,7,0,0,0],[2,12,8,4,0,0,0],[2,12,6,5,0,1,0],[2,12,6,6,0,0,0],[2,12,11,1,0,0,0],[2,12,7,4,0,1,0],[2,12,8,4,0,0,0],[2,12,11,0,0,1,0],[2,12,8,4,0,0,0],[2,12,7,5,0,0,0],[2,12,7,5,0,0,0],[2,12,11,1,0,0,0]]]],[[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,0],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,1],[2,0,3],[2,3,1],[2,3,2],[2,3,1],[2,3,2],[2,3,2],[2,3,1],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,2],[2,0,4],[2,3,1],[2,2,2],[2,3,1],[2,3,2],[2,3,3],[2,3,1],[2,3,3],[2,3,2],[2,3,3]],[[3,4,0],[4,4,0],[2,3,2],[2,0,5],[2,3,1],[2,2,3],[2,3,1],[2,3,3],[2,3,3],[2,3,2],[2,3,4],[2,3,3],[2,3,4]],[[3,4,0],[4,4,0],[2,3,2],[2,3,5],[2,3,1],[2,2,3],[2,3,2],[2,3,3],[2,3,4],[2,3,2],[2,3,4],[2,3,4],[2,3,4]]],[[[3,4,0],[4,4,0],[2,3,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[2,0,2],[1,4,0]],[[3,4,0],[4,4,0],[2,2,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,0],[2,2,0],[2,3,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,1],[2,0,3],[2,3,1],[2,2,0],[2,3,0],[2,3,2],[2,3,2],[2,3,1],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,1],[2,0,4],[2,3,1],[2,2,1],[2,3,0],[2,3,2],[2,3,2],[2,3,2],[2,3,3],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,2],[2,0,5],[2,3,1],[2,2,1],[2,3,1],[2,3,3],[2,3,2],[2,3,2],[2,3,3],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,2],[2,3,5],[2,3,2],[2,2,1],[2,3,2],[2,3,3],[2,3,3],[2,3,2],[2,3,4],[2,3,4],[2,3,4]]],[[[3,4,0],[4,4,0],[1,4,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[2,0,2],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,0,2],[2,3,1],[2,3,1],[2,0,2],[2,3,1],[2,3,1],[2,0,2],[2,3,1],[2,3,1],[2,0,2],[2,0,2]],[[3,4,0],[4,4,0],[2,3,2],[2,3,1],[2,3,2],[2,3,2],[2,3,1],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[2,3,3],[2,3,1],[2,3,3],[2,3,3],[2,3,2],[2,3,2],[2,0,4],[2,3,2],[2,3,3],[2,3,3],[2,0,4]],[[3,4,0],[4,4,0],[2,3,3],[2,2,1],[2,3,3],[2,3,4],[2,3,3],[2,3,3],[2,0,5],[2,3,2],[2,3,3],[2,3,4],[2,0,5]],[[3,4,0],[4,4,0],[2,3,4],[2,2,2],[2,3,4],[2,3,5],[2,3,3],[2,3,4],[2,0,6],[2,3,3],[2,3,3],[2,3,5],[2,0,6]]],[[[3,4,0],[4,4,0],[2,3,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[2,2,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]]]],"raw":[[[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,1],[2,2,1,1,0,0,1],[2,2,2,0,0,0,1],[2,2,0,1,0,1,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,2],[2,2,2,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,0,3,0,0,3],[2,3,2,1,0,0,2],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,2],[2,3,1,2,0,0,1],[2,3,3,0,0,0,2],[2,3,1,1,0,1,3],[2,3,1,2,0,0,2],[2,3,2,1,0,0,3],[2,3,2,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,1,4,0,0,4],[2,5,3,1,0,1,3],[2,5,1,3,0,1,4],[2,5,1,4,0,0,5],[2,5,4,1,0,0,4],[2,5,3,2,0,0,2],[2,5,4,1,0,0,4],[2,5,2,2,0,1,4],[2,5,2,3,0,0,4],[2,5,3,2,0,0,4],[2,5,3,2,0,0,4]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,2,4,0,0,4],[2,6,4,1,0,1,4],[2,6,1,3,0,2,5],[2,6,2,4,0,0,6],[2,6,5,1,0,0,5],[2,6,3,3,0,0,3],[2,6,4,2,0,0,5],[2,6,3,2,0,1,5],[2,6,2,4,0,0,5],[2,6,4,2,0,0,4],[2,6,3,3,0,0,5]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,3,6,0,1,8],[2,10,8,1,0,1,7],[2,10,3,5,0,2,7],[2,10,5,5,0,0,8],[2,10,8,2,0,0,9],[2,10,4,6,0,0,7],[2,10,7,2,0,1,8],[2,10,5,4,0,1,6],[2,10,4,6,0,0,9],[2,10,8,2,0,0,7],[2,10,7,3,0,0,7]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,3,8,0,1,8],[2,12,10,1,0,1,8],[2,12,5,5,0,2,9],[2,12,7,5,0,0,10],[2,12,9,3,0,0,11],[2,12,4,8,0,0,9],[2,12,9,2,0,1,9],[2,12,6,5,0,1,8],[2,12,4,8,0,0,11],[2,12,9,3,0,0,9],[2,12,9,3,0,0,9]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,2],[2,2,0,1,0,1,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,0,3,0,0,3],[2,3,3,0,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,3,0,0,0,3],[2,3,1,1,0,1,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,2,1,0,0,3]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,1,4,0,0,5],[2,5,5,0,0,0,5],[2,5,1,2,0,2,5],[2,5,1,4,0,0,5],[2,5,4,1,0,0,5],[2,5,2,3,0,0,5],[2,5,3,2,0,0,5],[2,5,3,1,0,1,5],[2,5,2,3,0,0,5],[2,5,4,1,0,0,5],[2,5,2,3,0,0,5]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,1,4,0,1,6],[2,6,6,0,0,0,6],[2,6,1,3,0,2,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,3,2,0,1,6],[2,6,3,3,0,0,6],[2,6,5,1,0,0,6],[2,6,3,3,0,0,6]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,3,6,0,1,10],[2,10,8,2,0,0,10],[2,10,4,4,0,2,10],[2,10,5,5,0,0,10],[2,10,8,2,0,0,10],[2,10,2,8,0,0,10],[2,10,7,2,0,1,10],[2,10,4,5,0,1,10],[2,10,4,6,0,0,10],[2,10,8,2,0,0,10],[2,10,6,4,0,0,10]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,4,7,0,1,12],[2,12,10,2,0,0,12],[2,12,4,6,0,2,12],[2,12,6,6,0,0,12],[2,12,8,4,0,0,12],[2,12,4,8,0,0,12],[2,12,9,2,0,1,12],[2,12,4,7,0,1,12],[2,12,5,7,0,0,12],[2,12,9,3,0,0,12],[2,12,7,5,0,0,12]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,0,1,0,1,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,0,2,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,1,2,0,0,0],[2,3,1,1,0,1,0],[2,3,1,2,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,2,3,0,0,0],[2,5,2,2,0,1,0],[2,5,2,3,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,5,3,2,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,5,4,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,3,3,0,0,0],[2,6,3,2,0,1,0],[2,6,3,3,0,0,0],[2,6,5,1,0,0,0],[2,6,3,3,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0],[2,6,4,2,0,0,0],[2,6,5,1,0,0,0],[2,6,5,1,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,7,3,0,0,0],[2,10,6,3,0,1,0],[2,10,4,6,0,0,0],[2,10,8,2,0,0,0],[2,10,5,4,0,1,0],[2,10,6,4,0,0,0],[2,10,9,1,0,0,0],[2,10,7,3,0,0,0],[2,10,9,1,0,0,0],[2,10,6,4,0,0,0],[2,10,7,3,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,8,4,0,0,0],[2,12,8,3,0,1,0],[2,12,4,8,0,0,0],[2,12,10,2,0,0,0],[2,12,6,5,0,1,0],[2,12,6,6,0,0,0],[2,12,11,1,0,0,0],[2,12,8,4,0,0,0],[2,12,10,2,0,0,0],[2,12,7,5,0,0,0],[2,12,9,3,0,0,0]]]],[[[[[3,4,0],[4,4,0],[2,3,0],[2,3,1],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[2,0,2],[2,2,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,1],[2,3,2],[2,3,1],[2,3,0],[2,3,2],[2,3,1],[2,0,3],[2,2,1],[2,3,1],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,1],[2,2,2],[2,3,2],[2,3,1],[2,3,3],[2,3,2],[2,3,3],[2,2,2],[2,3,2],[2,3,2],[2,3,3]],[[3,4,0],[4,4,0],[2,3,2],[2,2,3],[2,3,2],[2,3,2],[2,3,4],[2,3,2],[2,3,3],[2,2,2],[2,3,3],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,2],[2,2,4],[2,3,3],[2,3,2],[2,3,4],[2,3,2],[2,3,4],[2,2,3],[2,3,3],[2,3,4],[2,3,3]]],[[[3,4,0],[4,4,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[2,0,2],[2,2,0],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,1],[2,0,3],[2,3,1],[2,3,0],[2,3,2],[2,3,1],[2,0,3],[2,2,1],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,1],[2,0,4],[2,3,1],[2,3,1],[2,3,3],[2,3,1],[2,3,3],[2,2,2],[2,3,3],[2,3,3],[2,3,2]],[[3,4,0],[4,4,0],[2,3,2],[2,0,5],[2,3,2],[2,3,1],[2,3,4],[2,3,2],[2,3,3],[2,2,3],[2,3,3],[2,3,4],[2,3,2]],[[3,4,0],[4,4,0],[2,3,2],[2,0,6],[2,3,3],[2,3,1],[2,3,4],[2,3,2],[2,3,4],[2,2,4],[2,3,3],[2,3,5],[2,3,3]]],[[[3,4,0],[4,4,0],[1,4,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,1],[2,2,0],[2,3,1],[2,0,2],[2,3,0],[2,3,1],[2,0,2],[2,3,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,1],[2,2,1],[2,3,1],[2,0,3],[2,3,1],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[2,3,2],[2,2,1],[2,3,2],[2,0,4],[2,3,2],[2,3,2],[2,0,4],[2,3,2],[2,3,3],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,3],[2,2,2],[2,3,3],[2,3,4],[2,3,2],[2,3,2],[2,0,5],[2,3,3],[2,3,4],[2,3,4],[2,3,3]],[[3,4,0],[4,4,0],[2,3,4],[2,2,3],[2,3,3],[2,3,5],[2,3,3],[2,3,3],[1,4,0],[2,3,3],[2,3,5],[2,3,4],[2,3,4]]],[[[3,4,0],[4,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]]]],"half":[[[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,1,1,0,0,1],[2,2,2,0,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,2,0,0,0,2],[2,2,0,2,0,0,1],[2,2,1,1,0,0,2],[2,2,2,0,0,0,1],[2,2,1,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,1,2,0,0,2],[2,3,3,0,0,0,2],[2,3,0,3,0,0,2],[2,3,1,2,0,0,3],[2,3,2,1,0,0,2],[2,3,1,2,0,0,2],[2,3,2,1,0,0,3],[2,3,1,2,0,0,1],[2,3,2,1,0,0,3],[2,3,2,1,0,0,1],[2,3,2,1,0,0,3]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,1,4,0,0,3],[2,5,4,1,0,0,3],[2,5,2,3,0,0,3],[2,5,2,3,0,0,4],[2,5,2,3,0,0,4],[2,5,2,3,0,0,3],[2,5,3,2,0,0,4],[2,5,1,3,0,1,3],[2,5,3,2,0,0,4],[2,5,3,2,0,0,2],[2,5,3,2,0,0,4]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,1,5,0,0,4],[2,6,5,1,0,0,4],[2,6,3,3,0,0,4],[2,6,3,3,0,0,4],[2,6,3,3,0,0,5],[2,6,3,3,0,0,4],[2,6,3,2,0,1,5],[2,6,2,3,0,1,4],[2,6,4,2,0,0,5],[2,6,4,2,0,0,3],[2,6,4,2,0,0,4]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,2,8,0,0,6],[2,10,7,2,0,1,7],[2,10,5,4,0,1,8],[2,10,6,3,0,1,7],[2,10,6,4,0,0,8],[2,10,5,5,0,0,8],[2,10,6,3,0,1,7],[2,10,4,5,0,1,7],[2,10,4,6,0,0,9],[2,10,7,3,0,0,7],[2,10,6,4,0,0,7]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,4,8,0,0,7],[2,12,9,2,0,1,8],[2,12,5,5,0,2,9],[2,12,7,4,0,1,8],[2,12,7,5,0,0,9],[2,12,7,5,0,0,9],[2,12,6,5,0,1,9],[2,12,5,6,0,1,9],[2,12,6,6,0,0,9],[2,12,8,4,0,0,9],[2,12,7,5,0,0,9]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,0,2,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,0,1,0,1,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,0,3,0,0,3],[2,3,3,0,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,0,2,0,1,3],[2,3,2,1,0,0,3],[2,3,2,1,0,0,3],[2,3,2,1,0,0,3]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,0,5,0,0,5],[2,5,4,1,0,0,5],[2,5,2,3,0,0,5],[2,5,2,3,0,0,5],[2,5,2,3,0,0,5],[2,5,3,2,0,0,5],[2,5,2,2,0,1,5],[2,5,2,2,0,1,5],[2,5,4,1,0,0,5],[2,5,3,2,0,0,5],[2,5,2,3,0,0,5]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,0,6,0,0,6],[2,6,5,1,0,0,6],[2,6,3,3,0,0,6],[2,6,3,3,0,0,6],[2,6,2,4,0,0,6],[2,6,4,2,0,0,6],[2,6,3,2,0,1,6],[2,6,2,3,0,1,6],[2,6,4,2,0,0,6],[2,6,4,2,0,0,6],[2,6,3,3,0,0,6]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,3,7,0,0,10],[2,10,8,2,0,0,10],[2,10,4,4,0,2,10],[2,10,5,4,0,1,10],[2,10,5,5,0,0,10],[2,10,5,5,0,0,10],[2,10,4,5,0,1,10],[2,10,4,5,0,1,10],[2,10,5,5,0,0,10],[2,10,7,3,0,0,10],[2,10,4,6,0,0,10]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,5,7,0,0,12],[2,12,9,3,0,0,12],[2,12,4,6,0,2,12],[2,12,5,6,0,1,12],[2,12,7,5,0,0,12],[2,12,5,7,0,0,12],[2,12,6,5,0,1,12],[2,12,5,6,0,1,12],[2,12,7,5,0,0,12],[2,12,9,3,0,0,12],[2,12,5,7,0,0,12]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,2,1,0,0,0],[2,3,1,1,0,1,0],[2,3,1,2,0,0,0],[2,3,3,0,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,3,2,0,0,0],[2,5,3,1,0,1,0],[2,5,2,3,0,0,0],[2,5,4,1,0,0,0],[2,5,3,2,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,5,4,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,4,2,0,0,0],[2,6,3,2,0,1,0],[2,6,3,3,0,0,0],[2,6,5,1,0,0,0],[2,6,4,2,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0],[2,6,3,3,0,0,0],[2,6,5,1,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,7,3,0,0,0],[2,10,5,4,0,1,0],[2,10,4,6,0,0,0],[2,10,8,2,0,0,0],[2,10,6,3,0,1,0],[2,10,5,5,0,0,0],[2,10,10,0,0,0,0],[2,10,7,3,0,0,0],[2,10,8,2,0,0,0],[2,10,6,4,0,0,0],[2,10,9,1,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,7,5,0,0,0],[2,12,6,5,0,1,0],[2,12,5,7,0,0,0],[2,12,10,2,0,0,0],[2,12,8,3,0,1,0],[2,12,6,6,0,0,0],[2,12,12,0,0,0,0],[2,12,9,3,0,0,0],[2,12,8,4,0,0,0],[2,12,7,5,0,0,0],[2,12,9,3,0,0,0]]]],[[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,0],[2,3,0],[2,3,1],[2,3,1],[2,0,2],[2,3,0],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,0],[2,3,2],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,2],[2,3,1],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,0],[2,3,3],[2,3,2],[2,3,2],[2,3,2],[2,3,2],[2,3,3],[2,2,1],[2,3,2],[2,3,2],[2,3,3]],[[3,4,0],[4,4,0],[2,3,1],[2,3,4],[2,3,3],[2,3,3],[2,3,3],[2,3,3],[2,3,3],[2,2,2],[2,3,3],[2,3,3],[2,3,4]],[[3,4,0],[4,4,0],[2,3,2],[2,3,5],[2,3,3],[2,2,3],[2,3,4],[2,3,3],[2,3,3],[2,2,2],[2,3,4],[2,3,4],[2,3,5]]],[[[3,4,0],[4,4,0],[2,3,0],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[2,2,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,0],[2,3,0],[2,3,1],[2,3,0],[2,0,2],[2,2,0],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,0],[2,0,3],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,2],[2,2,0],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,0],[2,0,4],[2,3,2],[2,2,1],[2,3,2],[2,3,2],[2,3,2],[2,2,1],[2,3,3],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,0],[2,0,5],[2,3,2],[2,2,2],[2,3,3],[2,3,3],[2,3,2],[2,2,2],[2,3,4],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,0],[2,0,6],[2,3,3],[2,2,2],[2,3,4],[2,3,3],[2,3,3],[2,2,2],[2,3,5],[2,3,4],[2,3,4]]],[[[3,4,0],[4,4,0],[1,4,0],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,1],[2,3,1],[2,3,1],[2,0,2],[2,3,1],[2,3,1],[2,0,2],[2,3,1],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,2],[2,2,1],[2,3,1],[2,0,3],[2,3,1],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[2,3,3],[2,2,2],[2,3,2],[2,3,3],[2,3,2],[2,3,2],[2,0,4],[2,3,1],[2,3,3],[2,3,3],[2,0,4]],[[3,4,0],[4,4,0],[2,3,4],[2,2,2],[2,3,3],[2,3,4],[2,3,3],[2,3,2],[2,0,5],[2,3,2],[2,3,4],[2,3,3],[2,0,5]],[[3,4,0],[4,4,0],[2,3,4],[2,2,2],[2,3,3],[2,3,5],[2,3,3],[2,3,2],[2,0,6],[2,3,3],[2,3,5],[2,3,4],[2,3,5]]],[[[3,4,0],[4,4,0],[2,3,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[2,2,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]]]],"under":[[[[[3,0,0,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,1,0,0,1,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,0,2,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[2,3,1,2,0,0,0],[2,3,1,2,0,0,0],[2,3,2,0,0,1,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,6,5,1,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,6,5,1,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,7,5,2,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,7,6,1,0,0,0],[2,7,6,1,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,7,5,2,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,7,6,1,0,0,0],[2,7,6,1,0,0,0]]],[[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]],[[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0],[6,0,0,0,0,0,0]]],[[[3,0,0,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,1,0,0,1,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,2,0,0,0,0],[2,2,0,2,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[2,3,1,2,0,0,0],[2,3,1,2,0,0,0],[2,3,2,0,0,1,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,6,5,1,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,6,5,1,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,7,5,2,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,7,6,1,0,0,0],[2,7,6,1,0,0,0]],[[3,0,0,0,0,0,0],[2,4,1,3,0,0,0],[2,3,1,2,0,0,0],[2,4,3,0,0,1,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,3,2,1,0,0,0],[2,7,5,2,0,0,0],[2,6,6,0,0,0,0],[2,5,3,2,0,0,0],[2,4,3,1,0,0,0],[2,7,6,1,0,0,0],[2,7,6,1,0,0,0]]]],[[[[[3,4,0],[4,4,0],[2,3,1],[2,1,1],[2,0,2],[2,0,2],[2,3,1],[2,0,2],[2,0,2],[2,3,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,1],[1,4,0],[2,0,3],[2,0,3],[1,4,0],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[2,0,4],[1,4,0],[2,3,3],[2,0,4],[1,4,0],[1,4,0],[2,3,3],[2,0,4]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[2,3,4],[2,0,5],[1,4,0],[1,4,0],[2,3,4],[2,3,4]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[2,3,4],[1,4,0],[1,4,0],[1,4,0],[2,3,5],[1,4,0]]],[[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]]],[[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]],[[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0],[6,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,1],[2,1,1],[2,0,2],[2,0,2],[2,3,1],[2,0,2],[2,0,2],[2,3,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,1],[1,4,0],[2,0,3],[2,0,3],[1,4,0],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[2,0,4],[1,4,0],[2,3,3],[2,0,4],[1,4,0],[1,4,0],[2,3,3],[2,0,4]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[2,3,4],[2,0,5],[1,4,0],[1,4,0],[2,3,4],[2,3,4]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[2,3,4],[1,4,0],[1,4,0],[1,4,0],[2,3,5],[1,4,0]]],[[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]]]],"workload":[[[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0],[5,0,0,0,0,0,0]]]],[[[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]],[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]]],[[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]],[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]]],[[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]],[[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]],[[3,4,0],[4,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0],[5,4,0]]]]]],"consensus":[[[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,1],[2,1,0,1,0,0,0],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,1],[2,2,1,1,0,0,2],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,2,0,0,0,1],[2,2,0,1,0,1,2],[2,2,1,1,0,0,1],[2,2,1,1,0,0,1],[2,2,2,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,0,3,0,0,2],[2,3,2,1,0,0,2],[2,3,1,2,0,0,1],[2,3,1,2,0,0,3],[2,3,2,1,0,0,2],[2,3,1,2,0,0,1],[2,3,3,0,0,0,2],[2,3,0,2,0,1,2],[2,3,1,2,0,0,2],[2,3,2,1,0,0,1],[2,3,2,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,1,4,0,0,3],[2,5,3,1,0,1,3],[2,5,2,3,0,0,3],[2,5,3,2,0,0,4],[2,5,3,2,0,0,4],[2,5,2,3,0,0,3],[2,5,3,2,0,0,4],[2,5,2,2,0,1,4],[2,5,2,3,0,0,4],[2,5,4,1,0,0,3],[2,5,3,2,0,0,3]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,1,5,0,0,4],[2,6,4,1,0,1,3],[2,6,3,3,0,0,4],[2,6,4,2,0,0,4],[2,6,4,2,0,0,5],[2,6,3,3,0,0,4],[2,6,3,2,0,1,5],[2,6,2,3,0,1,5],[2,6,2,4,0,0,5],[2,6,5,1,0,0,3],[2,6,4,2,0,0,4]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,2,8,0,0,6],[2,10,7,2,0,1,5],[2,10,5,5,0,0,7],[2,10,6,4,0,0,7],[2,10,7,3,0,0,9],[2,10,5,5,0,0,7],[2,10,6,3,0,1,8],[2,10,4,5,0,1,7],[2,10,4,6,0,0,9],[2,10,6,4,0,0,7],[2,10,7,3,0,0,7]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,4,8,0,0,6],[2,12,9,2,0,1,6],[2,12,5,7,0,0,9],[2,12,8,4,0,0,8],[2,12,8,4,0,0,11],[2,12,7,5,0,0,9],[2,12,7,4,0,1,10],[2,12,5,6,0,1,8],[2,12,6,6,0,0,9],[2,12,8,4,0,0,9],[2,12,8,4,0,0,9]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,0,1,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1],[2,1,1,0,0,0,1]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,0,2,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,2],[2,2,0,1,0,1,2],[2,2,1,1,0,0,2],[2,2,2,0,0,0,2],[2,2,1,1,0,0,2]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,0,3,0,0,3],[2,3,3,0,0,0,3],[2,3,1,2,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,1,2,0,0,3],[2,3,2,1,0,0,3],[2,3,1,1,0,1,3],[2,3,1,2,0,0,3],[2,3,3,0,0,0,3],[2,3,1,2,0,0,3]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,0,5,0,0,5],[2,5,5,0,0,0,5],[2,5,3,2,0,0,5],[2,5,3,2,0,0,5],[2,5,3,2,0,0,5],[2,5,2,3,0,0,5],[2,5,2,2,0,1,5],[2,5,2,2,0,1,5],[2,5,2,3,0,0,5],[2,5,4,1,0,0,5],[2,5,3,2,0,0,5]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,0,6,0,0,6],[2,6,6,0,0,0,6],[2,6,4,2,0,0,6],[2,6,3,3,0,0,6],[2,6,4,2,0,0,6],[2,6,2,4,0,0,6],[2,6,3,2,0,1,6],[2,6,3,2,0,1,6],[2,6,3,3,0,0,6],[2,6,4,2,0,0,6],[2,6,4,2,0,0,6]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,2,8,0,0,10],[2,10,8,2,0,0,10],[2,10,4,6,0,0,10],[2,10,5,4,0,1,10],[2,10,7,3,0,0,10],[2,10,5,5,0,0,10],[2,10,5,4,0,1,10],[2,10,3,6,0,1,10],[2,10,4,6,0,0,10],[2,10,6,4,0,0,10],[2,10,6,4,0,0,10]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,3,9,0,0,12],[2,12,9,3,0,0,12],[2,12,4,7,0,1,12],[2,12,6,5,0,1,12],[2,12,8,4,0,0,12],[2,12,6,6,0,0,12],[2,12,7,4,0,1,12],[2,12,4,7,0,1,12],[2,12,5,7,0,0,12],[2,12,6,6,0,0,12],[2,12,6,6,0,0,12]]],[[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,1,0,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,0,1,0,0,0],[2,1,1,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,2,1,1,0,0,0],[2,2,0,1,0,1,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0],[2,2,0,2,0,0,0],[2,2,1,1,0,0,0],[2,2,1,1,0,0,0],[2,2,2,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,3,1,2,0,0,0],[2,3,1,1,0,1,0],[2,3,1,2,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0],[2,3,1,2,0,0,0],[2,3,2,1,0,0,0],[2,3,2,1,0,0,0],[2,3,3,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,5,3,2,0,0,0],[2,5,2,2,0,1,0],[2,5,3,2,0,0,0],[2,5,5,0,0,0,0],[2,5,2,3,0,0,0],[2,5,4,1,0,0,0],[2,5,5,0,0,0,0],[2,5,3,2,0,0,0],[2,5,4,1,0,0,0],[2,5,3,2,0,0,0],[2,5,5,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,6,4,2,0,0,0],[2,6,3,2,0,1,0],[2,6,4,2,0,0,0],[2,6,5,1,0,0,0],[2,6,3,3,0,0,0],[2,6,4,2,0,0,0],[2,6,6,0,0,0,0],[2,6,4,2,0,0,0],[2,6,5,1,0,0,0],[2,6,3,3,0,0,0],[2,6,6,0,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,10,6,4,0,0,0],[2,10,6,3,0,1,0],[2,10,5,5,0,0,0],[2,10,8,2,0,0,0],[2,10,5,4,0,1,0],[2,10,5,5,0,0,0],[2,10,9,1,0,0,0],[2,10,8,2,0,0,0],[2,10,9,1,0,0,0],[2,10,5,5,0,0,0],[2,10,9,1,0,0,0]],[[3,0,0,0,0,0,0],[4,0,0,0,0,0,0],[2,12,8,4,0,0,0],[2,12,8,3,0,1,0],[2,12,5,7,0,0,0],[2,12,9,3,0,0,0],[2,12,7,4,0,1,0],[2,12,6,6,0,0,0],[2,12,11,1,0,0,0],[2,12,9,3,0,0,0],[2,12,9,3,0,0,0],[2,12,7,5,0,0,0],[2,12,10,2,0,0,0]]]],[[[[[3,4,0],[4,4,0],[2,3,0],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,0,2],[2,2,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,0],[2,2,1],[2,3,2],[2,3,2],[2,3,2],[2,3,1],[2,0,3],[2,2,0],[2,3,1],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,0],[2,2,2],[2,3,2],[2,3,3],[2,3,2],[2,3,2],[2,3,3],[2,2,1],[2,3,2],[2,3,3],[2,3,2]],[[3,4,0],[4,4,0],[2,3,0],[2,2,3],[2,3,3],[2,3,3],[2,3,3],[2,3,2],[2,3,3],[2,2,2],[2,3,2],[2,3,4],[2,3,3]],[[3,4,0],[4,4,0],[2,3,1],[2,2,4],[2,3,4],[2,3,4],[2,3,4],[2,3,3],[2,3,4],[2,2,2],[2,3,3],[2,3,4],[2,3,4]]],[[[3,4,0],[4,4,0],[2,3,1],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,0],[2,0,2],[2,3,1],[2,3,1],[2,3,1],[2,3,1],[2,0,2],[2,2,0],[2,3,1],[2,3,1],[2,3,1]],[[3,4,0],[4,4,0],[2,3,0],[2,0,3],[2,3,1],[2,3,1],[2,3,2],[2,3,1],[2,3,2],[2,2,1],[2,3,2],[2,3,2],[2,3,1]],[[3,4,0],[4,4,0],[2,3,0],[2,0,4],[2,3,2],[2,3,2],[2,3,2],[2,3,2],[2,3,2],[2,2,2],[2,3,2],[2,3,2],[2,3,2]],[[3,4,0],[4,4,0],[2,3,0],[2,0,5],[2,3,3],[2,3,3],[2,3,3],[2,3,2],[2,3,3],[2,2,3],[2,3,2],[2,3,3],[2,3,3]],[[3,4,0],[4,4,0],[2,3,0],[2,0,6],[2,3,3],[2,2,3],[2,3,4],[2,3,3],[2,3,4],[2,2,3],[2,3,3],[2,3,3],[2,3,3]]],[[[3,4,0],[4,4,0],[1,4,0],[2,3,1],[2,3,0],[2,3,1],[2,3,1],[1,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,1],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[2,3,2],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]],[[[[3,4,0],[4,4,0],[2,3,1],[2,2,0],[2,3,1],[2,0,2],[2,3,0],[2,3,1],[2,0,2],[2,3,0],[2,3,1],[2,3,1],[2,0,2]],[[3,4,0],[4,4,0],[2,3,2],[2,2,1],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,0,3],[2,3,1],[2,3,2],[2,3,2],[2,0,3]],[[3,4,0],[4,4,0],[2,3,3],[2,2,1],[2,3,3],[2,0,4],[2,3,1],[2,3,2],[2,0,4],[2,3,2],[2,3,3],[2,3,2],[2,3,3]],[[3,4,0],[4,4,0],[2,3,4],[2,2,2],[2,3,4],[2,3,4],[2,3,2],[2,3,2],[2,0,5],[2,3,3],[2,3,4],[2,3,2],[2,3,4]],[[3,4,0],[4,4,0],[2,3,4],[2,2,3],[2,3,4],[2,3,5],[2,3,3],[2,3,2],[1,4,0],[2,3,4],[2,3,5],[2,3,3],[2,3,5]]],[[[3,4,0],[4,4,0],[2,3,1],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]],[[3,4,0],[4,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0],[1,4,0]]]]]],"qualified":[[[[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]]],[[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]]],[[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]],[[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0],[0,0,0,0,0,0,0]]]],[[[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]],[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]]],[[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]],[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]]],[[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]],[[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]],[[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0],[0,4,0]]]]]]}];
  const field=id=>document.getElementById("a14-"+id);
  const draw=()=>{
    const s=field("side").selectedIndex,k=field("k").selectedIndex,n=field("size").selectedIndex,b=field("book").selectedIndex;
    const start=+field("from").value,end=+field("to").value;
    field("issued").innerHTML="";
    if(start>end){field("scores").textContent="Choose an ending week on or after the first.";return}
    const saved=[[56,31,25,0,0,56,0,0,0,0],[452,242,210,0,0,58,1,34,21,338],[434,216,215,3,0,143,8,150,19,114],[412,243,164,5,0,181,10,119,10,92],[430,210,216,4,0,160,17,136,17,100],[471,226,238,7,0,208,13,171,19,60],[413,201,212,0,0,188,6,157,9,53],[395,201,193,1,0,162,13,140,4,76],[519,282,233,4,0,249,5,135,14,116],[441,240,197,4,0,130,8,166,5,132],[454,237,206,11,0,209,15,150,0,80],[468,254,213,1,0,203,12,164,6,83],[487,261,214,8,4,255,3,161,10,58]].slice(start-4,end-3);
    const totals=saved.reduce((a,r)=>a.map((n,j)=>n+r[j]),Array(10).fill(0));
    const [issued,hit,miss,dnp,unknown,same,flip,line,book,absent]=totals;
    field("issued").innerHTML=`<details><summary>Original Website · ${hit}–${miss} from ${issued} issued</summary>
      <p>Revised statistical grades · ${dnp} DNP, ${unknown} unresolved. Weeks only. Other filters apply to the separate simulation below.</p>
      <p>Archive versus earlier snapshots · ${same} identical calls, ${flip} side changes or passes, ${line} line changes, ${book} book changes, ${absent} missing terms. Week 4 uses the remaining games only.</p>
      ${saved.map(([n,h,m,d,u],i)=>`<p>W${start+i} · ${h}–${m} · ${d} DNP · ${u} unresolved</p>`).join("")}</details>
      <h4>Earlier Website snapshots · simulation</h4>`;
    field("scores").innerHTML=Object.entries(astraRegistry()).map(([id,label])=>{
      const [singles,groups]=data[id],rows=singles[s][k].slice(start-4,end-3),gs=groups[s][b][n].slice(start-4,end-3);
      const sum=i=>rows.reduce((a,x)=>a+x[i],0),d=sum(2)+sum(3),wins=gs.filter(x=>x[1]===0).length;
      const g=wins+gs.filter(x=>x[1]===3).length;
      return `<details><summary>${id==="classic"?"Original Classic editions":label} · ${sum(2)}–${sum(3)} · ${d?(100*sum(2)/d).toFixed(1)+"%":"no decisions"}
      · ${sum(1)}/${rows.length*+field("k").value} slots · ${g?wins+"/"+g+" decided groups":"no decided groups"}</summary>
      <p>${sum(4)} pushes · ${sum(5)} unknown · ${gs.filter(x=>x[1]===4).length} unfilled groups · ${gs.filter(x=>[1,2].includes(x[1])).length} incomplete</p>
      ${rows.map(([state,total,w,l,p,u,o],i)=>`<p><strong>W${start+i}</strong> · ${states[state]} · ${o} Over, ${total-o} Under · ${w} W, ${l} L, ${p} push, ${u} unknown<br>Group · ${states[gs[i][0]]} · ${grades[gs[i][1]]}${gs[i][1]===4?"":" · "+gs[i][2]+" hits"}</p>`).join("")}</details>`;
    }).join("");
  };
  field("history").addEventListener("change",draw);draw();
}

async function astraResolveKeys(doc) {
  const entries=await Promise.all([...doc.picks.over,...doc.picks.under].map(async r=>{
    const bytes=new TextEncoder().encode("('"+[r.game_id,r.player_id,r.key].join("', '")+"')");
    const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    return [r,Array.from(digest.slice(0,8),v=>v.toString(16).padStart(2,"0")).join("")];
  }));
  if(doc!==S.selectedRankings||new Set(entries.map(x=>x[1])).size!==entries.length)return;
  S.astraCombined=new WeakMap(entries);
  if(!S.gameView&&["props","research"].includes(S.tab))astraShowComparison($("#a14-picks"));
}
function astraCompareBox(builder=false) {
  return `<section class="rr-screen" style="overflow-wrap:anywhere;min-width:0" id="a14-${builder?"builder":"picks"}">
    <strong>${builder?"Compare same settings":"Compare methods"} · Research</strong>
    <p>Upcoming preview · No qualified recommendations. Mixed allows either direction without quotas.</p>
    <label>Method <select style="width:100%;max-width:19rem" data-a14-method>${Object.entries(astraRegistry()).map(([id,name])=>`<option value="${id}">${name}</option>`).join("")}</select></label>
    ${builder?"":'<label>Side <select data-a14-side><option value="mixed">Combined · 12 total</option><option value="over">Overs</option><option value="under">Unders</option></select></label>'}
    <div data-a14-list></div>
    ${builder?'<div data-a14-saved></div>':""}
  </section>`;
}
function astraShowComparison(root,settings={}) {
  if(!root)return;
  const selector=root.querySelector("[data-a14-method]"),out=root.querySelector("[data-a14-list]");
  const board=S.data,names=astraRegistry(),id=Object.hasOwn(names,S.compareMethod)?S.compareMethod:"classic";
  const now=Date.now(), builder=settings.builder;
  selector.value=id;
  selector.onchange=()=>{
    S.compareMethod=selector.value;
    if($("#a14-picks"))astraShowComparison($("#a14-picks"));
    $("#research-builder")?.refreshSavedLines?.();
  };
  if(builder){
    const box=root.querySelector("[data-a14-saved]");
    box.innerHTML="";
    box.onclick=null;
  }else{
    const side=root.querySelector("[data-a14-side]");
    side.value=S.astraCompareSide||"mixed";
    settings={side:side.value};
    side.onchange=()=>{S.astraCompareSide=side.value;astraShowComparison(root)};
  }
  if(settings.review){out.textContent="Groups available only for upcoming games.";return}
  const doc=S.selectedRankings, hash=doc?.display_board_sha256;
  const sealed=doc&&["under","over"].flatMap(side=>doc.picks[side].flatMap((r,i)=>
    r.forecast_source==="CURRENT_BASELINE"?[{...r,rank:i+1,point:r.adj,book:r.line_from,side}]:[]));
  const result=astraMethods(board,S.games,now,injOf,{...settings,sealed:sealed??null});
  if(doc){
    const relevant=settings.side==="mixed"?["under","over"]:[settings.side];
    if(!builder&&settings.side==="mixed"){
      const keys=new Map(sealed.map(r=>[astraTerm(r),S.astraCombined?.get(doc.picks[r.side][r.rank-1])]));
      const classic=result.classic;
      if(classic.pool.some(r=>!keys.has(astraTerm(r))||!keys.get(astraTerm(r)))){
        Object.assign(classic,{state:"unavailable",pool:[],reason:"Waiting for Combined rank tie keys. Side lists remain separate."});
      }else{
        classic.pool.sort((a,b)=>a.originalRank-b.originalRank||keys.get(astraTerm(a)).localeCompare(keys.get(astraTerm(b))));
        classic.pool.forEach((r,i)=>r.methodRank=i+1);
      }
    }
    // A selected overlay is a different forecast. Never convert it to Classic.
    for(const k of ["under","classic"]){
      const r=result[k];
      if(k==="classic"&&builder||!r.state.startsWith("evaluated-"))continue;
      const scope=k==="under"?["under"]:relevant;
      const excluded=scope.reduce((n,s)=>n+doc.picks[s].filter(x=>x.forecast_source!=="CURRENT_BASELINE"&&(k==="classic"||["rec","pass_att"].includes(x.key))).length,0);
      if(excluded){
        r.state=r.pool.length?"partial":"unavailable";
        r.reason+=" · "+excluded+" different-source rankings withheld";
      }
    }
  }
  const admission=typeof qualificationReports==="object"&&qualificationReports.get(board);
  if(admission&&admission.hash===S.weeklyOverlayBoardHash){
    const state=admission.until<=now?"stale":admission.status;
    result.qualified.state=state==="evaluated_empty"?"evaluated-empty":state==="identity_conflict"?"conflicting":state==="evaluated_with_output"?"unsupported":state;
    result.qualified.reason=state==="evaluated_with_output"?"See verified singles above. No transferable group or exact ranking authorization.":(admission.reasons||[]).join(", ")||"Checked current qualification report";
  }
  const focus=result[id], signed=r=>JSON.stringify([astraTerm(r),r.side]);
  const selections=t=>builder?t.groups.flat():t.pool.slice(0,12);
  const comparable=["evaluated-with-output","evaluated-empty","partial"].includes(result.classic.state);
  const peak=m=>Math.max(0,...m.values()),classic=new Set(selections(result.classic).map(signed));
  const row=r=>`<p><b>#${r.methodRank} ${esc(r.name)}</b> · ${esc(r.book)} · ${esc(r.side)} ${r.line} ${esc(board.categories[r.key].label)}
    <br>${!comparable?"No Classic comparison":classic.has(signed(r))?"Also Classic":"Added"} · Original side rank ${r.originalRank??"—"}
    <br>Provider ${r.raw??"unavailable"} · Classic ${r.original??"—"} · Selected ${r.point??("P(Over) "+r.probability)}
    <br>${esc(r.kickoff)} · ${r.n} prior games${r.rawAgreement!=null?" · eligible raw Under "+(r.rawAgreement?"yes":"no"):""}</p>`;
  out.innerHTML=`<p>Board ${esc(board.generated_at)} · age ${Number.isFinite(Date.parse(board.generated_at))?Math.floor((now-Date.parse(board.generated_at))/60000)+" min":"unknown"} · latest preview only</p>${!builder&&settings.side==="mixed"?"<p>Original side ranks interleaved by rank then stable term key when verified. Under Research repeats its Under list.</p>":""}`+
    [id,...Object.keys(names).filter(k=>k!==id)].map(k=>{
      const t=result[k],legs=selections(t),set=new Set(legs.map(signed)),shared=[...set].filter(x=>classic.has(x)).length;
      return `<details ${k===id?"open":""}><summary><b>${names[k]}</b> · ${builder?t.groups.length+"/"+settings.count+" groups":legs.length+" picks"} · ${t.state}</summary>
        <p>${t.version} · ${esc(t.reason)} · ${comparable&&["evaluated-with-output","evaluated-empty","partial"].includes(t.state)?shared+" shared signed picks · +"+(set.size-shared)+" / −"+(classic.size-shared)+" vs Classic":"comparison unavailable"}</p>
        ${builder?`<small>Peak exposures · player ${peak(t.players)} · game ${peak(t.games)} · ${settings.count-t.groups.length} unfilled</small>`+
          t.groups.map((g,i)=>`<h4>Group ${i+1}</h4>`+g.map(row).join("")).join(""):legs.map(row).join("")}
      </details>`;
    }).join("");
  if(!builder){
    clearTimeout(root.a14Timer);
    const deadline=Math.min(Date.parse(board.generated_at)+36*3600000,...board.games.map(g=>Date.parse(g.kickoff)).filter(t=>t>now));
    if(deadline>now&&deadline-now<=36*3600000)root.a14Timer=setTimeout(()=>{if(root.isConnected)astraShowComparison(root)},deadline-now+1);
    return;
  }
  const saved=root.querySelector("[data-a14-saved]"),storageKey="astra-comparisons-v1";
  const previous=store(storageKey)??[];
  if(!Array.isArray(previous)){saved.textContent="Unreadable local comparison history.";return}
  const canSave=focus.groups.length&&/^[0-9a-f]{64}$/.test(hash)&&/^[0-9a-f]{64}$/.test(S.selectedRankingsHash);
  saved.innerHTML=(canSave?'<button type="button" data-a14-save>Save this preview</button>':'<small>Saving requires a verified board hash and at least one group.</small>')+
    previous.map((item,i)=>`<details><summary>Saved preview · ${esc(item?.version)} · ${esc(item?.cutoff)}</summary>
      <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(item,null,2))}</pre>
      <button type="button" data-a14-remove="${i}">Delete this preview</button></details>`).join("");
  saved.onclick=e=>{
    const button=e.target.closest("button");
    if(!button||!saved.contains(button))return;
    e.stopPropagation();
    const latest=store(storageKey)??[];
    if(JSON.stringify(latest)!==JSON.stringify(previous)){astraShowComparison(root,settings);return}
    if(button.hasAttribute("data-a14-save")&&canSave){
      const t=Date.now();
      const check=astraMethods(board,S.games,t,injOf,{...settings,sealed})[id];
      if(S.data!==board||S.selectedRankings!==doc||JSON.stringify(check.groups)!==JSON.stringify(focus.groups)){astraShowComparison(root,settings);return}
      latest.push({version:focus.version,strategy:"practice-v1",boardHash:hash,rankHash:S.selectedRankingsHash,
        source:board.generated_at,season:board.season,week:board.week,cutoff:new Date(t).toISOString(),settings,groups:focus.groups.map(g=>g.map(r=>({signedKey:signed(r),name:r.name,line:r.line,point:r.point})))});
    }else if(button.hasAttribute("data-a14-remove"))latest.splice(Number(button.dataset.a14Remove),1);
    else return;
    if(store(storageKey,latest)===null){saved.textContent="Local changes could not be saved.";return}
    astraShowComparison(root,settings);
  };
}

function mountResearchBuilder(panel) {
  const board = S.data;
  if (researchDraft?.board !== board) researchDraft = { board, legs: [], size: 2, mode: "mixed", scope: "upcoming", source: "all" };
  const draft = researchDraft;
  const label = r => `${r.name} · ${r.side === "under" ? "Under" : "Over"} ${r.line} ${r.stat}`;
  panel.innerHTML = `<div class="rb-heading"><div><strong>WEEK ${esc(board.week)} · PRACTICE</strong><h2>Parlay builder</h2></div>
    <button type="button" id="rb-reset">Clear</button></div>
    <p>Build a hypothetical group from saved Website leans. Lines may have moved. No live odds, payouts or combined win probabilities.</p>
    <div class="rb-sizes" role="group" aria-label="Leg count">${[2,3,4,5,6].map(n => `<button type="button" data-rb-size="${n}">${n} legs</button>`).join("")}</div>
    <div class="rb-controls">
      <label>Side<select id="rb-side"><option value="mixed">Mixed</option><option value="over">Overs</option><option value="under">Unders</option></select></label>
      <label>Source<select id="rb-source"><option value="all">All saved leans</option><option value="top">Projection rankings only</option></select></label>
      <label>Games<select id="rb-scope"><option value="upcoming">Upcoming</option><option value="review">Full week · replay</option></select></label>
    </div>
    <section class="rl-card" aria-label="Astra automatic practice groups">
      <strong>ASTRA · AUTOMATIC GROUPS</strong>
      <p>Uses the leg count and side above. Upcoming games only. The manual source and replay filters apply to the draft below.</p>
      <div class="rb-controls">
        <label>Book<select id="rb-book"><option value="dk">DraftKings</option><option value="sleeper">Sleeper Picks</option></select></label>
        <label>Legacy strength<select id="rb-adjust"><option value="2">Full</option><option value="1">Half</option><option value="0">None</option></select></label>
        <label>Groups<select id="rb-count-auto">${[1,2,3,4,5].map(n=>`<option>${n}</option>`).join("")}</select></label>
        <label>Player limit<select id="rb-limit">${[5,4,3,2,1].map(n=>`<option>${n}</option>`).join("")}</select></label>
        <label>Game limit<select id="rb-game-cap">${[5,4,3,2,1].map(n=>`<option>${n}</option>`).join("")}</select></label>
      </div>
      <p>First compatible groups from up to 12 players ranked by scaled projection gap. One player per game in each group. Limits can leave requests unfilled.</p>
      <small>For comparison only, recent games get more weight (×0.85 per game). Passing TDs, interceptions and receiving yards use the last 10 games’ median. Current season only, at least five observations. No validated win probabilities.</small>
      ${astraCompareBox(true)}
      <details><summary>Legacy strength preview and verification</summary><div id="rb-auto" aria-live="polite"></div></details>
    </section>
    <h3>Manual draft</h3>
    <div id="rb-summary" role="status"></div>
    <div id="rb-legs"></div>
    <label>Find a player, team or stat<input id="rb-search" type="search" placeholder="Search saved lines" autocomplete="off"></label>
    <p id="rb-count"></p>
    <section class="rl-card" aria-label="Compare forecasts">
      <strong>SHADOW · SAVED LINE</strong>
      <label>Compare forecasts<select id="rb-inspect"></select></label>
      <div id="rb-lens"></div>
    </section>
    <div id="rb-options" role="group" aria-label="Saved selections"></div>
    <small>One leg per player. The draft stays on this page until reload. Shared games can link outcomes. Verify current availability separately.</small>`;
  const field = id => panel.querySelector("#rb-" + id);
  for (const k of ["source","scope"]) field(k).value = draft[k];
  field("side").value = draft.mode;
  let rows = [];
  const detail = r => `<span><b>${esc(label(r))}</b><small>${esc(r.team)} vs ${esc(r.opp)} · ${esc(LINE_FROM[r.book])} · forecast ${esc(r.point)}${r.rank ? " · Top #" + r.rank : ""}${r.status ? " · " + esc(r.status) : ""}</small></span>`;
  function draw() {
    const top = S.selectedRankings ? S.selectedRankings.picks : {};
    const review = draft.scope === "review";
    const pool = builderRows(board, S.games, top, Date.now(), injOf)
      .filter(r => (review || r.eligible) && (draft.source !== "top" || r.rank));
    const available = new Set(pool.map(r => r.key));
    const { legs, size, mode } = draft;
    astraShowComparison($("#a14-builder"),{builder:true,review,size,side:mode,count:+field("count-auto").value,cap:+field("limit").value,gameCap:+field("game-cap").value,book:field("book").value});
    field("auto").innerHTML = review ? "Switch to Upcoming for automatic groups." : astraPractice(board,S.games,Date.now(),injOf,size,+field("count-auto").value,+field("limit").value,field("book").value,+field("adjust").value,mode,+field("game-cap").value);
    const report = builderSummary(legs, size, mode, available);
    for (const b of panel.querySelectorAll("[data-rb-size]")) b.setAttribute("aria-pressed", String(+b.dataset.rbSize === size));
    field("summary").innerHTML = `<b>${review ? "Replay" : "Draft"} · ${legs.length}/${size} legs · ${report.games} games${report.complete ? " · Complete" : ""}</b>
      ${report.games < legs.length ? "<div>Shared game exposure</div>" : ""}
      ${review ? "<div>Includes started or finished games. Retrospective only.</div>" : ""}
      ${report.issues.map(t => "<div>" + t + "</div>").join("")}`;
    field("legs").innerHTML = legs.map((r,i) => `<button type="button" data-rb-remove="${i}">${detail(r)}<span>${available.has(r.key) ? "" : "Held · "}Remove</span></button>${astraProof(board,board.players.find(p=>p.id===r.id&&p.game_id===r.game),r,"Manual v1",available.has(r.key)?"Manual pool only":"Held")}`).join("");
    const query = field("search").value.trim().toLowerCase();
    rows = pool.filter(r => (mode === "mixed" || mode === r.side)
      && [label(r), r.team, r.opp, LINE_FROM[r.book]].join(" ").toLowerCase().includes(query));
    field("count").textContent = rows.length ? rows.length + " saved choices · " + new Date(board.generated_at).toLocaleString()
      : draft.source === "top" && !S.selectedRankings ? "Typed ranking unavailable. Try all saved leans."
      : "No matching saved choices. Try another filter or full-week replay.";
    const inspect = field("inspect");
    const previous = inspect.value;
    if (rows.length !== inspect.options.length || rows.some((r,i) => inspect.options[i].value !== r.key)) {
      inspect.replaceChildren(...rows.map(r => new Option(r.name + " · " + (r.side === "over" ? "O" : "U") + r.line + " " + r.stat, r.key)));
      if (rows.some(r => r.key === previous)) inspect.value = previous;
    }
    inspect.closest(".rl-card").hidden = !rows.length;
    field("lens").innerHTML = researchComparisonCard(board, rows[inspect.selectedIndex]);
    field("options").innerHTML = rows.map((r,i) => {
      const held = legs.some(l => l.id === r.id);
      return `<button type="button" data-rb-add="${i}" ${held || legs.length >= size ? "disabled" : ""}>${detail(r)}<span>${held ? "Player used" : "+"}</span></button>`;
    }).join("");
  }
  panel.addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.id === "rb-reset") draft.legs = [];
    if (b.dataset.rbSize) draft.size = Number(b.dataset.rbSize);
    if (b.dataset.rbRemove != null) draft.legs.splice(Number(b.dataset.rbRemove),1);
    if (b.dataset.rbAdd != null) {
      const leg = rows[Number(b.dataset.rbAdd)];
      draw(); // Recheck kickoff, identity and availability before accepting this exact leg.
      if (leg && rows.some(r => r.key === leg.key) && draft.legs.length < draft.size
          && !draft.legs.some(r => r.id === leg.id)) draft.legs.push(leg);
    }
    draw();
  });
  panel.addEventListener("change", () => {
    draft.mode = field("side").value;
    for (const k of ["source","scope"]) draft[k] = field(k).value;
    draw();
  });
  field("search").addEventListener("input", draw);
  mountPriceDemo();
  astraShowComparison($("#a14-picks"));
  const refreshRanks = mountStudyRanks($("#research-ranks"));
  panel.refreshSavedLines = () => { astraShowComparison($("#a14-picks")); draw(); refreshRanks(); armAstraExpiry(panel,board); };
  armAstraExpiry(panel,board);
  draw();
}

function renderResearch() {
  const options = Object.entries(RESEARCH_WINDOWS).map(([k, [name]]) => `<option value="${k}">${name}</option>`).join("");
  $("#main").innerHTML = `<section id="research-panel">
    <section id="research-builder" aria-label="Practice parlay builder"></section>
    <header><strong>ASTRA · NFL RESEARCH</strong>
    <h2>How the methods compare</h2>
    <p>Fixed review · Dec 28, 2026 · 07:11 UTC. Historical results only. Live Top Picks are unchanged. Week 16 was frozen with 15 games final. <a href="#/record">Later Website grades</a> cover their own archived lists and do not revise this snapshot.</p></header>
    ${qualificationSummary()}
    <button type="button" class="tbtn" data-view-rankings>View projection rankings on Props</button>
    ${astraCompareBox()}
    ${candidateScreen(visibleTopPicks("over"), visibleTopPicks("under"))}
    <details id="price-demo" class="rr-screen">
      <summary>Check a price · calculator</summary>
      <small>Use both American prices from the same book, player, market, half-point line and time. This example stays on your device and never qualifies a pick.</small>
      <div class="demo-prices"><label>Over<input type="text" id="demo-over" placeholder="-110" maxlength="8" autocomplete="off"></label>
        <label>Under<input type="text" id="demo-under" placeholder="-110" maxlength="8" autocomplete="off"></label></div>
      <p id="demo-answer" role="status">Enter both prices to see the break-even rates.</p>
      <small>For a decided single, expected return per unit = win probability × decimal odds − 1. The market estimate normalizes both implied probabilities. It cannot establish an edge or price a combination.</small>
    </details>
    <details id="research-ranks">
      <summary>Compare upcoming rankings</summary>
      <p>Open “Why this rank?” for a line stress test and past workload ranges. Explore how changing the matchup adjustment moves players up or down. Each list starts fresh with upcoming games only. Official Top Picks keep their started slots.</p>
      <div class="rr-fields">
        <label>Strength<select id="rr-method"><option value="2">Full</option><option value="1">Half</option><option value="0">None</option></select></label>
        <label>Side<select id="rr-side"><option value="under">Unders</option><option value="over">Overs</option></select></label>
        <label>Depth<select id="rr-size"><option>3</option><option>6</option><option>12</option></select></label>
      </div>
      <p>Ranks show the largest gaps relative to each stat’s scale. A higher rank does not mean a higher chance of winning. Availability uses the latest loaded status.</p>
      <label class="rr-toggle"><input type="checkbox" id="rr-stable"> Only show leans that hold at a harder line</label>
      <div id="rr-out" aria-live="polite"></div>
    </details>
    <details id="a14-forward" style="overflow-wrap:anywhere"><summary>Weekly comparisons · awaiting authorized issues</summary></details>
    ${astraScoreboard()}
    ${astraReview()}
    <h2>Historical results</h2>
    <div class="rs-controls">
    <label>Snapshot<select id="rs-period">${options}</select></label>
    <label>Side<select id="rs-side"><option value="under">Unders</option><option value="over">Overs</option></select></label>
    <label>List size<select id="rs-size"><option value="12">Top 12</option><option value="6">First 6</option><option value="3">First 3</option></select></label>
    </div>
    <div id="rs-table" aria-live="polite"></div>
    <details><summary>How to read these results</summary>
    <p>Every list keeps its original order. All hit counts complete lists with every selection correct, out of all weeks shown. A loss fails a full list. Open lists have unresolved legs or a push and no loss. Short lists have empty slots and cannot count as perfect.</p>
    <p>Each method has different selections. A statistical DNP indicates no appearance. Unknown includes unsupported outcomes. Neither indicates how a venue settled a bet. Week 16 uses supplemental final statistics alongside Website grades.</p>
    <p>Full, half and none change the matchup adjustment to the starting forecast. Gate uses prior errors to decide when to apply it. The comparable pool and role weighting change the effect of similar players. Probability methods rank by modeled outcomes. Only methods with retained lists appear.</p>
    <p>Lists overlap and several players can share one game. These exposed results cannot establish a future probability, a payout or a profitable strategy. The published ranking has its own record.</p></details></section>`;
  const refresh = () => {
    $("#rs-table").innerHTML = researchComparison($("#rs-period").value, $("#rs-side").value, Number($("#rs-size").value));
  };
  mountResearchBuilder($("#research-builder"));
  mountAstraReview();
  astraMountScores(); void astraForwardMount();
  $("#research-panel .rs-controls").addEventListener("change", refresh);
  refresh();
}

function integritySummary(b, now = Date.now()) {
  const stamp = Date.parse(b.generated_at);
  const age = now - stamp;
  const freshness = !Number.isFinite(age) || age < 0 ? "Clock unavailable" :
    (age >= 36*3600000 ? "Older than 36 hours · " : "") + Math.floor(age/60000)+" min at page open";
  const logs = b.players.filter(p => ["QB","RB","WR","TE"].includes(p.pos)).flatMap(p => p.log || []);
  const props = b.players.flatMap(p => p.props || []);
  const rows = Object.entries(b.categories).filter(([k])=>!["fpts","anytime_td"].includes(k)).map(([k,c])=>{
    const group = props.filter(t => t.key===k);
    const ok = group.filter(t => Array.isArray(t.values) && Number.isFinite(t.line) &&
      t.values.every(v => Number.isFinite(v?.v)) && t.values.length===t.n &&
      t.values.filter(v => v.v>t.line).length===t.over);
    const count = fn => ok.filter(fn).length;
    const values = ok.flatMap(t => t.values);
    return '<details><summary>'+esc(c.label)+' · '+ok.length+'/'+group.length+' consistent</summary>'+
      '<p>'+count(t=>["dk","sleeper"].includes(t.line_from))+' external lines · '+
      count(t=>t.forecast_base_source==="qualified_history_average")+' history-based forecasts</p>'+
      '<p>'+values.length+' recorded values · '+values.filter(v=>v.v===0).length+' zeros · '+
      values.filter(v=>v.v<0).length+' negative · '+count(t=>!t.n)+' empty histories</p></details>';
  });
  const n = b.history_admission?.admission_states?.SUPPLEMENTAL_KNOWN;
  return '<section class="card" id="data-integrity"><h2>Data integrity and accuracy</h2>'+
    '<p>Week '+esc(b.week)+' · '+esc(b.generated_at)+' · '+freshness+'</p>'+
    '<p>Each check compares recorded sample size and strict Over count with saved values. Missing games and source accuracy remain unverified. A player-game can appear under multiple stats.</p>'+
    rows.join("")+'<p>'+props.filter(t=>t.key==="anytime_td").length+' anytime touchdown records · event coverage unverified</p>'+
    '<p>'+logs.filter(x=>Number.isFinite(x.pts)).length+'/'+logs.length+' skill-player log rows with computed fantasy points</p>'+
    '<p>Supplemental history records · '+(Number.isSafeInteger(n)&&n>=0?n:"unavailable")+'</p>'+
    '<p>Additional props have separate samples under <a href="#/props">Props</a>. Quote age, probability calibration and profitability remain unverified.</p></section>';
}

function renderAbout() {
  const sc = S.data.scoring;
  const scoreRows = [
    ["Passing yard", sc.pass_yd], ["Passing TD", sc.pass_td], ["Interception", sc.pass_int], ["Rushing yard", sc.rush_yd],
    ["Rushing or receiving TD", sc.rush_td], ["Reception", sc.rec], ["Receiving yard", sc.rec_yd], ["2-point conversion", sc.pass_2pt],
    ["Fumble lost", sc.fum_lost], ["Special teams TD", sc.st_td],
  ];
  const cats = Object.entries(S.data.categories).filter(([k]) => k !== "anytime_td");
  $("#main").innerHTML = `<div class="about">
    ${integritySummary(S.data)}
    <h2>Reliability foundation · Phase 1</h2>
    <div class="card note"><p><b>Correctness repairs do not establish better forecasting accuracy.</b> The baseline uses Sleeper projections and classic matchup arithmetic, with its actual source and presence-handling version identified below. Original benchmark code, forecasts and reports remain preserved separately. Statistical grading, publication and capture have their own versions; these checks establish neither greater predictive accuracy nor profitability.</p>
    <p>Top picks are projection-gap rankings, not calibrated win probabilities or positive-EV recommendations. DraftKings player-prop prices are not captured. A recent build does not verify the age of each quote.</p>
    <p>After installation, the update workflow saves append-only pregame capture receipts with both raw and adjusted projections, input and code hashes, and the local observation time. These are not verified execution receipts. Replay tests are stored separately and never called prospective results.</p>
    <p>Recovery preserves the original code and retains subsequent evidence. <a href="recovery.html">How to restore the original</a>.</p></div>
    <h2 id="features">What's here</h2>
    <div class="feat">
      <div class="card"><b>Props with real lines</b><p>DraftKings lines (then Sleeper Picks) for every prop, our pregame projection, leans, hit rates this season, and Top Overs / Unders for real starters only.</p></div>
      <div class="card"><b>Live everything</b><p>Scores, every player's stats and fantasy points from Sleeper's live feed, prop progress (cleared, lost, hit, miss), all refreshing together every 15 to 30 seconds.</p></div>
      <div class="card"><b>Game pages</b><p>Tap a game: field position, last play, quarter scores, win probability, play-by-play with filters (quarter, scoring, big plays, turnovers, flags), box score, props and fantasy for that game.</p></div>
      <div class="card"><b>Past weeks</b><p>Pick any earlier week above the scores: final scores, box scores, play-by-play, fantasy points and every player against DraftKings' closing lines.</p></div>
      <div class="card"><b>Future weeks and teams</b><p>Pick any week through 18 above the scores: upcoming games with DraftKings' line once it's posted and a preview of who matters (projection, recent form, snap share, depth chart role, matchup). The Teams tab has every team's schedule, ESPN depth chart (offense, defense, special teams), fantasy players and injuries.</p></div>
      <div class="card"><b>Rest of your fantasy season</b><p>Your schedule for every remaining week with projected scores, and any future week's matchups across your league.</p></div>
      <div class="card"><b>Injuries by game</b><p>Each game page has both teams' injury lists: every position from ESPN's report plus IR and fantasy statuses from Sleeper.</p></div>
      <div class="card"><b>Game lines</b><p>DraftKings spread, total, moneyline and implied points next to ours (player projections added up), pregame and live, with leans that get graded.</p></div>
      <div class="card"><b>Your scoring</b><p>Sleeper or ESPN, PPR or half, or your own Sleeper league's exact settings. Every number on the site follows it. Kickers and defenses use ESPN scoring.</p></div>
      <div class="card"><b>Fantasy rankings</b><p>This week or rest of season, by position or FLEX, with live points, snap share and byes.</p></div>
      <div class="card"><b>Game logs</b><p>Every player's games this season with snaps, then a projection for each remaining week, like Sleeper's. Games he missed show as Did not play (0 points).</p></div>
      <div class="card"><b>Compare</b><p>Two players side by side with a start recommendation, matchup, props and game logs.</p></div>
      <div class="card"><b>Your league</b><p>Sync Sleeper with just your username (or ESPN by league ID): start/sit for this week (locked players stay put), this week's matchups live, standings, every roster, and free agents ranked against your worst player at each spot.</p></div>
      <div class="card"><b>Trades</b><p>Top targets for your weak spots and fair trade ideas with every team (fair for both sides, and their lineup can't get worse), filtered by position, plus a calculator, position ranks (WR14), how both lineups look after the trade, and an AI trade builder.</p></div>
      <div class="card"><b>Matchup difficulty</b><p>Every player shows his opponent's rank against his position this season (#1 = toughest), and every remaining schedule is rated easy, average or hard.</p></div>
      <div class="card"><b>My Picks</b><p>Track any prop you like, live, with a running record for your slate. Saved on your device.</p></div>
      <div class="card"><b>News and injuries</b><p>ESPN headlines tagged with players, and an in-depth injury report: injury and side, expected return, games missed, recent snap shares, how his status has changed, and who plays more if he sits. Game-day inactives show up as they post.</p></div>
      <div class="card"><b>Versioned statistical track record</b><p>Saved selections graded after confirmed finals; missing participation is unresolved. Historical regrades and forward-capture evidence remain distinct. No verified ROI claim.</p></div>
      <div class="card"><b>Ask AI (optional)</b><p>After Nick's Cloudflare Worker and Gemini key are configured, the built-in chat can use your league, roster, picks and trade context to answer in plain language.</p></div>
    </div>
    <h2>Lines</h2>
    <p>Every prop uses the real <b>DraftKings</b> line when DraftKings has posted one (ESPN carries DraftKings' player props). If DraftKings hasn't, it uses <b>Sleeper Picks</b>' line, and only after that our own estimate, which is labeled "est". Each card shows all of them side by side, plus where DraftKings' line opened.</p>
    <h2>Our projection</h2>
    <p>Supported category forecasts show a provisional mean, median or touchdown probability, conditional on participation. Top Picks and new forecast-gap sorting use selected projections with explicit ${isClassicBaseline(S.data.execution_model?.model) ? "current baseline" : "R0"} fallbacks. Top selections, sportsbook lines and model identities are saved before kickoff and frozen afterward. Fixed category-scaled gaps are descriptive, not calibrated win probabilities or expected returns. Anytime TD has a separate probability sort. ${isClassicBaseline(S.data.execution_model?.model) ? "Current baseline model: " + esc(S.data.execution_model.model) + ". The original R0 shadow is captured separately under original code. Historical classic results establish neither current-model accuracy nor selected-policy accuracy." : "Fantasy points, on-pace estimates, game forecasts and the historical Record retain R0; old R0 results are not the record of the new selection policy."}</p>
    <p>The ${isClassicBaseline(S.data.execution_model?.model) ? "current baseline" : "R0 reference"} projection starts from Sleeper's projection for the week and adjusts it for the matchup: we look at every player at the same position with a similar season average who has faced this defense <b>this season</b>, and compare what they did against it with what they usually do. With only a few games that adjustment is pulled toward zero, so early in the season it's small. Last season's games are never used, and every chart and hit rate shows this season only.</p>
    <h2>Leans and top picks</h2>
    <p>A lean means the ${isClassicBaseline(S.data.execution_model?.model) ? "current baseline" : "R0 reference"} projection is far enough above (over) or below (under) a real sportsbook line. There are no leans against our own estimate. Top Overs and Top Unders are the biggest gaps, measured in each category's typical spread, and only use real sportsbook lines. They include players with 2+ games this season who aren't out, doubtful or on IR, and lock at kickoff. During a game, cards also show DraftKings' live line.</p>
    <h2>How our lines compare with DraftKings</h2>
    <p>See the Track Record tab. In short: DraftKings' lines are sharper than a season average, and three or four weeks in, the matchup adjustment hasn't yet made a season average more accurate. That's why the real line is the one that counts, and why the adjustment is kept small until there's more data.</p>
    <h2>Our game lines</h2>
    <p>Our spread, total and moneyline come from the same player projections, added up: each team's projected touchdowns (passing TDs from the quarterback, rushing TDs from everyone, so no catch is counted twice), 2-point conversions, its kicker's field goals and extra points, and its defense's touchdowns and safeties. Those totals are scaled to this season's real average points per team, then turned into a spread, total and win chance (a fair moneyline with no sportsbook margin). We show a lean when we're 2+ points off DraftKings' spread or 3+ off the total, lock it at kickoff, and grade it on the Track Record tab.</p>
    <h2>Future weeks and trades</h2>
    <p>Every player's game log continues past this week with Sleeper's projection for each remaining game (and his bye), scored in whatever scoring you've picked. In Sleeper scoring the totals are Sleeper's own, so they match the app exactly. The Fantasy tab has a rest-of-season ranking.</p>
    <p>The Trade tab values each player by his rest-of-season points above <b>replacement level</b>: the best player at his position you could likely pick up once every team has filled its starters and bench (12 teams with QB, 2 RB, 2 WR, TE, FLEX, K, DEF and 6 bench spots, unless you've picked one of your Sleeper leagues, which uses its size and lineup). That's why a quarterback's big point total doesn't automatically beat a running back's.</p>
    <h2>Fantasy points</h2>
    <p>QB, RB, WR and TE use Sleeper's standard scoring, in PPR or half PPR (the switch at the top changes every number on the site). Our totals match Sleeper's own on about 6,000 player-weeks from 2025 and 2026, both settings, re-checked every update.</p>
    <table class="ptable">${scoreRows.map(([k, v]) => `<tr><td>${k}</td><td class="num">${v > 0 ? "+" : ""}${v}</td></tr>`).join("")}<tr><td>Reception (half PPR)</td><td class="num">+0.5</td></tr></table>
    <p>Kickers and team defenses use <b>ESPN's standard scoring</b>: field goals 3 (under 40 yards), 4 (40-49), 5 (50-59), 6 (60+), -1 per miss, 1 per extra point; defenses get 1 per sack, 2 per interception, fumble recovery, safety or blocked kick, 6 per touchdown, plus points-allowed and yards-allowed tiers. Every kicker and defense matches ESPN's own totals each week we've checked.</p>
    <h2>Live</h2>
    <p>Scores, box scores and play-by-play come straight from ESPN every 30 seconds while games are on (every 8 seconds for the game you have open, and the newest play shows "just in" the moment the scoreboard has it, before the full play-by-play catches up), paused when this tab is hidden. Live points use the same scoring, including 2-point conversions and field goal distances. Live prop values remain provisional because signed yardage and corrections can move down. Hits, misses and integer-line pushes are final only after the game finishes.</p>
    <h2>News and injuries</h2>
    <p>Injury designations come from Sleeper with each update, along with ESPN's injury report (notes, body part and expected return). On game days the page also checks ESPN's latest news for games kicking off within 4 hours, so game-day inactives show up right away (outlined badges, with the time ESPN posted them). The News tab has ESPN's latest headlines, tagged with the players they mention, and an injury report by game. Opening a player and tapping More news loads his latest Rotowire note and headlines.</p>
    <h2>Updates, grading, and evidence</h2>
    <p>One refresh is scheduled daily at 8:06 a.m. America/Chicago; deliberate manual or code-change runs may also occur. Browser live data uses a separate clock. The displayed build time is the actual snapshot time, and scheduling does not guarantee on-time execution or fresh offers all day. Critical structural checks and offline regression tests must pass before publishing a new release. Older network-dependent diagnostics remain visible as advisory results. A failed critical build leaves the prior published snapshot in place; the build-age warning identifies when it becomes stale.</p>
    <p>Selections for started games remain frozen. Versioned grading reports pushes, confirmed DNP and unresolved statistics separately and preserves the raw and adjusted projection for each top pick. A reported zero is valid; participation alone cannot establish that an omitted statistic was zero. Required composite components must be known. Prior compacted rows can have unrecoverable presence uncertainty. These are statistical comparisons, not verified venue settlement or ROI. Original reports and forecasts are preserved when supported grading corrections are published. A historical regrade is neither a new prospective prediction nor a forecasting improvement.</p>
    <h2 id="maker">Nick's Expert NFL Picks</h2>
    <div class="card bio">
      <p>Nick's edition brings NFL props, fantasy projections, live scoring, league tools and trade ideas together in one place.</p>
      <p>The projection code and historical results were originally created by <a href="https://github.com/joshuam0y/joshua-moy-expert-nfl-picks" target="_blank" rel="noopener">Joshua Moy</a>. This edition keeps that history visible while publishing new updates from Nick's repository.</p>
      <p class="note">Code: <a href="https://github.com/NickNicky19/nicks-expert-nfl-picks" target="_blank" rel="noopener">github.com/NickNicky19/nicks-expert-nfl-picks</a></p>
    </div>
  </div>`;
}

// ---------------------------------------------------------------- game page

// ---- finished weeks (data/weeks/, built by pull/build.py): final scores, DraftKings' closing lines, every stat line

const gameOf = (id) => S.games[id] || S.pastGames[id] || S.futureGames[id];
const pastRows = (g) => S.weeks[g.pastWeek]?.byGame[g.id] || [];
const dayShort = (iso) => new Date(iso).toLocaleDateString(undefined, { weekday: "short", month: "numeric", day: "numeric" });

async function loadWeek(w) {
  if (S.weeks[w]) return S.weeks[w];
  const d = await getJSON(`data/weeks/${S.data.season}_w${String(w).padStart(2, "0")}.json?v=${encodeURIComponent(S.data.generated_at)}`);
  d.byGame = {};
  for (const r of d.players) (d.byGame[r.game_id] ??= []).push(r);
  for (const g of d.games) S.pastGames[g.id] = { ...g, pastWeek: w };
  S.weeks[w] = d;
  return d;
}

const loadPastWeeks = () => Promise.all(Array.from({ length: S.data.week - 1 }, (_, i) => loadWeek(i + 1).catch(() => null)));

function renderWeekPick() {
  const el = $("#wkpick");
  if (!el) return;
  const w = S.viewWeek || S.data.week;
  if (!S.teamsData && !S.teamsLoading) loadTeams().then(renderWeekPick);
  const last = lastWeek();
  el.innerHTML = `<button class="wkb" data-wk="${w - 1}" ${w <= 1 ? "disabled" : ""} aria-label="Previous week">‹</button>
    <select class="wks" data-wksel aria-label="Week">${Array.from({ length: last }, (_, i) => i + 1).map((x) => `<option value="${x}" ${x === w ? "selected" : ""}>${x === S.data.week ? `Week ${x} (now)` : `Week ${x}`}</option>`).join("")}</select>
    <button class="wkb" data-wk="${w + 1}" ${w >= last ? "disabled" : ""} aria-label="Next week">›</button>`;
}

async function setWeek(w) {
  await loadTeams();
  w = Math.max(1, Math.min(lastWeek(), w));
  if (w === S.data.week) { S.viewWeek = null; renderScores(); return; }
  if (w > S.data.week) { S.viewWeek = w; renderScores(); return; }
  S.viewWeek = w;
  if (!S.weeks[w]) {
    $("#strip").innerHTML = `<div class="muted small" style="padding:8px 16px">Loading week ${w}...</div>`;
    try { await loadWeek(w); } catch { S.viewWeek = null; $("#scores-status").textContent = `Week ${w} isn't available`; return; }
  }
  renderScores();
}

// Past results require every component even on legacy rows with no presence marker.
function pastOutcome(key, stats, line) {
  const value = propValue(stats, key);
  if (!Number.isSafeInteger(value) || !Number.isFinite(line)) return { value: null, status: "unknown" };
  return { value, status: value > line ? "over" : value < line ? "under" : "push" };
}

// A finished game's players against DraftKings' closing lines
function renderPastProps(g, teams) {
  const st = gs(g.id);
  const rows = pastRows(g).filter((r) => r.lines && (!st.team || r.team === st.team) && posMatch(r.pos, st.pos))
    .sort((a, b) => fantasyPts(b.st, b.pos) - fantasyPts(a.st, a.pos));
  const counts = { over: 0, under: 0, push: 0, unknown: 0 };
  const body = rows.map((r) => {
    const cells = Object.entries(r.lines).filter(([k]) => S.data.categories[k]).map(([k, line]) => {
      const { value, status } = pastOutcome(k, r.st, line);
      counts[status]++;
      return `<div class="pp-line ${status}"><span>${esc(S.data.categories[k].label)}</span><b class="num">${value === null ? "—" : fmtStat(k, value)}</b><span class="muted">line ${esc(line)}</span><span class="pp-res">${status[0].toUpperCase() + status.slice(1)}</span></div>`;
    }).join("");
    return `<div class="card pp-card ${isMine(r.id) ? "is-mine" : ""}" ${S.byId[r.id] ? `data-open="${r.id}"` : ""}>
      <div class="pp-who"><span class="pos ${r.pos}">${r.pos}</span> <b>${esc(r.name)}</b> <span class="muted">${r.team}</span>${S.byId[r.id] ? mineTag(r) : ""}<span class="num pp-pts">${fmtPts(fantasyPts(r.st, r.pos))} pts</span></div>
      <div class="pp-lines">${cells}</div></div>`;
  }).join("");
  return `<div class="gtool">${teamSeg(teams, st.team)}${seg("data-gpos", st.pos, withFlex(["ALL", "QB", "RB", "WR", "TE"]).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}</div>
    ${rows.length ? `<div class="gcount">${rows.length} players \u00b7 overs hit ${counts.over}, unders hit ${counts.under}, pushes ${counts.push}, unknown ${counts.unknown}</div>` : ""}
    <div class="pp-list">${body || `<div class="empty">No DraftKings player lines for this game.</div>`}</div>
    <p class="note">DraftKings' closing lines (via ESPN). Missing statistics, including omitted legacy components, are unknown and excluded from both directions. Points in ${esc(scoringName())}.</p>`;
}

// A finished game's fantasy points, scored with the current settings
function renderPastFantasy(g, teams) {
  const st = gs(g.id);
  const rows = pastRows(g).filter((r) => posOk(r.pos) && (!st.team || r.team === st.team) && posMatch(r.pos, st.pos))
    .map((r) => ({ r, pts: fantasyPts(r.st, r.pos) })).filter((x) => x.pts !== 0 || x.r.pos === "DEF").sort((a, b) => b.pts - a.pts);
  return `<div class="gtool">${teamSeg(teams, st.team)}${seg("data-gpos", st.pos, usePositions(withFlex(["ALL", "QB", "RB", "WR", "TE", "K", "DEF"])).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}</div>
    <div class="tbl-wrap"><table class="tbl">
      <thead><tr><th class="l">Player</th><th>Snaps</th><th>Final</th></tr></thead>
      <tbody>${rows.map(({ r, pts }) => {
        const p = S.byId[r.id];
        return `<tr ${p ? `data-open="${r.id}"` : ""} class="${p ? "click" : ""} ${isMine(r.id) ? "is-mine" : ""}">
          <td class="l"><div class="who">${p ? avatar(p) : ""}<div><div><b>${esc(r.name)}</b>${p ? mineTag(p) : ""}</div><div class="pmeta"><span class="pos ${r.pos}">${r.pos}</span> ${r.team}</div></div></div></td>
          <td>${r.st.off_snp != null ? `${r.st.off_snp}${r.st.tm_off_snp ? ` <span class="muted">${Math.round((100 * r.st.off_snp) / r.st.tm_off_snp)}%</span>` : ""}` : "-"}</td>
          <td class="big" style="color:var(--cyan)">${fmtPts(pts)}</td>
        </tr>`;
      }).join("") || `<tr><td class="l" colspan="3">No players match.</td></tr>`}</tbody>
    </table></div>
    <p class="note">Week ${g.pastWeek} points in ${esc(scoringName())}.</p>`;
}

// ---------------------------------------------------------------- teams: schedules, depth charts, future games

// data/teams.json (pull/build.py): the season schedule (weeks 1 to 18) and every team's ESPN depth chart
function loadTeams() {
  if (S.teamsData) return Promise.resolve(S.teamsData);
  if (S.teamsLoading) return S.teamsLoading;
  S.teamsLoading = getJSON(`data/teams.json?v=${encodeURIComponent(S.data.generated_at)}`).then((d) => {
    S.teamsData = d;
    for (const g of d.schedule) if (g.w > S.data.week) S.futureGames[g.id] = { ...g, state: "pre", futureWeek: g.w };
    return d;
  }).catch(() => { S.teamsData = { schedule: [], teams: {} }; return S.teamsData; });
  return S.teamsLoading;
}

const lastWeek = () => Math.max(S.data.week, ...(S.teamsData?.schedule || []).map((g) => g.w));
const teamInfo = (abbr) => S.teamsData?.teams?.[abbr] || null;

// A player's recent form: average points and snap share over his last 3 games
function recentForm(p) {
  const log = (p.log || []).slice(-3);
  if (!log.length) return null;
  const pts = log.map((x) => logPts(p, x)).filter((v) => v != null);
  const snaps = log.filter((x) => x.snp != null && x.tsnp).map((x) => x.snp / x.tsnp);
  return { pts: pts.length ? pts.reduce((a, b) => a + b, 0) / pts.length : null, snap: snaps.length ? snaps.reduce((a, b) => a + b, 0) / snaps.length : null, n: log.length };
}

// Where he sits on his team's depth chart ("WR2"), from ESPN
function depthRole(p) {
  const t = teamInfo(p.team);
  if (!t) return null;
  const off = t.depth.find((g) => g.kind === "offense");
  if (!off) return null;
  if (p.pos === "WR") {
    const wrs = off.rows.filter((r) => r.slot === "WR");
    for (let i = 0; i < wrs.length; i++) if (wrs[i].players[0]?.id === p.id) return `WR${i + 1}`;
    for (const r of wrs) { const k = r.players.findIndex((x) => x.id === p.id); if (k > 0) return "WR backup"; }
    return null;
  }
  for (const r of off.rows) {
    const k = r.players.findIndex((x) => x.id === p.id);
    if (k >= 0) return `${r.slot}${k + 1}`;
  }
  return null;
}

// This player's projection for a given week (Sleeper's, scored like everything else)
const weekProjOf = (p, w) => (w === S.data.week ? (S.games[p.game_id]?.state === "pre" ? projPts(p) : null) : futureRows(p).find((x) => x.w === w)?.pts ?? null);

// One team's depth chart, easy to read: each spot with its starter first
function depthHtml(abbr, kind = "offense") {
  const t = teamInfo(abbr);
  if (!S.teamsData) { loadTeams().then(() => S.gameView ? renderGame() : render()); return `<div class="empty">Loading depth charts...</div>`; }
  if (!t) return `<p class="note">No depth chart for ${abbr}.</p>`;
  const g = t.depth.find((x) => x.kind === kind);
  if (!g) return `<p class="note">ESPN hasn't posted this part of the depth chart.</p>`;
  let wr = 0;
  return `<div class="depth"><div class="depth-h"><img src="${logo(abbr)}" alt=""> <b>${esc(t.short || abbr)}</b> <span class="muted small">${esc(g.formation)}</span></div>
    ${g.rows.map((r) => {
      const slot = r.slot === "WR" ? `WR${++wr}` : r.slot;
      return `<div class="depth-row"><span class="depth-slot" title="${esc(r.label || "")}">${esc(slot)}</span><span class="depth-ps">${r.players.map((x, i) => {
        const p = x.id && S.byId[x.id];
        const inj = p ? injBadge(p) : "";
        return `<span class="dpl ${i === 0 ? "start" : ""} ${p && isMine(p.id) ? "is-mine" : ""}" ${p ? `data-open="${p.id}"` : ""}>${esc(x.n)}${inj}</span>`;
      }).join("")}</span></div>`;
    }).join("")}</div>`;
}

function depthSection(teams, st, key = "dkind") {
  const kind = st.depthKind || "offense";
  const tabs = seg("data-depth-kind", kind, [["offense", "Offense"], ["defense", "Defense"], ["special", "Special teams"]], "Unit");
  return `<div class="gtool">${tabs}</div><div class="depth-grid">${teams.map((abbr) => depthHtml(abbr, kind)).join("")}</div>
    <p class="note">From ESPN. The first name at each spot is the starter; tap a fantasy player for his page. Injury tags are today's.</p>`;
}

// A future game: who matters for fantasy that week, and more than projections: recent form, role, matchup, injuries
function renderPreview(g, teams) {
  const st = gs(g.id);
  if (!S.future) { loadFuture().then(() => S.gameView === g.id && renderGame()); return `<div class="empty">Loading projections...</div>`; }
  const list = rosPool().filter((p) => (p.team === g.home || p.team === g.away) && posOk(p.pos) && (!st.team || p.team === st.team) && posMatch(p.pos, st.pos))
    .map((p) => ({ p, proj: weekProjOf(p, g.futureWeek), form: recentForm(p), role: depthRole(p), opp: p.team === g.home ? g.away : g.home }))
    .filter((x) => (x.proj ?? 0) >= 1).sort((a, b) => (b.proj ?? 0) - (a.proj ?? 0)).slice(0, 40);
  return `<div class="gtool">${teamSeg(teams, st.team)}${seg("data-gpos", st.pos, usePositions(withFlex(["ALL", "QB", "RB", "WR", "TE", "K", "DEF"])).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}</div>
    <div class="pv-list">${list.map(({ p, proj, form, role, opp }) => `<div class="pv-row ${isMine(p.id) ? "is-mine" : ""}" data-open="${p.id}">
      ${avatar(p)}
      <div class="pv-main"><div><b>${esc(p.name)}</b>${injBadge(p)}${mineTag(p)} <span class="muted small">${p.pos} ${p.team}${role ? ` · ${role} on the depth chart` : ""}</span></div>
        <div class="pv-facts">${form?.pts != null ? `<span>Last ${form.n}: <b>${fmt(form.pts, 1)}</b> a game</span>` : `<span class="muted">No games yet</span>`}${form?.snap != null ? `<span>Snaps <b>${Math.round(100 * form.snap)}%</b></span>` : ""}${rankChip(opp, p.pos, true)}</div></div>
      <div class="pv-side"><b class="num">${fmtPts(proj)}</b><span class="small muted">proj</span></div>
    </div>`).join("") || `<div class="empty">No projections for this game yet.</div>`}</div>
    <p class="note">Week ${g.futureWeek} projections are Sleeper's, in ${esc(scoringName())}. "Last 3" is his recent scoring and snap share, the depth chart role is ESPN's, and the matchup rank is how that defense has played his position this season (#1 = toughest). Injury tags are today's.</p>`;
}

// ---- Teams tab: every team, then one team's schedule, depth chart, injuries and fantasy players

function renderTeams() {
  if (!S.teamsData) { $("#main").innerHTML = `<h2>Teams</h2><div class="empty">Loading teams...</div>`; loadTeams().then(() => S.tab === "teams" && renderTeams()); return; }
  if (S.teamView && teamInfo(S.teamView)) return renderTeamPage(S.teamView);
  const codes = Object.keys(S.teamsData.teams).sort((a, b) => (S.teamsData.teams[a].name || a).localeCompare(S.teamsData.teams[b].name || b));
  $("#main").innerHTML = `<h2>Teams <small>schedule, depth chart and injuries</small></h2>
    <div class="team-grid">${codes.map((c) => { const t = S.teamsData.teams[c]; return `<button class="team-card" data-team="${c}"><img src="${logo(c)}" alt=""><span><b>${esc(t.name || c)}</b><span class="small muted">${esc(t.record || "")}${t.standing ? ` · ${esc(t.standing)}` : ""}</span></span></button>`; }).join("")}</div>`;
}

function renderTeamPage(code) {
  const t = teamInfo(code);
  const view = S.teamTab || "schedule";
  if (!S.future) loadFuture().then(() => S.tab === "teams" && renderTeams());
  const games = S.teamsData.schedule.filter((g) => g.home === code || g.away === code);
  const byWeek = Object.fromEntries(games.map((g) => [g.w, g]));
  const sched = Array.from({ length: lastWeek() }, (_, i) => i + 1).map((w) => {
    const g = S.games[byWeek[w]?.id] || byWeek[w];
    if (!g) return `<div class="ts-row bye"><span class="ts-w">Wk ${w}</span><span>Bye</span></div>`;
    const home = g.home === code, opp = home ? g.away : g.home;
    const us = home ? g.home_score : g.away_score, them = home ? g.away_score : g.home_score;
    const res = g.state === "post" && us != null ? `<b class="${us > them ? "win" : us < them ? "loss" : ""}">${us > them ? "W" : us < them ? "L" : "T"} ${us}-${them}</b>` : g.state === "in" ? `<b class="live">Live ${us ?? 0}-${them ?? 0}</b>` : `<span class="muted">${esc(kickoffText(g.kickoff))}</span>`;
    const tough = ["QB", "RB", "WR", "TE"].map((pos) => defRank(opp, pos)).filter(Boolean);
    return `<div class="ts-row ${w === S.data.week ? "now" : ""}" data-game="${g.id}"><span class="ts-w">Wk ${w}</span>
      <span class="ts-opp">${home ? "vs" : "@"} <img src="${logo(opp)}" alt=""> <b>${opp}</b> <span class="muted small">${esc(teamInfo(opp)?.record || "")}</span></span>
      <span class="ts-res">${res}${g.state === "pre" && g.line ? `<span class="small muted">${esc(g.line)}${g.total ? ` · ${g.total}` : ""}</span>` : ""}</span></div>`;
  }).join("");
  const players = rosPool().filter((p) => p.team === code && posOk(p.pos)).map((p) => ({ p, form: recentForm(p), role: depthRole(p) }))
    .filter((x) => rosPts(x.p) > 5 || x.form).sort((a, b) => rosPerGame(b.p) - rosPerGame(a.p)).slice(0, 25);
  const injured = rosPool().filter((p) => p.team === code && injOf(p).status);
  const body = view === "schedule" ? `<div class="ts-list">${sched}</div><p class="note">Tap a game for its page. Upcoming games show DraftKings' line once it's posted.</p>`
    : view === "depth" ? depthSection([code], S.teamPageSt ??= {})
    : view === "injuries" ? (injured.length ? `<div class="ginj-wrap one">${injured.map((p) => `<div class="ginj-row tap" data-open="${p.id}"><span class="pos ${p.pos}">${p.pos}</span><span class="ginj-n"><b>${esc(p.name)}</b>${p.inj_report?.part || injOf(p).part ? ` <span class="muted">${esc(p.inj_report?.part || injOf(p).part)}</span>` : ""}</span><span class="ginj-s">${injBadge(p)}${p.inj_report?.ret ? `<span class="muted small">back ${esc(dayText(p.inj_report.ret))}</span>` : ""}</span></div>`).join("")}</div>` : `<div class="empty">No fantasy players on the injury report.</div>`)
      + `<p class="note">Fantasy players only. A game page's Injuries tab has ESPN's full report for every position.</p>`
    : `<div class="pv-list">${players.map(({ p, form, role }) => `<div class="pv-row ${isMine(p.id) ? "is-mine" : ""}" data-open="${p.id}">${avatar(p)}
        <div class="pv-main"><div><b>${esc(p.name)}</b>${injBadge(p)}${mineTag(p)} <span class="muted small">${p.pos}${role ? ` · ${role}` : ""}</span></div>
          <div class="pv-facts">${gradeChip(p)}${form?.pts != null ? `<span>Last ${form.n}: <b>${fmt(form.pts, 1)}</b> a game</span>` : ""}${form?.snap != null ? `<span>Snaps <b>${Math.round(100 * form.snap)}%</b></span>` : ""}</div></div>
        <div class="pv-side"><b class="num">${fmt(rosPerGame(p), 1)}</b><span class="small muted">a game rest of season</span></div></div>`).join("") || `<div class="empty">No fantasy players.</div>`}</div>`;
  $("#main").innerHTML = `<div class="gnav"><button class="back" data-team="">← All teams</button></div>
    <div class="team-h"><img src="${logo(code)}" alt=""><div><h2>${esc(t.name || code)}</h2><div class="muted">${esc(t.record || "")}${t.standing ? ` · ${esc(t.standing)}` : ""}</div></div></div>
    ${seg("data-team-tab", view, [["schedule", "Schedule"], ["depth", "Depth chart"], ["players", "Fantasy players"], ["injuries", "Injuries"]], "Section")}
    <div class="team-body">${body}</div>`;
}

// ---- League: your fantasy schedule for the rest of the season, with projected scores

function loadLeagueWeek(w) {
  const ld = S.leagueData;
  ld.weekly ??= {};
  if (ld.weekly[w]) return Promise.resolve();
  if (ld.weekLoading?.[w]) return ld.weekLoading[w];
  (ld.weekLoading ??= {})[w] = getJSON(`${SLEEPER}/league/${ld.league.league_id}/matchups/${w}`).then((m) => { ld.weekly[w] = m || []; }).catch(() => { ld.weekly[w] = []; });
  return ld.weekLoading[w];
}

// Each roster's best lineup for a future week, from that week's projections
const projLineup = (r, w) => bestLineup(r.players || [], leagueSlots(), (p) => weekProjOf(p, w) || 0);

function futureMatchups(w, pick) {
  const ld = S.leagueData;
  if (!S.future) { loadFuture().then(() => S.tab === "league" && renderLeagueTab()); return pick + `<div class="empty">Loading projections...</div>`; }
  if (!ld.weekly?.[w]) { loadLeagueWeek(w).then(() => S.tab === "league" && renderLeagueTab()); return pick + `<div class="empty">Loading week ${w}...</div>`; }
  const groups = {};
  for (const m of ld.weekly[w]) if (m.matchup_id != null) (groups[m.matchup_id] ??= []).push(m);
  const cards = Object.values(groups).filter((g) => g.length === 2).sort((a, b) => (b.some((x) => x.roster_id === S.sync.roster_id)) - (a.some((x) => x.roster_id === S.sync.roster_id)));
  if (!cards.length) return pick + `<p class="note">No matchups scheduled for week ${w} yet (playoff weeks fill in once the regular season ends).</p>`;
  const rec = Object.fromEntries(standingsRows().map((x) => [x.id, x]));
  return pick + cards.map(([a, b]) => {
    const la = projLineup(ld.rosters.find((r) => r.roster_id === a.roster_id), w), lb = projLineup(ld.rosters.find((r) => r.roster_id === b.roster_id), w);
    const col = (m, lu, other) => `<div class="mu-side ${m.roster_id === S.sync.roster_id ? "me" : ""}">
      <div class="mu-name">${esc(teamName(m.roster_id))}</div><div class="muted small">${rec[m.roster_id] ? recText(rec[m.roster_id]) : ""}</div>
      <div class="mu-pts num ${lu.total > other.total ? "lead" : ""}">${fmtPts(lu.total)}</div>
      <div class="muted small">projected${lu.total > other.total ? ", favored" : ""}</div>
      ${lu.starters.filter((s2) => s2.pick).map((s2) => `<div class="mu-row" data-open="${s2.pick.p.id}"><span><span class="pos ${s2.pick.p.pos}">${s2.pick.p.pos}</span> ${esc(s2.pick.p.name)}${injBadge(s2.pick.p)}</span><span class="num muted">${fmtPts(s2.pick.v)}</span></div>`).join("")}
    </div>`;
    return `<div class="mu-card">${col(a, la, lb)}${col(b, lb, la)}</div>`;
  }).join("") + `<p class="note">Week ${w} lineups are each team's best lineup from Sleeper's projections for that week (byes and injuries included as Sleeper has them). Records and form matter too: tap a player for his recent games.</p>`;
}

// My team: the rest of my fantasy schedule
function myScheduleHtml() {
  const ld = S.leagueData;
  if (S.sync.source && S.sync.source !== "sleeper") return "";
  const end = Math.min(lastWeek(), (ld.league.settings?.playoff_week_start || 15) - 1);
  const weeks = [];
  for (let w = S.data.week + 1; w <= end; w++) weeks.push(w);
  if (!weeks.length || !S.future) return "";
  const missing = weeks.filter((w) => !ld.weekly?.[w]);
  if (missing.length) {
    // redraw once they're all in (never in a loop: a week that fails to load is stored as empty)
    Promise.all(missing.map(loadLeagueWeek)).then(() => { if (S.tab === "league" && (S.leagueView || "team") === "team" && weeks.every((w) => ld.weekly?.[w])) renderLeagueTab(); });
    return `<h3>Your schedule</h3><div class="empty small">Loading...</div>`;
  }
  const rec = Object.fromEntries(standingsRows().map((x) => [x.id, x]));
  const me = myRoster();
  const rows = weeks.map((w) => {
    const mine = ld.weekly[w].find((m) => m.roster_id === me.roster_id);
    const opp = mine && ld.weekly[w].find((m) => m.matchup_id === mine.matchup_id && m.roster_id !== me.roster_id);
    if (!opp) return `<div class="ts-row bye"><span class="ts-w">Wk ${w}</span><span class="muted">No matchup</span></div>`;
    const a = projLineup(me, w).total, b = projLineup(ld.rosters.find((r) => r.roster_id === opp.roster_id), w).total;
    return `<div class="ts-row" data-mu-go="${w}"><span class="ts-w">Wk ${w}</span><span class="ts-opp">vs <b>${esc(teamName(opp.roster_id))}</b> <span class="muted small">${rec[opp.roster_id] ? recText(rec[opp.roster_id]) : ""}</span></span>
      <span class="ts-res"><b class="${a > b ? "win" : a < b ? "loss" : ""}">${fmt(a, 1)} - ${fmt(b, 1)}</b><span class="small muted">${a >= b ? "favored" : "underdog"}</span></span></div>`;
  }).join("");
  return `<h3>Your schedule</h3><div class="ts-list">${rows}</div><p class="note">Projected best lineups for each week (Sleeper's projections). Tap a week to see the whole matchup.</p>`;
}

function gameTeams(g) {
  const comp = S.sum[g.id]?.header?.competitions?.[0];
  const out = {};
  for (const side of ["away", "home"]) {
    const c = comp?.competitors?.find((x) => x.homeAway === side);
    out[side] = {
      abbr: g[side], id: c?.team?.id, name: c?.team?.displayName || teamInfo(g[side])?.name || g[side],
      short: c?.team?.name || c?.team?.shortDisplayName || teamInfo(g[side])?.short || g[side],
      color: c?.team?.color ? `#${c.team.color}` : "#344677",
      alt: c?.team?.alternateColor ? `#${c.team.alternateColor}` : null,
      record: c?.record?.find((r) => r.type === "total")?.summary || c?.record?.[0]?.summary || teamInfo(g[side])?.record || "",
    };
  }
  return out;
}

function allDrives(sum) {
  const d = sum?.drives || {};
  const list = [...(d.previous || [])];
  if (d.current && !list.some((x) => x.id === d.current.id)) list.push(d.current);
  return list;
}

function playTags(play) {
  const type = play.type?.text || "";
  const text = play.text || "";
  const tags = [];
  if (play.scoringPlay) tags.push(["score", play.type?.abbreviation === "FG" || /field goal/i.test(type) ? "FG" : /safety/i.test(type) ? "SAFETY" : /extra point|two-point/i.test(type) ? "PAT" : "TD"]);
  if (/interception/i.test(type) || /intercepted/i.test(text)) tags.push(["to", "INT"]);
  else if (/fumble recovery \(opponent\)|opp fumble recovery/i.test(type) || (/fumbles/i.test(text) && /recovered by/i.test(text) && play.end?.team?.id && play.start?.team?.id && play.end.team.id !== play.start.team.id)) tags.push(["to", "FUMBLE"]);
  if (/sack/i.test(type)) tags.push(["flag", "SACK"]);
  if (/penalty/i.test(text)) tags.push(["flag", /declined/i.test(text) ? "FLAG, DECLINED" : "FLAG"]);
  if ((play.statYardage || 0) >= 20 && !play.scoringPlay && !/punt|kickoff/i.test(type)) tags.push(["big", `+${play.statYardage}`]);
  return tags;
}

// ESPN writes players as "D.Watson" / "M.Harrison Jr." in play text
function playersInPlay(text, roster) {
  return roster.filter((r) => r.abbrs.some((a) => text.includes(a)));
}

function gameRoster(g) {
  return S.data.players.filter((p) => p.game_id === g.id && p.pos !== "DEF").map((p) => {
    const parts = p.name.split(" ");
    const rest = parts.slice(1).join(" ");
    const bare = rest.replace(/ (Jr\.|Sr\.|II|III|IV|V)$/, "");
    return { p, abbrs: [...new Set([`${parts[0][0]}.${rest}`, `${parts[0][0]}.${bare}`])] };
  });
}

function playRow(play, teams, roster = [], fresh = false) {
  const tags = playTags(play);
  const who = playersInPlay(play.text || "", roster);
  const dd = play.start?.down > 0 ? `${play.start.shortDownDistanceText || ""} at ${play.start.possessionText || ""}` : "";
  const score = play.scoringPlay ? `<span class="pl-score">${teams.away.abbr} ${play.awayScore} - ${teams.home.abbr} ${play.homeScore}</span>` : "";
  const cls = play.scoringPlay ? "scoring" : tags.some((t) => t[0] === "to") ? "turnover" : "";
  return `<div class="play ${cls} ${fresh ? "fresh" : ""}">
    <div class="pl-time">Q${play.period?.number ?? ""}<br>${esc(play.clock?.displayValue || "")}</div>
    <div class="pl-body">
      ${dd ? `<div class="pl-dd">${esc(dd)}</div>` : ""}
      <div class="pl-text">${esc(play.text || play.type?.text || "")}</div>
      ${tags.length || score || who.length ? `<div class="pl-tags">${tags.map(([k, v]) => `<span class="ptag ${k}">${v}</span>`).join("")}${score}
        ${who.map(({ p }) => `<button class="pl-who ${S.favs.has(p.id) ? "fav-on" : ""} ${isMine(p.id) ? "is-mine" : ""}" data-open="${p.id}" title="Open ${esc(p.name)}"><span class="pos ${p.pos}">${p.pos}</span> ${esc(p.name.split(" ").slice(1).join(" "))} <b class="num">${fmtPts(livePPR(p))}</b></button>`).join("")}</div>` : ""}
    </div>
  </div>`;
}

function fieldView(g, teams, sum) {
  if (g.state !== "in") return "";
  const drives = allDrives(sum);
  const last = drives.length ? drives[drives.length - 1].plays?.slice(-1)[0] : null;
  const sb = g.spot;
  const spot = sb ? { yardLine: sb.yardLine, down: sb.down, distance: sb.distance, downDistanceText: sb.text, team: { id: sb.team }, possessionText: sb.text } : last?.end;
  if (!spot || spot.yardLine == null) return "";
  // ESPN's yardLine is yards from the home team's goal line: home end zone on the left, away on the right
  const x = Math.max(0, Math.min(100, spot.yardLine));
  const homeBall = spot.team?.id === teams.home.id;
  const toGo = spot.distance || 0;
  const firstDown = spot.down > 0 && toGo ? Math.max(0, Math.min(100, homeBall ? x + toGo : x - toGo)) : null;
  const pos = (v) => `calc(8% + ${v * 0.84}%)`;
  const ticks = [10, 20, 30, 40, 50, 60, 70, 80, 90].map((v) => `<i class="yl" style="left:${pos(v)}"><b>${v <= 50 ? v : 100 - v}</b></i>`).join("");
  return `<div class="field">
    <div class="ez" style="left:0;background:${teams.home.color}">${teams.home.abbr}</div>
    <div class="ez" style="right:0;background:${teams.away.color}">${teams.away.abbr}</div>
    ${ticks}
    ${firstDown != null ? `<i class="fd" style="left:${pos(firstDown)}"></i>` : ""}
    <i class="los" style="left:${pos(x)}"></i>
    <span class="ball ${homeBall ? "right" : "left"}" style="left:${pos(x)}" title="${esc(spot.possessionText || "")}"></span>
  </div>
  <div class="field-cap">${esc(spot.downDistanceText || spot.possessionText || "")}${g.rz ? ` <span class="ptag to">RED ZONE</span>` : ""}</div>`;
}

function winProb(sum, teams) {
  const wp = sum?.winprobability || [];
  if (wp.length < 2) return "";
  const home = wp[wp.length - 1].homeWinPercentage;
  const hp = Math.round(100 * home), ap = 100 - hp;
  const hc = readable(teams.home), ac = readable(teams.away);
  const w = 600, h = 96, mid = h / 2;
  const x = (i) => (i / (wp.length - 1)) * w;
  const y = (v) => h * (1 - v);
  const line = wp.map((p, i) => `${x(i).toFixed(1)},${y(p.homeWinPercentage).toFixed(1)}`).join(" ");
  const area = `0,${mid} ${line} ${w},${mid}`;
  // Quarter markers, from the play each probability belongs to
  const period = {};
  for (const d of allDrives(sum)) for (const pl of d.plays || []) period[pl.id] = pl.period?.number;
  const marks = [];
  let last = null;
  wp.forEach((p, i) => {
    const q = period[p.playId];
    if (q && q !== last) { if (last != null) marks.push([x(i), q]); last = q; }
  });
  const qLabel = (q) => (q <= 4 ? `Q${q}` : "OT");
  return `<div class="wp">
    <div class="wp-top">
      <span class="wp-team"><img src="${logo(teams.away.abbr)}" alt=""> ${teams.away.abbr} <b class="num" style="color:${ac}">${ap}%</b></span>
      <span class="wp-title">Win probability</span>
      <span class="wp-team right"><b class="num" style="color:${hc}">${hp}%</b> ${teams.home.abbr} <img src="${logo(teams.home.abbr)}" alt=""></span>
    </div>
    <div class="wp-bar"><i style="width:${ap}%;background:${ac}"></i><i style="width:${hp}%;background:${hc}"></i></div>
    <div class="wp-chart">
      <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-label="${teams.home.abbr} win probability over the game">
        <defs>
          <clipPath id="wp-top"><rect x="0" y="0" width="${w}" height="${mid}"/></clipPath>
          <clipPath id="wp-bot"><rect x="0" y="${mid}" width="${w}" height="${mid}"/></clipPath>
        </defs>
        <polygon points="${area}" fill="${hc}" fill-opacity=".35" clip-path="url(#wp-top)"/>
        <polygon points="${area}" fill="${ac}" fill-opacity=".35" clip-path="url(#wp-bot)"/>
        <line x1="0" x2="${w}" y1="${mid}" y2="${mid}" class="mid"/>
        ${marks.map(([mx]) => `<line x1="${mx}" x2="${mx}" y1="0" y2="${h}" class="q"/>`).join("")}
        <polyline points="${line}" fill="none" stroke="#fff" stroke-width="1.6" vector-effect="non-scaling-stroke"/>
      </svg>
      <span class="wp-lab top"><img src="${logo(teams.home.abbr)}" alt=""> ${teams.home.abbr}</span>
      <span class="wp-lab bot"><img src="${logo(teams.away.abbr)}" alt=""> ${teams.away.abbr}</span>
      <span class="wp-lab fifty">50%</span>
      ${marks.map(([mx, q]) => `<span class="wp-q" style="left:${(100 * mx) / w}%">${qLabel(q)}</span>`).join("")}
    </div>
  </div>`;
}

// A team color that shows up on the dark background (falls back to the team's alternate color, then a light gray)
function readable(t) {
  const lum = (hex) => {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    if (!m) return 0;
    const n = parseInt(m[1], 16);
    return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
  };
  if (lum(t.color) >= 0.3) return t.color;
  if (lum(t.alt) >= 0.3) return t.alt;
  return "#c7d0dc";
}


const TEAM_STATS = [
  ["firstDowns", "1st downs"], ["totalYards", "Total yards"], ["netPassingYards", "Passing"], ["rushingYards", "Rushing"],
  ["thirdDownEff", "3rd down"], ["fourthDownEff", "4th down"], ["redZoneAttempts", "Red zone"], ["turnovers", "Turnovers"],
  ["sacksYardsLost", "Sacks-yards"], ["totalPenaltiesYards", "Penalties"], ["possessionTime", "Possession"],
];


function linescore(sum, teams) {
  const comp = sum?.header?.competitions?.[0];
  const rows = ["away", "home"].map((side) => comp?.competitors?.find((c) => c.homeAway === side));
  if (!rows[0]?.linescores?.length) return "";
  const n = Math.max(4, ...rows.map((r) => r.linescores.length));
  const head = Array.from({ length: n }, (_, i) => `<th>${i < 4 ? i + 1 : i === 4 ? "OT" : `OT${i - 3}`}</th>`).join("");
  const row = (r, side) => `<tr><td class="l"><img src="${logo(teams[side].abbr)}" alt=""> ${teams[side].abbr}</td>${Array.from({ length: n }, (_, i) => `<td>${r.linescores[i]?.displayValue ?? r.linescores[i]?.value ?? ""}</td>`).join("")}<td class="t">${r.score ?? ""}</td></tr>`;
  return `<table class="linescore"><thead><tr><th></th>${head}<th>T</th></tr></thead><tbody>${row(rows[0], "away")}${row(rows[1], "home")}</tbody></table>`;
}


// ---- game page: tabs, toolbars and their state

const GAME_TABS = [["plays", "Plays"], ["box", "Box Score"], ["props", "Props"], ["fantasy", "Fantasy"], ["injuries", "Injuries"], ["depth", "Depth chart"], ["preview", "Preview"]];
// an upcoming game in a later week has no plays, box score or props yet
const gameTabs = (g) => GAME_TABS.filter(([k]) => (g?.futureWeek ? ["preview", "depth", "injuries"].includes(k) : k !== "preview"));
const PLAY_FILTERS = [["all", "All"], ["scoring", "Scoring"], ["big", "Big plays"], ["to", "Turnovers"], ["flag", "Flags"]];
const BOX_SECTIONS = [["off", "Offense", ["passing", "rushing", "receiving", "fumbles"]], ["def", "Defense", ["defensive", "interceptions"]],
  ["st", "Special teams", ["kicking", "punting", "kickReturns", "puntReturns"]]];

// Each game remembers its own tab and filters for the session
function gs(id = S.gameView) {
  const g = gameOf(id);
  return (S.gs[id] ??= {
    tab: g.futureWeek ? "preview" : g.state === "pre" ? "props" : g.state === "in" ? "plays" : "box",
    pbp: "all", team: "", q: "", order: "new", drives: null, box: "off", bteam: g.away, pos: "ALL", sort: g.state === "pre" ? "proj" : "live", leans: false,
  });
}

function seg(attr, cur, options, label) {
  return `<div class="seg" role="group" aria-label="${label}">${options.map(([v, l]) =>
    `<button class="${cur === v ? "on" : ""}" ${attr}="${v}" aria-pressed="${cur === v}">${l}</button>`).join("")}</div>`;
}

function teamSeg(teams, cur) {
  return seg("data-gteam", cur, [["", "Both"], ...["away", "home"].map((s) => [teams[s].abbr, `<img src="${logo(teams[s].abbr)}" alt="">${teams[s].abbr}`])], "Team");
}

function gamesInOrder(g) {
  if (g?.futureWeek) return Object.values(S.futureGames).filter((x) => x.futureWeek === g.futureWeek).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id));
  if (g?.pastWeek) return S.weeks[g.pastWeek].games.map((x) => S.pastGames[x.id]).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id));
  return Object.values(S.games).sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id));
}

// ---- plays

function renderPlays(g, sum, teams) {
  const st = gs(g.id);
  if (g.state === "pre") return `<div class="empty">Play-by-play starts at kickoff (${esc(kickoffText(g.kickoff))}).</div>`;
  if (!sum) return `<div class="empty">Loading plays...</div>`;
  const roster = gameRoster(g);
  const seen = S.seenPlays[g.id];
  const isFresh = (pl) => seen && !seen.has(pl.id);
  const all = allDrives(sum);
  const newest = all.length ? all[all.length - 1].id : null;
  // Quarter filter: a drive that crosses quarters shows only that quarter's plays
  const inQ = (pl) => !st.q || (st.q === "5" ? (pl.period?.number || 0) >= 5 : String(pl.period?.number) === st.q);
  const drives = all
    .filter((d) => !st.team || teamCode(d.team?.abbreviation || "") === st.team)
    .map((d) => (st.q ? { ...d, plays: (d.plays || []).filter(inQ) } : d))
    .filter((d) => !st.q || d.plays.length);
  const quarters = [...new Set(all.flatMap((d) => (d.plays || []).map((pl) => Math.min(5, pl.period?.number || 0))))].filter(Boolean).sort();
  const ordered = (arr) => (st.order === "new" ? arr.slice().reverse() : arr);
  const isOpen = (d) => (st.drives === "all" ? true : st.drives === "none" ? false : d.id === newest) !== S.openDrives.has(d.id);
  const allOpen = drives.length > 0 && drives.every(isOpen);
  // the scoreboard often has the newest play a few seconds before the play-by-play feed does
  const known = new Set(all.flatMap((d) => (d.plays || []).map((pl) => pl.id)));
  const lp = g.lastPlay && !known.has(g.lastPlay.id) && (!st.team || teamCode(Object.values(teams).find((x) => x.id === g.lastPlay.start?.team?.id)?.abbr || "") === st.team || !g.lastPlay.start?.team?.id) ? g.lastPlay : null;
  const justIn = lp && (st.pbp === "all" || (st.pbp === "scoring" ? lp.scoringPlay : playTags(lp).some((x) => x[0] === st.pbp)))
    ? `<div class="justin"><span class="ptag big">JUST IN</span>${playRow(lp, teams, roster, true)}</div>` : "";

  const toolbar = `<div class="gtool">
    ${seg("data-pbp", st.pbp, PLAY_FILTERS, "Show")}
    ${teamSeg(teams, st.team)}
    ${quarters.length > 1 ? seg("data-gq", st.q, [["", "All Qs"], ...quarters.map((q) => [String(q), q === 5 ? "OT" : `Q${q}`])], "Quarter") : ""}
    ${seg("data-order", st.order, [["new", "Newest first"], ["old", "Oldest first"]], "Order")}
    ${st.pbp === "all" ? `<button class="tbtn" data-drives="${allOpen ? "none" : "all"}">${allOpen ? "Collapse all" : "Expand all"}</button>` : ""}
  </div>`;
  if (!drives.length) return toolbar + `<div class="empty">No plays yet.</div>`;

  if (st.pbp !== "all") {
    const keep = (pl) => st.pbp === "scoring" ? pl.scoringPlay : playTags(pl).some((t) => t[0] === st.pbp);
    const plays = ordered(drives.flatMap((d) => (d.plays || []).filter(keep)));
    return toolbar + justIn + `<div class="gcount">${plays.length} ${plays.length === 1 ? "play" : "plays"}</div>`
      + (plays.length ? `<div class="play-list">${plays.map((pl) => playRow(pl, teams, roster, isFresh(pl))).join("")}</div>` : `<div class="empty">None yet.</div>`);
  }

  return toolbar + justIn + ordered(drives).map((d) => {
    const open = isOpen(d);
    const abbr = teamCode(d.team?.abbreviation || "");
    const live = g.state === "in" && d.id === newest && !d.displayResult;
    const result = live ? "In progress" : d.displayResult || d.result || "";
    const lost = /fumble|interception|downs|safety/i.test(d.displayResult || d.result || "");
    return `<div class="drive ${d.isScore ? "scored" : ""} ${lost ? "lost" : ""} ${live ? "live" : ""}">
      <button class="drive-h" data-drive="${d.id}" aria-expanded="${open}">
        <img src="${logo(abbr)}" alt="">
        <span class="drive-r"><b>${esc(result)}</b> <span class="muted">${esc(d.description || "")}</span></span>
        <span class="muted drive-s">${d.start?.text ? `from ${esc(d.start.text)}` : ""}</span>
        <span class="chev">${open ? "▴" : "▾"}</span>
      </button>
      ${open ? `<div class="drive-b">${ordered(d.plays || []).map((pl) => playRow(pl, teams, roster, isFresh(pl))).join("")}</div>` : ""}
    </div>`;
  }).join("");
}

// ---- box score

function boxName(sum, key) {
  for (const team of sum.boxscore?.players || []) for (const grp of team.statistics || []) for (const at of grp.athletes || [])
    if (`${normName(at.athlete.displayName)}|${teamCode(team.team.abbreviation)}` === key) return at.athlete.displayName;
  return key.split("|")[0];
}

function statNumber(v) {
  if (v == null) return null;
  const s = String(v);
  let m = s.match(/^(\d+):(\d+)$/);
  if (m) return +m[1] * 60 + +m[2];                       // possession time
  m = s.match(/^(\d+)-(\d+)$/);
  if (m) return +m[2] ? +m[1] / +m[2] : 0;                // 3rd down 4-11, as a rate
  const n = parseFloat(s);
  return Number.isNaN(n) ? null : n;
}

function renderBox(g, sum, teams) {
  const st = gs(g.id);
  if (g.state === "pre") return `<div class="empty">The box score fills in once the game starts.</div>`;
  if (!sum?.boxscore) return `<div class="empty">Loading box score...</div>`;
  const stat = (side) => {
    const t = sum.boxscore.teams?.find((x) => teamCode(x.team.abbreviation) === teams[side].abbr);
    return Object.fromEntries((t?.statistics || []).map((x) => [x.name, x.displayValue]));
  };
  const a = stat("away"), h = stat("home");
  const teamRows = TEAM_STATS.filter(([k]) => a[k] != null || h[k] != null).map(([k, label]) => {
    const x = statNumber(a[k]), y = statNumber(h[k]);
    const share = x != null && y != null && x + y > 0 ? (100 * x) / (x + y) : 50;
    return `<div class="tsr">
      <span class="num">${esc(a[k] ?? "-")}</span><span class="lbl">${label}</span><span class="num">${esc(h[k] ?? "-")}</span>
      <div class="tsb"><i style="width:${share}%;background:${teams.away.color}"></i><i style="width:${100 - share}%;background:${teams.home.color}"></i></div>
    </div>`;
  }).join("");

  const lines = liveStatsFromSummary(sum);
  const pprOf = (name, abbr) => { const s = lines[`${normName(name)}|${abbr}`]; return s ? ppr(s) : null; };
  const groupsWanted = BOX_SECTIONS.find((x) => x[0] === st.box)[2];
  // One team's tables, then the other's (away first)
  const teamOrder = [teams.away.abbr, teams.home.abbr].filter((abbr) => !st.bteam || st.bteam === abbr);
  const byTeam = Object.fromEntries((sum.boxscore.players || []).map((team) => [teamCode(team.team.abbreviation), team]));
  const tables = teamOrder.map((abbr) => groupsWanted.map((name) => {
    const team = byTeam[abbr];
    if (!team) return "";
    const grp = (team.statistics || []).find((x) => x.name === name);
    if (!grp || !grp.athletes?.length) return "";
    const labels = grp.labels || [];
    const withPts = st.box === "off" && name !== "fumbles";
    const title = grp.text || name.replace(/([A-Z])/g, " $1").replace(/^./, (c) => c.toUpperCase());
    return `<div class="tbl-wrap"><table class="box">
      <thead><tr><th class="l"><img src="${logo(abbr)}" alt=""> ${abbr} ${esc(title)}</th>${labels.map((l) => `<th>${esc(l)}</th>`).join("")}${withPts ? `<th class="ppr">PPR</th>` : ""}</tr></thead>
      <tbody>${grp.athletes.map((at) => {
        const pid = S.byKey[`${normName(at.athlete.displayName)}|${abbr}`];
        return `<tr ${pid && S.byId[pid].props.length ? `data-open="${pid}"` : ""} class="${pid && S.byId[pid].props.length ? "click" : ""} ${pid && isMine(pid) ? "is-mine" : ""}"><td class="l">${esc(at.athlete.displayName)}</td>${(at.stats || []).map((v) => `<td>${esc(v)}</td>`).join("")}${withPts ? `<td class="ppr">${fmtPts(pprOf(at.athlete.displayName, abbr))}</td>` : ""}</tr>`;
      }).join("")}</tbody>
    </table></div>`;
  }).join("")).join("");

  // Fantasy leaders across both teams, kickers and defenses included
  const leaders = [];
  const seenIds = new Set();
  for (const [key, st2] of Object.entries(lines)) {
    const pid = S.byKey[key];
    const p = pid ? S.byId[pid] : null;
    if (p) seenIds.add(pid);
    const pts = p ? livePPR(p) : fantasyPts(st2, "WR");
    if (pts) leaders.push({ name: p?.name || boxName(sum, key), team: key.split("|")[1], pos: p?.pos, pid, proj: p ? projPts(p) : null, pts, props: p?.props.length });
  }
  for (const p of S.data.players) {
    if (p.game_id !== g.id || seenIds.has(p.id) || !["K", "DEF"].includes(p.pos) || !posOk(p.pos)) continue;
    const pts = livePPR(p);
    if (pts) leaders.push({ name: p.name, team: p.team, pos: p.pos, pid: p.id, proj: projPts(p), pts, props: 0 });
  }
  if (g.pastWeek) {   // a finished week: that week's stat lines, not this week's players
    leaders.length = 0;
    for (const r of pastRows(g)) {
      const pts = fantasyPts(r.st, r.pos);
      if (pts) leaders.push({ name: r.name, team: r.team, pos: r.pos, pid: S.byId[r.id] ? r.id : null, proj: null, pts, props: 0 });
    }
  }
  leaders.sort((x, y) => y.pts - x.pts);
  const leaderCard = `<div class="card"><div class="cat-h" style="margin-bottom:6px"><span>Fantasy leaders (${scoringName()})</span><span class="muted" style="font-weight:500;font-size:12px">both teams</span></div>
    ${leaders.filter((x) => posOk(x.pos)).slice(0, 12).map((x, i) => `<div class="fl ${x.pid && isMine(x.pid) ? "is-mine" : ""}" ${x.props ? `data-open="${x.pid}"` : ""}>
      <span><span class="muted num">${i + 1}</span> ${esc(x.name)} <span class="muted">${x.team}${x.pos ? ` ${x.pos}` : ""}</span></span>
      <span>${x.proj != null ? `<span class="muted">proj ${fmtPts(x.proj)}</span> ` : ""}<b class="num">${fmtPts(x.pts)}</b></span></div>`).join("") || `<div class="note">No points yet.</div>`}
  </div>`;

  const teamToggle = seg("data-bteam", st.bteam, [...["away", "home"].map((sd) => [teams[sd].abbr, `<img src="${logo(teams[sd].abbr)}" alt="">${teams[sd].abbr}`]), ["", "Both"]], "Team");
  return `<div class="box-grid"><div class="card team-stats">
      <div class="tsr head"><span><img src="${logo(teams.away.abbr)}" alt=""> ${teams.away.abbr}</span><span class="lbl">Team stats</span><span>${teams.home.abbr} <img src="${logo(teams.home.abbr)}" alt=""></span></div>
      ${teamRows || `<div class="note">No team stats yet.</div>`}
    </div>${leaderCard}</div>
    <div class="gtool">${teamToggle}${seg("data-box", st.box, BOX_SECTIONS.map(([k, l]) => [k, l]), "Section")}</div>
    ${tables || `<div class="empty">Nothing here yet.</div>`}`;
}

// ---- props in this game

function renderGameProps(g, teams) {
  const st = gs(g.id);
  let list = S.data.players.filter((p) => p.game_id === g.id && p.props.length
    && (!st.team || p.team === st.team) && posMatch(p.pos, st.pos)
    && (!st.leans || p.props.some((x) => selectedPropGap(p, x)?.lean)));
  const leanSize = (p) => Math.max(0, ...p.props.map(x => { const gap = selectedPropGap(p, x); return gap?.lean ? Math.abs(gap.score) : 0; }));
  const key = { proj: (p) => -(projPts(p) ?? -1), live: (p) => -(livePPR(p) ?? -1), lean: (p) => -leanSize(p) }[st.sort];
  list = list.sort((a, b) => key(a) - key(b));
  const picks = [...visibleTopPicks("over"), ...visibleTopPicks("under")].filter((x) => x.game_id === g.id);
  return `<div class="gtool">
      ${teamSeg(teams, st.team)}
      ${seg("data-gpos", st.pos, withFlex(["ALL", "QB", "RB", "WR", "TE"]).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}
      ${seg("data-gsort", st.sort, [["proj", isClassicBaseline(S.data.execution_model?.model) ? "Current baseline points" : "R0 points"], ["live", "Live pts"], ["lean", "Forecast gap"]], "Sort")}
      <button class="tbtn ${st.leans ? "on" : ""}" data-gleans aria-pressed="${st.leans}">Leans only</button>
    </div>
    ${picks.length ? `<div class="picks game-picks"><h3>Projection rankings in this game · unqualified</h3>${picks.map(pickCard).join("")}</div>` : ""}
    <div class="gcount">${list.length} players</div>
    <div class="plist">${list.map(playerCard).join("") || `<div class="empty">No players match.</div>`}</div>`;
}

// ---- fantasy in this game

// Both teams' injury lists: ESPN's game report (every position, defense too) plus Sleeper's statuses (IR included)
const INJ_ORDER = ["Out", "Doubtful", "Questionable", "IR", "PUP", "Suspended", "NA", "COV", "DNR"];
function gameInjuries(g, sum) {
  const out = [], seen = new Set();
  const norm = (st) => (st === "Injured Reserve" ? "IR" : st === "Physically Unable to Perform" ? "PUP" : st);
  for (const t of sum?.injuries || []) {
    const team = teamCode(t.team?.abbreviation);
    if (team !== g.home && team !== g.away) continue;
    for (const i of t.injuries || []) {
      const status = norm(i.status);
      if (!status || status === "Active") continue;
      const pid = S.byEspn[String(i.athlete?.id)];
      const d = i.details || {};
      seen.add(pid || `n:${i.athlete?.displayName}`);
      out.push({ team, pid, name: i.athlete?.displayName, pos: i.athlete?.position?.abbreviation || "", status,
        part: [d.side, d.type, d.detail].filter((x) => x && x !== "Not Specified").join(" "), ret: d.returnDate, date: i.date });
    }
  }
  for (const p of g.pastWeek ? [] : [...S.data.players, ...(S.extra || [])]) {
    if (p.team !== g.home && p.team !== g.away) continue;
    const inj = injOf(p), r = p.inj_report || {};
    const status = norm(inj.status || (r.status && r.status !== "Active" ? r.status : null));
    if (!status || seen.has(p.id) || seen.has(`n:${p.name}`)) continue;
    out.push({ team: p.team, pid: p.id, name: p.name, pos: p.pos, status, part: [r.side !== "Not Specified" && r.side, r.part || inj.part, r.detail !== "Not Specified" && r.detail].filter(Boolean).join(" "), ret: r.ret, date: r.date || inj.news?.date });
  }
  const rank = (st) => { const k = INJ_ORDER.indexOf(st); return k < 0 ? 99 : k; };
  return out.sort((a, b) => rank(a.status) - rank(b.status) || a.name.localeCompare(b.name));
}

function renderGameInjuries(g, sum, teams) {
  if (!S.future && !g.pastWeek) loadFuture().then(() => S.gameView && renderGame());
  const all = gameInjuries(g, sum);
  const block = (key) => {
    const t = teams[key], list = all.filter((x) => x.team === t.abbr);
    return `<section class="ginj">
      <h3><img src="${logo(t.abbr)}" alt=""> ${esc(t.short)} <span class="muted">${list.length ? `${list.length} on the report` : ""}</span></h3>
      ${list.length ? list.map((x) => {
        const p = x.pid && S.byId[x.pid];
        const short = INJ_SHORT[x.status] || x.status;
        return `<div class="ginj-row ${p ? "tap" : ""} ${p && isMine(p.id) ? "is-mine" : ""}" ${p ? `data-open="${p.id}"` : ""}>
          <span class="pos ${x.pos}">${esc(x.pos)}</span>
          <span class="ginj-n"><b>${esc(x.name)}</b>${p && isMine(p.id) ? mineTag(p) : ""}${x.part ? ` <span class="muted">${esc(x.part)}</span>` : ""}</span>
          <span class="ginj-s"><span class="inj ${short === "Q" ? "Q" : ""}">${esc(short)}</span>${x.ret ? `<span class="muted small">back ${esc(dayText(x.ret.slice(0, 10)))}</span>` : ""}</span>
        </div>`;
      }).join("") : `<div class="empty small">No one on the injury report.</div>`}
    </section>`;
  };
  return `<div class="ginj-wrap">${block("away")}${block("home")}</div>
    <p class="note">${g.pastWeek ? "Both teams' injuries as of today, from ESPN (it doesn't keep each week's old report)."
      : "ESPN's injury report for this game (every position) plus Sleeper's statuses for fantasy players, including IR. Tap a fantasy player for his full report."}</p>`;
}

function renderGameFantasy(g, teams) {
  const st = gs(g.id);
  const started = g.state !== "pre";
  const rows = S.data.players.filter((p) => p.game_id === g.id && posOk(p.pos) && (!st.team || p.team === st.team) && posMatch(p.pos, st.pos))
    .map((p) => ({ p, proj: projPts(p), live: livePPR(p) }))
    .filter((r) => (r.proj ?? 0) >= 0.5 || (r.live ?? 0) !== 0)
    .sort((a, b) => (started ? (b.live ?? -99) - (a.live ?? -99) : 0) || (b.proj ?? -1) - (a.proj ?? -1));
  return `<div class="gtool">
      ${teamSeg(teams, st.team)}
      ${seg("data-gpos", st.pos, usePositions(withFlex(["ALL", "QB", "RB", "WR", "TE", "K", "DEF"])).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}
    </div>
    <div class="tbl-wrap"><table class="tbl">
      <thead><tr><th class="l">Player</th><th>Proj</th><th>${g.state === "post" ? "Final" : "Live"}</th><th>+/-</th></tr></thead>
      <tbody>${rows.map(({ p, proj, live }) => {
        const diff = live != null && proj != null ? live - proj : null;
        return `<tr ${p.props.length ? `data-open="${p.id}"` : ""} class="${p.props.length ? "click" : ""} ${isMine(p.id) ? "is-mine" : ""}">
          <td class="l"><div class="who">${avatar(p)}<div><div><b>${esc(p.name)}</b>${injBadge(p)}${mineTag(p)}</div><div class="pmeta"><span class="pos ${p.pos}">${p.pos}</span> ${p.team}</div></div></div></td>
          <td class="big">${fmtPts(proj)}</td>
          <td class="big" style="color:var(--cyan)">${started ? (current(p)?.none ? "Unknown" : fmtPts(live)) : "-"}</td>
          <td class="${diff > 0 ? "up" : diff < 0 ? "down" : ""}">${diff == null ? "-" : (diff > 0 ? "+" : "") + fmtPts(diff)}</td>
        </tr>`;
      }).join("") || `<tr><td class="l" colspan="4">No players match.</td></tr>`}</tbody>
    </table></div>`;
}

// ---- the page

function renderGame() {
  const g = gameOf(S.gameView);
  const past = !!g.pastWeek;
  const sum = S.sum[g.id];
  const teams = gameTeams(g);
  const st = gs(g.id);
  const started = g.state !== "pre";
  const side = (key) => {
    const t = teams[key];
    const score = g[`${key}_score`];
    const other = g[`${key === "home" ? "away" : "home"}_score`];
    return `<div class="gt ${key}" data-team="${t.abbr}" title="${esc(t.name)}: schedule and depth chart">
      <img src="${logo(t.abbr)}" alt="">
      <div class="gt-n"><b class="long">${esc(t.short)}</b><b class="abbr">${t.abbr}</b><span class="muted">${esc(t.record)}</span>${g.state === "in" ? `<span class="gt-to">${toDots(key === "home" ? g.homeTO : g.awayTO)} <span class="muted">TO</span></span>` : ""}</div>
      <div class="gt-s num ${g.state === "post" && score < other ? "lose" : ""}">${started && score != null ? score : ""}${g.state === "in" && g.poss === t.abbr ? `<i class="poss-dot"></i>` : ""}</div>
    </div>`;
  };
  const lastDrive = allDrives(sum).slice(-1)[0];
  const fromFeed = lastDrive?.plays?.slice(-1)[0];
  const lastPlay = g.state === "in" ? (g.lastPlay && g.lastPlay.id !== fromFeed?.id && !allDrives(sum).some((d) => (d.plays || []).some((pl) => pl.id === g.lastPlay.id)) ? g.lastPlay : fromFeed || g.lastPlay) : null;
  const order = gamesInOrder(g);
  const i = order.findIndex((x) => x.id === g.id);
  const prev = order[i - 1], next = order[i + 1];
  const nPlays = allDrives(sum).reduce((a, d) => a + (d.plays?.length || 0), 0);
  const nProps = past ? pastRows(g).filter((r) => r.lines).length : S.data.players.filter((p) => p.game_id === g.id && p.props.length).length;
  const nInj = gameInjuries(g, sum).length;
  const badge = { plays: started && nPlays ? nPlays : "", props: nProps || "", box: "", fantasy: "", injuries: nInj || "", depth: "", preview: "" };
  const body = { plays: () => renderPlays(g, sum, teams), box: () => renderBox(g, sum, teams), props: () => (past ? renderPastProps(g, teams) : renderGameProps(g, teams)), fantasy: () => (past ? renderPastFantasy(g, teams) : renderGameFantasy(g, teams)), depth: () => depthSection([teams.away.abbr, teams.home.abbr], st), preview: () => renderPreview(g, teams), injuries: () => renderGameInjuries(g, sum, teams) }[st.tab]();

  $("#main").innerHTML = `
    <div class="gnav">
      <button class="back" data-back>← ${past ? `Week ${g.pastWeek}` : g.futureWeek ? `Week ${g.futureWeek}` : "All games"}</button>
      <div class="gnav-r">
        <button class="tbtn" data-game="${prev?.id || ""}" ${prev ? "" : "disabled"} title="Previous game ([)">‹ ${prev ? `${prev.away} @ ${prev.home}` : ""}</button>
        <button class="tbtn" data-game="${next?.id || ""}" ${next ? "" : "disabled"} title="Next game (])">${next ? `${next.away} @ ${next.home}` : ""} ›</button>
      </div>
    </div>
    <div class="card game-head">
      <div class="gh">${side("away")}
        <div class="gh-mid">
          <div class="gh-st ${g.state === "in" ? "live" : ""}">${esc(gameStatus(g))}</div>
          <div class="muted">${esc(g.state === "in" ? g.dd || "" : g.state === "pre" ? [g.tv, g.venue].filter(Boolean).join(" · ") : g.venue || "")}</div>
          ${g.state === "in" && g.drive ? `<div class="gh-drive">Drive: ${esc(g.drive)}</div>` : ""}
        </div>
        ${side("home")}</div>
      ${(() => {
        if (past) {
          const mine = S.sync ? pastRows(g).filter((r) => isMine(r.id)) : [];
          return mine.length ? `<div class="yours-line"><b>Your players:</b> ${mine.map((r) => `<span ${S.byId[r.id] ? `data-open="${r.id}"` : ""}>${esc(r.name)} <b class="num">${fmtPts(fantasyPts(r.st, r.pos))}</b></span>`).join(" · ")}</div>` : "";
        }
        if (g.futureWeek) {
          const mine = S.sync ? [...mySet()].map((id) => S.byId[id]).filter((p) => p && (p.team === g.home || p.team === g.away)) : [];
          return mine.length ? `<div class="yours-line"><b>Your players:</b> ${mine.map((p) => `<span data-open="${p.id}">${esc(p.name)} <b class="num">proj ${fmtPts(weekProjOf(p, g.futureWeek))}</b></span>`).join(" · ")}</div>` : "";
        }
        const mine = S.sync ? S.data.players.filter((p) => p.game_id === g.id && isMine(p.id)) : [];
        return mine.length ? `<div class="yours-line"><b>Your players:</b> ${mine.map((p) => `<span data-open="${p.id}">${esc(p.name)} <b class="num">${current(p) ? fmtPts(livePPR(p)) : `proj ${fmtPts(projPts(p))}`}</b></span>`).join(" · ")}</div>` : "";
      })()}
      ${fieldView(g, teams, sum)}
      ${lastPlay ? `<div class="last-play"><span class="muted">Last play</span> ${esc(lastPlay.text || "")}</div>` : ""}
      ${g.futureWeek ? `<div class="fut-line">${g.line ? `DraftKings: <b>${esc(g.line)}</b>${g.total ? `, total <b>${g.total}</b>` : ""}` : "DraftKings hasn't posted a line yet."}${g.tv ? ` <span class="muted">· ${esc(g.tv)}</span>` : ""}</div>` : gameLines(g, teams)}
      ${linescore(sum, teams)}
      ${winProb(sum, teams)}
    </div>
    <nav class="gtabs" role="tablist" aria-label="Game sections">
      ${gameTabs(g).map(([k, l]) => `<button role="tab" aria-selected="${st.tab === k}" class="${st.tab === k ? "on" : ""}" data-gsub="${k}">
        ${l}${k === "plays" && g.state === "in" ? `<i class="ldot" title="Live"></i>` : ""}${badge[k] !== "" ? `<span class="gbadge">${badge[k]}</span>` : ""}</button>`).join("")}
      ${g.state === "in" ? `<span class="gtabs-note">updates every 8s</span>` : ""}
    </nav>
    <div class="gbody" role="tabpanel">${body}</div>`;
  // Plays drawn now count as seen; anything that shows up on a later refresh gets highlighted once
  const ids = allDrives(sum).flatMap((d) => (d.plays || []).map((pl) => pl.id));
  if (ids.length) S.seenPlays[g.id] = new Set(ids);
}

// Switch a game's tab, keeping the tab bar in view if the page was scrolled past it
function setGameTab(tab) {
  if (!S.gameView || !gameTabs(gameOf(S.gameView)).some(([k]) => k === tab)) return;
  gs().tab = tab;
  renderGame();
  syncHash(false);
  const bar = $(".gtabs");
  if (bar) {
    const top = bar.getBoundingClientRect().top + window.scrollY - (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--top-h")) || 0);
    if (window.scrollY > top) window.scrollTo(0, top);
  }
}

function stepGameTab(dir) {
  const tabs = gameTabs(gameOf(S.gameView));
  const k = tabs.findIndex(([t]) => t === gs().tab);
  setGameTab(tabs[(k + dir + tabs.length) % tabs.length][0]);
  $(".gtabs button.on")?.focus({ preventScroll: true });
}

function openGame(id, push = true) {
  const g = gameOf(id);
  if (!g) return;
  if (g.pastWeek) S.viewWeek = g.pastWeek;
  if (g.futureWeek) S.viewWeek = g.futureWeek;
  S.gameView = id;
  delete S.seenPlays[id];
  S.openDrives.clear();
  gs(id);
  render();
  syncHash(push);
  window.scrollTo(0, 0);
  gameTick();
}

// ---- links: #/props, #/fantasy, #/record, #/research, #/about, #/game/<id>/<tab>

function hashNow() {
  return S.gameView ? `#/game/${S.gameView}/${gs().tab}` : S.tab === "teams" && S.teamView ? `#/teams/${S.teamView}` : `#/${S.tab}`;
}

function syncHash(push) {
  const h = hashNow();
  if (location.hash === h) return;
  try { push ? history.pushState(null, "", h) : history.replaceState(null, "", h); } catch { /* file:// or sandboxed */ }
}

function applyHash() {
  const m = location.hash.match(/^#\/game\/(\d+)(?:\/(\w+))?/);
  if (m && gameOf(m[1])) {
    S.gameView = m[1];
    if (S.pastGames[m[1]] && !S.games[m[1]]) S.viewWeek = S.pastGames[m[1]].pastWeek;
    if (S.futureGames[m[1]]) S.viewWeek = S.futureGames[m[1]].futureWeek;
    if (m[2] && gameTabs(gameOf(m[1])).some(([k]) => k === m[2])) gs().tab = m[2];
    return true;
  }
  const tm = location.hash.match(/^#\/teams(?:\/([A-Z]{2,3}))?$/);
  if (tm) { S.gameView = null; S.tab = "teams"; S.teamView = tm[1] || null; return true; }
  const t = location.hash.match(/^#\/(props|fantasy|compare|league|trade|mine|news|record|research|about)$/);
  if (t) { S.gameView = null; S.tab = t[1]; return true; }
  return false;
}

window.addEventListener("popstate", () => {
  if (!S.data) return;
  takeYahooTokens();
  if (!applyHash()) S.gameView = null;
  render();
  if (S.gameView) gameTick();
});

document.addEventListener("keydown", (e) => {
  if (!S.gameView || e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.("input,select,textarea")) return;
  if (e.key === "Escape") { S.gameView = null; render(); syncHash(true); window.scrollTo(0, 0); }
  else if (e.key === "ArrowRight") { e.preventDefault(); stepGameTab(1); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); stepGameTab(-1); }
  else if (e.key === "]" || e.key === "[") {
    const order = gamesInOrder();
    const next = order[order.findIndex((x) => x.id === S.gameView) + (e.key === "]" ? 1 : -1)];
    if (next) openGame(next.id);
  }
});

// Swipe left or right on a game page to change tabs (not inside things that scroll sideways)
let swipe = null;
document.addEventListener("touchstart", (e) => {
  if (!S.gameView || e.touches.length !== 1 || e.target.closest(".tbl-wrap,.strip,.props-row,.gtool,.field,.gtabs")) { swipe = null; return; }
  swipe = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() };
}, { passive: true });
document.addEventListener("touchend", (e) => {
  if (!swipe || !S.gameView) return;
  const dx = e.changedTouches[0].clientX - swipe.x, dy = e.changedTouches[0].clientY - swipe.y;
  if (Math.abs(dx) > 70 && Math.abs(dy) < 45 && Date.now() - swipe.t < 600) stepGameTab(dx < 0 ? 1 : -1);
  swipe = null;
}, { passive: true });

function setTopHeight() {
  // on phones the header scrolls away (it would cover half the screen), so sticky bars sit at the very top
  const top = $(".top");
  const pinned = top && getComputedStyle(top).position === "sticky";
  document.documentElement.style.setProperty("--top-h", `${pinned ? top.offsetHeight : 0}px`);
}
window.addEventListener("resize", setTopHeight);

// ---------------------------------------------------------------- news and injuries

function ago(iso) {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)}h ago`;
  return `${Math.round(m / 1440)}d ago`;
}

function dayText(iso) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

async function loadNews(force) {
  if (S.newsLoading || Date.now() < S.newsRetryAt) return;
  if (!force && S.newsAt && Date.now() - S.newsAt < 300000) return;
  S.newsLoading = true;
  try {
    const d = await getJSON(`${ESPN}/news?limit=100`);
    if (!Array.isArray(d.articles)) throw new Error("Missing news articles");
    S.news = d.articles;
    S.newsRetryAt = 0;
    S.newsAt = Date.now();
  } catch (err) {
    S.newsRetryAt = Date.now() + 300000;
    console.warn("news", err);
  } finally {
    S.newsLoading = false;
  }
}

// A player's latest notes from ESPN (Rotowire blurb and headlines), loaded when asked for
async function loadPlayerNews(pid) {
  const p = S.byId[pid];
  if (!p?.espn_id || S.pnews[pid]) return;
  S.pnews[pid] = { loading: true };
  try {
    const d = await getJSON(`https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/${p.espn_id}/overview`);
    S.pnews[pid] = {
      note: d.rotowire ? { headline: d.rotowire.headline, story: d.rotowire.story, date: d.rotowire.published || d.rotowire.lastModified } : null,
      news: (d.news || []).slice(0, 5).map((n) => ({ headline: n.headline, date: n.lastModified || n.published, href: n.links?.web?.href })),
    };
  } catch (err) {
    S.pnews[pid] = { error: true };
  }
}

const LOG_LABELS = {
  pass_cmp: "Cmp", pass_att: "Att", pass_yd: "Pass Yds", pass_td: "Pass TD", pass_int: "Int", rush_att: "Car",
  rush_yd: "Rush Yds", rush_td: "Rush TD", rec_tgt: "Tgt", rec: "Rec", rec_yd: "Rec Yds", rec_td: "Rec TD",
};

// This season's games, like Sleeper's game log: snaps (and share of the team's snaps), main stats, points
function gameLog(p) {
  const keys = S.data.log_stats?.[p.pos];
  if (!keys) return "";
  const rows = (p.log || []).map((x) => ({ ...x, pts: logPts(p, x) }));
  // A missing log alone establishes neither nonparticipation nor zero points.
  const opps = teamOpps(p.team), playedW = new Set(rows.map((x) => x.w));
  for (let w = 1; w < S.data.week; w++) {
    if (playedW.has(w)) continue;
    rows.push(opps[w] ? { w, opp: opps[w], unknown: true, pts: null } : { w, bye: true });
  }
  rows.sort((a, b) => a.w - b.w);
  const g = S.games[p.game_id];
  const c = current(p);
  if (c && c.none && g) rows.push({ w: S.data.week, opp: p.opp, unknown: true, pts: null, now: true });
  else if (c && !c.none) {
    const st = c.stats;
    rows.push({ w: S.data.week, opp: p.opp, snp: st.off_snp, tsnp: st.tm_off_snp, s: keys.map((k) => st[k] ?? null), pts: livePPR(p), now: true });
  } else if (g && g.state === "pre" && p.proj) {
    rows.push({ w: S.data.week, opp: p.opp, s: keys.map((k) => p.proj[k] ?? null), pts: projPts(p), proj: true });
  }
  if (!S.future) loadFuture().then(refreshOpenCards);
  if (S.future) {
    const fut = futureRows(p);
    const byes = new Set(byesLeft(p));
    const last = Math.max(S.data.week, ...fut.map((x) => x.w));
    for (let w = S.data.week + 1; w <= last; w++) {
      const x = fut.find((y) => y.w === w);
      if (x) rows.push({ w, opp: x.opp, s: keys.map((k) => x.st[k] ?? null), pts: x.pts, proj: true });
      else if (byes.has(w)) rows.push({ w, bye: true });
    }
  }
  if (!rows.length) return "";
  const snaps = (r) => (r.snp == null ? "-" : `${r.snp}${r.tsnp ? ` <span class="muted">${Math.round((100 * r.snp) / r.tsnp)}%</span>` : ""}`);
  const cellv = (v, proj) => v == null ? "—" : (proj ? fmt(v, v < 10 ? 1 : 0) : v);
  const fut = rows.filter((r) => r.proj);
  const ros = S.future ? rosPts(p) : null;
  return `<div class="glog" style="grid-column:1/-1"><div class="tbl-wrap"><table class="box">
    <thead><tr><th class="l">Game log</th><th>Opp</th><th>Snaps</th>${keys.map((k) => `<th>${LOG_LABELS[k]}</th>`).join("")}<th class="ppr">Pts</th></tr></thead>
    <tbody>${rows.map((r) => r.bye
      ? `<tr class="bye"><td class="l">Week ${r.w}</td><td colspan="${keys.length + 3}">Bye</td></tr>`
      : r.unknown
      ? `<tr class="dnp"><td class="l">${r.now ? "Final" : `Week ${r.w}`}</td><td>${r.opp || ""}</td><td colspan="${keys.length + 1}" class="dnp-t">Participation unknown</td><td class="ppr">—</td></tr>`
      : `<tr class="${r.now ? "now" : r.proj ? "proj" : ""}"><td class="l">${r.now ? (g.state === "post" ? "Final" : "Now") : `Week ${r.w}`}${r.proj ? ` <span class="ptag big">proj</span>` : ""}</td><td>${r.opp || ""}</td><td>${r.proj ? "" : snaps(r)}</td>${r.s.map((v) => `<td>${cellv(v, r.proj)}</td>`).join("")}<td class="ppr">${fmtPts(r.pts)}</td></tr>`).join("")}</tbody>
  </table></div>
  <div class="note">${S.future ? `Future weeks are Sleeper's projections, scored in ${esc(scoringName())}. Rest of season: <b>${fmtPts(ros)}</b> over ${rosGames(p)} games${byesLeft(p).length ? `, bye in week ${byesLeft(p).join(", ")}` : ""}.` : "Loading future weeks..."}</div></div>`;
}

// Who each team played in each past week (from every player's game log), so missed games still show up
function teamOpps(team) {
  if (!S.teamOppsMap) {
    S.teamOppsMap = {};
    for (const q of S.data.players) for (const x of q.log || []) if (x.opp) (S.teamOppsMap[q.team] ??= {})[x.w] = x.opp;
  }
  return S.teamOppsMap[team] || {};
}

// Weeks each team has played this season (from every player's game log), for "missed N of M games"
function teamWeeks(team) {
  if (!S.teamWeeksMap) {
    S.teamWeeksMap = {};
    for (const q of S.data.players) for (const x of q.log || []) (S.teamWeeksMap[q.team] ??= new Set()).add(x.w);
  }
  return S.teamWeeksMap[team]?.size || 0;
}

// Who plays more if he sits: teammates at his position, next on the depth chart
function nextUp(p) {
  return S.data.players.filter((q) => q.team === p.team && q.pos === p.pos && q.id !== p.id && !UNAVAILABLE.has(injOf(q).status))
    .sort((a, b) => (a.depth ?? 99) - (b.depth ?? 99) || (projPts(b) ?? 0) - (projPts(a) ?? 0)).slice(0, 2);
}

// The full injury picture for one player
function injuryDetail(p) {
  const inj = injOf(p), r = p.inj_report || {};
  const status = inj.status || (r.status && r.status !== "Active" ? r.status : null);
  const played = (p.log || []).length, teamGames = teamWeeks(p.team);
  const snaps = (p.log || []).slice(-3).map((x) => (x.snp != null && x.tsnp ? `Wk ${x.w} ${Math.round((100 * x.snp) / x.tsnp)}%` : null)).filter(Boolean);
  const tl = (p.inj_timeline || []).slice().reverse();
  const backups = nextUp(p);
  const when = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return `<div class="injd">
    <div class="injd-facts">
      ${status ? `<span><b>Status</b> ${esc(status)}${inj.news?.inactive ? " (game-day inactive)" : ""}</span>` : ""}
      ${r.part || inj.part ? `<span><b>Injury</b> ${esc([r.side, r.part || inj.part, r.detail].filter((x) => x && x !== "Not Specified").join(" "))}</span>` : ""}
      ${r.ret ? `<span><b>Expected back</b> ${esc(dayText(r.ret))}</span>` : ""}
      ${teamGames ? `<span><b>Played</b> ${played} of ${teamGames} games${played < teamGames ? ` (missed ${teamGames - played})` : ""}</span>` : ""}
      ${snaps.length ? `<span><b>Snap share</b> ${snaps.join(", ")}</span>` : ""}
    </div>
    ${r.short ? `<p>${esc(r.short)}</p>` : ""}
    ${r.long ? `<details><summary>Full report</summary><p>${esc(r.long)}</p></details>` : ""}
    ${tl.length > 1 ? `<div class="injd-h">Timeline</div><ul class="injd-tl">${tl.map((x) => `<li><span class="muted">${esc(when(x.t))}</span> <b>${esc(x.status)}</b>${x.part ? ` (${esc(x.part)})` : ""}${x.note ? ` · ${esc(x.note)}` : ""}</li>`).join("")}</ul>` : ""}
    ${status && backups.length ? `<div class="injd-h">If he sits</div>${backups.map((q) => `<div class="injd-next" data-open="${q.id}"><span><b>${esc(q.name)}</b> <span class="muted">${q.pos}${q.depth ? q.depth : ""} on the depth chart</span>${injBadge(q)}</span><span class="num">${fmtPts(projPts(q))} <span class="muted small">proj this week · avg ${fmtPts(avgPts(q))}</span></span></div>`).join("")}` : ""}
  </div>`;
}

function latestBlock(p) {
  const r = p.inj_report;
  const inj = injOf(p);
  const extra = S.pnews[p.id];
  const status = inj.status || (r?.status && r.status !== "Active" ? r.status : null);
  if (!r && !inj.news && !p.espn_id) return "";
  return `<div class="latest" style="grid-column:1/-1">
    <div class="latest-h"><b>Latest</b>${status ? ` ${injBadge(p)}` : ""}
      ${r?.date ? `<span class="muted when">${ago(r.date)}</span>` : ""}</div>
    ${inj.news ? `<p class="gd">Game day (ESPN, ${ago(inj.news.date)}): <b>${inj.news.inactive ? "Inactive" : esc(inj.news.status || "Active")}</b></p>` : ""}
    ${status ? injuryDetail(p) : `${r?.short ? `<p>${esc(r.short)}</p>` : ""}${r?.long ? `<details><summary>More</summary><p>${esc(r.long)}</p></details>` : ""}`}
    ${extra?.note && extra.note.headline !== r?.short ? `<p class="rw"><span class="muted">Rotowire${extra.note.date ? `, ${ago(extra.note.date)}` : ""}:</span> ${esc(extra.note.headline)}</p>` : ""}
    ${extra?.news?.length ? `<ul class="hl">${extra.news.map((n) => `<li><a href="${esc(n.href || "#")}" target="_blank" rel="noopener">${esc(n.headline)}</a> <span class="muted">${n.date ? ago(n.date) : ""}</span></li>`).join("")}</ul>` : ""}
    ${p.espn_id && !extra ? `<button class="tbtn" data-pnews="${p.id}">More news</button>` : extra?.loading ? `<span class="muted">Loading...</span>` : extra?.error ? `<span class="muted">Couldn't load more news.</span>` : ""}
  </div>`;
}

function renderNews() {
  const view = S.newsView || "headlines";
  const head = `<h2>News</h2><div class="gtool">${seg("data-newsview", view, [["headlines", "Headlines"], ["injuries", "Injury report"]], "View")}</div>`;
  if (view === "injuries") return renderInjuries(head);
  const mine = new Set([...S.favs, ...S.mine.map((m) => m.pid)]);
  const mineOnly = S.newsMine;
  if (!S.news) {
    if (Date.now() < S.newsRetryAt) {
      $("#main").innerHTML = head + `<div class="empty">News unavailable. Retry after ${new Date(S.newsRetryAt).toLocaleTimeString()}.</div>`;
      return;
    }
    $("#main").innerHTML = head + `<div class="empty">Loading news...</div>`;
    if (S.newsLoading) return;
    loadNews().then(() => { if (S.tab === "news" && !S.gameView) renderNews(); });
    return;
  }
  // Newest first, optionally only the last few hours or days
  const within = S.newsWithin || "all";
  const now = Date.now();
  const startOfToday = new Date().setHours(0, 0, 0, 0);
  const keepTime = (t) => within === "all" ? true : within === "today" ? t >= startOfToday : now - t <= { "3h": 3, "72h": 72 }[within] * 3600000;
  const items = S.news.map((a) => {
    const ids = (a.categories || []).filter((c) => c.type === "athlete").map((c) => S.byEspn[String(c.athleteId || c.athlete?.id)]).filter(Boolean);
    return { a, ids: [...new Set(ids)], t: new Date(a.published || a.lastModified || 0).getTime() };
  }).filter((x) => (!mineOnly || x.ids.some((id) => mine.has(id))) && keepTime(x.t))
    .sort((x, y) => y.t - x.t);
  const bucket = (t) => {
    if (now - t < 3600000) return "Last hour";
    if (t >= startOfToday) return "Today";
    if (t >= startOfToday - 86400000) return "Yesterday";
    return "Earlier";
  };
  let lastBucket = null;
  $("#main").innerHTML = head.replace("</div>", ` ${seg("data-newswithin", within, [["3h", "Last 3 hours"], ["today", "Today"], ["72h", "Last 3 days"], ["all", "All"]], "Recency")}
      <button class="tbtn ${mineOnly ? "on" : ""}" data-newsmine>My players</button> <span class="note">${S.newsRetryAt ? "Refresh failed · showing saved headlines · " : ""}ESPN · newest first · checked ${S.newsAt ? ago(new Date(S.newsAt).toISOString()) : ""}</span></div>`)
    + `<div class="news">${items.map(({ a, ids, t }) => {
      const img = a.images?.[0]?.url;
      const b = bucket(t);
      const head2 = b !== lastBucket ? `<h3 class="nbucket">${b}</h3>` : "";
      lastBucket = b;
      return `${head2}<article class="card nitem">
        ${img ? `<img class="nimg" src="${esc(img)}" alt="" loading="lazy">` : ""}
        <div>
          <a class="nh" href="${esc(a.links?.web?.href || "#")}" target="_blank" rel="noopener">${esc(a.headline)}</a>
          <p class="nd">${esc(a.description || "")}</p>
          <div class="nmeta"><span class="muted">${a.published ? ago(a.published) : ""}${a.byline ? ` · ${esc(a.byline)}` : ""}</span>
            ${ids.map((id) => { const q = S.byId[id]; return `<button class="pl-who" data-open="${id}"><span class="pos ${q.pos}">${q.pos}</span> ${esc(q.name)}</button>`; }).join("")}</div>
        </div>
      </article>`;
    }).join("") || `<div class="empty">${mineOnly ? "No news about your favorites or picks in this window." : "No news in this window."}</div>`}</div>`;
}

function renderInjuries(head) {
  const st = S.injFilter || "ALL";
  const pos = S.injPos || "ALL";
  const statusOf = (p) => injOf(p).status || (p.inj_report?.status !== "Active" ? p.inj_report?.status : null);
  const want = (status) => st === "ALL" || (st === "Q" ? status === "Questionable" : st === "D" ? status === "Doubtful" : st === "O" ? ["Out", "Suspended", "PUP", "NA", "DNR", "COV"].includes(status) : st === "IR" ? status === "IR" || status === "Injured Reserve" : true);
  const rows = S.data.players.filter((p) => {
    const status = statusOf(p);
    return status && want(status) && posMatch(p.pos, pos) && ((projPts(p) ?? 0) >= 2 || p.depth === 1);
  });
  const byGame = {};
  for (const p of rows) (byGame[p.game_id] ??= []).push(p);
  const games = gamesInOrder().filter((g) => byGame[g.id]);
  $("#main").innerHTML = head.replace("</div>", ` ${seg("data-injf", st, [["ALL", "All"], ["Q", "Questionable"], ["D", "Doubtful"], ["O", "Out"], ["IR", "IR"]], "Status")}
      ${seg("data-injpos", pos, usePositions(withFlex(["ALL", "QB", "RB", "WR", "TE", "K"])).map((x) => [x, x === "ALL" ? "All" : x]), "Position")}</div>`)
    + `<p class="note">Fantasy-relevant players only (projected 2+ points or a starter). Tap a player for the full report: injury and side, expected return, games missed, recent snap shares, how his status has changed this season, and who plays more if he sits. Status from Sleeper and ESPN, plus game-day news from ESPN as it's posted.</p>`
    + (games.map((g) => `<section class="inj-game">
        <h3><button class="linkbtn" data-game="${g.id}">${g.away} @ ${g.home}</button> <span class="muted">${esc(gameStatus(g))}</span></h3>
        ${byGame[g.id].sort((a, b) => a.team.localeCompare(b.team) || (projPts(b) ?? 0) - (projPts(a) ?? 0)).map((p) => {
          const r = p.inj_report || {};
          return `<details class="inj-d"><summary class="inj-row">
            ${avatar(p)}
            <div><div><b>${esc(p.name)}</b> <span class="pos ${p.pos}">${p.pos}</span> <span class="muted">${p.team}</span> ${injBadge(p)}
              ${r.part ? `<span class="muted">${esc(r.part)}</span>` : ""}${r.ret ? ` <span class="ret">back ${esc(dayText(r.ret))}</span>` : ""}</div>
              ${r.short ? `<div class="inj-note">${esc(r.short)}</div>` : ""}</div>
            <div class="side"><div class="small">proj</div><div class="num">${fmtPts(projPts(p))}</div><div class="small">${r.date ? ago(r.date) : ""}</div></div>
          </summary>${injuryDetail(p)}<button class="tbtn" data-open="${p.id}">Open ${esc(p.name)}</button></details>`;
        }).join("")}
      </section>`).join("") || `<div class="empty">No injuries match.</div>`);
}

// ---------------------------------------------------------------- scoring menu

function updateSyncBtn() {
  const b = $("#sync-btn");
  if (!b) return;
  b.textContent = S.sync ? `${S.sync.name || "My league"}` : "Sync league";
  b.classList.toggle("on", !!S.sync);
  b.title = S.sync ? "Your lineup and trade ideas" : "Sync your Sleeper or ESPN league";
}

async function goToSync() {
  S.tab = "league";
  S.gameView = null;
  await loadFuture();     // the Trade tab needs rest-of-season projections; wait so the sync box is there to focus
  render();
  syncHash(true);
  const box = $(".league-sync, .league");
  if (box) box.scrollIntoView({ block: "start" });
  $("#sync-q")?.focus();
}

function applyScoring() {
  S.ideas = null;
  $("#sc-btn").textContent = `${scoringName()} \u25be`;
  setTopHeight();
  const y = window.scrollY;
  render();
  window.scrollTo(0, y);
}

function renderScoringPanel() {
  const on = (mode, x) => (S.sc.mode === mode && (mode === "league" ? S.sc.league === x : !!S.sc.half === (x === "half")) ? "on" : "");
  const preset = (mode, half, label, note) => `<button class="sc-opt ${on(mode, half ? "half" : "ppr")}" data-sc="${mode}|${half ? "half" : "ppr"}"><b>${label}</b><span>${note}</span></button>`;
  $("#sc-panel").innerHTML = `
    <div class="sc-h">Scoring for QB, RB, WR, TE</div>
    <div class="sc-grid">
      ${preset("sleeper", false, "Sleeper PPR", "default")}
      ${preset("sleeper", true, "Sleeper Half PPR", "0.5 per catch")}
      ${preset("espn", false, "ESPN PPR", "INT -2")}
      ${preset("espn", true, "ESPN Half PPR", "INT -2, 0.5 per catch")}
    </div>
    <div class="sc-h">My Sleeper leagues</div>
    ${S.leagues.map((l) => `<div class="sc-lg"><button class="sc-opt ${on("league", l.id)}" data-sc="league|${l.id}"><b>${esc(l.name)}</b><span>${esc(l.season || "")} \u00b7 ${leagueSummary(l.settings)}</span></button><button class="rm" data-sc-rm="${l.id}" title="Remove" aria-label="Remove">\u00d7</button></div>`).join("") || `<p class="note">Use your league's exact scoring: enter your Sleeper username (or a league ID).</p>`}
    <div class="sc-find"><input id="sc-q" placeholder="Sleeper username or league ID" autocomplete="off" autocapitalize="off" spellcheck="false"><button class="tbtn" data-sc-find>Find</button></div>
    ${S.scMsg ? `<p class="note">${esc(S.scMsg)}</p>` : ""}
    ${S.scFound?.length ? S.scFound.map((l) => `<div class="sc-lg"><span><b>${esc(l.name)}</b> <span class="muted">${esc(l.season || "")} \u00b7 ${leagueSummary(l.scoring_settings)}</span></span><button class="tbtn" data-sc-add="${l.league_id}">Use</button></div>`).join("") : ""}
    <p class="note">Kickers and defenses always use ESPN standard scoring. Your choices are saved on this device.</p>`;
}

function leagueSummary(w = {}) {
  const bits = [w.rec === 1 ? "PPR" : w.rec === 0.5 ? "Half PPR" : w.rec ? `${w.rec} per catch` : "Standard"];
  if (w.pass_td && w.pass_td !== 4) bits.push(`${w.pass_td}-pt pass TD`);
  if (w.bonus_rec_te) bits.push(`TE +${w.bonus_rec_te}`);
  if (w.pass_int != null && w.pass_int !== -1) bits.push(`INT ${w.pass_int}`);
  return bits.join(", ");
}

async function findLeagues(q) {
  if (!q) return;
  S.scMsg = "Looking...";
  S.scFound = null;
  renderScoringPanel();
  try {
    let found = [];
    if (/^\d{8,}$/.test(q)) {
      const l = await getJSON(`https://api.sleeper.app/v1/league/${q}`);
      if (l?.league_id) found = [l];
    } else {
      const u = await getJSON(`https://api.sleeper.app/v1/user/${encodeURIComponent(q)}`);
      if (u?.user_id) found = (await getJSON(`https://api.sleeper.app/v1/user/${u.user_id}/leagues/nfl/${S.data.season}`)) || [];
    }
    S.scFound = found.filter((l) => l.scoring_settings);
    S.scMsg = S.scFound.length ? "" : "No Sleeper leagues found for that.";
  } catch {
    S.scMsg = "Couldn't reach Sleeper. Try again.";
  }
  renderScoringPanel();
  $("#sc-q").value = q;
}

document.addEventListener("submit", (e) => {
  if (!e.target.closest(".chat-in")) return;
  e.preventDefault();
  const ta = e.target.querySelector("textarea");
  const v = ta.value;
  ta.value = "";
  sendChat(v);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && e.target.closest?.(".chat-in")) { e.preventDefault(); e.target.closest("form").requestSubmit(); return; }
  if (e.key === "Enter" && e.target.id === "sc-q") findLeagues(e.target.value.trim());
  if (e.key === "Enter" && e.target.id === "sync-q") syncFindUser(e.target.value);
  if (e.key === "Enter" && e.target.id === "espn-q") $("[data-espn-find]")?.click();
});

// ---------------------------------------------------------------- future weeks and rest of season

async function loadFuture() {
  if (S.future || S.futureLoading) return S.futureLoading;
  S.futureLoading = getJSON(`data/future.json?v=${encodeURIComponent(S.data.generated_at)}`)
    .then((f) => {
      S.future = f;
      // players not in this week's data (on bye or hurt), so league rosters and rankings still include them
      S.extra = Object.entries(f.meta || {}).filter(([id]) => !S.byId[id]).map(([id, [name, pos, team, injury]]) => {
        const p = { id, name, pos, team: team || "FA", injury, props: [], log: [], extra: true, freeAgent: !team };
        S.byId[id] = p;
        return p;
      });
    })
    .catch((err) => { console.warn("future", err); S.future = { players: {}, byes: {} }; });
  return S.futureLoading;
}

// Sleeper's projection for each remaining week, scored the same way as everything else on the site
function futureRows(p) {
  const sleeperOwn = isDefault() && p.pos !== "K" && p.pos !== "DEF";
  return ((S.future?.players || {})[p.id] || []).map((x) => {
    const own = S.sc.half ? x.ph : x.pp;
    return {...x, pts: sleeperOwn && Number.isFinite(own) ? own : fantasyPts(x.st, p.pos)};
  });
}

function byesLeft(p) {
  return (S.future?.byes || {})[p.team] || [];
}

// Rest of season: this week (if his game hasn't started) plus every remaining week
function rosPts(p) {
  // memoized per scoring choice: the trade finder asks for these thousands of times
  const key = `${S.sc.mode}|${S.sc.half}|${S.sc.league || ""}|${S.future ? 1 : 0}`;
  if (S.rosKey !== key) { S.rosKey = key; S.rosMemo = new Map(); }
  if (S.rosMemo.has(p.id)) return S.rosMemo.get(p.id);
  const g = S.games[p.game_id];
  const now = g && g.state === "pre" ? projPts(p) : 0;
  const rows = futureRows(p);
  const v = !Number.isFinite(now) || rows.some(x => !Number.isFinite(x.pts)) ? null : rows.reduce((a, x) => a + x.pts, now);
  S.rosMemo.set(p.id, v);
  return v;
}

// Points per game when he plays: byes and weeks he's projected out don't count against him
function rosPerGame(p) {
  const g = S.games[p.game_id];
  const future = futureRows(p), current = g && g.state === "pre" ? projPts(p) : 0;
  if (!Number.isFinite(current) || future.some(x => !Number.isFinite(x.pts))) return null;
  const rows = future.filter((x) => x.pts > 0.5).map((x) => x.pts);
  if (current > 0.5) rows.push(current);
  return rows.length ? rows.reduce((a, b) => a + b, 0) / rows.length : 0;
}

// His rank at his position by projected points per game for the rest of the season (WR14 = 14th-best receiver).
// Byes and games he's expected to miss don't count against him.
function gradeOf(p) {
  const key = `${S.sc.mode}|${S.sc.half}|${S.sc.league || ""}|${S.future ? 1 : 0}`;
  if (S.gradeKey !== key) {
    S.gradeKey = key;
    S.gradeRank = {};
    for (const pos of ["QB", "RB", "WR", "TE", "K", "DEF"]) {
      rosPool().filter((q) => q.pos === pos && futureRows(q).length >= 2).map((q) => [q.id, rosPerGame(q)]).filter(([,v]) => Number.isFinite(v)).sort((a, b) => b[1] - a[1])
        .forEach(([id], i) => { S.gradeRank[id] = i + 1; });
    }
  }
  const rank = S.gradeRank[p.id];
  if (!rank) return null;
  // tiers for a 12-team league: starter, solid, flex or backup, deep bench
  const per = ["RB", "WR"].includes(p.pos) ? 12 : 6;
  const tier = rank <= per ? 1 : rank <= 2 * per ? 2 : rank <= 3 * per ? 3 : 4;
  return { label: `${p.pos}${rank}`, rank, tier, letter: `${p.pos}${rank}` };
}

const ordinal = (n) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"}`;
const POS_WORD = { QB: "quarterback", RB: "running back", WR: "receiver", TE: "tight end", K: "kicker", DEF: "defense" };

function gradeChip(p) {
  const g = gradeOf(p);
  if (!g) return "";
  return `<span class="prank t${g.tier}" title="${ordinal(g.rank)}-best ${POS_WORD[p.pos] || p.pos} by projected points per game the rest of the season">${g.label}</span>`;
}

// "A- · 14.2 a game · 13 games left"
function rosText(p) {
  if (!Number.isFinite(rosPerGame(p))) return '<span class="muted">Rest-of-season projection unavailable: incomplete scoring inputs</span>';
  const n = futureRows(p).filter((x) => x.pts > 0.5).length + (S.games[p.game_id]?.state === "pre" && (projPts(p) || 0) > 0.5 ? 1 : 0);
  return `${gradeChip(p)} <b class="num">${fmtPts(rosPerGame(p))}</b> <span class="muted">a game · ${n} games left</span>`;
}

// Kickers and defenses only show for leagues that start them (all positions when no league is synced)
function posOk(pos) {
  const slots = S.leagueData?.league.roster_positions || S.sync?.slots;
  if (!slots || !["K", "DEF"].includes(pos)) return true;
  return slots.includes(pos);
}
const usePositions = (list) => list.filter((x) => x === "FLEX" || posOk(x));
// FLEX: the positions your league's flex spot takes (RB, WR and TE unless your league says otherwise)
function flexPositions() {
  const slots = S.leagueData?.league.roster_positions || S.sync?.slots;
  const fx = slots ? [...new Set(slots.filter((x) => x.includes("FLEX") && x !== "SUPER_FLEX").flatMap((x) => SLOT_ELIG[x] || []))] : [];
  return fx.length ? fx : ["RB", "WR", "TE"];
}
// does a player's position match a filter (All / Any, one position, or FLEX)
const posMatch = (pos, want) => !want || want === "ALL" || want === "ANY" || (want === "FLEX" ? flexPositions().includes(pos) : pos === want);
// a position list with FLEX added after the last flex position
const withFlex = (list) => { const i = Math.max(...list.map((x, k) => (["RB", "WR", "TE"].includes(x) ? k : -1))); return i < 0 ? list : [...list.slice(0, i + 1), "FLEX", ...list.slice(i + 1)]; };

// My synced roster (kept from the last sync until the league reloads)
function mySet() {
  if (S.leagueData && S.sync?.roster_id != null) {
    const ids = myRoster()?.players || [];
    if (S.sync.myIds?.join() !== ids.join()) { S.sync.myIds = ids; store("sync", S.sync); }
    return new Set(ids);
  }
  return new Set(S.sync?.myIds || []);
}
const isMine = (id) => !!S.sync && mySet().has(id);
const mineTag = (p) => (isMine(p.id) ? `<span class="yours-tag" title="On your team">YOURS</span>` : "");

// Everyone with rest-of-season projections: this week's players plus those on bye or hurt this week
const rosPool = () => [...S.data.players, ...(S.extra || []).filter((p) => !p.freeAgent)];

function rosGames(p) {
  const g = S.games[p.game_id];
  return futureRows(p).length + (g && g.state === "pre" ? 1 : 0);
}

function refreshOpenCards() {
  for (const id of S.open) {
    const c = $(`[data-player="${id}"]`);
    if (c) c.outerHTML = playerCard(S.byId[id]);
  }
}

// ---------------------------------------------------------------- compare two players

function playerLabel(p) {
  return `${p.name} (${p.pos} ${p.team})`;
}

function seasonPts(p) {
  return (p.log || []).map((x) => ({ w: x.w, opp: x.opp, v: logPts(p, x) })).filter((x) => x.v != null);
}

// Our pregame projection in the current scoring: the fantasy points prop (Sleeper x matchup) when he has one
function ourProj(p) {
  const f = p.props.find((x) => x.key === "fpts");
  const v = f ? pv(p, f).adj : null;
  return v ?? projPts(p);
}

function renderCompare() {
  const [a, b] = (S.cmp || []).map((id) => S.byId[id]);
  const options = S.data.players.filter((p) => (projPts(p) != null || p.log?.length) && posOk(p.pos))
    .sort((x, y) => (projPts(y) ?? 0) - (projPts(x) ?? 0)).map((p) => `<option value="${esc(playerLabel(p))}"></option>`).join("");
  const picker = (slot, p) => `<div class="cmp-pick">
    <input list="cmp-list" data-cmp-slot="${slot}" placeholder="Search a player" value="${p ? esc(playerLabel(p)) : ""}" autocomplete="off">
    ${p ? `<button class="rm" data-cmp-clear="${slot}" title="Clear" aria-label="Clear">×</button>` : ""}</div>`;
  const head = `<h2>Compare players <small>${esc(scoringName())}</small></h2>
    <datalist id="cmp-list">${options}</datalist>
    <div class="cmp-pickers">${picker(0, a)}<span class="vs">vs</span>${picker(1, b)}</div>`;
  if (!a || !b) {
    $("#main").innerHTML = head + `<div class="card empty-card"><p>Pick two players to compare them side by side. You can also tap <b>Compare</b> on any player card.</p></div>`;
    return;
  }
  const pa = seasonPts(a), pb = seasonPts(b);
  const avg = (xs) => (xs.length ? xs.reduce((s2, x) => s2 + x.v, 0) / xs.length : null);
  const last3 = (xs) => avg(xs.slice(-3));
  const lo = (xs) => (xs.length ? Math.min(...xs.map((x) => x.v)) : null);
  const hi = (xs) => (xs.length ? Math.max(...xs.map((x) => x.v)) : null);
  const projA = ourProj(a), projB = ourProj(b);
  const origin = p => {
    const f = p.props.find(x => x.key === "fpts");
    if (f && Number.isFinite(pv(p, f).adj)) return "Matchup-adjusted";
    if (projPts(p) == null) return "Unavailable";
    return isDefault() ? "Sleeper fallback" : "Provider stats · current scoring";
  };
  const noGame = { state: "pre", kickoff: "" };
  const ga = S.games[a.game_id] || noGame, gb = S.games[b.game_id] || noGame;
  const live = (p) => (current(p) ? livePPR(p) : null);
  const status = (p) => injOf(p).status || "Healthy";
  const mrank = (p) => defRank(p.opp, p.pos)?.rank;

  // one row: label, both values, which side is better ("high", "low" or none)
  const row = (label, va, vb, better, f = fmtPts, title = "") => {
    let wa = "", wb = "";
    if (better && va != null && vb != null && va !== vb) {
      const aWins = better === "high" ? va > vb : va < vb;
      wa = aWins ? "win" : ""; wb = aWins ? "" : "win";
    }
    return `<tr${title ? ` title="${esc(title)}"` : ""}><td class="${wa}">${va == null ? "-" : f(va)}</td><th>${label}</th><td class="${wb}">${vb == null ? "-" : f(vb)}</td></tr>`;
  };
  const pctF = (v) => `${Math.round(100 * v)}%`;
  const rankF = (v) => `#${v} of 32`;
  const txt = (v) => esc(v);
  const card = (p, g) => `<div class="cmp-card" data-open="${p.id}">
    ${avatar(p)}<div><div><b>${esc(p.name)}</b> <span class="pos ${p.pos}">${p.pos}</span>${injBadge(p)}</div>
    <div class="pmeta">${p.freeAgent ? "Free agent" : `${p.team} ${p.opp ? oppText(p) : ""} · ${esc(gameStatus(S.games[p.game_id]))}`}</div></div></div>`;

  // the call: our pregame projections, with a note when they're close
  let verdict = "";
  if (projA != null && projB != null) {
    const d = projA - projB;
    const fav = d >= 0 ? a : b;
    verdict = Math.abs(d) < 1
      ? `<div class="verdict even">Too close to call: projections are within a point (${fmtPts(projA)} vs ${fmtPts(projB)}).</div>`
      : `<div class="verdict">Higher projection · <b>${esc(fav.name)}</b>: projected ${fmtPts(Math.max(projA, projB))} vs ${fmtPts(Math.min(projA, projB))} (+${fmtPts(Math.abs(d))}) in ${esc(scoringName())}.</div>`;
  }

  const keys = [...new Set([...a.props, ...b.props].map((x) => x.key))].filter((k) => k !== "fpts");
  const propRow = (k) => {
    const xa = a.props.find((x) => x.key === k), xb = b.props.find((x) => x.key === k);
    const cell = (x) => !x ? "-" : k === "anytime_td" ? baselineTdProbability(x) == null ? "TD probability unavailable" : `${Math.round(100 * baselineTdProbability(x))}% TD chance`
      : `${x.line} <span class="src ${x.line_from || "ours"}">${LINE_TAG[x.line_from] || "est"}</span> · proj ${fmtStat(k, x.adj)}${x.lean ? ` <span class="arrow ${x.lean}">${x.lean === "over" ? "▲" : "▼"}</span>` : ""}<div class="muted">over in ${x.over} of ${x.n}</div>`;
    return `<tr><td>${cell(xa)}</td><th>${S.data.categories[k].label}</th><td>${cell(xb)}</td></tr>`;
  };
  const weeks = [...new Set([...pa, ...pb].map((x) => x.w))].sort((x, y) => x - y);
  const wk = (xs, w) => xs.find((x) => x.w === w);

  $("#main").innerHTML = head + `
    ${pprCoverage()}
    <div class="cmp-heads">${card(a, ga)}${card(b, gb)}</div>
    ${verdict}
    <div class="tbl-wrap"><table class="cmp">
      <tbody>
        <tr class="sec"><td colspan="3">Fantasy (${esc(scoringName())})</td></tr>
        ${row("Projection source", origin(a), origin(b), null, esc)}
        ${row("Pregame projection", projA, projB, "high")}
        ${row("Sleeper projection", projPts(a), projPts(b), "high")}
        ${ga.state !== "pre" || gb.state !== "pre" ? row(ga.state === "post" && gb.state === "post" ? "Final" : "Live", live(a), live(b), "high") : ""}
        ${row("Season average", avg(pa), avg(pb), "high")}
        ${row("Rest-of-season schedule", scheduleFor(a)?.avg ?? null, scheduleFor(b)?.avg ?? null, "high", (v) => `${fmt(v)} ${v >= 20 ? "(easy)" : v <= 13 ? "(hard)" : ""}`, "Average defensive rank of remaining opponents against the position (higher = easier)")}
        ${row("Last 3 games", last3(pa), last3(pb), "high")}
        ${row("Floor (worst game)", lo(pa), lo(pb), "high")}
        ${row("Ceiling (best game)", hi(pa), hi(pb), "high")}
        ${row("Snap share", a.snap_share, b.snap_share, "high", pctF)}
        <tr class="sec"><td colspan="3">Matchup</td></tr>
        ${row("Opponent", a.opp ? `${a.home ? "vs" : "@"} ${a.opp}` : "Not playing", b.opp ? `${b.home ? "vs" : "@"} ${b.opp}` : "Not playing", null, txt)}
        ${row(`Opponent's defense rank`, mrank(a), mrank(b), "high", rankF, "The opponent's rank against the position this season: #1 allows the fewest fantasy points (toughest), #32 the most (easiest)")}
        ${row("Team implied points", impliedFor(a), impliedFor(b), "high", (v) => fmt(v), "From the DraftKings spread and total")}
        ${row("Status", status(a), status(b), null, txt)}
        ${keys.length ? `<tr class="sec"><td colspan="3">Props (line · our pregame projection)</td></tr>${keys.map(propRow).join("")}` : ""}
        ${weeks.length ? `<tr class="sec"><td colspan="3">Game log (${esc(scoringName())})</td></tr>${weeks.map((w) => {
          const x = wk(pa, w), y = wk(pb, w);
          return row(`Week ${w}`, x ? x.v : null, y ? y.v : null, "high", (v) => fmtPts(v)).replace("<th>", `<th title="${x ? `${a.name}: vs ${x.opp}` : ""} ${y ? `${b.name}: vs ${y.opp}` : ""}">`);
        }).join("")}` : ""}
      </tbody>
    </table></div>
    <p class="note">Green marks the better number in each row. A provider fallback is used when matchup-adjusted fantasy points are unavailable. It is not an independent estimate.</p>`;
}

function setCompare(slot, id) {
  S.cmp = [...(S.cmp || [null, null])];
  S.cmp[slot] = id;
  store("cmp", S.cmp);
}

// ---------------------------------------------------------------- my picks

function persistMine() {
  // Explicit user edits preserve every unchanged record's original JSON bytes.
  // Reads/renders never invoke this writer and never migrate old identities.
  try {
    const raw = localStorage.getItem("nflprops.mine");
    if (raw == null) { localStorage.setItem("nflprops.mine", JSON.stringify(S.mine)); return; }
    const old = JSON.parse(raw);
    if (!Array.isArray(old)) return;
    const start = raw.indexOf("["), end = raw.lastIndexOf("]"), pieces = [];
    let from = start + 1, depth = 0, quoted = false, escaped = false;
    for (let n = from; n < end; n++) {
      const ch = raw[n];
      if (quoted) { if (escaped) escaped = false; else if (ch === "\\") escaped = true; else if (ch === '"') quoted = false; continue; }
      if (ch === '"') quoted = true;
      else if (ch === "[" || ch === "{") depth++;
      else if (ch === "]" || ch === "}") depth--;
      else if (ch === "," && depth === 0) { pieces.push(raw.slice(from, n)); from = n + 1; }
    }
    if (old.length) pieces.push(raw.slice(from, end));
    if (pieces.length !== old.length) return;
    const used = new Set(), forms = old.map(x => JSON.stringify(x));
    const next = S.mine.map(m => {
      const form = JSON.stringify(m), n = forms.findIndex((x, i) => !used.has(i) && x === form);
      if (n < 0) return form;
      used.add(n); return pieces[n];
    });
    localStorage.setItem("nflprops.mine", raw.slice(0, start + 1) + next.join(",") + raw.slice(end));
  } catch { /* A storage error must never replace an unreadable old collection. */ }
}

// Additive migration. Keep original v1 rows intact. Without an offer binding
// they remain visible in My Picks, never checked on a newly observed line.
function minePick(pid, key, dir, line, operator = "custom") {
  const p = S.byId[pid], g = p && S.games[p.game_id];
  const prop = p?.props?.find(x => x.key === key);
  const mult = operator === "sleeper" && prop?.sleeper?.line === Number(line) ? prop.sleeper[dir] : null;
  const product = operator === "sleeper" ? "sleeper_picks" : operator === "dk" ? "dk_player_prop" : "reference";
  return S.mine.find(m => m.pid === pid && m.key === key && m.dir === dir && propPickBound(m, p, g)
    && m.product === product && m.price === (Number.isFinite(mult) ? mult : null)
    && m.price_unit === (Number.isFinite(mult) ? "sleeper_multiplier" : null)
    && m.offer_version === 2 && m.line === Number(line) && m.venue === operator
    && m.board_at === (S.data.generated_at ?? null));
}

function toggleMine(pid, key, dir, line, displayPoint = null, operator = "custom") {
  const have = minePick(pid, key, dir, line, operator);
  if (have) S.mine = S.mine.filter((m) => m !== have);
  else {
    const p = S.byId[pid], g = p && S.games[p.game_id];
    if (!p || !g || !["string", "number"].includes(typeof line) || typeof line === "string" && !line.trim() || !Number.isFinite(+line) || !["over", "under"].includes(dir)) return;
    const prop = p.props?.find(x => x.key === key);
    if (operator !== "custom" && (prop?.line !== +line || (prop.line_from || "ours") !== operator)) return;
    const mult = operator === "sleeper" && prop?.sleeper?.line === +line ? prop.sleeper[dir] : null;
    S.mine.push({ pid, key, dir, line: +line, season: S.data.season, week: S.data.week, at: Date.now(),
      offer_version: 2, revision: 1, board_at: S.data.generated_at ?? null, venue: operator,
      product: operator === "sleeper" ? "sleeper_picks" : operator === "dk" ? "dk_player_prop" : "reference",
      price: Number.isFinite(mult) ? mult : null, price_unit: Number.isFinite(mult) ? "sleeper_multiplier" : null,
      quote_at: null, quote_id: null,
      schema_version: "mypicks-player-game-v1", gid: String(p.game_id), team: p.team, espn_id: p.espn_id ?? null,
      kickoff: g.kickoff, period: "full_game_including_overtime", stat_source: "ESPN_EVENT_BOXSCORE",
      ...(() => {
        // Revalidate the live point at the save instant, rather than attach a
        // stale object from a card rendered before its producer expiry.
        const fresh = displayPoint && maeDisplayForecast(p, key);
        const point = fresh && fresh.row === displayPoint.row && fresh.value === displayPoint.value ? fresh : null;
        return point ? { display_forecast_snapshot: { schema_version: "stat-point-mae-display-snapshot-v2", public_feed_sha256: S.maeBodyHash, row: JSON.parse(JSON.stringify(point.row)), meaning: "DISPLAY_ONLY_NOT_SELECTION_OR_PROBABILITY_POLICY" } } : {};
      })() });
  }
  persistMine();
  updateMineBadge();
}

// Game bets: {kind: "game", gid, market: "spread" | "total" | "ml", side: team code or "over"/"under", line, odds}
function mineGame(gid, market, side) {
  return S.mine.find((m) => m.kind === "game" && m.gid === gid && m.market === market && m.side === side && m.season === S.data.season && m.week === S.data.week);
}

function toggleGame(gid, market, side, line, odds) {
  const have = mineGame(gid, market, side);
  if (have) S.mine = S.mine.filter((m) => m !== have);
  else {
    // one side per market: taking one team's spread replaces the other's
    S.mine = S.mine.filter((m) => !(m.kind === "game" && m.gid === gid && m.market === market && m.season === S.data.season && m.week === S.data.week));
    S.mine.push({ kind: "game", gid, market, side, line: line === "" ? null : +line, odds: odds === "" ? null : +odds, season: S.data.season, week: S.data.week, at: Date.now() });
  }
  persistMine();
  updateMineBadge();
}

function gameBetLabel(m, g) {
  const sign = (x) => (x > 0 ? `+${x}` : `${x}`);
  if (m.market === "total") return `${m.side === "over" ? "Over" : "Under"} ${m.line} total points`;
  if (m.market === "spread") return `${m.side} ${m.line === 0 ? "pick'em" : sign(m.line)}`;
  return `${m.side} to win${m.odds != null ? ` (${ml(m.odds)})` : ""}`;
}

// Where a game bet stands: live margins and totals, then hit, miss or push at the final
function gameBetStatus(m) {
  if (!m || typeof m !== "object" || Array.isArray(m)) return { res: "unresolved", final: false, note: "Saved game selection unavailable" };
  const validId = value => typeof value === "string" ? Boolean(value.trim()) : Number.isSafeInteger(value) && value >= 0;
  if (!validId(m.gid)) return { res: "unresolved", final: false, note: "Saved game identity unavailable" };
  const g = S.games[m.gid];
  if (!g) return null;
  if (!validId(g.id) || String(g.id) !== String(m.gid)) return { res: "unresolved", final: false, note: "Saved game does not match this game" };
  if (g.state === "pre") return null;
  if (!["in", "post"].includes(g.state)) return { res: "unresolved", final: false, note: "Game status unavailable" };
  if (!["spread", "total", "ml"].includes(m.market) || (m.market !== "ml" && !Number.isFinite(m.line)))
    return { res: "unresolved", final: false, note: "Saved market or line missing/invalid" };
  if (typeof m.side !== "string" || (m.market === "total" ? !["over", "under"].includes(m.side) : ![g.home, g.away].includes(m.side)))
    return { res: "unresolved", final: false, note: "Saved side does not match this game/market" };
  if (![g.home_score, g.away_score].every(score => Number.isSafeInteger(score) && score >= 0))
    return { res: "unresolved", final: false, note: "Missing or invalid recorded game score" };
  if (g.state === "post" && (typeof g.detail !== "string" || !/^Final(?:\/\d*OT)?$/i.test(g.detail.trim()))) return { res: "unresolved", final: false, note: "Final status unconfirmed; cancellation/void settlement unavailable" };
  const final = g.state === "post";
  const hs = g.home_score, as = g.away_score;
  if (m.market === "total") {
    const t = hs + as;
    const over = t > m.line;
    const res = final ? (t === m.line ? "push" : over === (m.side === "over") ? "hit" : "miss") : t === m.line ? "equal" : over ? "above" : "below";
    return { res, final, v: t, note: `${t} points${final ? "" : " so far"}${!final && t === m.line ? ", equal to the line" : !final && !over ? `, ${fmt(m.line - t, 1)} under the line` : ""}`, pct: Math.min(100, (100 * t) / Math.max(m.line, 1)) };
  }
  const mine = m.side === g.home ? hs - as : as - hs;
  if (m.market === "spread") {
    const margin = mine + m.line;
    const res = final ? (margin === 0 ? "push" : margin > 0 ? "hit" : "miss") : "live";
    return { res, final, v: mine, note: margin > 0 ? `covering by ${fmt(margin, margin % 1 ? 1 : 0)}` : margin < 0 ? `short by ${fmt(-margin, margin % 1 ? 1 : 0)}` : "right on the number" };
  }
  const res = final ? (mine === 0 ? "push" : mine > 0 ? "hit" : "miss") : "live";
  const ahead = final ? ["won by", "lost by", "tied"] : ["leads by", "trails by", "tied"];
  return { res, final, v: mine, note: mine > 0 ? `${m.side} ${ahead[0]} ${mine}` : mine < 0 ? `${m.side} ${ahead[1]} ${-mine}` : ahead[2] };
}

function updateMineBadge() {
  const n = S.data ? S.mine.filter((m) => m.season === S.data.season && m.week === S.data.week).length : 0;
  const el = $("#mine-n");
  if (el) { el.textContent = n || ""; el.hidden = !n; }
}

function renderMine() {
  if (!Array.isArray(S.mine) || S.mine.some(m => !m || typeof m !== "object" || Array.isArray(m))) {
    $("#main").innerHTML = `<h2>My Picks</h2><div class="card note" role="status">Stored selections contain an unsupported record. They have not been changed, and no totals were calculated.</div>`;
    return;
  }
  const validGameId = value => typeof value === "string" ? Boolean(value.trim()) : Number.isSafeInteger(value) && value >= 0;
  const thisWeek = (m) => m.season === S.data.season && m.week === S.data.week;
  const now = S.mine.filter((m) => thisWeek(m) && (m.kind === "game" ? validGameId(m.gid) && S.games[m.gid] : true));
  const old = S.mine.length - now.length;
  const nonCurrent = S.mine.filter(m => !thisWeek(m)).length;
  if (!now.length) {
    $("#main").innerHTML = `<h2>My Picks</h2><div class="card empty-card">
      <p><b>Track any prop or game bet live.</b> Open a player on the Props tab and tap <span class="add over on demo">+ Over</span> or <span class="add under on demo">+ Under</span> on any line, tap <b>+</b> on a top pick, or open a game and tap <b>+</b> on its spread, total or moneyline. Your picks are saved on this device and follow the games live.</p>
      ${old ? `<p class="note">${old} saved selection${old === 1 ? " is" : "s are"} outside the current board and remain stored.${nonCurrent ? ` <button class="tbtn" data-mine-clear="old">Clear non-current periods</button>` : ""}</p>` : ""}
    </div>`;
    return;
  }
  const rows = now.map((m) => {
    if (m.kind === "game") {
      const g = S.games[m.gid];
      return { m, g, st: gameBetStatus(m) };
    }
    const p = validGameId(m.pid) ? S.byId[m.pid] : null;
    const g = p && S.games[p.game_id] || { state: "unknown" };
    return { m, p, g, st: m.schema_version === "mypicks-player-game-v1" ? propStatus(p, m.key, m.line, m.dir, m) : { v: null, res: "unresolved", final: false }, prop: p?.props?.find((x) => x.key === m.key) };
  });
  const rank = (r) => (r.g.state === "in" ? 0 : r.g.state === "pre" ? 1 : 2);
  rows.sort((a, b) => rank(a) - rank(b) || String(a.g.kickoff || "").localeCompare(String(b.g.kickoff || "")) || a.m.at - b.m.at);
  const hit = rows.filter((r) => r.st?.final && r.st.res === "hit").length;
  const miss = rows.filter((r) => r.st?.final && r.st.res === "miss").length;
  const push = rows.filter((r) => r.st?.final && r.st.res === "push").length;
  const dnp = rows.filter((r) => r.st?.final && r.st.res === "dnp").length;
  const unresolved = rows.filter((r) => r.st?.res === "unresolved").length;
  const final = rows.filter((r) => r.st?.final).length;
  const live = rows.filter((r) => r.g.state === "in").length;
  const gameRow = ({ m, g, st }) => {
    const identityKnown = validGameId(g.id) && validGameId(m.gid) && String(g.id) === String(m.gid);
    const phaseKnown = ["pre", "in", "post"].includes(g.state);
    const marketKnown = ["spread", "total", "ml"].includes(m.market);
    const sideKnown = typeof m.side === "string" && (m.market === "total" ? ["over", "under"].includes(m.side) : [g.home, g.away].includes(m.side));
    const actionable = identityKnown && marketKnown && sideKnown && [g.id, m.market, m.side].every(value => ["string", "number"].includes(typeof value) && String(value) && !String(value).includes("|"));
    const lineKnown = m.market === "ml" || Number.isFinite(m.line);
    const displayPick = { ...m, odds: Number.isFinite(m.odds) ? m.odds : null };
    const title = identityKnown && marketKnown && sideKnown && lineKnown ? gameBetLabel(displayPick, g) : "Saved game selection unavailable";
    const team = marketKnown && sideKnown && m.market !== "total" ? m.side : g.home;
    const icon = identityKnown && typeof team === "string" && team ? `<img src="${esc(logo(team))}" alt="">` : "";
    const scoresKnown = [g.home_score, g.away_score].every(score => Number.isSafeInteger(score) && score >= 0);
    const action = actionable ? esc([g.id, m.market, m.side].join("|")) : "";
    return `<div class="pick mine ${st?.res || ""}" ${identityKnown ? `data-game="${esc(g.id)}"` : ""}>
      <div class="av def">${icon}</div>
      <div>
        <div><b>${esc(title)}</b> <span class="ptag big">${marketKnown ? m.market === "ml" ? "MONEYLINE" : m.market.toUpperCase() : "UNAVAILABLE"}</span>
          ${m.market !== "ml" ? `<label class="mline">line <input type="number" step="0.5" inputmode="decimal" value="${Number.isFinite(m.line) ? m.line : ""}" ${actionable ? `data-mline="g|${action}"` : "disabled"} aria-label="Your line"></label>` : ""}</div>
        <div class="what">${identityKnown ? `${esc(g.away)} @ ${esc(g.home)}${g.state !== "pre" ? scoresKnown ? ` · <b class="num">${esc(g.away)} ${g.away_score} - ${esc(g.home)} ${g.home_score}</b>` : " · Score unavailable" : ""}` : "Saved game identity unavailable"}</div>
        <div class="small">${identityKnown ? phaseKnown ? esc(gameStatus(g)) : "Game status unavailable" : "Game unavailable"}${st?.note ? ` · ${esc(st.note)}` : ""}</div>
        ${st?.pct != null ? `<div class="prog ${st.res === "hit" ? "hit" : st.res === "miss" ? "miss" : ""}"><i style="width:${st.pct}%"></i></div>` : ""}
      </div>
      <div class="side">
        ${st ? resBadge(st) : ""}
        ${actionable ? `<button class="rm" data-rm-game="${action}" title="Remove" aria-label="Remove">×</button>` : `<span class="small">Stored record retained</span>`}
      </div>
    </div>`;
  };
  const propRow = ({ m, p, g, st, prop }) => {
    const label = typeof m.key === "string" ? S.data.categories?.[m.key]?.label || m.key : "Prop";
    const index = S.mine.indexOf(m);
    if (m.schema_version !== "mypicks-player-game-v1" || !propPickBound(m, p, g)) return `<div class="pick mine unresolved"><div class="av" aria-hidden="true"></div><div>
      <b>${esc(p?.name || "Saved player selection unavailable")}</b>
      <div class="what">${esc(m.dir === "over" ? "Over" : m.dir === "under" ? "Under" : "Saved direction unavailable")}
      <label class="mline">line <input type="number" step="0.5" value="${Number.isFinite(m.line) ? m.line : ""}" disabled aria-label="Original line"></label> ${esc(label)}</div>
      <div class="small">Saved player/game/period binding unavailable; stored record retained</div></div>
      <div class="side">${resBadge(st)}<button class="rm" data-rm="p" data-mine-index="${index}" aria-label="Remove">×</button></div></div>`;
    const lineNow = prop?.line;
    return `<div class="pick mine ${st?.res || ""}" data-open="${p.id}">
        ${avatar(p)}
        <div>
          <div><b>${esc(p.name)}</b> <span class="pos ${p.pos}">${p.pos}</span>${injBadge(p)} <span class="muted">${oppText(p)}</span></div>
          <div class="what">${m.dir === "over" ? "Over" : "Under"} <label class="mline"><input type="number" step="0.5" inputmode="decimal" value="${m.line}" data-mline="p" data-mine-index="${index}" aria-label="Your line"></label> ${label}${lineNow != null && lineNow !== m.line ? ` <span class="muted">(board line ${lineNow})</span>` : ""}</div>
          <div class="small">${esc(m.venue || "Source unknown")} · ${m.price_unit === "sleeper_multiplier" ? esc(m.price) + "× Sleeper multiplier" : "price unknown"} · edit to replace line${m.replacements?.length ? " · previous lines " + esc(m.replacements.map(x => x.line).join(", ")) : ""}</div>
          <div class="small">${esc(gameStatus(g))}${liveLineText(p, m.key, m.line)}</div>
          ${m.key === "fpts" && st?.reason ? `<div class="small">${esc(st.reason)}</div>` : ""}
          ${progress(st, m.line, m.dir, m.key)}
        </div>
        <div class="side">
          ${st ? `<div class="big">${st.v == null ? "-" : fmtStat(m.key, st.v)}</div>${resBadge(st)}` : `<div class="small">${esc(kickoffText(g.kickoff))}</div>`}
          <button class="rm" data-rm="p" data-mine-index="${index}" title="Remove" aria-label="Remove">×</button>
        </div>
      </div>`;
  };
  $("#main").innerHTML = `
    <h2>My Picks <small>${S.data.season} week ${S.data.week}</small></h2>
    <div class="mine-sum card">
      <div><div class="k">Final wins</div><div class="v num" style="color:var(--green)">${hit}</div></div>
      <div><div class="k">Final losses</div><div class="v num" style="color:var(--red)">${miss}</div></div>
      <div><div class="k">Push / DNP</div><div class="v num">${push} / ${dnp}</div></div>
      <div><div class="k">Unresolved</div><div class="v num">${unresolved}</div></div>
      <div><div class="k">Live</div><div class="v num" style="color:var(--cyan)">${live}</div></div>
      <div><div class="k">Not started</div><div class="v num">${rows.filter((r) => r.g.state === "pre").length}</div></div>
    </div>
    <div class="plist">${rows.map((r) => (r.m.kind === "game" ? gameRow(r) : propRow(r))).join("")}</div>
    <div class="gtool" style="margin-top:12px">
      ${final ? `<button class="tbtn" data-mine-clear="final">Clear finished</button>` : ""}
      <button class="tbtn" data-mine-clear="all">Clear all</button>
      ${nonCurrent ? `<button class="tbtn" data-mine-clear="old">Clear ${nonCurrent} non-current period selections</button>` : ""}
    </div>
    <p class="note">Counts describe individual selections, not a combined ticket. Game bets use your saved line and require a recorded Final status with valid whole-number scores. Live prop values remain provisional, including overs already above the line: signed yardage and corrections can move down. Final equality with an integer line is a push. Player-prop results still use the current statistics feed: confirmed final results require exact event/athlete evidence and the requested statistic. Missing participation or fields stay unresolved; legacy picks without saved game bindings are retained unresolved. Venue settlement and combined-ticket results are unavailable.</p>`;
}

// ---------------------------------------------------------------- render and events

function render() {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", !S.gameView && b.dataset.tab === S.tab));
  if (S.gameView) { renderGame(); renderScores(); return; }
  ({ props: renderProps, fantasy: renderFantasy, compare: renderCompare, league: renderLeagueTab, trade: renderTrade, mine: renderMine, news: renderNews, teams: renderTeams, record: renderRecord, research: renderResearch, about: renderAbout })[S.tab]();
  updateSyncBtn();
  updateMineBadge();
  renderScores();
}

// Live ticks update numbers in place, so open cards, focus and scroll position survive
document.addEventListener("toggle", ev => {
  if (ev.target.isConnected && ev.target.matches?.("details.rs1")) S.rs1Open = ev.target.open;
}, true);

function renderLiveParts() {
  if (!S.gameView && (S.tab === "research" || S.tab === "props")) {
    const screen = document.querySelector(".rs1");
    if (screen) {
      const expanded = screen.open;
      const rows = side => visibleTopPicks(side).filter(p => S.tab === "research" ||
        ((!S.f.game || p.game_id === S.f.game) && (!S.f.cat || p.key === S.f.cat)));
      screen.outerHTML = candidateScreen(rows("over"), rows("under"));
      document.querySelector(".rs1").open = expanded;
    }
  }
  if (!S.gameView && S.tab === "research") return $("#research-builder")?.refreshSavedLines?.();
  if (!S.gameView && S.tab === "mine") { if (!document.activeElement?.matches("input")) { const y = window.scrollY; renderMine(); window.scrollTo(0, y); } return; }
  if (!S.gameView && S.tab === "league") { if ((S.leagueView || "team") === "matchups" && !document.activeElement?.matches("input")) { const y = window.scrollY; renderLeagueTab(); window.scrollTo(0, y); } return; }
  if (!S.gameView && S.tab === "compare") { if (!document.activeElement?.matches("input")) { const y = window.scrollY; renderCompare(); window.scrollTo(0, y); } return; }
  if (!S.gameView && S.tab === "news") {
    if (!S.newsLoading && !(Date.now() < S.newsRetryAt) && Date.now() - S.newsAt > 300000) loadNews().then(() => { if (S.tab === "news" && !S.gameView && (S.newsView || "headlines") === "headlines") { const y = window.scrollY; renderNews(); window.scrollTo(0, y); } });
    return;
  }
  if (S.gameView) {
    if (document.activeElement?.matches("input,select")) return;
    const y = window.scrollY;
    renderGame();
    window.scrollTo(0, y);
    return;
  }
  if (S.tab === "fantasy") return renderFantasy();
  if (S.tab !== "props") return;
  const active = document.activeElement;
  if (active && active.matches("input,select")) {
    // Don't redraw while someone is typing; just refresh the numbers that don't hold focus
    document.querySelectorAll("[data-chips]").forEach((el) => {
      const p = S.byId[el.dataset.chips];
      el.innerHTML = displayedProps(p).map((x) => propChip(p, x)).join("");
    });
    return;
  }
  const y = window.scrollY;
  renderProps();
  window.scrollTo(0, y);
}

document.addEventListener("click", (e) => {
  const t = e.target;
  const tab = t.closest(".tabs button");
  if (tab) { if (tab.dataset.tab === "teams") S.teamView = null; S.tab = tab.dataset.tab; S.gameView = null; store("tab", S.tab); render(); syncHash(true); window.scrollTo(0, 0); return; }
  if (t.closest("[data-back]")) { S.gameView = null; render(); syncHash(true); window.scrollTo(0, 0); return; }
  const gsub = t.closest("[data-gsub]");
  if (gsub) { setGameTab(gsub.dataset.gsub); return; }
  // game page toolbars
  for (const [attr, field] of [["data-pbp", "pbp"], ["data-gteam", "team"], ["data-gq", "q"], ["data-order", "order"], ["data-box", "box"], ["data-bteam", "bteam"], ["data-gpos", "pos"], ["data-gsort", "sort"]]) {
    const el = t.closest(`[${attr}]`);
    if (el && S.gameView) { gs()[field] = el.getAttribute(attr); renderGame(); return; }
  }
  if (t.closest("[data-gleans]") && S.gameView) { gs().leans = !gs().leans; renderGame(); return; }
  const drivesAll = t.closest("[data-drives]");
  if (drivesAll && S.gameView) { gs().drives = drivesAll.dataset.drives; S.openDrives.clear(); renderGame(); return; }
  const drive = t.closest("[data-drive]");
  if (drive) {
    const id = drive.dataset.drive;
    S.openDrives.has(id) ? S.openDrives.delete(id) : S.openDrives.add(id);
    renderGame();
    return;
  }
  if (t.closest("[data-view-rankings]")) {
    S.showSavedRanks = true;
    S.gameView = null;
    S.tab = "props";
    render();
    syncHash(true);
    $("#saved-ranks > summary")?.focus();
    $("#saved-ranks")?.scrollIntoView({block:"start"});
    return;
  }
  const jump=t.closest("[data-astra]");
  if(jump){
    const target=jump.dataset.astra;
    S.tab=target==="saved-ranks"?"props":target==="players"?"compare":"research";
    S.gameView=null; store("tab",S.tab); render(); syncHash(true);
    const el=document.getElementById(target);
    if(el){if(el.tagName==="DETAILS") el.open=true;el.scrollIntoView({block:"start"});}
    else window.scrollTo(0,0);
    return;
  }
  const go = t.closest("[data-goto]");
  if (go) { e.preventDefault(); S.tab = go.dataset.goto; S.gameView = null; render(); syncHash(true); window.scrollTo(0, 0); return; }
  const nv = t.closest("[data-newsview]");
  if (nv) { S.newsView = nv.dataset.newsview; renderNews(); return; }
  if (t.closest("[data-newsmine]")) { S.newsMine = !S.newsMine; renderNews(); return; }
  const nw = t.closest("[data-newswithin]");
  if (nw) { S.newsWithin = nw.dataset.newswithin; renderNews(); return; }
  const injf = t.closest("[data-injf]");
  if (injf) { S.injFilter = injf.dataset.injf; renderNews(); return; }
  const injpos = t.closest("[data-injpos]");
  if (injpos) { S.injPos = injpos.dataset.injpos; renderNews(); return; }
  const pn = t.closest("[data-pnews]");
  if (pn) {
    const id = pn.dataset.pnews;
    const redraw = () => { const c = $(`[data-player="${id}"]`); if (c) c.outerHTML = playerCard(S.byId[id]); };
    loadPlayerNews(id).then(redraw);
    redraw();
    return;
  }
  if (t.closest("#sc-btn")) { const panel = $("#sc-panel"); panel.hidden = !panel.hidden; if (!panel.hidden) renderScoringPanel(); return; }
  const pick = t.closest("[data-sc]");
  if (pick) {
    const [mode, x] = pick.dataset.sc.split("|");
    S.sc = mode === "league" ? { mode, league: x, half: false } : { mode, half: x === "half" };
    store("scoring", S.sc);
    $("#sc-panel").hidden = true;
    applyScoring();
    return;
  }
  const addLg = t.closest("[data-sc-add]");
  if (addLg) {
    const l = S.scFound.find((x) => x.league_id === addLg.dataset.scAdd);
    if (l && !S.leagues.some((x) => x.id === l.league_id)) {
      S.leagues.push({ id: l.league_id, name: l.name, season: l.season, settings: l.scoring_settings, teams: l.total_rosters, roster_positions: l.roster_positions });
      store("leagues", S.leagues);
    }
    S.sc = { mode: "league", league: l.league_id, half: false };
    store("scoring", S.sc);
    S.scFound = null;
    $("#sc-panel").hidden = true;
    applyScoring();
    return;
  }
  const rmLg = t.closest("[data-sc-rm]");
  if (rmLg) {
    S.leagues = S.leagues.filter((l) => l.id !== rmLg.dataset.scRm);
    store("leagues", S.leagues);
    if (S.sc.mode === "league" && S.sc.league === rmLg.dataset.scRm) { S.sc = { mode: "sleeper", half: false }; store("scoring", S.sc); applyScoring(); }
    renderScoringPanel();
    return;
  }
  if (t.closest("[data-sc-find]")) { findLeagues($("#sc-q").value.trim()); return; }
  if (!t.closest("#sc-panel") && $("#sc-panel") && !$("#sc-panel").hidden) $("#sc-panel").hidden = true;
  const ca = t.closest("[data-cmp-add]");
  if (ca) {
    const id = ca.dataset.cmpAdd;
    const cur = S.cmp || [null, null];
    // first empty slot; with both filled, he replaces the second player
    if (!cur.includes(id)) setCompare(cur[0] ? 1 : 0, id);
    S.tab = "compare"; S.gameView = null;
    render(); syncHash(true); window.scrollTo(0, 0);
    return;
  }
  if (t.closest("[data-sync-find]")) { syncFindUser($("#sync-q").value); return; }
  if (t.closest("[data-yahoo-find]")) { yahooFind(); return; }
  if (t.closest("[data-yahoo-out]")) { S.yahoo = null; S.yahooLeagues = null; store("yahoo", null); rerenderLeagueViews(); return; }
  const yp = t.closest("[data-yahoo-pick]");
  if (yp) { syncLeague(yp.dataset.yahooPick, null, "yahoo"); return; }
  if (t.closest("[data-go-sync]")) { goToSync(); return; }
  if (t.closest("[data-hide-promo]")) { store("syncPromoHidden", true); renderProps(); return; }
  const sa = t.closest("[data-sync-app]");
  if (sa) { S.syncApp = sa.dataset.syncApp; S.syncMsg = ""; rerenderLeagueViews(); return; }
  if (t.closest("[data-espn-find]")) {
    const id = $("#espn-q").value.trim();
    if (/^\d+$/.test(id)) syncLeague(id, null, "espn");
    else { S.syncMsg = "That doesn't look like an ESPN league ID (it's a number)."; rerenderLeagueViews(); }
    return;
  }
  const sp = t.closest("[data-sync-pick]");
  if (sp) { syncLeague(sp.dataset.syncPick, S.syncUser?.id); return; }
  const st2 = t.closest("[data-sync-team]");
  if (st2) { S.sync.roster_id = +st2.dataset.syncTeam; store("sync", S.sync); S.ideas = null; rerenderLeagueViews(); return; }
  if (t.closest("[data-sync-refresh]")) { S.leagueData = null; S.syncMsg = ""; rerenderLeagueViews(); return; }
  if (t.closest("[data-sync-clear]")) { S.sync = null; S.leagueData = null; S.ideas = null; store("sync", null); rerenderLeagueViews(); updateSyncBtn(); return; }
  const idea = t.closest("[data-idea]");
  if (idea) {
    const x = S.ideas[+idea.dataset.idea];
    S.trade = { give: [...x.give], get: [...x.get] };
    store("trade", S.trade);
    renderTrade();
    $("#calc")?.scrollIntoView({ block: "start" });
    return;
  }
  if (t.closest("[data-ai-build]")) { buildAiTrades(); return; }
  const aid = t.closest("[data-ai-idea]");
  if (aid) {
    const x = S.aiTrades[+aid.dataset.aiIdea];
    S.trade = { give: [...x.give], get: [...x.get] };
    store("trade", S.trade);
    renderTrade();
    $("#calc")?.scrollIntoView({ block: "start" });
    return;
  }
  const tg = t.closest("[data-target]");
  if (tg) {
    // put him on the "get" side and show the deals that bring him back (or let the calculator take it from there)
    S.trade = { give: [], get: [tg.dataset.target] };
    store("trade", S.trade);
    renderTrade();
    $("#calc")?.scrollIntoView({ block: "start" });
    return;
  }
  const tmb = t.closest("[data-team]");
  if (tmb) { S.tab = "teams"; S.teamView = tmb.dataset.team || null; S.teamTab = S.teamTab || "schedule"; S.gameView = null; render(); syncHash(true); window.scrollTo(0, 0); return; }
  const ttab = t.closest("[data-team-tab]");
  if (ttab) { S.teamTab = ttab.dataset.teamTab; renderTeams(); return; }
  const dk = t.closest("[data-depth-kind]");
  if (dk) { (S.gameView ? gs() : (S.teamPageSt ??= {})).depthKind = dk.dataset.depthKind; S.gameView ? renderGame() : renderTeams(); return; }
  const mg = t.closest("[data-mu-go]");
  if (mg) { S.leagueView = "matchups"; S.muWeek = +mg.dataset.muGo; renderLeagueTab(); window.scrollTo(0, 0); return; }
  const fs = t.closest("[data-fa-sort]");
  if (fs) { S.faSort = fs.dataset.faSort; renderLeagueTab(); return; }
  const tk = t.closest("[data-tx-kind]");
  if (tk) { S.txKind = tk.dataset.txKind; renderLeagueTab(); return; }
  if (t.closest("[data-draft-mine]")) { S.draftMine = !S.draftMine; renderLeagueTab(); return; }
  const lv = t.closest("[data-league-view]");
  if (lv) { e.preventDefault(); S.leagueView = lv.dataset.leagueView; renderLeagueTab(); return; }
  if (t.closest("[data-go-trade]")) { e.preventDefault(); S.tab = "trade"; render(); syncHash(true); window.scrollTo(0, 0); return; }
  const fp = t.closest("[data-fa-pos]");
  if (fp) { S.faPos = fp.dataset.faPos; renderLeagueTab(); return; }
  const ai = t.closest("[data-ask-idea]");
  if (ai) { const x = S.ideas[+ai.dataset.askIdea]; askAboutTrade(x.give, x.get, x.roster); return; }
  if (t.closest("[data-ask-trade]")) {
    const owner = S.leagueData?.rosters.find((r) => S.trade.get.every((id) => (r.players || []).includes(id)));
    askAboutTrade(S.trade.give, S.trade.get, owner?.roster_id);
    return;
  }
  if (t.closest("[data-ask-close]") || t.id === "ask-box") { $("#ask-box")?.remove(); return; }
  if (t.closest("[data-chat-here]")) { const q = $("#ask-box textarea").value; $("#ask-box")?.remove(); openChat(q); return; }
  if (t.closest("#chat-btn")) { openChat(); return; }
  const cq = t.closest("[data-chat-q]");
  if (cq) { sendChat(cq.dataset.chatQ); return; }
  if (t.closest("[data-chat-close]")) { $("#chat").hidden = true; document.body.classList.remove("chat-open"); return; }
  if (t.closest("[data-chat-clear]")) { S.chat = []; S.chatExtra = null; renderChat(); return; }
  if (t.closest("[data-ask-copy]")) {
    const ta = $("#ask-box textarea");
    navigator.clipboard?.writeText(ta.value).then(() => { t.closest("[data-ask-copy]").textContent = "Copied"; }).catch(() => { ta.select(); });
    return;
  }
  const ig = t.closest("[data-idea-get]");
  if (ig) { S.ideaGet = ig.dataset.ideaGet; S.ideas = null; renderTrade(); return; }
  const iv = t.closest("[data-idea-give]");
  if (iv) { S.ideaGive = iv.dataset.ideaGive; S.ideas = null; renderTrade(); return; }
  const fv = t.closest("[data-fview]");
  if (fv) { S.ff.view = fv.dataset.fview; S.ff.shown = 60; renderFantasy(); return; }
  const trm = t.closest("[data-trade-rm]");
  if (trm) {
    const [k, id] = trm.dataset.tradeRm.split("|");
    S.trade[k] = S.trade[k].filter((x) => x !== id);
    store("trade", S.trade); renderTrade(); return;
  }
  if (t.closest("[data-trade-clear]")) { S.trade = { give: [], get: [] }; store("trade", S.trade); renderTrade(); return; }
  const cc = t.closest("[data-cmp-clear]");
  if (cc) { setCompare(+cc.dataset.cmpClear, null); renderCompare(); return; }
  const gadd = t.closest("[data-gadd]");
  if (gadd) {
    e.stopPropagation();
    const [gid, market, side, line, odds] = gadd.dataset.gadd.split("|");
    toggleGame(gid, market, side, line, odds);
    if (S.gameView) renderGame();
    return;
  }
  const rmg = t.closest("[data-rm-game]");
  if (rmg) {
    e.stopPropagation();
    const [gid, market, side] = rmg.dataset.rmGame.split("|");
    toggleGame(gid, market, side);
    renderMine();
    return;
  }
  const add = t.closest("[data-add]");
  if (add) {
    e.stopPropagation();
    const [pid, key, dir, line] = add.dataset.add.split("|");
    // A Top card saves its recorded selection; only a player detail that
    // actually showed the MAE display receives that separate display snapshot.
    const displayPoint = t.closest(".pick") ? null : maeDisplayForecast(S.byId[pid], key);
    toggleMine(pid, key, dir, line, displayPoint, add.dataset.operator);
    if (S.gameView) renderGame();
    else if (S.tab === "props") {
      const card = $(`[data-player="${pid}"]`);
      if (card) card.outerHTML = playerCard(S.byId[pid]);
      document.querySelectorAll(`.pick [data-add^="${pid}|${key}|"]`).forEach((b) => {
        const on = !!minePick(pid, key, ...b.dataset.add.split("|").slice(2), b.dataset.operator);
        b.classList.toggle("on", on);
        b.textContent = on ? "\u2713" : "+";
      });
    } else render();
    return;
  }
  const rm = t.closest("[data-rm]");
  if (rm) {
    const index = Number(rm.dataset.mineIndex);
    if (!Number.isSafeInteger(index) || !S.mine[index] || S.mine[index].kind === "game") return;
    S.mine = S.mine.filter((m, n) => n !== index);
    persistMine(); updateMineBadge();
    renderMine();
    return;
  }
  const clr = t.closest("[data-mine-clear]");
  if (clr) {
    const kind = clr.dataset.mineClear;
    const thisWeek = (m) => m.season === S.data.season && m.week === S.data.week;
    if (kind === "all" && !confirm("Remove all your picks for this week?")) return;
    S.mine = S.mine.filter((m) => kind === "old" ? thisWeek(m)
      : kind === "all" ? !thisWeek(m)
      : !(thisWeek(m) && (m.kind === "game" ? gameBetStatus(m)?.final : m.schema_version === "mypicks-player-game-v1" && ["string", "number"].includes(typeof m.pid) && S.byId[m.pid] && propStatus(S.byId[m.pid], m.key, m.line, m.dir, m)?.final)));
    persistMine();
    renderMine();
    updateMineBadge();
    return;
  }
  const fav = t.closest("[data-fav]");
  if (fav) {
    const id = fav.dataset.fav;
    S.favs.has(id) ? S.favs.delete(id) : S.favs.add(id);
    store("favs", [...S.favs]);
    render();
    return;
  }
  const wk = t.closest("[data-wk]");
  if (wk) { if (!wk.disabled) setWeek(+wk.dataset.wk); return; }
  const game = t.closest("[data-game]");
  if (game) {
    const id = game.dataset.game;
    if (!id) return;
    if (S.gameView === id && game.closest(".strip")) { S.gameView = null; render(); syncHash(true); return; }
    openGame(id);
    return;
  }
  const pos = t.closest("[data-pos]");
  if (pos) { S.f.pos = pos.dataset.pos; S.shown = 40; renderProps(); return; }
  const fpos = t.closest("[data-fpos]");
  if (fpos) { S.ff.pos = fpos.dataset.fpos; S.ff.shown = 60; renderFantasy(); return; }
  const sort = t.closest("[data-sort]");
  if (sort) {
    const k = sort.dataset.sort;
    if (S.ff.sort === k) S.ff.desc = !S.ff.desc; else { S.ff.sort = k; S.ff.desc = k !== "name"; }
    renderFantasy();
    return;
  }
  if (t.closest("[data-more]")) { S.shown += 40; renderLiveParts(); return; }
  if (t.closest("[data-fmore]")) { S.ff.shown += 60; renderFantasy(); return; }
  const openEl = t.closest("[data-open]");
  if (openEl) {
    // From a pick card or the fantasy table: show that player's full card on the Props tab
    const p = S.byId[openEl.dataset.open];
    if (S.gameView && p.game_id === S.gameView && p.props.length) {
      const st = gs();
      Object.assign(st, { tab: "props", leans: false, pos: "ALL", team: "" });
      S.open.add(p.id);
      renderGame();
      syncHash(false);
      $(`[data-player="${p.id}"]`)?.scrollIntoView({ block: "center" });
      return;
    }
    S.tab = "props";
    S.gameView = null;
    S.f = { ...S.f, pos: "ALL", game: "", cat: "", q: p.name, favs: false, hideOut: false };
    S.open.add(p.id);
    render();
    syncHash(true);
    $(`[data-player="${p.id}"]`)?.scrollIntoView({ block: "center" });
    return;
  }
  const toggle = t.closest("[data-toggle]");
  if (toggle && !t.closest("input")) {
    const id = toggle.dataset.toggle;
    S.open.has(id) ? S.open.delete(id) : S.open.add(id);
    if (!S.future) loadFuture().then(() => { const c = $(`[data-player="${id}"]`); if (c && S.open.has(id)) c.outerHTML = playerCard(S.byId[id]); });
    const card = $(`[data-player="${id}"]`);
    card.outerHTML = playerCard(S.byId[id]);
    return;
  }
  if (t.closest("[data-chips]")) {
    const id = t.closest("[data-chips]").dataset.chips;
    S.open.add(id);
    $(`[data-player="${id}"]`).outerHTML = playerCard(S.byId[id]);
  }
});

document.addEventListener("input", (e) => {
  const t = e.target;
  if (t.id === "ai-want") { S.aiWant = t.value; return; }
  if (t.id === "f-q") {
    S.f.q = t.value;
    S.shown = 40;
    const pos = t.selectionStart;
    renderProps();
    const box = $("#f-q");
    box.focus();
    box.setSelectionRange(pos, pos);
    return;
  }
  if (t.dataset.line) {
    const v = parseFloat(t.value);
    if (Number.isNaN(v)) return;
    S.lines[t.dataset.line] = v;
    const [pid, key] = t.dataset.line.split("|");
    const p = S.byId[pid];
    const pos = t.selectionStart;
    $(`[data-cat="${CSS.escape(t.dataset.line)}"]`).outerHTML = catCard(p, p.props.find((x) => x.key === key));
    $(`[data-chips="${pid}"]`).innerHTML = displayedProps(p).map((x) => propChip(p, x)).join("");
    const box = $(`[data-line="${CSS.escape(t.dataset.line)}"]`);
    box.focus();
    try { box.setSelectionRange(pos, pos); } catch { /* number inputs don't support selection */ }
  }
});

document.addEventListener("change", (e) => {
  if (e.target.matches("[data-wksel]")) { setWeek(+e.target.value); return; }
  if (e.target.matches("[data-mu-week]")) { S.muWeek = +e.target.value; renderLeagueTab(); return; }
  const t = e.target;
  if (t.dataset.mline) {
    if (!t.value.trim()) return;
    const v = Number(t.value);
    if (!Number.isFinite(v)) return;
    const [kind, a, b, c] = t.dataset.mline.split("|");
    if (kind === "p") {
      const index = Number(t.dataset.mineIndex), m = S.mine[index];
      if (!Number.isSafeInteger(index) || !m || m.kind === "game" || m.season !== S.data.season || m.week !== S.data.week) return;
      if (m.line === v || !propPickBound(m, S.byId[m.pid], S.games[m.gid])) return;
      const { replacements = [], ...previous } = m;
      S.mine[index] = { ...previous, line: v, at: Date.now(), board_at: S.data.generated_at ?? null,
        venue: "custom", product: "reference", price: null, price_unit: null, quote_at: null, quote_id: null,
        offer_version: 2, revision: (m.revision || 1) + 1, replacements: [...replacements, previous] };
      persistMine(); renderMine(); return;
    }
    const m = S.mine.find((x) => (kind === "g" ? x.kind === "game" && x.gid === a && x.market === b && x.side === c : x.kind !== "game" && x.pid === a && x.key === b && x.dir === c) && x.season === S.data.season && x.week === S.data.week);
    if (m) { m.line = v; persistMine(); renderMine(); }
    return;
  }
  if (t.dataset.tradeSide) {
    const p = rosPool().find((x) => playerLabel(x) === t.value);
    const k = t.dataset.tradeSide, other = k === "give" ? "get" : "give";
    if (p && !S.trade[k].includes(p.id)) {
      S.trade[k].push(p.id);
      S.trade[other] = S.trade[other].filter((x) => x !== p.id);
      store("trade", S.trade);
      renderTrade();
      $(`[data-trade-side="${k}"]`)?.focus();
    }
    return;
  }
  if (t.dataset.cmpSlot != null) {
    const p = S.data.players.find((x) => playerLabel(x) === t.value);
    if (p) { setCompare(+t.dataset.cmpSlot, p.id); t.blur(); renderCompare(); }
    return;
  }
  const set = { "rank-game": "game", "rank-cat": "cat", "f-game": "game", "f-cat": "cat", "f-sort": "sort" }[t.id];
  if (set) { S.f[set] = t.value; if (set === "cat" && (!t.value || t.value === "fpts") && S.f.sort === "selected_value") S.f.sort = "selected_edge"; S.shown = 40; render(); return; }
  if (t.id === "f-out") { S.f.hideOut = t.checked; renderProps(); return; }
  if (t.id === "f-favs") { S.f.favs = t.checked; renderProps(); }
});

$("#sync-btn").addEventListener("click", goToSync);

$("#all-features").addEventListener("click", (e) => {
  e.preventDefault();
  S.tab = "about";
  S.gameView = null;
  render();
  syncHash(true);
  window.scrollTo(0, 0);
});

$("#made-by").addEventListener("click", (e) => {
  e.preventDefault();
  S.tab = "about";
  S.gameView = null;
  render();
  $("#maker")?.scrollIntoView({ block: "start" });
});

$("#reload").addEventListener("click", async () => {
  $("#banner").hidden = true;
  await load();
  render();
  S.weeklyOverlayReady = true; startWeeklyOverlay(); startMaeDisplay();
  liveTick();
});

(async function start() {
  const saved = store("tab");
  if (["props", "fantasy", "compare", "league", "trade", "mine", "news", "record", "research", "about"].includes(saved)) S.tab = saved;
  try {
    await load();
  } catch (err) {
    $("#main").innerHTML = `<div class="empty">Couldn't load this week's data. Try refreshing.</div>`;
    console.error(err);
    return;
  }
  takeYahooTokens();
  const deep = location.hash.match(/^#\/game\/(\d+)/);
  if (deep && !S.games[deep[1]]) await Promise.all([loadPastWeeks(), loadTeams()]);
  if (/^#\/teams/.test(location.hash)) await loadTeams();
  applyHash();
  if (WORKER_URL) {
    document.body.insertAdjacentHTML("beforeend", `<button id="chat-btn" class="chat-btn" title="Ask AI about trades, start/sit, matchups"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H8l-4 4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>Ask AI</button>`);
  }
  if (S.sc.mode === "league" && !currentLeague()) S.sc = { mode: "sleeper", half: false };
  $("#sc-btn").textContent = `${scoringName()} \u25be`;
  setTopHeight();
  render();
  S.weeklyOverlayReady = true; startWeeklyOverlay(); startMaeDisplay();
  syncHash(false);
  liveTick();
  setInterval(() => { if (!document.hidden) checkMeta(); }, META_MS);
})();
