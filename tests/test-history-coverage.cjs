'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const src = require('node:fs').readFileSync('output/app.js','utf8');
const display = vm.runInNewContext('('+src.match(/function historyDisclosure\([^]*?\n}/)[0]+')');
function render(key, stats, adjust = ()=>{}) {
  const player={id:'1',team:'AAA',log:[],props:[{key, values:[]}]};
  const board={week:5,season:2026};
  for(const [i,row] of stats.entries()){
    const w=i+1;
    const g={w,opp:'BBB',st:{...row,_presence:{kind:'actual',version:'nfl-data-presence-strict-v3',
      source_context:{season:2026,week:w,adapter:'sleeper-week-stats-v1'},
      original_row:{player_id:'1',team:'AAA',opponent:'BBB',stats:{gp:1,...row}}}}};
    player.log.push(g);
    player.props[0].values.push({w,s:2026,opp:g.opp,v:row[key]??0});
  }
  adjust(player,board);
  const before=JSON.stringify([player,board]);
  const r=display(board,player,key);
  assert.equal(JSON.stringify([player,board]),before);
  return r;
}
assert.match(render('rec',[{rec:0,rec_tgt:0},{rec:0,rec_tgt:2},{rec:0},{},{rec:2}]),/3\/4 recorded · 1 unknown.*3 zeros · 1 with no recorded opportunity · 1 with opportunity · 1 with unknown/);
assert.match(render('rec',[{rec:2,rec_tgt:1}]),/0\/1 recorded/);
assert.match(render('rush_yd',[{rush_yd:-4,rush_att:1}]),/Negative results · 1/);
assert.match(render('rush_rec_yd',[{rush_yd:4},{rush_yd:4,rec_yd:-4}]),/1\/2 recorded/);
assert.match(render('anytime_td',[{rush_td:0}]),/0\/1 recorded/);
assert.match(render('fpts',[]),/unavailable/);
for(const mutate of [m=>m.version='x',m=>m.original_row.player_id='2',m=>m.source_context.adapter='x',m=>m.original_row.stats.gp=0]){
  assert.match(render('rec',[{rec:0}],p=>mutate(p.log[0].st._presence)),/No comparable/);
}
assert.match(render('rec',[{rec:0}],p=>p.log.push(p.log[0])),/No comparable/);
assert.match(render('rec',[{rec:0}],p=>p.log[0].st._presence.original_row.stats.rec=1),/0\/1 recorded/);
for(const admitted of [false,true]){
 const out=render('pass_int',[{pass_int:0,pass_att:25}],(p,b)=>{
  delete p.log[0].st._presence.original_row.stats.pass_int;
  b.history_admission={admission_states:{SUPPLEMENTAL_KNOWN:1}};
  // A positive board-wide count alone grants no authority for this player.
  if(admitted)display.links={board:b,proofs:new Map([["1/1",{team:"AAA",opp:"BBB",attempts:25}]]),factors:new Map()};
 });
 assert.match(out,admitted?/1\/1 recorded \(1 board only\).*Board-only zeros in W1/:/0\/1 recorded/);
}
console.log('History disclosure semantics and immutability passed');
assert.match(render('anytime_td',[{rec_td:1},{rush_td:0},{rush_td:0,rec_td:0},{rush_td:1,rec_td:0}]),/2 scored \(1 partial totals\) · 1 confirmed no TD · 1 unknown/);
const link = vm.runInNewContext('('+src.match(/function historyLinks\([^]*?\n}/)[0]+')');
const hash='f'.repeat(64),cutoff='2026-12-30T00:00:00Z';
const b={week:17,history_admission:{feature_input:{sha256:hash},factor_bundle:{sha256:hash},forecast_cutoff_utc:cutoff,admission_states:{SUPPLEMENTAL_KNOWN:1}}};
const doc={schema:1,board:hash,feature:hash,bundle:hash,cutoff,supplements:[['1',1,'AAA','BBB','11',hash,25]],factors:[[hash,6]]};
assert.equal(link(b,hash,doc).proofs.size,1);
for(const breakDoc of [{board:'1'.repeat(64)},{feature:''},{bundle:null},{cutoff:'old'},{factors:[...doc.factors,...doc.factors]},{supplements:[]},{supplements:[['1',1,'AAA','BBB','11',hash,0]]}])assert.equal(link(b,hash,{...doc,...breakDoc}),null);
