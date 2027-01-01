'use strict';
// Execute only the reviewed prediction functions from the exact release.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {board,ranking,cutoff}=JSON.parse(fs.readFileSync(0,'utf8'));
const source=fs.readFileSync(process.argv[2],'utf8');
function part(a,b){
 const i=source.indexOf('function '+a+'('),j=source.indexOf('function '+b+'(');
 assert(i>=0&&j>i);return source.slice(i,j).replace(/async\s*$/,'');
}
const code=part("injOf","defenseFromSummary")+part("isClassicBaseline","rankingCanonical")+part("compareSelectedRankingItems","validateSelectedRankings")+part("researchRound","priorTeamEvidence")+part("lineReview","mountStudyRanks");
const run=vm.runInNewContext('const S={injNews:{}};'+code+'\n;({astraMethods,injOf,astraGroups,astraRegistry})',{});
const ids=Object.keys(run.astraRegistry());assert.equal(ids.length,7);
const games=Object.fromEntries(board.games.map(g=>[g.id,g])),terms=new Map(),sealed=[],now=Date.parse(cutoff);
assert.equal(Object.keys(games).length,board.games.length);
const identity=r=>JSON.stringify([r.game_id,r.player_id,r.key]);
for(const p of board.players)for(const x of p.props){
 if(!['dk','sleeper'].includes(x.line_from))continue;
 const key=identity({game_id:p.game_id,player_id:p.id,key:x.key});
 assert(!terms.has(key)&&games[p.game_id]&&Number.isFinite(x.line));terms.set(key,x);
}
for(const side of ['over','under']){
 const picks=ranking.picks[side];assert(Array.isArray(picks)&&picks.length<=12);
 picks.forEach((p,j)=>{
  const x=terms.get(identity(p));assert(x&&x.line===p.line&&x.line_from===p.line_from&&p.adj===x.adj&&p.direction===side);
  sealed.push({...p,rank:j+1,side,point:p.adj,book:p.line_from});
 });
}
assert.equal(new Set(sealed.map(identity)).size,sealed.length);
const call=opt=>run.astraMethods(board,games,now,run.injOf,{sealed,...opt});
const key=r=>JSON.stringify([r.game_id,r.player_id,r.key,r.book,r.line,r.side]);
function row(r){
 assert(Number.isFinite(r.point)&&['over','under'].includes(r.side));
 return {id:key(r),kickoff:r.kickoff,point:r.point,score:r.score,originalRank:r.originalRank??null,rank:r.methodRank};
}
const keyHash=r=>require('node:crypto').createHash('sha256').update("('"+[r.game_id,r.player_id,r.key].join("', '")+"')").digest('hex').slice(0,16);
const lists=[],requests=[],settings={count:1,cap:5,gameCap:5},counts=[1,2,3,5,6,10,12];
for(const side of ['over','under','mixed']){
 const singles=call({side});
 for(const id of ids){
  const {pool,version,state,reason}=singles[id];
  if(id==='classic'){
   const native=sealed.filter(r=>side==='mixed'||r.side===side);
   assert.deepEqual(Array.from(pool,r=>key(r)).sort(),native.map(key).sort(),'Classic mismatch');
  }
  if(id==='classic'&&side==='mixed'){
   pool.sort((a,b)=>a.originalRank-b.originalRank||keyHash(a).localeCompare(keyHash(b)));
   pool.forEach((r,i)=>r.methodRank=i+1);
  }
  lists.push({id,version,state,reason,side,rows:pool.slice(0,12).map(row),eligible:pool.length,all:pool.map(row),
    prefixes:counts.map(k=>({k,keys:pool.slice(0,k).map(key),unfilled:Math.max(0,k-pool.length)}))});
 }
 for(const book of ['dk','sleeper']){
  const groups=call({book,side,builder:true,size:2,...settings});
  for(const id of ids){
   const {pool,version,state,reason}=groups[id];
   for(let size=2;size<=6;size++){
    const ordered=run.astraGroups(pool,size,settings.count,settings.cap,settings.gameCap).groups.map(g=>g.map(key));
    requests.push({id,version,state,reason,side,book,size,eligible:pool.length,ordered,unfilled:settings.count-ordered.length});
   }
  }
 }
}
assert.equal(requests.length,210);assert.equal(lists.length,21);
process.stdout.write(JSON.stringify({lists,requests,settings}));
