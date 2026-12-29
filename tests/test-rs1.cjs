"use strict";
// Fictional archive. No prices, eligibility changes, live clock, network or issuance.
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const src = fs.readFileSync(__dirname + "/../output/app.js","utf8");
const clock = Date.parse("2026-01-04T16:00Z");
const model = "sleeper-matchup-classic-verified-history-v3";
const board = {season:2025,week:18,execution_model:{model,matchup_strength:1},
  categories:{rec:{label:"Receptions",lean:.4}}, games:[{id:"g",state:"pre",kickoff:"2026-01-04T17:00Z"}],
  players:[{game_id:"g",id:"1",props:[{key:"rec",line:5.5,line_from:"dk",adj:3,lean:"under",mf:1,
    forecast_base_source:"provider_projection",proj:3,forecast_base:3,values:[14,15,16].map(w=>({s:2025,w,v:0,opp:"B"}))}]}]};
const pick = {player_id:"1",game_id:"g",key:"rec",line:5.5,line_from:"dk",adj:3,direction:"under",model_version:model};
const names=["screenPass","candidateScreen","researchLens","researchRound"];
const S={data:board,byId:{"1":{name:"Tester"}},games:{g:board.games[0]},selectedRankings:{picks:{under:[pick]}}};
const funcs=names.map(n=>src.match(new RegExp("function "+n+"\\([^]*?\\n}"))[0]).join("\n");
const {screenPass,candidateScreen}=vm.runInNewContext(funcs+'\n({screenPass,candidateScreen})',
  {S,Date:{parse:Date.parse,now:()=>clock},esc:String,fmt:String,LINE_FROM:{dk:"DraftKings"}});
assert(screenPass(board,pick,clock));
assert(!screenPass(board,pick,Date.parse(board.games[0].kickoff)));
for (const diff of [{line:4.5},{line_from:"sleeper"},{adj:4},{direction:"over"},{forecast_source:"SELECTED"},{model_version:"v2"}])
  assert(!screenPass(board,{...pick,...diff},clock));
for(const change of [b=>b.games.push(b.games[0]),b=>b.players.push(b.players[0]),b=>b.players[0].props[0].proj++,
  b=>b.players[0].props[0].forecast_base_source="qualified_history_average",b=>b.players[0].props[0].values[0].w=18,
  b=>b.categories.rec.lean=1.5,b=>b.games[0].state="in",b=>b.players[0].late=true]){
  const b=structuredClone(board);change(b);assert(!screenPass(b,pick,clock));
}
assert.match(candidateScreen([], [pick]),/#1 · Tester/);
S.games.g={...board.games[0],state:"in"};
assert.doesNotMatch(candidateScreen([], [pick]),/Tester/);
S.games.g=board.games[0];S.selectedRankings.picks.under.push(pick);
assert.doesNotMatch(candidateScreen([], [pick]),/Tester/);
console.log("PASS RS1 identity, margin, provider, start, duplicates and live-state guards");
