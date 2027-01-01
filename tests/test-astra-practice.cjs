// Run from repository root with node tests/test-astra-practice.cjs
const source = require("node:fs").readFileSync("output/app.js","utf8");
const part = (a,b) => {
  const start = source.indexOf("function "+a+"(");
  const end = source.indexOf("function "+b+"(",start);
  if (start<0 || end<=start) throw Error("Missing function boundary "+a);
  return source.slice(start,end).replace(/async\s*$/, "");
};
const tests = `
const esc=String,LINE_FROM={dk:"DraftKings"},injOf=p=>({});
const games=Array.from({length:12},(_,i)=>({id:String(i+1),state:"pre",kickoff:new Date(Date.now()+5000000).toISOString()}));
const players=games.map(g=>({id:g.id,game_id:g.id,team:"BUF",opp:"NYJ",name:"Test "+g.id,pos:"QB",snap_share:1,proj_ppr:20,games_this_season:7,props:[{key:"pass_att",line:35.5,line_from:"dk",adj:27,proj:30,forecast_base:30,mf:.9,forecast_base_source:"provider_projection",lean:"under",n:7,over:0,values:Array.from({length:7},(_,i)=>({s:2026,w:i+1,opp:"KC",v:20+i}))}]}));
const S={games:Object.fromEntries(games.map(g=>[g.id,g])),data:{players,games,generated_at:new Date().toISOString(),season:2026,week:17,execution_model:{model:"sleeper-matchup-classic-verified-history-v3",matchup_strength:1},categories:{pass_att:{label:"Attempts",lean:1}}}};
const assert=require('node:assert/strict');
const render=(n,k,c=5,b="dk",a=2,d="mixed")=>astraPractice(S.data,S.games,Date.now(),injOf,n,k,c,b,a,d);
for(let n=2;n<=6;n++) for(let k=1;k<=5;k++){
assert(render(n,k).startsWith('<p>'+k+'/'+k))
assert(render(n,k,1).startsWith('<p>'+Math.min(k,Math.floor(12/n))+'/'+k))
assert(render(n,k,5,"dk",1).includes('forecast 28.5'))
assert(render(n,k,5,"dk",0).includes('forecast 30'))
assert(render(n,k,5,"sleeper").startsWith('<p>0/'))
assert(render(n,k,5,"dk",2,"over").startsWith('<p>0/'))
}
for(const p of players) delete p.props[0].proj; assert(render(2,1).startsWith("<p>0/")); for(const p of players) p.props[0].proj=30;
for(let c of [1,2,5]){
const r=astraGroups(players.map((p,i)=>({player_id:p.id,game_id:Math.floor(i/2)})),3,5,c);
assert(Math.max(...r.games.values(),...r.players.values())<=c);
assert(r.groups.every(g=>new Set(g.map(x=>x.game_id)).size===3));
}
const independent=players.map((p,i)=>({player_id:p.id,game_id:Math.floor(i/2)}));
for (const [p,g] of [[1,5],[5,1],[2,3]]) {const x=astraGroups(independent,2,5,p,g);assert(x.groups.length>=3);assert(Math.max(...x.players.values())<=p);assert(Math.max(...x.games.values())<=g);}
assert(render(2,1).includes("Group verification"));assert(render(2,1).includes("Method & evidence"));
const [areas,stats,results]=astraArchive();assert.equal(Object.keys(areas).length,57);assert.equal(stats.length,23);assert.deepEqual(Object.values(results).map(x=>x[0][0]),[16,19,20,21,22]);
games[0].state="post";assert(render(2,5).includes('11 ranked'))
players[1].late=true;assert(render(2,5).includes('10 ranked'))
S.data.generated_at='invalid';assert(render(2,5).includes('stale'))
console.log('PASS')
`;
require("node:vm").runInNewContext(
  part("isClassicBaseline","rankingCanonical")+
  part("compareSelectedRankingItems","validateSelectedRankings")+
  part("researchRound","priorTeamEvidence")+
  part("lineReview","mountStudyRanks")+tests,{require,console});

// Study v1 historical ordering on normalized inputs (offline only).
// Frozen historical study v1. Only normalized eligible offers with precomputed
// earlier same-category residuals, never a substitute for the live board.
function astraReplay(rows,nativeKeys,method,size,count) {
  if(!Number.isInteger(size)||size<2||size>6||!Number.isInteger(count)||count<1||count>5) return [];
  const strict=method==='strict'||method==='free', byKey=new Map(rows.map(x=>[x.key,x]));
  if(byKey.size!==rows.length||!['native','half','full','strict','free'].includes(method)) return [];
  const seen=new Set();
  const keyOrder=(a,b)=>a.key<b.key?-1:a.key>b.key?1:0;
  let seq=strict?rows.filter(x=>x.base<x.line&&x.player)
    .sort((a,b)=>(a.base-a.line)/a.scale-(b.base-b.line)/b.scale)
    .filter(x=>!seen.has(x.player)&&seen.add(x.player)).slice(0,12):nativeKeys.map(k=>byKey.get(k));
  if(seq.some(x=>!x||!x.player||!x.event||!x.eligible||x.book!=='dk'))return [];
  if(method!=='native'){
    const arm=method==='half'?'half':'full';
    const score=x=>1-x['p'+arm];
    if(seq.some(x=>!Number.isFinite(x['p'+arm])||score(x)<0||score(x)>1))return [];
    seq.sort((a,b)=>score(b)-score(a)||keyOrder(a,b));
  }
  const groups=[];let stop=false;
  function walk(i,legs){
    if(legs.length===size){
      if(strict&&!legs.every(x=>1-x.pfull>.5&&Math.abs(x.base-x.line)>1)){
        if(!groups.length)stop=true;
        return;
      }
      groups.push(legs.map(x=>x.key));return;
    }
    for(;i<seq.length&&!stop&&groups.length<count;i++){
      const x=seq[i];
      if(!legs.some(y=>x.player===y.player||(method!=='free'&&x.event===y.event)))walk(i+1,[...legs,x]);
    }
  }
  walk(0,[]);return groups;
}
const check=require("node:assert/strict");
const terms=[.3,.1,.2].map((p,i)=>({key:String(i),player:String(i),event:i<2?"a":"b",book:"dk",eligible:true,line:10.5,base:7,scale:1,pfull:p,phalf:1-p}));
const ids=terms.map(x=>x.key);
check.deepEqual(astraReplay(terms,ids,"full",2,1),[["1","2"]]);
check.deepEqual(astraReplay(terms,ids,"half",2,1),[["0","2"]]);
check.deepEqual(astraReplay(terms,ids,"strict",3,1),[]);
check.deepEqual(astraReplay(terms,ids,"free",3,1),[["1","2","0"]]);
terms[1].base=9.5;
check.deepEqual(astraReplay(terms,ids,"strict",2,5),[]);

// Strict pre-pool sort uses stable source order for ties, then term key for probability ties.
const tiedPool=['z','a','b'].map((key,i)=>({key,book:'dk',player:i<2?'P':'Q',event:i<2?'X':'Y',base:3,scale:1,line:6,pfull:0.25,eligible:true}));
check.deepEqual(astraReplay(tiedPool,[],'strict',2,1),[['b','z']]);
// Enforce the exact predecessor and permit only the display binding to advance.
const read=require("node:fs").readFileSync;
const digest=bytes=>require("node:crypto").createHash("sha256").update(bytes).digest("hex");
const old=read("config/weekly-derived-selected-policy-v35.json");
check.equal(digest(old),"aa389f6c555b6cf9195ced57402bafe359be1919919b9360802942926e9a96fc");
const prev=JSON.parse(old), policy=JSON.parse(read("config/weekly-derived-selected-policy-v37.json"));
check(Date.parse(policy.registered_at_utc)>Date.parse(prev.registered_at_utc));
prev.registered_at_utc=policy.registered_at_utc;
for(const file of ["output/app.js","output/index.html"]) {
  check.notEqual(policy.website_code_sha256[file],prev.website_code_sha256[file]);
  prev.website_code_sha256[file]=policy.website_code_sha256[file];
}
check.deepEqual(policy,prev);
check(read("output/index.html","utf8").includes("app.js?v="+digest(source)));

check.equal(digest(read("config/weekly-derived-selected-policy-v37.json")),"891a2b09d3fc6a67352a5cddf65bafd817b1e11cc42eb112cffe3df8c56409e3");
check.equal(digest(read("config/weekly-derived-selected-policy-v38.json")),"2a5653a939c07d5db57566a3f90ef5765cc400c5d95d679e403329955c6cc291");
const next=JSON.parse(read("config/weekly-derived-selected-policy-v39.json"));
check(Date.parse(next.registered_at_utc)>Date.parse(JSON.parse(read("config/weekly-derived-selected-policy-v38.json")).registered_at_utc));
check(Date.parse(next.registered_at_utc)>Date.parse(policy.registered_at_utc));
policy.registered_at_utc=next.registered_at_utc;
for(const file of ["output/app.js","output/index.html"]) {
 check.notEqual(next.website_code_sha256[file],policy.website_code_sha256[file]);
 policy.website_code_sha256[file]=digest(read(file));
}
check.deepEqual(next,policy);
require("./test-astra-methods.cjs");

// Weekly research must never show a sweep inconsistent with its signed terms.
{
  const verify = new Function(part("astraCheckForward","astraForwardSummary")+
    "\nreturn astraCheckForward")();
  const assert = require("node:assert/strict");
  const methods = ["classic","under","half","raw","qualified","workload","consensus"];
  const players = ["1","2"].map(id=>({id,game_id:id}));
  const keys = players.map(({id})=>JSON.stringify([id,id,"rec","dk",3.5,"under"]));
  const requests=[], lists=[];
  for(const id of methods)for(const side of ["under","mixed","over"]){
    const all=id==="classic"&&side!=="over"?keys.map(id=>({id})):[];
    lists.push({id,side,all,rows:all,eligible:all.length,prefixes:[1,2,3,5,6,10,12].map(k=>
      ({k,keys:all.slice(0,k).map(r=>r.id),unfilled:Math.max(0,k-all.length)}))});
    for(const book of ["dk","sleeper"])for(let size=2;size<=6;size++){
      const ordered=all.length&&size===2&&book==="dk"?[keys]:[];
      requests.push({id,side,size,book,ordered,unfilled:1-ordered.length});
    }
  }
  const hash="a".repeat(64), at="2099-01-01T00:00:00Z";
  const grade={hash,graded:at,values:{[keys[0]]:[0,"hit"],[keys[1]]:[null,"pending"]},
    groups:requests.map(r=>r.ordered.map(()=>"incomplete"))};
  const data={schema:"astra-score-1",weeks:[{season:2099,week:1,state:"research",hash,
    board_sha256:hash,cutoff:at,computed:at,players,lists,requests,versions:[grade]}]};
  verify(data,methods);
  const group=grade.groups.find(g=>g.length);
  group[0]="all-correct";
  assert.throws(()=>verify(data,methods));
  group[0]="incomplete";
  grade.values[keys[0]]=[0,"miss"];
  assert.throws(()=>verify(data,methods));
  grade.values[keys[0]]=[0,"hit"];
  requests.pop();
  assert.throws(()=>verify(data,methods));
}
