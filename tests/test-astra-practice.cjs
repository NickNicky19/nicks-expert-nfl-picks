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
const players=games.map(g=>({id:g.id,game_id:g.id,team:"BUF",opp:"NYJ",name:"Test "+g.id,pos:"QB",snap_share:1,proj_ppr:20,games_this_season:7,props:[{key:"pass_att",line:35.5,line_from:"dk",adj:27,forecast_base:30,mf:.9,forecast_base_source:"provider_projection",lean:"under",n:7,over:0,values:Array.from({length:7},(_,i)=>({s:2026,w:i+1,opp:"KC",v:20+i}))}]}));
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
for(let c of [1,2,5]){
const r=astraGroups(players.map((p,i)=>({player_id:p.id,game_id:Math.floor(i/2)})),3,5,c);
assert(Math.max(...r.games.values(),...r.players.values())<=c);
assert(r.groups.every(g=>new Set(g.map(x=>x.game_id)).size===3));
}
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
