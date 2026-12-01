/* Exact displayed-list statistical attribution. No forecasting or selection. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.DisplayedSelectionAttributionV1 = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const VERSION = "displayed-selection-attribution-renderer-v1";
  const SCHEMA = "displayed-selection-attribution-v1";
  const POINTER = "displayed-selection-attribution-pointer-v1";
  const LIMIT = 1024 * 1024;
  const HASH = /^[a-f0-9]{64}$/;
  const SIDES = ["over", "under"];
  const RESULTS = ["hit", "miss", "push", "dnp", "unresolved"];
  const FIELDS = ["game_id", "player_id", "key", "direction", "line_from", "line"];
  const POINTER_FIELDS = ["schema_version", "path", "sha256", "bytes", "display_board_sha256", "ranking_sha256", "policy_sha256", "season", "week"].sort();
  const LABELS = {pass_yd:"passing yards", pass_td:"passing TDs", pass_cmp:"completions", pass_att:"passing attempts", pass_int:"interceptions", rush_yd:"rushing yards", rush_att:"rushing attempts", rec:"receptions", rec_yd:"receiving yards", rush_rec_yd:"rush + receiving yards"};
  function require(ok, reason) { if (!ok) throw Error("Displayed selection attribution: " + reason); }
  function object(value) { return value !== null && typeof value === "object" && !Array.isArray(value); }
  function number(value) { return typeof value === "number" && Number.isFinite(value); }
  function count(value) { return Number.isSafeInteger(value) && value >= 0; }
  function text(value, cap = 1000) { return typeof value === "string" && value.length > 0 && value.length <= cap; }
  function escape(value) { return String(value == null ? "Unknown" : value).replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c])); }
  function equalIdentity(a, b) { return FIELDS.every(key => a[key] === b[key]); }
  function rowIdentity(row) { return JSON.stringify(FIELDS.map(key => row[key])); }
  function tally(rows) {
    const out = {selected: rows.length, hit:0, miss:0, push:0, dnp:0, unresolved:0, n_decided:0, pct:null};
    for (const row of rows) out[row.result]++;
    out.n_decided = out.hit + out.miss;
    out.pct = out.n_decided ? 100 * out.hit / out.n_decided : null;
    return out;
  }
  function validateTally(value, rows) {
    require(object(value) && Array.isArray(rows), "side tally");
    const actual = tally(rows);
    for (const key of ["selected", "hit", "miss", "push", "dnp", "unresolved", "n_decided"]) {
      require(count(value[key]) && value[key] === actual[key], "side count " + key);
    }
    require(actual.pct === null ? value.pct === null : number(value.pct) && Math.abs(value.pct - actual.pct) <= 0.051, "decided rate");
    return actual;
  }
  function validateRow(row, side, ordinal, rankingHash, policyHash, grade) {
    require(object(row) && row.direction === side && row.selection_ordinal === ordinal
      && ["game_id", "player_id", "key", "name"].every(key => text(row[key], 200))
      && ["dk", "sleeper"].includes(row.line_from) && number(row.line)
      && RESULTS.includes(row.result) && text(row.grading_version, 150) && row.grading_version === grade
      && row.ranking_sha256 === rankingHash && row.selector_policy_sha256 === policyHash
      && text(row.selector_version, 150) && text(row.underlying_grader, 150)
      && text(row.forecast_source, 100) && text(row.forecast_product, 100)
      && (row.model_version === null || text(row.model_version, 200))
      && row.settlement_status === "STATISTICAL_ONLY_NOT_VENUE_VERIFIED", "row binding or product");
    require(["dnp", "unresolved"].includes(row.result) ? row.actual === null : number(row.actual), "zero/missing/DNP outcome");
    require(number(row.decision_projection), "original point");
    if (row.adjudication !== null) {
      require(object(row.adjudication) && HASH.test(row.adjudication.case_sha256)
        && HASH.test(row.adjudication.raw_source_sha256) && text(row.adjudication.fact_kind, 100)
        && text(row.adjudication.participation, 30), "source adjudication");
    }
    return row;
  }
  function validatePointer(pointer, context) {
    require(object(pointer) && JSON.stringify(Object.keys(pointer).sort()) === JSON.stringify(POINTER_FIELDS)
      && pointer.schema_version === POINTER && HASH.test(pointer.sha256)
      && pointer.path === `data/displayed-selection-attribution-v1/${pointer.sha256}.json`
      && count(pointer.bytes) && pointer.bytes > 0 && pointer.bytes <= LIMIT
      && Number.isInteger(pointer.season) && Number.isInteger(pointer.week)
      && [pointer.display_board_sha256, pointer.ranking_sha256, pointer.policy_sha256].every(x => HASH.test(x)), "closed pointer");
    if (context) {
      require(pointer.season === context.board?.season && pointer.week === context.board?.week
        && pointer.display_board_sha256 === context.boardHash && pointer.ranking_sha256 === context.rankingHash
        && pointer.policy_sha256 === context.policyHash, "pointer outside current board/ranking");
    }
    return pointer;
  }
  function nextExpiryDelay(ranking, now = Date.now()) {
    if (!ranking?.picks || !number(now)) return null;
    let next = Infinity;
    for (const side of SIDES) for (const item of ranking.picks[side] || []) {
      if (item.forecast_source !== "SELECTED") continue;
      try {
        const row = JSON.parse(item.selected_row_canonical), expiry = Date.parse(row.valid_until_utc), kickoff = Date.parse(row.kickoff_utc);
        if (number(expiry) && number(kickoff) && expiry < kickoff && expiry > now) next = Math.min(next, expiry);
      } catch (_) { /* A malformed row cannot grant displayed-list admission. */ }
    }
    return Number.isFinite(next) ? Math.min(2147483647, Math.max(1, next - now)) : null;
  }
  function validateFirstSix(value, report) {
    require(object(value) && value.procedure === "NOV25_UNDER_FIRST_SIX_SNAPSHOT_V1"
      && HASH.test(value.ranking_sha256) && HASH.test(value.receipt_sha256) && HASH.test(value.hosted_proof_sha256)
      && /^[a-f0-9]{40}$/.test(value.original_commit) && Array.isArray(value.ordered_legs) && value.ordered_legs.length === 6
      && number(Date.parse(value.frozen_at)) && number(Date.parse(value.earliest_kickoff))
      && Date.parse(value.frozen_at) < Date.parse(value.earliest_kickoff), "fixed first-six snapshot");
    const proof = value.hosted_publication_proof;
    require(object(proof) && proof.repository === "NickNicky19/nicks-expert-nfl-picks"
      && proof.published_head === value.original_commit && proof.run_conclusion === "success"
      && number(Date.parse(proof.run_completed_at)) && Date.parse(proof.run_completed_at) < Date.parse(value.earliest_kickoff)
      && proof.snapshot_at_published_commit?.sha256 === value.ranking_sha256, "first-six original publication");
    const seen = new Set();
    value.ordered_legs.forEach((row, n) => {
      validateRow(row, "under", n, value.ranking_sha256, report.policy_sha256, report.grading_version);
      require(!seen.has(rowIdentity(row)), "duplicate first-six leg"); seen.add(rowIdentity(row));
    });
    const totals = validateTally(value.tally, value.ordered_legs);
    const outcome = totals.miss ? "miss" : totals.unresolved ? "unresolved" : totals.dnp || totals.push ? "not_all_legs_decided" : totals.hit === 6 ? "hit" : "unresolved";
    require(value.ticket_result === outcome && text(value.ticket_contract, 1500), "first-six statistical ticket");
    return Object.freeze({ ...value, tally:totals, ordered_legs:value.ordered_legs.map(row => Object.freeze({...row})) });
  }
  function validate(report, pointer, context) {
    validatePointer(pointer, context);
    require(object(context) && object(context.board) && object(context.ranking)
      && context.ranking.schema_version === "weekly-selected-rankings-v1"
      && context.ranking.season === context.board.season && context.ranking.week === context.board.week
      && context.ranking.display_board_sha256 === context.boardHash && context.ranking.policy_sha256 === context.policyHash
      && object(context.visible) && number(context.now), "current typed context");
    return validateReport(report, pointer, context.ranking, context.visible);
  }
  function validateReport(report, pointer, ranking, visiblePicks) {
    require(object(report) && report.schema_version === SCHEMA && report.season === pointer.season && report.week === pointer.week
      && report.display_board_sha256 === pointer.display_board_sha256 && report.ranking_sha256 === pointer.ranking_sha256
      && report.policy_sha256 === pointer.policy_sha256 && text(report.grading_version, 150)
      && text(report.underlying_grader, 150) && text(report.source_limits, 2500)
      && object(report.displayed), "exact report period/identities");
    const displayed = {};
    for (const side of SIDES) {
      const full = ranking.picks?.[side], declared = report.displayed[side], visible = visiblePicks[side];
      require(Array.isArray(full) && full.length <= 12 && Array.isArray(visible) && visible.length <= full.length
        && object(declared) && Array.isArray(declared.picks) && declared.picks.length === full.length, "complete displayed side");
      const seen = new Set();
      declared.picks.forEach((row, n) => {
        validateRow(row, side, n, report.ranking_sha256, report.policy_sha256, report.grading_version);
        const item = full[n];
        require(equalIdentity(row, item) && row.decision_projection === item.adj
          && row.model_version === item.model_version && row.forecast_source === item.forecast_source
          && row.forecast_product === item.product && !seen.has(rowIdentity(row)), "ordered ranking membership/point/source");
        seen.add(rowIdentity(row));
      });
      validateTally(declared, declared.picks);
      const expected = full;
      require(expected.length === visible.length && expected.every((item, n) => equalIdentity(item, visible[n])
        && item.adj === visible[n].adj && item.model_version === visible[n].model_version
        && item.forecast_source === visible[n].forecast_source), "actual visible membership; expired or filtered lists require their own report");
      const rows = declared.picks.map(row => Object.freeze({...row}));
      displayed[side] = Object.freeze({...tally(rows), picks:Object.freeze(rows)});
    }
    const models = report.archive_history?.model_counts;
    require(object(models) && Object.entries(models).every(([name, n]) => text(name, 200) && count(n)), "historical provenance");
    const firstSix = validateFirstSix(report.first_six, report);
    return Object.freeze({schema_version:SCHEMA, season:report.season, week:report.week,
      ranking_sha256:report.ranking_sha256, display_board_sha256:report.display_board_sha256,
      policy_sha256:report.policy_sha256, grading_version:report.grading_version,
      underlying_grader:report.underlying_grader, source_limits:report.source_limits,
      displayed:Object.freeze(displayed), first_six:firstSix, archive_model_counts:Object.freeze({...models})});
  }
  function canonical(value) {
    if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
    if (object(value)) return "{" + Object.keys(value).sort().map(key => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
    return JSON.stringify(value);
  }
  function earlier(pointer, board) {
    return object(board) && Number.isInteger(board.season) && Number.isInteger(board.week)
      && (pointer.season < board.season || pointer.season === board.season && pointer.week < board.week);
  }
  async function validateHistorical(report, pointer, ranking, actualHash, currentBoard) {
    validatePointer(pointer);
    require(earlier(pointer, currentBoard), "historical period must precede current board");
    require(actualHash === pointer.ranking_sha256 && object(ranking)
      && ranking.schema_version === "weekly-selected-rankings-v1"
      && ranking.season === pointer.season && ranking.week === pointer.week
      && ranking.display_board_sha256 === pointer.display_board_sha256
      && ranking.policy_sha256 === pointer.policy_sha256 && object(ranking.policy), "frozen historical ranking binding");
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(canonical(ranking.policy)));
    const policyHash = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
    require(policyHash === pointer.policy_sha256, "historical canonical policy hash");
    const view = validateReport(report, pointer, ranking, ranking.picks);
    return Object.freeze({...view, mode:"HISTORICAL_SNAPSHOT", historical_board_reopened:false,
      current_season:currentBoard.season, current_week:currentBoard.week});
  }
  function resultText(row) {
    return row.result === "dnp" ? "DNP · statistical participation" : row.result === "unresolved" ? "UNKNOWN" : row.result.toUpperCase();
  }
  function rowsHtml(rows) {
    return rows.map(row => `<div><div class="g"><span>${row.selection_ordinal + 1}. ${escape(row.name)} ${row.direction === "over" ? "O" : "U"}${escape(row.line)} ${escape(LABELS[row.key] || row.key)} · ${row.line_from === "dk" ? "DK" : "Sleeper"}</span><span><span class="num">${row.actual === null ? "—" : escape(row.actual)}</span> <span class="res ${escape(row.result)}">${escape(resultText(row))}</span></span></div><div class="small">${escape(row.forecast_source)} · ${escape(row.model_version || "model unknown / not retained")}${row.adjudication ? ` · ${escape(row.adjudication.fact_kind)}` : ""}</div></div>`).join("");
  }
  function render(view) {
    require(view?.schema_version === SCHEMA && object(view.displayed), "validated view required");
    const metric = side => {
      const value = view.displayed[side];
      return `<div class="card stat"><div class="k">Displayed ${side === "over" ? "Overs" : "Unders"}</div><div class="v">${value.hit}–${value.miss}</div><div class="d">${value.n_decided} decided · ${value.selected} displayed${value.pct === null ? "" : ` · ${value.pct.toFixed(1)}%`}<br>${value.dnp} DNP · ${value.push} push · ${value.unresolved} unknown</div></div>`;
    };
    const first = view.first_six, totals = first.tally;
    const historical = view.mode === "HISTORICAL_SNAPSHOT";
    const heading = historical ? `Historical displayed Top Picks — ${escape(view.season)} Week ${escape(view.week)}` : `Displayed Top Picks · ${escape(view.season)} Week ${escape(view.week)}`;
    const scope = historical ? `This is an audit of the exact frozen ranking and versioned grading report, not the current ${escape(view.current_season)} Week ${escape(view.current_week)} list. The historical board commitment ${escape(view.display_board_sha256)} is retained in the report; that historical board was not reopened by this browser.` : "Statistical results for the exact ordered list currently displayed.";
    return `<section data-displayed-selection-attribution style="overflow-wrap:anywhere" data-attribution-mode="${historical ? "HISTORICAL_SNAPSHOT" : "CURRENT_DISPLAY"}" aria-label="Exact displayed Top Picks results"><h2>${heading}</h2><p class="note">${scope} Archived lists below can contain different selections. DNP, push and unknown outcomes are excluded from decided rates. Venue settlement and payout remain unverified.</p><div class="stats">${SIDES.map(metric).join("")}</div><details><summary>Displayed selections and source attribution</summary>${SIDES.map(side => `<h3>${side === "over" ? "Overs" : "Unders"}</h3><div class="glist">${rowsHtml(view.displayed[side].picks)}</div>`).join("")}<p class="note">Grading: ${escape(view.grading_version)} · underlying ${escape(view.underlying_grader)}.</p><p class="note">${escape(view.source_limits)}</p></details><details data-original-first-six><summary>Original November 25 first six · ${totals.hit} hits / ${totals.miss} misses</summary><p class="note">One frozen ordered six-leg snapshot, separate from later live rankings. Frozen ${escape(first.frozen_at)} before the earliest included kickoff ${escape(first.earliest_kickoff)}. Statistical ticket: ${first.ticket_result === "hit" ? "all six hit" : escape(first.ticket_result)}; venue settlement and payout are unverified. No leg was replaced.</p><div class="glist">${rowsHtml(first.ordered_legs)}</div><p class="note">${escape(first.ticket_contract)}</p></details><details><summary>Historical model attribution</summary><p class="note">The archive contains multiple model versions and unknown provenance. Its totals are not assigned to today's model or a research overlay.</p><div class="glist">${Object.entries(view.archive_model_counts).map(([name, n]) => `<div class="g"><span>${escape(name === "UNKNOWN_NOT_RETAINED" ? "Unknown / not retained" : name)}</span><span>${n}</span></div>`).join("")}</div></details></section>`;
  }
  async function loadSnapshot(context, transport, fetcher, allowHistorical) {
    try {
      require(typeof transport?.bound === "function", "bounded transport required");
      const origin = typeof location === "object" && location ? location : null;
      require(!origin || origin.protocol === "https:", "HTTPS origin required");
      const sameOrigin = (url, options) => {
        if (origin) { const target = new URL(url, origin.href); require(target.origin === origin.origin && target.protocol === "https:", "same origin required"); }
        return fetcher(url, {...options, redirect:"error", credentials:"same-origin"});
      };
      const pointer = (await transport.bound("data/displayed-selection-attribution-v1/pointer.json", 4096, sameOrigin, 2000)).value;
      validatePointer(pointer);
      const historical = earlier(pointer, context.board);
      if (!historical || !allowHistorical) validatePointer(pointer, context);
      const saved = await transport.bound(pointer.path, LIMIT, sameOrigin, 2000);
      require(saved.hash === pointer.sha256 && saved.bytes === pointer.bytes, "actual report byte binding");
      if (historical && allowHistorical) {
        const frozen = await transport.bound(`data/weekly-selected-rankings/${pointer.ranking_sha256}.json`, 262144, sameOrigin, 2000);
        require(frozen.hash === pointer.ranking_sha256 && count(frozen.bytes) && frozen.bytes > 0 && frozen.bytes <= 262144, "actual frozen ranking bytes");
        const historicalView = await validateHistorical(saved.value, pointer, frozen.value, frozen.hash, context.board);
        return Object.freeze({pointer:Object.freeze({...pointer}), report:saved.value, historicalView});
      }
      validate(saved.value, pointer, context);
      return Object.freeze({pointer:Object.freeze({...pointer}), report:saved.value});
    } catch (_) { return null; }
  }
  function load(context, transport, fetcher = fetch) { return loadSnapshot(context, transport, fetcher, false); }
  function loadRecord(context, transport, fetcher = fetch) { return loadSnapshot(context, transport, fetcher, true); }
  return Object.freeze({VERSION, SCHEMA, LIMIT, validatePointer, validate, validateHistorical, render, load, loadRecord, nextExpiryDelay});
});
