const {chromium}=require("playwright"),fs=require("fs"),path=require("path"),assert=require("node:assert/strict");
(async()=>{
const b=await chromium.launch({executablePath:process.env.NFL_CHROMIUM_PATH,headless:true});
try{
 for(const width of [390,1280]){
 const page=await b.newPage({viewport:{width,height:844},serviceWorkers:"block"});
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 await page.route("**/*",async r=>{
 const u=new URL(r.request().url());
 if(u.origin!=="https://audit.invalid")return r.abort();
 let p=u.pathname==="/"?"index.html":u.pathname.slice(1);
 if(!/^[\w./-]+$/.test(p)||p.includes(".."))return r.abort();
 let f=p==="data/track_record.json"?path.join(__dirname,"RETAINED_GRADE_V1.json"):path.resolve("output",p);
 if(!fs.existsSync(f))return r.fulfill({status:404,body:""});
 return r.fulfill({path:f});
 });
 await page.goto("https://audit.invalid/#/record");
 await page.locator("details.week[open]").first().waitFor({timeout:15000});
 const w=page.locator("details.week[open]").first(),t=await w.innerText();
 for(const s of ["2026 Week 14","Overs 9-3","Unders 5-6","Leans 225-194","454 issued","419 decided","24 pending game","0 missing outcome","11 DNP","Rudolph u30.5","PENDING"])assert.ok(t.includes(s),s);
 assert.equal(await w.locator(":scope > .glist > .g").count(),24);
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({width,visible:t.slice(0,460),slots:24,errors}));
 await page.close();
 }
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1;});
