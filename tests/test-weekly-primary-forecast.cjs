"use strict";
// Actual render functions, fictional inputs, browser DOM; no external requests.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const { chromium } = require("playwright");
const root = path.resolve(__dirname, ".."), source = fs.readFileSync(path.join(root, "output/app.js"), "utf8");
new vm.Script(source); // Parse the complete changed application without booting it.
const extract = name => { const match = source.match(new RegExp(`function ${name}\\([^]*?\\n\\}`)); assert(match, name); return match[0]; };
const functions = ["observedComponent", "statValue", "ppr", "isClassicBaseline", "selectedRankingPolicy", "baselineTdProbability", "effectivePropForecast", "selectedPropGap", "selectedPlayerGap", "visibleTopPicks", "topPicksSourceCaption", "maeDisplayForecast", "maeDisplayDetails", "selectedPropForecast", "propChip", "historyDisclosure","catCard", "displayedProps", "filteredPlayers", "qualificationSummary", "candidateScreen", "screenPass", "researchRound", "researchLens", "astraRegistry", "astraMethods", "astraTerm", "astraCompareBox", "astraShowComparison", "renderProps"].map(extract).join("\n");
const helper = fs.readFileSync(path.join(root, "output/weekly-adaptive-overlay.js"), "utf8");
const css = fs.readFileSync(path.join(root, "output/style.css"), "utf8");
const widths = process.env.WEEKLY_PRIMARY_CUSTOM_LINE_ONLY === "1" ? [390] : [320, 390, 1280];
let checks = 0, networkRequests = 0;
const check = (a, b, message) => { assert.deepEqual(a, b, message); checks++; };
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.NFL_CHROMIUM_PATH || "/usr/bin/chromium", headless: true, args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  try {
    for (const width of widths) {
      const context = await browser.newContext({ viewport: { width, height: 900 } });
      await context.route("**/*", route => { networkRequests++; return route.abort(); });
      const page = await context.newPage(), errors = [];
      page.on("pageerror", error => errors.push(error.message));
      await page.setContent('<main id="main"></main>');
      await page.addStyleTag({ content: css });
      await page.addScriptTag({ content: helper });
      await page.addScriptTag({ content: `
const TEST_NOW = Date.parse("2031-10-24T12:00:00Z"), TEST_KICKOFF = "2031-10-25T17:00:00Z", TEST_HASH = "a".repeat(64);
Date.now = () => TEST_NOW;
const esc = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = (v, digits=1) => Number(v).toFixed(digits), fmtPts = v => Number(v).toFixed(1), fmtStat = (k,v) => fmt(v);
const pv = (p, raw) => raw, propStatus = () => null, minePick = () => false, scoringName = () => "PPR", remaining = () => .5;
const LINE_FROM = { dk:"DraftKings", sleeper:"Sleeper Picks", ours:"Our estimate" }, LINE_TAG = { dk:"DK", sleeper:"SLP", ours:"est" };
const SHORT = { rush_att:"Carries", rush_yd:"Rush yds", anytime_td:"TD", fpts:"PPR" }, UNAVAILABLE = new Set();
const normName = v => v.toLowerCase(), posMatch = () => true, injOf = () => ({status:""}), projPts = p => p.proj_ppr, livePPR = () => null;
const store = () => true, withFlex = v => v, $ = selector => document.querySelector(selector), pickCard = pick => '<div data-r0-pick>'+pick.line+'</div>';
const props = [
 {key:"rush_att",line:4,adj:2.5,proj:2,lean:"under",line_from:"dk",values:[]},
 {key:"rush_yd",line:10,adj:8,proj:7,lean:null,line_from:"ours",values:[]},
 {key:"anytime_td",line:.5,adj:null,proj:.4,td_chance:.55,lean:"over",line_from:"dk",values:[]},
 {key:"fpts",line:9,adj:8,proj:7,lean:null,line_from:"ours",values:[]}];
function deepFreeze(value) { if (value && typeof value === "object") { Object.freeze(value); Object.values(value).forEach(deepFreeze); } return value; }
const board = deepFreeze({season:2031,week:7,games:[{id:"fictional-game",kickoff:TEST_KICKOFF,state:"pre",home:"AAA",away:"BBB"}],
 players:[{id:"fictional-player",game_id:"fictional-game",name:"Fictional",team:"AAA",opp:"BBB",pos:"RB",proj_ppr:8,props}],
 categories:Object.fromEntries(props.map(p => [p.key,{label:SHORT[p.key],lean:1}])),picks:{over:[{line:4,game_id:"fictional-game"}],under:[]}});
const S = {data:board,weeklyOverlay:null,lines:{},liveLines:{},games:{"fictional-game":board.games[0]},tab:"props",gameView:null,
 f:{sort:"edge",cat:"",q:"",pos:"ALL",game:"",hideOut:false,favs:false},favs:new Set(),shown:40};
const playerCard = p => '<div class="props-row">'+displayedProps(p).map(x=>propChip(p,x)).join("")+'</div>'+displayedProps(p).map(x=>catCard(p,x)).join("");
function candidate(category,value,product,functional,expiry=TEST_KICKOFF) {
 return {player_id:"fictional-player",game_id:"fictional-game",category,method_id:"FICTIONAL",model_version:TEST_HASH,procedure_version:TEST_HASH,
 product,prediction_functional:functional,forecast_value:value,horizon:"player_game",source_cutoff_utc:"2031-10-24T11:00:00Z",
 issued_at:"2031-10-24T10:00:00Z",persistence_completed_at:"2031-10-24T10:01:00Z",kickoff_utc:TEST_KICKOFF,valid_until_utc:expiry,
 selection_sha256:TEST_HASH,source_policy_sha256:TEST_HASH,query_source_sha256:TEST_HASH,first_prepared_at:"2031-10-24T10:02:00Z"};
}
function overlayRows(rows) {
 return WeeklyAdaptiveOverlay.validate({schema_version:"weekly-adaptive-public-overlay-v1",registration_id:"weekly-adaptive-release-v1",state:"PROVISIONAL",
 season:2031,week:7,canonical_board_sha256:TEST_HASH,display_board_sha256:TEST_HASH,board_contract_sha256:TEST_HASH,
 prepared_at:"2031-10-24T10:02:00Z",packaged_at:"2031-10-24T10:02:00Z",website_source_sha:"b".repeat(40),publication_review_sha256:TEST_HASH,
 rows,frozen_rows:[],fallback_counts:{}},board,TEST_HASH);
}
window.fixture={S,board,candidate,overlayRows};
${functions}
` });
      const result = await page.evaluate(() => {
        const { S, board, candidate, overlayRows } = fixture, p = board.players[0], before = JSON.stringify(board);
        const availability = {};
        S.f.sort='selected_edge'; renderProps();
        availability.baselineLabel=document.querySelector('#f-sort option[value="selected_edge"]').textContent.includes('R0: forecast gap');
        availability.baselineStatus=document.querySelector('[data-selected-product-status]').textContent.includes('No approved selected forecasts');
        S.f.cat='rush_att'; S.f.sort='selected_value'; renderProps();
        availability.unavailableHighestDisabled=document.querySelector('#f-sort option[value="selected_value"]').disabled;
        const missingTD={...p.props[2],proj:null,td_chance:0};
        availability.unknownTDChip=propChip(p,missingTD).includes('Probability unavailable')&&!propChip(p,missingTD).includes('0%');
        availability.unknownTDCard=catCard(p,missingTD).includes('TD probability unavailable')&&!catCard(p,missingTD).includes('0% TD chance');
        availability.knownTDZero=catCard(p,{...missingTD,proj:0}).includes('0% TD chance');
        S.weeklyOverlay=overlayRows([candidate('anytime_td',.35,'binary_probability','event_probability')]);
        availability.selectedWithUnknownReference=catCard(p,missingTD).includes('35.0%')&&catCard(p,missingTD).includes('reference probability<span class="n">Unavailable');
        S.f.cat='rush_att'; renderProps();
        availability.tdOnlyCannotLabelNumericGap=document.querySelector('#f-sort option[value="selected_edge"]').textContent.includes('R0: forecast gap');
        availability.tdOnlyCannotEnableNumericHighest=document.querySelector('#f-sort option[value="selected_value"]').disabled;
        S.f.cat='anytime_td'; renderProps();
        availability.selectedHighestEnabled=!document.querySelector('#f-sort option[value="selected_value"]').disabled;
        availability.selectedHighestLabel=document.querySelector('#f-sort option[value="selected_value"]').textContent.includes('Selected TD probability');
        availability.tdGapIsUnavailable=document.querySelector('#f-sort option[value="selected_edge"]').disabled;
        S.selectedRankings={picks:{over:[{...board.picks.over[0],player_id:p.id,key:'anytime_td',forecast_source:'SELECTED'}],under:[]}};
        S.f.cat='';S.f.q='no-filtered-player';renderProps();
        availability.topSourceIndependentOfPlayerFilter=document.querySelector('[data-selected-product-status]').textContent.includes('Top Picks retain the sources labeled on each card')&&document.querySelector('.picks .small').textContent.includes('Selected forecasts');
        S.selectedRankings=null;S.f.q='';

        S.weeklyOverlay=null; S.f.sort='edge'; S.f.cat='';
        const baselineOrder = displayedProps(p).map(x => x.key), baselineRank = filteredPlayers().map(x => x.id);
        const baseCards = p.props.map(x => catCard(p, x)), baseChips = p.props.map(x => propChip(p, x));
        S.weeklyOverlay = overlayRows([candidate("rush_att",3.25,"point_mean","expected_mean"), candidate("rush_yd",-2.5,"point_median","intended_median"), candidate("anytime_td",.35,"binary_probability","event_probability")]);
        renderProps();
        const card = key => document.querySelector('[data-cat="fictional-player|'+key+'"]');
        const selected = Object.fromEntries(p.props.map(x => [x.key, card(x.key).querySelector('[data-weekly-primary]')?.textContent || null]));
        const meansFirst = card("rush_att").querySelector('.cat-nums').firstElementChild.hasAttribute('data-weekly-primary');
        const text = document.querySelector('#main').textContent;
        const snapshots = { selected, meansFirst, reference:card("rush_att").textContent.includes("R0 reference forecast2.5"),
          negative:card("rush_yd").textContent.includes("-2.50"), r0TD:card("anytime_td").textContent.includes("R0 reference probability55.0%"),
          primaryTD:card("anytime_td").querySelector('.cat-h').textContent.includes("35.0% provisional TD probability"),
          tdHasNoDirectionalLean:card("anytime_td").querySelector('.lean').className === 'lean none',
          chips:[...document.querySelectorAll('.pchip[data-weekly-primary]')].map(x=>x.textContent),
          pointWarning:card("rush_att").textContent.includes("does not give a bet-win probability"),
          r0Controls:text.includes("historical Record remain explicitly on R0"),
          r0Sort:[...document.querySelector('#f-sort').options].filter(x=>['proj','edge'].includes(x.value)).every(x=>x.textContent.includes('R0')),
          line:card("rush_att").querySelector('input').value,
          orderUnchanged:JSON.stringify(displayedProps(p).map(x=>x.key))===JSON.stringify(baselineOrder),
          rankUnchanged:JSON.stringify(filteredPlayers().map(x=>x.id))===JSON.stringify(baselineRank),
          noPageOverflow:document.documentElement.scrollWidth<=innerWidth };
        S.lines['fictional-player|rush_att']=6; renderProps();
        snapshots.customLine=document.querySelector('[data-line="fictional-player|rush_att"]').value;
        snapshots.customStillSelected=card('rush_att').querySelector('[data-weekly-primary]').textContent.includes('3.25');
        const customBookChip=[...document.querySelectorAll('.pchip')].find(x=>x.textContent.startsWith('Carries')).textContent;
        snapshots.customBookLabel=customBookChip.includes('Your line6custom')&&!customBookChip.includes('book line');
        S.lines['fictional-player|rush_yd']=12;renderProps();
        const customR0Chip=[...document.querySelectorAll('.pchip')].find(x=>x.textContent.startsWith('Rush yds')).textContent;
        snapshots.customR0Label=customR0Chip.includes('Your line12custom')&&!customR0Chip.includes('R0 line');
        S.lines={};
        snapshots.frozen=selectedPropForecast(p,'rush_att',Date.parse('2031-10-25T18:00:00Z')).frozen;
        S.weeklyOverlay=overlayRows([candidate('rush_att',3.25,'point_mean','expected_mean','2031-10-24T11:00:00Z')]);
        snapshots.expired=selectedPropForecast(p,'rush_att')===null && catCard(p,p.props[0])===baseCards[0];
        snapshots.expiredCannotBecomeFrozen=selectedPropForecast(p,'rush_att',Date.parse('2031-10-25T18:00:00Z'))===null;
        S.weeklyOverlay=null;
        snapshots.absentSameCards=p.props.every((x,i)=>catCard(p,x)===baseCards[i]);
        snapshots.absentSameChips=p.props.every((x,i)=>propChip(p,x)===baseChips[i]);
        snapshots.fantasyNoSelection=selectedPropForecast(p,'fpts')===null;
        S.weeklyOverlay={rows:new Map([[JSON.stringify([p.game_id,p.id,'rush_att']),{}]])};
        snapshots.malformedFallback=selectedPropForecast(p,'rush_att')===null;
        snapshots.boardUnchanged=JSON.stringify(board)===before;
        return {...snapshots,availability};
      });
      check(result.selected.rush_att,"Provisional mean forecast3.25","selected count is primary");
      check(result.selected.rush_yd,"Provisional median forecast-2.50","signed median is primary");
      check(result.selected.anytime_td,"Provisional TD probability35.0%","selected TD probability is primary");
      check(result.selected.fpts,null,"exact PPR is unchanged");
      for (const [key,value] of Object.entries(result.availability)) check(value,true,key+' at width '+width);
      for (const key of ["meansFirst","reference","negative","r0TD","primaryTD","tdHasNoDirectionalLean","pointWarning","r0Controls","r0Sort","orderUnchanged","rankUnchanged","noPageOverflow","customStillSelected","customBookLabel","customR0Label","frozen","expired","expiredCannotBecomeFrozen","absentSameCards","absentSameChips","fantasyNoSelection","malformedFallback","boardUnchanged"]) check(result[key],true,key+" at width "+width);
      check(result.line,"4","market line unchanged"); check(result.customLine,"6","personal line unchanged");
      check(result.chips.length,3,"all supported selected chips are primary");
      check(result.chips.every(x=>!x.includes('R0 lean')),true,"selected chips do not inherit R0 direction");
      check(result.chips.some(x=>x.includes('35.0%')&&x.includes('provisional TD probability')),true,"chip uses selected TD probability");
      const presence = await page.evaluate(() => {
        const {S, board} = fixture;
        const successor = JSON.parse(JSON.stringify(board));
        successor.execution_model = {model: 'sleeper-matchup-classic-presence-strict-v2'};
        for (const p of successor.players) p.reference_model = successor.execution_model.model;
        S.data = successor; S.weeklyOverlay = null; S.selectedRankings = null;
        S.f.sort = 'selected_edge'; S.f.cat = ''; S.f.q = '';
        renderProps();
        const p = successor.players[0], meta = {_presence:{version:'nfl-data-presence-strict-v3',kind:'actual'},gp:1};
        const td = {...p.props[2],proj:null,td_chance:null};
        return {
          newBaselineLabel:document.querySelector('#f-sort option[value="selected_edge"]').textContent.includes('Current baseline: forecast gap'),
          newBaselineStatus:document.querySelector('[data-selected-product-status]').textContent.includes('Current baseline'),
          missingTD:catCard(p,td).includes('TD probability unavailable')&&!catCard(p,td).includes('0% TD chance'),
          explicitNull:statValue('rec',{...meta,rec:null})===null,
          absent:statValue('rec',meta)===null,
          actualZero:statValue('rec',{...meta,rec:0})===0,
          partialCombined:statValue('rush_rec_yd',{...meta,rush_yd:55,rec_yd:null})===null,
          invalid:statValue('rec',{...meta,rec:NaN})===null,
          noOverflow:document.documentElement.scrollWidth<=innerWidth,
        };
      });
      for (const [name, passed] of Object.entries(presence)) check(passed,true,'presence successor '+name+' at '+width);
      const customBaseline = await page.evaluate(() => {
        const p = S.data.players[0], prop = p.props[0], key = p.id+'|'+prop.key;
        const savedBoard = JSON.stringify(S.data), savedChip = propChip(p, prop);
        const source = prop.line_from, originalLine = prop.line, originalLean = prop.lean;
        const node = html => { const wrap=document.createElement('div');wrap.innerHTML=html;return wrap; };
        S.lines[key]=1;
        const over=node(propChip(p,prop)), detail=node(catCard(p,prop));
        S.lines[key]=2.25;
        const neutral=node(propChip(p,prop));
        S.lines[key]=0;
        const zero=node(propChip(p,prop));
        delete S.lines[key];
        return {
          noResearchOverride:selectedPropForecast(p,prop.key)===null,
          customSide:over.querySelector('.pchip').classList.contains('lean-over') && over.textContent.includes('▲') && !over.textContent.includes('▼'),
          detailAgrees:detail.querySelector('.lean').textContent.includes('Lean over'),
          customSource:over.querySelector('.src').textContent==='custom' && !over.querySelector('.src').classList.contains('dk'),
          neutralHasNoArrow:!neutral.querySelector('.arrow'),
          zeroLine:zero.querySelector('b').textContent==='0' && zero.textContent.includes('▲'),
          resetRestoresSerializedChip:propChip(p,prop)===savedChip,
          sourceUnchanged:prop.line_from===source && prop.line===originalLine && prop.lean===originalLean,
          savedBoardUnchanged:JSON.stringify(S.data)===savedBoard,
        };
      });
      for (const [name, passed] of Object.entries(customBaseline)) check(passed,true,'baseline custom line '+name+' at '+width);
      check(errors,[],"browser has no errors");
      await context.close();
    }
    check(networkRequests,0,"no actual network requests");
    console.log(JSON.stringify({state:"PASS",checks,widths,actual_network_requests:networkRequests,scope:"fictional actual render functions/DOM; no NFL/model/provider/publication"}));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
