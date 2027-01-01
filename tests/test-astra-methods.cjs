const fs=require('fs'),vm=require('vm'),assert=require('assert/strict')
const app=fs.readFileSync('output/app.js','utf8')
const part=(a,b)=>app.slice(app.indexOf('function '+a+'('),app.indexOf('function '+b+'(')).replace(/async\s*$/,'')
const setup=fs.readFileSync('tests/test-astra-practice.cjs','utf8').split('const tests = `')[1].split('const assert=')[0]
const api=vm.runInNewContext(part("isClassicBaseline","rankingCanonical")+part("compareSelectedRankingItems","validateSelectedRankings")+part("researchRound","priorTeamEvidence")+part("lineReview","mountStudyRanks")+setup+';({S,injOf,astraMethods,astraTerm,players,games})')
const {S,injOf,astraMethods,astraTerm,players,games}=api,t=Date.now(), call=(o)=>astraMethods(S.data,S.games,t,injOf,o)
const native=call({}),sealed=native.classic.pool.map((r,i)=>({...r,rank:i+1}))
assert.equal(sealed.length,12)
assert.equal(call({sealed,side:'under'}).under.pool.length,12)
assert.equal(call({sealed,side:'over'}).under.state,"unsupported")
assert.equal(call({sealed:[sealed[0],sealed[0]]}).under.state,"conflicting")
assert.equal(call({sealed:[sealed[11]]}).under.pool[0].methodRank,12)
assert.equal(native.half.pool[0].point,28.5)
assert.equal(native.consensus.pool[0].score,-5.5/3)
assert.equal(native.qualified.state,'disabled')
assert.equal(native.workload.state,'unavailable')
const p=players[0], x=p.props[0]
Object.assign(p,{pos:'RB'})
Object.assign(x,{key:"rush_att",line:4.5,over:7})
const termKeys={[astraTerm({player_id:p.id,game_id:p.game_id,key:x.key,book:'dk',line:x.line})]:'fixture'}
const good={point:null,side:'over',book:'dk',probability:.7,version:'forecast-cp42-1',line:'4.5',uncertainty:'fixture',cutoff:new Date(t).toISOString()}
const read=changes=>call({termKeys,workload:{fixture:{...good,...changes}}}).workload.pool
assert.equal(read({})[0].point,null)
assert.equal(read({})[0].probability,.7)
for(const invalid of [{side:'under'},{line:'5.5'},{probability:1.1},{probability:.5},{uncertainty:null},{cutoff:'wrong'},{book:'sleeper'},{point:5}])assert.equal(read(invalid).length,0)
games[0].state="post";assert.equal(read({}).length,0)
console.log('PASS synthetic direction, half, score, rank, duplicate, disabled, event binding and clock tests')
