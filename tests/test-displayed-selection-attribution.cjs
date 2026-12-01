"use strict";
// Validate the bound derived ledger and actual consumer seams. These checks do
// not reproduce source outcome collection or claim new forecasting evidence.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), crypto = require("node:crypto");
const {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, ".."), api = require("../output/displayed-selection-attribution-v1.js");
const read = name => fs.readFileSync(path.join(root, name));
const clone = value => JSON.parse(JSON.stringify(value));
const pointer = JSON.parse(read("output/data/displayed-selection-attribution-v1/pointer.json"));
const raw = read("output/" + pointer.path), report = JSON.parse(raw);
const ranking = JSON.parse(read("output/data/weekly-selected-rankings/" + pointer.ranking_sha256 + ".json"));
// This report grades the pinned W12 display. A later legitimate data refresh
// must not become its fixture or be mislabeled with the old report's hash.
const boardRaw = execFileSync("git", ["show", "ab10cbe2dd3e1d3dbd20fb6d54e45902a1e5cd6f:output/data/week.json"], {cwd:root, maxBuffer:8*1024*1024});
const board = JSON.parse(boardRaw);
const context = {board, ranking, boardHash:pointer.display_board_sha256, rankingHash:pointer.ranking_sha256,
  policyHash:pointer.policy_sha256, visible:ranking.picks, now:Date.parse("2026-12-01T20:00:00Z")};
let checks = 0;
const check = (actual, expected, why) => { assert.deepEqual(actual, expected, why); checks++; };
const rejects = work => { assert.throws(work, /Displayed selection attribution/); checks++; };
const before = JSON.stringify({board, ranking, report});
check(raw.length, pointer.bytes, "physical report byte count");
check(crypto.createHash("sha256").update(boardRaw).digest("hex"), pointer.display_board_sha256, "actual pinned board bytes");
check(crypto.createHash("sha256").update(raw).digest("hex"), pointer.sha256, "physical report SHA");
const view = api.validate(report, pointer, context), html = api.render(view);
const liveBoard = JSON.parse(read("output/data/week.json"));
if (liveBoard.week !== board.week || liveBoard.season !== board.season) {
  rejects(() => api.validate(report,pointer,{...context,board:liveBoard}));
}
check([view.displayed.over.hit,view.displayed.over.miss,view.displayed.over.dnp,view.displayed.over.n_decided], [6,5,1,11], "exact typed Over population");
check([view.displayed.under.hit,view.displayed.under.miss,view.displayed.under.n_decided], [10,2,12], "explicit-zero corrected typed Under population");
const allen = view.displayed.under.picks.find(row => row.player_id === "4984" && row.key === "pass_td");
check(allen.actual, 0, "qualified actual zero remains zero");
check(html.includes('class="num">0</span>'), true, "zero rendered as zero");
check(html.includes("DNP · statistical participation"), true, "DNP distinguished from settlement");
check(html.includes("venue settlement and payout are unverified"), true, "ticket settlement not inferred");
check(view.first_six.ordered_legs.map(row => row.actual), [21,29,19,15,7,198], "original ordered first six");
check(view.first_six.tally.hit, 6, "first-six legs separate from current typed board");
check(html.includes("not assigned to today's model or a research overlay"), true, "historical provenance disclosure");
for (const edit of [c => c.board = {...c.board, week:c.board.week+1}, c => c.board = {...c.board, season:c.board.season+1},
  c => c.boardHash = "a".repeat(64), c => c.rankingHash = "a".repeat(64), c => c.policyHash = "a".repeat(64),
  c => c.ranking.policy_sha256 = "b".repeat(64), c => c.visible.over.reverse(),
  c => c.visible.over[0].line += 1, c => c.visible.over[0].line_from = "sleeper", c => c.visible.over[0].direction = "under",
  c => c.visible.over[0].player_id = "other", c => c.visible.over[0].adj += 1]) {
  const bad = clone(context); // visible intentionally detached to simulate actual UI list.
  edit(bad); rejects(() => api.validate(report, pointer, bad));
}
for (const edit of [p => p.path = "https://outside.example/" + p.sha256 + ".json", p => p.path = "../" + p.path,
  p => p.bytes = api.LIMIT+1, p => p.extra = true]) {
  const bad = clone(pointer);edit(bad);rejects(() => api.validatePointer(bad, context));
}
// The consumer may omit an expired SELECTED forecast. The full-list ledger
// must then be withheld, not silently retallied as the full displayed list.
{
  const d = clone(report), c = clone(context), item = c.ranking.picks.over[0];
  item.forecast_source = "SELECTED"; d.displayed.over.picks[0].forecast_source = "SELECTED";
  item.selected_row_canonical = JSON.stringify({valid_until_utc:"2026-12-01T19:00:00Z",kickoff_utc:"2026-12-02T01:00:00Z"});
  c.visible = clone(c.ranking.picks); c.visible.over.shift();
  rejects(() => api.validate(d,pointer,c));
  check(api.nextExpiryDelay(c.ranking,Date.parse("2026-12-01T18:59:00Z")),60000,"expiry refresh scheduled before kickoff");
  item.selected_row_canonical = JSON.stringify({valid_until_utc:"2026-12-02T01:00:00Z",kickoff_utc:"2026-12-02T01:00:00Z"});
  check(api.nextExpiryDelay(c.ranking,context.now),null,"kickoff-frozen expiry does not invent an earlier expiry");
}
{
  const d = clone(report), row = d.displayed.over.picks[0];
  row.name = '<img src=x onerror="bad()">';
  const output = api.render(api.validate(d,pointer,context));
  check(output.includes("<img"),false,"name escaped");
  check(output.includes("&lt;img"),true,"escaped name remains readable");
}
{
  const d = clone(report), side = d.displayed.over, row = side.picks[0];
  row.result="unresolved";row.actual=null;side.hit--;side.unresolved++;side.n_decided--;side.pct=100*side.hit/side.n_decided;
  const output=api.render(api.validate(d,pointer,context));
  check(output.includes("1 unknown"),true,"unknown remains outside decided denominator");
  row.actual=0;rejects(() => api.validate(d,pointer,context));
}
check(JSON.stringify({board,ranking,report}),before,"reader leaves original board, ranking and report untouched");
const app = read("output/app.js").toString(), extract = name => {
  const value=app.match(new RegExp(`(?:async )?function ${name}\\([^]*?\\n\\}`)); assert(value,name);return value[0];
};
(async () => {
  const calls=[];
  const transport={bound:async (url,cap,fetcher) => {
    calls.push([url,cap]);
    await fetcher(url,{});
    return url.endsWith("pointer.json") ? {value:pointer} : {value:report,hash:pointer.sha256,bytes:raw.length};
  }};
  const fetched=[];
  const result=await api.load(context,transport,async (url,options)=>{fetched.push([url,options]);return {};});
  check(Boolean(result),true,"exact bounded immutable evidence loaded");
  check(calls,[["data/displayed-selection-attribution-v1/pointer.json",4096],[pointer.path,1048576]],"only declared pointer and bounded report reads");
  check(fetched.every(([,options])=>options.redirect==="error" && options.credentials==="same-origin"),true,"redirects disabled and same-origin credentials");
  check(await api.load(context,{bound:async url=>url.endsWith("pointer.json")?{value:pointer}:{value:report,hash:"a".repeat(64),bytes:raw.length}},()=>{}),null,"wrong physical hash withholds evidence");
  check(await api.load(context,{bound:async url=>url.endsWith("pointer.json")?{value:pointer}:{value:report,hash:pointer.sha256,bytes:raw.length+1}},()=>{}),null,"wrong physical size withholds evidence");
  // Explicit historical audit mode verifies the real frozen ranking, not a
  // forged W12 current context or a current-board/historical-member mixture.
  const currentBoard={...board,season:pointer.season,week:pointer.week+1};
  const laterContext={...context,board:currentBoard};
  rejects(() => api.validate(report,pointer,laterContext));
  const historical=await api.validateHistorical(report,pointer,ranking,pointer.ranking_sha256,currentBoard);
  check(historical.mode,"HISTORICAL_SNAPSHOT","separate historical mode");
  check(historical.historical_board_reopened,false,"no claim to historical board reopening");
  const historicalHtml=api.render(historical);
  check(historicalHtml.includes("Historical displayed Top Picks — 2026 Week 12"),true,"historical period explicit");
  check(historicalHtml.includes("not the current 2026 Week 13 list"),true,"historical totals never labeled current");
  check(historicalHtml.includes("historical board was not reopened by this browser"),true,"browser verification scope explicit");
  check(historical.displayed.under.picks.find(row=>row.player_id==="4984"&&row.key==="pass_td").actual,0,"historical qualified zero");
  check(historical.displayed.over.dnp,1,"historical statistical DNP");
  for (const edit of [r=>r.picks.over[0].adj+=1,r=>r.picks.over[0].model_version="different-model",r=>r.picks.over[0].forecast_source="SELECTED",r=>r.picks.over.reverse(),r=>r.policy.top_n=11]) {
    const wrong=clone(ranking);edit(wrong);await assert.rejects(()=>api.validateHistorical(report,pointer,wrong,pointer.ranking_sha256,currentBoard));checks++;
  }
  await assert.rejects(()=>api.validateHistorical(report,pointer,ranking,"a".repeat(64),currentBoard));checks++;
  await assert.rejects(()=>api.validateHistorical(report,pointer,ranking,pointer.ranking_sha256,board));checks++;
  const historicalCalls=[];
  const historicalTransport={bound:async (url,cap) => {historicalCalls.push([url,cap]);return url.endsWith("pointer.json")?{value:pointer}:url===pointer.path?{value:report,hash:pointer.sha256,bytes:raw.length}:{value:ranking,hash:pointer.ranking_sha256,bytes:12000};}};
  const historicalSaved=await api.loadRecord(laterContext,historicalTransport,()=>{});
  check(historicalSaved.historicalView.mode,"HISTORICAL_SNAPSHOT","Record loader admits older snapshot explicitly");
  check(historicalCalls,[["data/displayed-selection-attribution-v1/pointer.json",4096],[pointer.path,1048576],["data/weekly-selected-rankings/"+pointer.ranking_sha256+".json",262144]],"only exact immutable historical ranking fetched; no board request");
  check(await api.loadRecord(laterContext,{bound:async url=>url.endsWith("pointer.json")?{value:pointer}:url===pointer.path?{value:report,hash:pointer.sha256,bytes:raw.length}:{value:ranking,hash:"a".repeat(64),bytes:12000}},()=>{}),null,"wrong physical historical ranking hash withheld");
  const unknownReport=clone(report), unknownSide=unknownReport.displayed.over;
  unknownSide.picks[0].actual=null;unknownSide.picks[0].result="unresolved";unknownSide.hit--;unknownSide.unresolved++;unknownSide.n_decided--;unknownSide.pct=100*unknownSide.hit/unknownSide.n_decided;
  const unknownHistorical=await api.validateHistorical(unknownReport,pointer,ranking,pointer.ranking_sha256,currentBoard);
  check(unknownHistorical.displayed.over.unresolved,1,"historical unknown not zero-filled");
  const state={data:board,selectedRankings:ranking,selectedRankingsHash:pointer.ranking_sha256,weeklyOverlayBoardHash:pointer.display_board_sha256,tab:"record",track:{unchanged:true}};
  let resolve;const wait=new Promise(r=>{resolve=r;});let renders=0;
  const box={S:state,Date,fetch:()=>{},visibleTopPicks:side=>state.selectedRankings.picks[side],
    DisplayedSelectionAttributionV1:{...api,loadRecord:()=>wait},WeeklyAdaptiveOverlay:{bound(){}},renderRecord:()=>{renders++;},setTimeout,clearTimeout};
  vm.createContext(box);vm.runInContext(["displayedSelectionAttributionContext","startDisplayedSelectionAttribution","displayedSelectionAttributionHtml","isClassicBaseline","selectedRankingPolicy"].map(extract).join("\n"),box);
  box.startDisplayedSelectionAttribution();state.data={...board,week:13};resolve(result);await wait;await Promise.resolve();
  check(state.displayedAttribution,null,"late asynchronous response cannot cross boards");check(renders,0,"no stale board rendering");
  state.data=board;state.displayedAttribution=result;
  check(box.displayedSelectionAttributionHtml().includes("Displayed Top Picks"),true,"actual app bound panel seam");
  const originalBoard=state.data;
  state.data=currentBoard;state.displayedAttribution=historicalSaved;
  check(box.displayedSelectionAttributionHtml().includes("Historical displayed Top Picks"),true,"actual app displays bound historical mode");
  state.data={...currentBoard,week:currentBoard.week+1};check(box.displayedSelectionAttributionHtml(),"","historical async result cannot cross current periods");
  state.data=originalBoard;state.displayedAttribution=result;
  state.selectedRankingsHash="a".repeat(64);check(box.displayedSelectionAttributionHtml(),"","app withholds wrong actual ranking hash");
  check(JSON.stringify(state.track),'{"unchanged":true}',"archive totals remain untouched");
  const v2=JSON.stringify(box.selectedRankingPolicy({execution_model:{model:"sleeper-matchup-classic-presence-strict-v2"}}));
  check(JSON.stringify(box.selectedRankingPolicy({execution_model:{model:"sleeper-matchup-classic-verified-history-v3"}})),v2,"history correction retains identical selector policy");
  check(box.isClassicBaseline("sleeper-matchup-classic-fg-identity-v1"),true,"old started origin model remains supported");
  const index=read("output/index.html").toString();
  for(const filename of ["app.js","displayed-selection-attribution-v1.js"]){const hash=crypto.createHash("sha256").update(read("output/"+filename)).digest("hex");check(index.includes(filename+"?v="+hash),true,"cache identity "+filename);}
  console.log(checks+" displayed-list binding, outcome, expiry, transport, async and archive-preservation assertions passed.");
})().catch(error=>{console.error(error);process.exitCode=1;});
