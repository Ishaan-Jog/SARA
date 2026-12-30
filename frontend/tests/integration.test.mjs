import {test} from "node:test";
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createInterface} from "node:readline";
import {once} from "node:events";
import {chromium} from "playwright-core";
import {preview} from "vite";

test("Chrome → FastAPI → PostgreSQL, known and skipped PIN", {timeout:120000}, async t => {
  const proc = spawn("docker",["compose","--env-file",".env.docker","run","-T","--build","--rm",
    "tests","python","-m","tests.qa_bridge"],{cwd:"..",stdio:["pipe","pipe","inherit"]});
  const exit = once(proc,"exit");
  let page;
  t.after(async()=>{
    await page?.unrouteAll({behavior:"wait"});
    proc.stdin.end();
    assert.equal((await exit)[0],0);
  });
  const lines=createInterface({input:proc.stdout})[Symbol.asyncIterator]();
  let queue=Promise.resolve();
  function call(data){
    queue=queue.then(async()=>{
      proc.stdin.write(JSON.stringify(data)+"\n");
      while(true){
        const {value,done}=await lines.next();
        assert.ok(!done,"test bridge stopped");
        if(value.startsWith("SARA_QA=")) return JSON.parse(value.slice(8));
      }
    });
    return queue;
  }
  assert.deepEqual(await call({check:true}),[]);
  const server=await preview({preview:{host:"127.0.0.1",port:0,open:false}});
  const base="http://127.0.0.1:"+server.httpServer.address().port;
  t.after(()=>server.close());
  const browser=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:"chrome"});
  t.after(()=>browser.close());
  page=await browser.newPage({serviceWorkers:"block"});
  page.setDefaultTimeout(12000);
  await page.route("**/*",async route=>{
    const req=route.request();
    const url=new URL(req.url());
    if(!["xhr","fetch"].includes(req.resourceType())) return url.origin===base?route.continue():route.abort();
    const headers=Object.fromEntries(Object.entries(req.headers()).filter(([k])=>
      ["authorization","content-type","idempotency-key"].includes(k)));
    const result=await call({path:url.pathname+url.search,method:req.method(),headers,body:req.postData()});
    if(result.status>=400) console.log(req.method(),url.pathname.split("/")[1],result.status);
    await route.fulfill(result);
  });
  await page.goto(base+"/signin");
  const click=name=>page.getByRole("button",{name,exact:true}).first().click();
  await click("New here? Create an account");
  await page.locator("#username").fill("qa_browser");
  await page.locator("#password").fill("synthetic-test-only");
  await click("Create account");
  for(const [index,pin] of ["411033",null].entries()){
    if(index) await page.goto(base+"/report");
    const message = pin ? "Water pipeline leaking in Chinchwad, Pune, 411033." :
      "Water pipeline leaking near the bus stand in Bhokar town.";
    await page.locator("#chat-input").fill(message);
    await click("Send");
    if(!pin) await click("I don't know the PIN code");
    await click("3. Moderate");
    assert.equal((await call({check:true})).length,index);
    await click("Confirm and submit");
    await page.getByText("Your grievance has been registered.").waitFor();
    const rows=await call({check:true});
    assert.equal(rows.length,index+1);
    const row=rows[index];
    assert.deepEqual(row,{id:row.id,pincode:pin,urgency:3,role:"citizen",status:"submitted"});
    await page.getByText("#"+row.id,{exact:true}).waitFor();
    await page.getByRole("link",{name:"Track this complaint"}).click();
    await page.waitForURL(base+"/my/"+row.id);
    await page.locator("main h1").waitFor();
    await page.waitForLoadState("networkidle");
  }
});
