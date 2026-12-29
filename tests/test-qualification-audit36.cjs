// In-memory fixtures only. No published or live admission.
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const src = fs.readFileSync(__dirname + "/../output/app.js", "utf8");
const implementation = src.slice(src.indexOf("function qualificationSummary("), src.indexOf("function renderProps("));
async function check() {
  const now=Date.now(), iso = ms => new Date(now+ms).toISOString();
  const S = {weeklyOverlayBoardHash:"b".repeat(64), data:{week:1,season:1999,
    players:[{id:"1",game_id:"g",name:"A<B",team:"A",opp:"B"}],games:[{id:"g",kickoff:iso(400000)}]}};
  const digest="a".repeat(64), api={bound:async()=>{throw Error("disabled must not fetch")}};
  const run=source=>vm.runInNewContext(source+"\n({qualificationSummary,loadQualification})",
    {S,Date,fetch:()=>{throw Error("unexpected network")},document:{querySelectorAll:()=>[]},setTimeout:()=>{}});
  const off=run(implementation);
  await off.loadQualification(S.data,S.weeklyOverlayBoardHash,api);
  assert.match(off.qualificationSummary(),/disabled/);
  const test=run(implementation.replace("Object.freeze({})","Object.freeze("+JSON.stringify({[S.weeklyOverlayBoardHash]:digest})+")"));
  const value={schema:"website-qualification-v1",bindings:{board:S.weeklyOverlayBoardHash},meta:{
    season:1999,week:1,persisted:iso(-10000),expires:iso(20000),decision:iso(-20000)},
    expected:1,evaluated:1,state:"evaluated_empty",qualified_count:0,qualified:[]};
  api.bound=async()=>({value,hash:digest});
  const read=async()=>{await test.loadQualification(S.data,S.weeklyOverlayBoardHash,api);return test.qualificationSummary()};
  assert.match(await read(),/No offers qualified/);
  value.qualified.push({name:"ignored",identity:{team:"A",opponent:"B",athlete:"1",event:"g",market:"rec",operator:"DraftKings",line:1.5,observed:iso(-25000)},blocked:[],price:2,side:"under",lower:.6});
  value.qualified_count=1;
  assert.match(await read(),/failed verification/);
  value.state="evaluated_with_output";
  assert.match(await read(),/A&lt;B/);
  S.qualification.until=now-1000;
  assert.doesNotMatch(test.qualificationSummary(),/A&lt;B/);
  api.bound=async()=>({value,hash:"c".repeat(64)});
  assert.match(await read(),/failed verification/);
  console.log("PASS disabled, empty, inconsistent, test-only admission, expired, digest mismatch");
}
check().catch(e=>{console.error(e);process.exitCode=1;});
