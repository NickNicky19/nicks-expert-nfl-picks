"use strict";
// The reviewed calendar packet is immutable. Join it anew to each verified display board.
(function(root) {
  const keys = {
    five:["First five rushing yards","RB","Yards on the first five credited carries, conditional on reaching five."],
    rating:["Passer rating","QB","NFL passer rating in games with an attempt."],
    long_cmp:["Longest completion","QB","Longest completed pass in yards, given a completion."],
    punts:["Individual punts","P","Credited punts in games with a punt. Team totals are excluded."],
    first:["First rush yards","RB","Signed yards on the first credited carry."],
    long_rush:["Longest rush","RB","Longest credited rush in yards, given a carry."],
    cmp_pct:["Completion percentage","QB","Average game completion percentage, given an attempt."],
    sacks:["Sacks taken","QB","Sacks charged to the passer in games with attempts or sacks."],
    fg:["Field goals made","K","Makes in games with a field goal or extra point attempt."],
    kicking_points:["Kicking points","K","Three per field goal and one per extra point, given kicking action."],
    inside20:["Punts inside the 20","P","Individual punts credited inside the 20, given a punt."]
  };
  const digest = "cf190066bd3251051239491347b89b62d447ba37d1fc79fe38cf3a5cf35b8785";
  const ms = s => typeof s==="string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(Z|\+00:00)$/.test(s)
    && Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,16)===s.slice(0,16) ? Date.parse(s) : NaN;
  function join(packet,b,hash,now,live={}) {
    const stale = msg=>({rows:[],reason:msg});
    if(!packet || packet.release!=="research-only" || packet.version!=="week17-research-1" || packet.schema!==1 ||
        !Array.isArray(packet.rows) || !/^[a-f0-9]{64}$/.test(hash) || b.season!==2026 || b.week!==17 ||
        packet.season!==b.season || packet.week!==b.week) return stale("No reviewed release matches this board.");
    const time=ms(b.generated_at), built=ms(packet.compiled), issue=ms(packet.labIssued);
    if(!(issue<=built && built<=now && issue<=time && time<=now && now-time<36*3600000))
      return stale("Stale or unverified board. Current estimates withheld.");
    const ids=new Set(), rows=[], locked=[];
    for (const r of packet.rows) {
      if (!r || !Object.hasOwn(keys,r.key) || typeof r.id!=="string" || !r.id ||
          typeof r.event!=="string" || !r.event || ids.has(r.key+"/"+r.id)) return stale("Missing or conflicting identity.");
      ids.add(r.key+"/"+r.id);
      const g=b.games.find(x=>x.id===r.event);
      const players=b.players.filter(x=>x.id===r.id);
      if(!g || ms(g.kickoff)!==ms(r.kick) || !(built<ms(r.kick)) ||
         r.pos!==keys[r.key][1] || ![g.home,g.away].includes(r.team) || r.opp!==(r.team===g.home?g.away:g.home) ||
         typeof r.name!=="string" || !r.name.trim())continue;
      if(r.pos==="P"){
        if(!/^P-\d\d-\d{7}$/.test(r.id) || players.length)continue;
      }else{
        const p=players[0];
        if(players.length!==1 || p.team!==r.team || p.opp!==r.opp || p.game_id!==r.event ||
           p.pos!==r.pos || p.name!==r.name || p.injury || !(p.depth===1 || (p.pos==="RB"&&p.depth===2)))continue;
      }
      const lab=["five","rating","long_cmp"].includes(r.key);
      if(r.source!==(lab?"Lab · period v1":"Recent 8 qualifying games") ||
         ![r.low,r.median,r.high,r.point].every(Number.isFinite) || r.low>Math.min(r.median,r.point) ||
         r.high<Math.max(r.median,r.point) || !Number.isInteger(r.n) || r.n<3 || r.n>8 ||
         !Array.isArray(r.weeks) || r.weeks.length!==r.n || r.weeks.some((w,i)=>!Number.isInteger(w)||w<1||w>16||(i&&w<=r.weeks[i-1])) ||
         (r.key==="five"? !(Number.isFinite(r.reach)&&r.reach>=.5&&r.reach<=1):r.reach!==null) ||
         (!["first","five","long_cmp","long_rush"].includes(r.key)&&r.low<0) ||
         (r.key==="rating"&&r.high>158.34) || (r.key==="cmp_pct"&&r.high>100))continue;
      const l=live[g.id],started=now>=ms(r.kick)||g.completed||l?.completed||["in","post"].includes(l?.state);
      (started?locked:rows).push({...r,match:g.away+" @ "+g.home});
    }
    return {hash,rows,locked};
  }
  let active, state={key:"five",term:"",order:"high",limit:"6"};
  const cache=new WeakMap();
  function mount(host,b,S){
    if(!host)return;
    if(active && active.board!==b)state={key:"five",term:"",order:"high",limit:"6"};
    const expanded=active?.board===b&&active.host.open;
    const ticket=active={host,board:b};
    const current=()=>ticket===active&&host.isConnected&&b===S.data&&S.tab==="props";
    const el=(tag,txt)=>{const n=document.createElement(tag);if(txt!=null)n.textContent=txt;return n};
    const form=el("div"), body=el("div"), foot=el("p");
    form.className="extra-controls";body.setAttribute("aria-live","polite");foot.className="note";
    function field(label,opts,prop){
      const n=el(opts?"select":"input"),l=el("label",label);
      if(opts)for(const [k,v]of Object.entries(opts))n.add(new Option(v,k));
      else{n.type="search";n.placeholder="Player or team";}
      n.setAttribute("aria-label",label);n.value=state[prop];
      n.oninput=()=>{state[prop]=n.value;draw()};l.append(n);form.append(l);
    }
    field("Research category",Object.fromEntries(Object.entries(keys).map(([k,v])=>[k,v[0]])),"key");
    field("Search research",null,"term");
    field("Projection order",{high:"Highest first",low:"Lowest first"},"order");
    field("Show",{"6":"First 6","12":"First 12",all:"All players"},"limit");
    const close=el("button","Back to standard props");close.className="tbtn";
    close.onclick=()=>{host.open=false;host.querySelector("summary").focus()};
    host.append(form,body,foot,close);
    function draw(){
      if(!current()||!host.open)return;
      const data=cache.get(b);body.replaceChildren();foot.textContent="";
      if(S.viewWeek&&S.viewWeek!==b.week)return body.append(el("p","Switch the scoreboard to the current week to see this release."));
      if(!data)return body.append(el("p","Checking the saved board…"));
      const v=data.packet?join(data.packet,b,data.hash,Date.now(),S.games):data;
      if(v.reason || (S.weeklyOverlayBoardHash&&S.weeklyOverlayBoardHash!==v.hash))
        return body.append(el("p",v.reason||"The board changed. Reload to check the release."));
      const match=r=>r.key===state.key&&(r.name+" "+r.match).toLowerCase().includes(state.term.trim().toLowerCase());
      const rows=v.rows.filter(match).sort((a,b)=>(state.order==="high"?b.point-a.point:a.point-b.point)||a.name.localeCompare(b.name));
      const locked=v.locked.filter(match), pct=state.key==="cmp_pct"?"%":"";
      const fmt=x=>x.toFixed(2)+pct;
      const caption=el("p","Week "+b.week+" · "+rows.length+" upcoming · "+keys[state.key][2]);body.append(caption);
      if(!rows.length)body.append(el("p",state.term?"No matches.":"No supported upcoming rows. Insufficient history, uncertain roles or completed games can leave this list empty."));
      for(const r of rows.slice(0,state.limit==="all"?rows.length:Number(state.limit))){
        const a=el("article"),top=el("div"),num=el("strong",fmt(r.point));
        top.append(el("b",r.name+" · "+r.team),num);
        a.append(top,el("small",r.match+" · "+r.n+" games · Median "+fmt(r.median)));
        if(r.key==="five")a.append(el("p","Reached five carries in "+Math.round(r.reach*100)+"% of sampled appearances."));
        const info=el("details");
        info.append(el("summary","History and support"),el("p",r.source+" · W"+r.weeks.join(", W")+" · Range "+fmt(r.low)+" to "+fmt(r.high)+"."));
        a.append(info);body.append(a);
      }
      if(locked.length){
        const old=el("details");old.append(el("summary","Frozen pregame history ("+locked.length+")"));
        for(const r of locked)old.append(el("p",r.name+" · "+r.match+" · "+fmt(r.point)+" · Locked"));
        body.append(old);
      }
      foot.textContent="Conditional means only. Role changes, injuries and limited action can invalidate these estimates. "+(keys[state.key][1]==="P"?"Single rostered punter with prior credits. Assignment unconfirmed. ":"")+
        "Full game including overtime. No verified prices, participation guarantee or qualification. Lab issued "+new Date(data.packet.labIssued).toUTCString()+". Summary compiled "+new Date(data.packet.compiled).toUTCString()+".";
    }
    async function start(){
      if(!host.open||!current())return;
      draw();if(cache.has(b))return;
      try{
        const api=root.WeeklyAdaptiveOverlay;
        const [board,file]=await Promise.all([S.weeklyOverlayBoardHash ? Promise.resolve({hash:S.weeklyOverlayBoardHash}) : api.bound("data/week.json",16777216,fetch,3800),api.bound("extra-2026-17.json",250000,fetch,3800)]);
        if(!current())return;
        if(board.hash!==S.weeklyOverlayBoardHash&&JSON.stringify(board.value)!==JSON.stringify(b))throw Error();
        if(file.hash!==digest)throw Error();
        cache.set(b,{packet:file.value,hash:board.hash});draw();
      }catch{if(current()){body.replaceChildren(el("p","No verified research packet available. Close and reopen to retry."));}}
    }
    ticket.draw=draw;host.ontoggle=start;host.open=!!expanded;
  }
  const api={mount,join,refresh:()=>active?.draw()};
  if(typeof module!=="undefined")module.exports=api;
  root.AdditionalProps=api;
})(globalThis);
