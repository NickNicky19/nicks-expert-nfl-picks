'use strict';
// Exercise the actual consumer functions without network, DOM dependencies or data writes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const app = fs.readFileSync(__dirname + '/../output/app.js', 'utf8');
const extract = name => app.match(new RegExp('^function ' + name + '\\([\\s\\S]*?^\\}', 'm'))[0];
const hosts = {'#main': {}, '#sub': {}, '#build-health': {dataset: {}}};
const categories = Object.fromEntries(['pass_int', 'rush_yd', 'rec', 'rush_rec_yd'].map(k => [k, {label:k}]));
let rows = [];
class Clock extends Date { static now() { return Date.parse('2026-12-14T16:30:00Z'); } }
const S = {byId: {}, data: {season:2026, week:14, categories, generated_at:'2026-12-14T12:00:00Z',
  history_admission:{forecast_cutoff_utc:'2026-12-14T10:00:00+00:00'}}};
const box = {
  S, Date:Clock, $:id=>hosts[id], gs:()=>({}), pastRows:()=>rows, posMatch:()=>true,
  fantasyPts:()=>0, fmtPts:String, fmtStat:(_,v)=>v==null?'-':String(v), esc:String, isMine:()=>false,
  teamSeg:()=>'', seg:()=>'', withFlex:x=>x, scoringName:()=>'fixture', fmt:String,
  SHORT:{pass_int:'INT'}, mountOriginalSideRecord:()=>{}, NflReliability:require('../output/reliability-ui.js')
};
vm.createContext(box);
vm.runInContext(['propValue','renderPastProps','snapshotAge','updateSub','pctText','dkSection','renderRecord'].map(extract).join('\n'),box);
const actual = {kind:'actual', invalid_fields:[]};
const fixtures = [
  [{pass_int:0,_presence:actual},'pass_int',0.5,'Under'],
  [{pass_int:0},'pass_int',0,'Push'],
  [{rec:1},'rec',0.5,'Over'],
  [{rush_yd:-1},'rush_yd',0.5,'Under'],
  [{rush_yd:0,rec_yd:10},'rush_rec_yd',9.5,'Over'],
  [{},'pass_int',0.5,'Unresolved'],
  [{_presence:actual},'pass_int',0.5,'Unresolved'],
  [{pass_int:null},'pass_int',0.5,'Unresolved'],
  [{pass_int:'0'},'pass_int',0.5,'Unresolved'],
  [{pass_int:-1},'pass_int',0.5,'Unresolved'],
  [{rush_yd:0.5,rec_yd:1.5},'rush_rec_yd',1,'Unresolved'],
  [{rush_yd:0},'rush_rec_yd',9.5,'Unresolved'],
  [{rush_yd:8,rec_yd:null},'rush_rec_yd',9.5,'Unresolved'],
  [{pass_int:1},'pass_int',null,'Unresolved'],
  [{pass_int:1},'pass_int','0.5','Unresolved'],
  [{pass_int:1,_presence:{kind:'projection'}},'pass_int',0.5,'Unresolved'],
  [{pass_int:1,_presence:{...actual,invalid_fields:['pass_int']}},'pass_int',0.5,'Unresolved'],
  [{pass_int:1,_presence:{...actual,invalid_fields:{}}},'pass_int',0.5,'Unresolved'],
];
rows = fixtures.map(([st,k,line],i)=>({st,lines:{[k]:line},name:'fixture '+i,id:String(i),pos:'QB',team:'T'}));
const html = box.renderPastProps({id:'all'},[]);
assert.deepEqual([...html.matchAll(/class="pp-res">([^<]+)</g)].map(m=>m[1]),fixtures.map(r=>r[3]));
assert.match(html,/overs hit 2, unders hit 2, pushes 1, unresolved 13/);
const pending = {name:'Pending',key:'pass_int',line:0.5,direction:'under',result:'pending_game',actual:null};
const picked = {...pending,name:'Final',result:'hit',actual:0};
const side = {issued:3,n_decided:1,hit:1,miss:0,pct:100,unresolved:1,missing_outcome:1,pending_game:1,push:0,dnp:0,void:0,unfilled:9,
  picks:[picked,{...picked,name:'Missing',result:'unresolved',actual:null}],pending_picks:[pending]};
const record = {top_over:{...side, picks:side.picks.map(item=>({...item,direction:'over'})),pending_picks:[{...pending,direction:'over'}]},
  top_under:side,leans:{...side,by_category:{},unfilled:0},ppr:{n:0}};
const week = {season:2026,week:14,...record,complete:false,games_complete:false};
S.track = {weeks:[week], cumulative:{...record,weeks:1},grading_version:'test',outcomes_collected_at:'2026-12-14T16:00:00Z'};
box.renderRecord();
const report = hosts['#main'].innerHTML;
assert.equal((report.match(/3 issued · 1 decided · 1 pending game · 1 missing outcome · 0 push · 0 DNP · 0 verified void · 9 unfilled/g)||[]).length,4);
assert.match(report,/Final u0.5 INT<.*?class="num">0</);
assert.match(report,/Pending u0.5 INT<.*?>PENDING</);
assert.match(report,/Missing u0.5 INT<.*?>UNRESOLVED</);
assert.match(report,/0 eligible player-games/);
assert.match(report,/fumble return touchdowns/);
assert.match(report,/nick-chart-ppr-v1/);
assert.doesNotMatch(report,/graded once games go final/);
box.updateSub();
assert.match(hosts['#build-health'].textContent,/STALE BUILD 4h 30m · Model input age 6h 30m · Quote age unknown · Outcome collection age 30m · Time since final whistle unknown/);
assert.equal(hosts['#build-health'].dataset.state,'stale');
for (const invalid of [null, '2026-12-14T11:00:00','2026-12-14T19:00:00Z', 'bad']) {
  assert.equal(box.snapshotAge(invalid, Clock.now()), 'unknown');
}
delete S.track.outcomes_collected_at;
delete S.data.history_admission;
delete side.issued;
delete side.pending_picks;
box.updateSub();
box.renderRecord();
assert.match(hosts['#build-health'].textContent,/Model input age unknown · Quote age unknown · Outcome collection age unknown/);
assert.match(hosts['#main'].innerHTML,/Final u0.5 INT/);
console.log('PASS • 18 Past Props edge cases, rendered totals, weekly and cumulative Track Record, legacy fields, PPR, independent clocks');
