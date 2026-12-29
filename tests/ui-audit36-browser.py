"""Offline W17 display regression. Use the pinned 40a41db6 data files, no live sources."""
from pathlib import Path
import hashlib
import json
import mimetypes
import os
import subprocess
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
BASE = "40a41db6e204aa79e51a64d9bf9bc6bd43130006"
BOARD = "d0012b1bdd67298aeb67354ee30518c91b9daed8727cd8b7be39ca3f1820c748"
ORIGIN = "https://offline.invalid/"


def check(browser, before):
    app = subprocess.check_output(["git", "show", BASE + ":output/app.js"], cwd=ROOT) if before else (OUT / "app.js").read_bytes()
    ctx = browser.new_context(service_workers="block", viewport={"width": 390, "height": 844})
    errors = []
    news = []

    def route(r):
        if not r.request.url.startswith(ORIGIN):
            if urlsplit(r.request.url).path.endswith("/news"):
                news.append(r.request.url)
            return r.abort()
        path = OUT / (urlsplit(r.request.url).path[1:] or "index.html")
        if not path.resolve().is_relative_to(OUT) or not path.is_file():
            return r.fulfill(status=404)
        return r.fulfill(body=app if path == OUT / "app.js" else path.read_bytes(), content_type=mimetypes.guess_type(str(path))[0] or "application/octet-stream")

    ctx.route("**/*", route)
    page = ctx.new_page()
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(12000)
    page.goto(ORIGIN + "#/props", wait_until="domcontentloaded")
    page.wait_for_selector("#f-q")
    page.wait_for_function("S.track?.weeks?.length > 0")
    if not before:
        panel = page.locator(".rr-decision")
        assert "Qualification system in development" in panel.inner_text()
        assert "0 Overs" not in panel.inner_text() and "Evaluated" not in panel.inner_text()
        anchor = panel.locator('[data-goto="research"]')
        assert "12 Overs / 12 Unders" in anchor.inner_text()
        anchor.click()
        page.wait_for_selector("#research-ranks")
        assert page.url.endswith("#/research")
        assert "Qualification system in development" in page.locator(".rr-decision").inner_text()
        page.locator('[data-tab="props"]').first.click()
        page.wait_for_selector("#f-q")
    page.evaluate("() => {S.f.hideOut=false; S.f.pos='ALL'; S.f.q='Pat Bryant';S.open.add('12492');renderProps()}")
    card = page.locator('[data-cat="12492|rec"]')
    under = card.locator('button.add.under')
    assert card.locator('input').input_value() == '5.5'
    stored = "JSON.parse(localStorage.getItem('nflprops.mine') || '[]')"
    assert page.evaluate(stored) == []
    under.click()
    saved = page.evaluate(stored)
    assert saved[0]["line"] == 5.5
    card.locator('input').fill("4.5")
    mark = under.inner_text()
    under.click()
    changed = page.evaluate(stored)
    print("before" if before else "after", hashlib.sha256(app).hexdigest(), mark, [m["line"] for m in changed], flush=True)
    if before:
        assert "✓" in mark and changed == []
    else:
        assert "✓" not in mark and [m["line"] for m in changed] == [5.5, 4.5]
        assert [m["venue"] for m in changed] == ["dk", "custom"]
        assert all(m["quote_at"] is None and m["price"] is None for m in changed)
        under.click()
        assert page.evaluate(stored) == saved
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#f-q")
        assert page.evaluate("""() => {
          const has = (v, book) => !!minePick('12492','rec','under',v,book);
          const exact=has(5.5,'dk'), other=has(5.5,'sleeper');
          S.data.week++;const wrong=has(5.5,'dk');S.data.week--;
          const legacy={...S.mine[0]};delete legacy.venue;delete legacy.offer_version;
          S.mine=[legacy];const inferred=has(5.5,'dk');
          S.mine=JSON.parse(localStorage.getItem('nflprops.mine'));
          S.tab='mine';renderMine();
          return [exact,other,wrong,inferred];
        }""") == [True, False, False, False]
        line = page.locator('[data-mline="p"]').first
        line.fill('4.5')
        line.dispatch_event('change')
        rev = page.evaluate(stored)[0]
        assert rev['replacements'] == saved and rev['revision'] == 2 and rev['venue'] == 'custom'
    results = page.evaluate("""async before => {
      await loadPastWeeks();
      const counts = {over:0,under:0,push:0,unknown:0,legacy:0,marked:0,games:0};
      const eq=(a,b)=>{if(a!==b)throw Error(JSON.stringify({a,b}))};
      for(const g of Object.values(S.pastGames)){
        counts.games++;
        const el=document.createElement('section');
        el.innerHTML=renderPastProps(g,{home:{abbr:g.home},away:{abbr:g.away}});
        const cards=el.querySelectorAll('.pp-card');
        const rows=pastRows(g).filter(r=>r.lines).sort((a,b)=>fantasyPts(b.st,b.pos)-fantasyPts(a.st,a.pos));
        eq(cards.length,rows.length);
        const local={over:0,under:0,push:0,unknown:0};
        rows.forEach((r,i)=>{
          const cells=cards[i].querySelectorAll('.pp-line');
          eq(cells.length,Object.keys(r.lines).length);
          Object.entries(r.lines).forEach(([k,t],j)=>{
            const v=k==='rush_rec_yd' ? r.st.rush_yd + r.st.rec_yd : r.st[k];
            const res=cells[j].querySelector('.pp-res').textContent.toLowerCase();
            if(!Number.isFinite(v)) counts[r.st._presence?'marked':'legacy']++;
            else eq(res,v>t?'over':v<t?'under':'push');
            if(!before&&!Number.isFinite(v))eq(res,'unknown');
            if(String(g.id)==='401873018'&&String(r.id)==='7567'&&k==='rush_rec_yd'){
              eq(t,26.5);counts.gainwell=res;
            }
            counts[res]++;local[res]++;
          });
        });
        if(!before&&cards.length)eq(el.querySelector('.gcount').textContent.includes(
          'overs hit '+local.over+', unders hit '+local.under+', pushes '+local.push+', unknown '+local.unknown),true);
      }
      S.tab='record'; renderRecord();
      const weeks=[...document.querySelectorAll('.week summary')].map(e=>e.textContent);
      counts.inProgress=weeks.filter(t=>t.includes('IN PROGRESS')).length;
      counts.finalIncomplete=weeks.filter(t=>t.includes('Games final · Grading incomplete')).length;
      if(!before){
        const pts=(k,v,pos='TE')=>scoreWith({[k]:2},{_presence:{kind:'actual'},...v},pos);
        eq(pts('bonus_rec_te',{rec:3}),6);eq(pts('bonus_rec_te',{},'WR'),0);
        eq(pts('bonus_rec_te',{}),null);eq(pts('bonus_rec_te',{rec:2,bonus_rec_te:0}),0);
        eq(pts('bonus_rush_rec_yd_100',{rec_yd:110,rush_yd:-10}),2);
        eq(pts('bonus_rush_rec_yd_100',{rec_yd:110}),null);
        eq(pts('bonus_rec_yd_100',{rec_yd:99}),0);eq(pts('bonus_pass_cmp_25',{pass_cmp:25}),2);
        eq(pts('bonus_rush_att_20',{rush_att:19}),0);
        eq(pastOutcome('rush_yd',{rush_yd:-2},-1).status,'under');
        eq(pastOutcome('rush_rec_yd',{rush_yd:-2,rec_yd:2},0).status,'push');
        eq(pastOutcome('rec',{rec:0},.5).status,'under');
        eq(pastOutcome('rec',{rec:null},.5).status,'unknown');
        S.cmp=S.data.players.filter(p=>p.pos==='WR'&&p.proj_ppr>0).slice(0,2).map(p=>p.id);
        renderCompare(); counts.ppr=document.querySelector('[data-ppr-coverage]').textContent;
        eq(document.querySelectorAll('.cmp').length>0,true);
        eq(document.querySelector('.cmp').textContent.includes('Sleeper fallback'),true);
        S.tab='news';renderNews();renderNews();
      }
      return counts;
    }""", before)
    print(json.dumps(results), flush=True)
    assert sum(results[k] for k in ('over', 'under', 'push', 'unknown')) == 11555
    assert results['marked'] == 987 and results['legacy'] == 556
    assert results['gainwell'] == ('under' if before else 'unknown')
    if before:
        assert results['inProgress'] >= 13
    else:
        assert [results[k] for k in ('over','under','unknown','finalIncomplete')] == [5415,4597,1543,13]
        assert 'computed PPR 0/6141' in results['ppr'] and 'reported PPR fields 4274/6141' in results['ppr']
        page.wait_for_function("document.querySelector('#main').textContent.includes('News unavailable')")
        page.evaluate("() => {for(let i=0;i<10;i++) {renderLiveParts();renderNews()}}")
        page.wait_for_timeout(150)
        assert len(news) == 1, news
    assert not errors, errors
    ctx.close()


if __name__ == "__main__":
    assert hashlib.sha256((OUT / "data/week.json").read_bytes()).hexdigest() == BOARD
    # Independently distinguish direct PPR coverage from reconstruction.
    board = json.loads((OUT / "data/week.json").read_bytes())
    direct = computed = total = 0
    for player in board["players"]:
        if player["pos"] not in ("WR","RB","TE","QB"):
            continue
        for log in player["log"]:
            total += 1
            computed += log["pts"] is not None
            presence = log["st"]["_presence"]
            original = presence["original_row"]
            if original["stats"].get("pts_ppr") is not None:
                assert (original["player_id"], original["opponent"]) == (player["id"], log["opp"])
                assert (presence["source_context"]["season"], presence["source_context"]["week"]) == (board["season"], log["w"])
                direct += 1
    assert (total, computed, direct) == (6141, 0, 4274)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("NFL_CHROMIUM_PATH", "/usr/bin/chromium"))
        try:
            for old in (True, False):
                check(browser, old)
        finally:
            browser.close()
    print("PASS · isolated Chromium · external traffic blocked")
