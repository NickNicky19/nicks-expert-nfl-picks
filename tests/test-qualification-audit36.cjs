// In-memory tests. No production pins, actual offers or model activation.
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const src = fs.readFileSync(__dirname + "/../output/app.js", "utf8");
const implementation = src.slice(src.indexOf("const qualificationReports"), src.indexOf("function renderProps("));
async function check() {
  let now = Date.parse("2025-01-01T00:10:00Z");
  const iso = ms => new Date(now + ms).toISOString();
  class Clock extends Date { static now() {return now;} }
  const S = {weeklyOverlayBoardHash:"b".repeat(64), data:{week:1,season:2024,generated_at:iso(-50000),
    categories:{rec:{label:"Receptions"}},
    players:[{id:"1",game_id:"g",name:"A<B",team:"A",opp:"B",props:[{key:"rec",line:1.5,line_from:"dk"}]}],
    games:[{id:"g",kickoff:iso(400000)}]}};
  const digest="a".repeat(64), api={bound:async()=>{throw Error("disabled must not fetch")}};
  const run=source=>vm.runInNewContext(source+"\n({qualificationSummary,loadQualification})",
    {S,Date:Clock,fetch:()=>{throw Error("unexpected network")},document:{querySelectorAll:()=>[]},setTimeout:()=>{}});
  const off=run(implementation);
  await off.loadQualification(S.data,S.weeklyOverlayBoardHash,api);
  assert.match(off.qualificationSummary(),/disabled/);
  assert.doesNotMatch(off.qualificationSummary(),/0 Overs|Evaluated/);
  const test=run(implementation.replace("Object.freeze({})","Object.freeze("+JSON.stringify({[S.weeklyOverlayBoardHash]:digest})+")"));
  const value={schema:"qualification-display-v1",board:S.weeklyOverlayBoardHash,receipt:digest,
    season:2024,week:1,persisted:iso(-10000),expires:iso(20000),decision:iso(-20000),
    issue_time:iso(-15000),cutoff:iso(-21000),deadline:iso(180000),first_kick:iso(400000),
    read_at:iso(-8000),last_success:iso(-8000),review:digest,
    expected:1,evaluated:1,priced:1,state:"evaluated_empty",excluded:1,exclusions:{role:1,terms:1},qualified:[]};
  const read=async(obj=value,hash=digest)=>{
    api.bound=async()=>({value:obj,hash});
    await test.loadQualification(S.data,S.weeklyOverlayBoardHash,api);return test.qualificationSummary();
  };
  const empty=await read();
  for (const detail of ["No offers qualified","Valid price pairs 1 of 1","Evaluated 1 of 1",
                        "Excluded 1 · Qualified 0","Role · 1","Settlement terms · 1","2025-01-01 00:09:52 UTC"])
    assert.ok(empty.includes(detail),detail);
  const line={team:"A",opponent:"B",athlete:"1",event:"g",market:"rec",operator:"DraftKings",line:1.5,
    product:"ordinary_single",period:"full_game_ot",observed:iso(-25000),offer_binding:digest,price:2,side:"under",lower:.6};
  value.qualified.push(line);
  assert.match(await read(),/failed verification/);
  Object.assign(value,{state:"evaluated_with_output",excluded:0,exclusions:{}});
  assert.match(await read(),/A&lt;B/);
  now+=21000;
  assert.doesNotMatch(test.qualificationSummary(),/A&lt;B/);
  assert.match(test.qualificationSummary(),/Assessment expired/);
  now-=21000;
  assert.match(await read(value,"c".repeat(64)),/failed verification/);
  const bad = [
    {review:null},{board:"e".repeat(64)},{season:2023},{priced:0},{excluded:1},{exclusions:{role:1}},
    {evaluated:-1},{expected:2},{issue_time:iso(60000)},{expires:iso(320000)},{last_success:iso(1000)},
    {state:"disabled"},{state:"evaluated_empty"},{state:"unrelated"},{expected:2,evaluated:2,priced:2,qualified:[line,line]}
  ];
  for (const field of bad) assert.match(await read({...value,...field}),/failed verification/,JSON.stringify(field));
  for (const field of [{line:2.5},{price:Infinity},{price:"2"},{lower:.5},{operator:"Sleeper"},{product:"flex"},
                       {observed:iso(-500000)},{observed:iso(1000)},{event:"z"},{team:"Z"},{market:"fpts"}])
    assert.match(await read({...value,qualified:[{...line,...field}]}),/failed verification/,JSON.stringify(field));
  assert.match(await read({...value,state:"unavailable",qualified:[]}),/Assessment unavailable/);
  const failed=await read({...value,state:"partial",qualified:[]});
  assert.match(failed,/Incomplete price coverage/);
  assert.match(failed,/Last verified evaluation/);
  assert.doesNotMatch(failed,/A&lt;B|Evaluated /);
  S.data={...S.data};
  assert.match(test.qualificationSummary(),/disabled/);
  console.log("PASS disabled, empty, test-only admission, expired, digest mismatch, clocks, identity, exclusions, stale board");
}
check().catch(e=>{console.error(e);process.exitCode=1;});
