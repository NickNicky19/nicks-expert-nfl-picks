"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),crypto=require("node:crypto");
const {join}=require("../output/additional-props.js"),p=require("../output/extra-2026-17.json");
const hash=crypto.createHash('sha256').update(fs.readFileSync('output/extra-2026-17.json')).digest('hex');
assert(fs.readFileSync('output/additional-props.js','utf8').includes(hash));
assert.equal(new Set(p.rows.map(x=>x.key)).size,11);
const now=Date.parse(p.compiled)+1,b={season:p.season,week:p.week,generated_at:p.compiled};
for(const r of p.rows){
 const player={...r,game_id:r.event,depth:1};
 const board={...b,players:r.pos==='P'?[]:[player],games:[{id:r.event,home:r.team,away:r.opp,kickoff:r.kick}]};
 const check=(row,board2=board,p2={},time=now)=>join({...p,rows:[row],...p2},board2,hash,time).rows.length;
 assert.equal(check(r),1);assert.equal(check({...r,point:null}),0);
 for(const change of [{n:0},{kick:'2027-02-31T00:00Z'},{id:''},{event:''},{team:'???'},{source:'team'},{weeks:[]},{point:9999},{pos:'TEAM'}])
   assert.equal(check({...r,...change}),0);
 for(const m of [{week:18},{release:'live'},{rows:[r,r]},{compiled:'bad'}])assert.equal(check(r,board,m),0);
 assert.equal(check(r,{...board,week:16}),0);assert.equal(check(r,board,{},now+3600000*37),0);
 if(r.pos!=='P')assert.equal(check(r,{...board,players:[{...player,injury:"Out"}]}),0);
 if(r.key==='five'){
   assert.equal(check({...r,point:0,low:-7}),1);assert.equal(check({...r,point:-1,low:-7}),1);
   assert.equal(check({...r,reach:null}),0);
 }
 const locked=join({...p,rows:[r]},board,hash,now,{[r.event]:{state:"in"}});
 assert.equal(locked.rows.length,0);assert.equal(locked.locked.length,1);
}
assert.equal(join({...p,rows:[]},b,hash,now).rows.length,0);
console.log("Research contract checks passed",p.rows.length);
