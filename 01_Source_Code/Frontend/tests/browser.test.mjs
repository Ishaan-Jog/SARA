/** Built React app, isolated browser contexts. Only static assets reach the preview server. */
import {test, before, after} from "node:test";
import assert from "node:assert/strict";
import {chromium} from "playwright-core";
import {preview} from "vite";
import {createRequire} from "node:module";

async function checkAccess(page) {
  await page.addScriptTag({path:createRequire(import.meta.url).resolve("axe-core/axe.min.js")});
  const issues = await page.evaluate(async()=>{
    const {violations} = await window.axe.run(document, {runOnly:{type:"tag",
      values:["wcag2a","wcag2aa","wcag21a","wcag21aa","wcag22aa"]}});
    return violations.map(v=>[v.id,v.nodes.length,v.nodes[0].target,v.nodes[0].failureSummary]);
  });
  assert.deepEqual(issues,[]);
}

let server, browser, base;
before(async () => {
  browser = await chromium.launch(process.env.CHROME_PATH
    ? {executablePath:process.env.CHROME_PATH} : {channel:"chrome"});
  server = await preview({preview:{host:"127.0.0.1",port:0,open:false}});
  base = "http://127.0.0.1:" + server.httpServer.address().port;
});
after(async () => {
  await browser?.close();
  await server?.close();
});

async function open(t, path, role, handle = () => null, lang = "en", width = 1366) {
  const page = await browser.newPage({viewport:{width,height:850}, serviceWorkers:"block"});
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  t.after(async () => { await page.close(); assert.deepEqual(errors, []); });
  page.setDefaultTimeout(10000);
  page.setDefaultNavigationTimeout(30000);
  await page.addInitScript(({role,lang}) => {
    if (role) sessionStorage.setItem("sara.token","synthetic-session");
    localStorage.setItem("sara.lang",lang);
  },{role,lang});
  await page.route("**/*", async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin === base && !["xhr","fetch"].includes(req.resourceType())) return route.continue();
    const p = url.pathname;
    const json = p === "/auth/me" && role ? {id:1,username:"qa",role,department_id:role==="officer"?1:null}
      : p === "/categories" ? [{id:1,code:"C003",name:"Water leakage",department_id:1}]
      : p === "/departments" ? [{id:1,name:"Water"}] : null;
    const result = json ? {json} : handle(p, req);
    if (result === "offline") return route.abort();
    return route.fulfill(result || {status:503,json:{detail:"Synthetic outage"}});
  });
  await page.goto(base+path,{waitUntil:"networkidle"});
  return page;
}

for (const role of ["admin", "officer"]) test("profile contact visibility " + role, async t => {
  const row = {id: 31, title: "Example leak", category_code: "C003", department: "Water",
    location: {locality: "Pune", taluka: "Haveli"}, urgency: 3, status: "Assigned",
    created_at: "2026-12-31T10:00:00Z", citizen: {id: 611, name: "Synthetic Citizen", phone: "9000000011"}};
  const page = await open(t, "/staff/grievances", role, path => path === "/complaints" ? {json:[row]} : null);
  await page.getByText(row.title).waitFor();
  const content = await page.locator("main").innerText();
  for (const part of ["#611", row.citizen.name, row.citizen.phone]) assert.equal(content.includes(part), role === "admin");
});

for (const [role,path,width,label] of [
  ["citizen","/my",1366,"Citizen"], ["citizen","/report",360,"Citizen"],
  ["admin","/staff",1366,"Administrator"], ["officer","/staff/grievances",360,"Officer · Water"],
]) test("account menu "+role+" "+width, async t => {
  const page = await open(t,path,role,undefined,"en",width);
  const trigger = page.getByRole("button",{name:"Account menu"});
  const panel = page.getByRole("group",{name:"Account menu"});
  assert.equal(await trigger.count(),1);
  assert.equal(await page.getByRole("button",{name:"Sign out"}).count(),0);
  if(width===360) await page.getByRole("button",{name:"Menu",exact:true}).click();
  await trigger.click();
  await panel.getByText("qa",{exact:true}).waitFor();
  await panel.getByText(label,{exact:true}).waitFor();
  const box = await panel.boundingBox();
  assert.ok(box.x>=0 && box.x+box.width<=width);
  assert.equal(await trigger.getAttribute("aria-expanded"),"true");
  await checkAccess(page);
  await page.keyboard.press("Tab");
  assert.ok(await panel.getByRole("link",{name:"Edit profile"}).evaluate(el=>document.activeElement===el));
  await page.keyboard.press("Escape");
  assert.equal(await trigger.getAttribute("aria-expanded"),"false");
  assert.ok(await trigger.evaluate(el=>document.activeElement===el));
  await trigger.click();
  await page.mouse.click(2,250);
  await panel.waitFor({state:"hidden"});
  await trigger.click();
  await panel.getByRole("link",{name:"Edit profile"}).click();
  await page.waitForURL(base+"/profile");
  await panel.waitFor({state:"hidden"});
  await trigger.click();
  await panel.getByRole("button",{name:"Sign out"}).click();
  await page.waitForURL(base+"/signin");
  assert.equal(await page.evaluate(()=>sessionStorage.getItem("sara.token")),null);
  assert.equal(await trigger.count(),0);
});

const staff = ["","/grievances","/grievances/1","/review","/sla","/duplicates","/agents",
  "/outbox","/evidence","/hotspots","/followups","/policy","/security"].map(p=>"/staff"+p);
for (const path of ["/","/help","/signin","/profile","/report","/my","/my/1",...staff]) {
  test("mount with unavailable data "+path, async t => {
    const role = path.startsWith("/staff") ? "admin" : "citizen";
    const page = await open(t,path,path==="/signin"?null:role);
    assert.equal(new URL(page.url()).pathname,path);
    assert.ok((await page.locator("main").innerText()).trim().length>5);
    await checkAccess(page);
  });
}

test("impact map handles empty data and a partial API outage", async t => {
  const page = await open(t, "/staff/hotspots", "admin", path => path === "/hotspots"
    ? {json:{as_of:"2026-12-31T00:00:00Z",lookback_days:365,same_incident_days:7,
      min_return_days:30,link_days:365,count:0,hotspots:[]}}
    : null);
  await page.getByText(/Could not load map data:/).waitFor();
  await page.getByRole("button",{name:"Show all areas"}).click();
});

for (const [role,path,expected] of [
  [null,"/profile","/signin"], [null,"/report","/signin"], [null,"/staff","/signin"], ["citizen","/staff/security","/"],
  ["officer","/staff/policy","/staff"], ["admin","/report","/staff"], [null,"/missing","/"],
]) test("redirect "+role+" "+path, async t => {
  const page = await open(t,path,role);
  assert.equal(new URL(page.url()).pathname,expected);
});

for (const [lang,title] of [["mr","तक्रार नोंदवा"],["hi","शिकायत दर्ज करें"]]) {
  test("mobile "+lang, async t => {
    const page = await open(t,"/report","citizen",undefined,lang,360);
    assert.equal(await page.locator("main h1").first().innerText(),title);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await checkAccess(page);
  });
}

test("login rejects invalid session and permits correction", async t => {
  let attempts = 0;
  const page = await open(t,"/signin",null,(path) => {
    if(path==="/auth/login") return ++attempts===1 ? {status:401,json:{detail:"Check login"}} : {json:{access_token:"mock"}};
    if(path==="/auth/me") return {json:{id:1,role:"citizen",username:"qa"}};
  });
  await page.locator("#username").fill("QA_citizen");
  assert.equal(await page.locator("#username").inputValue(),"qa_citizen");
  await page.locator("#password").fill("synthetic-password");
  await page.locator("form button[type=submit]").click();
  await page.getByText("Check login").waitFor();
  assert.equal(await page.evaluate(()=>sessionStorage.getItem("sara.token")),null);
  await page.locator("form button[type=submit]").click();
  await page.locator("#chat-input").waitFor();
  assert.equal(attempts,2);
});

test("receiving officer can complete delegated work without opening a complaint", async t => {
  const requests = [];
  let completed = false;
  const page = await open(t, "/staff/grievances", "officer", (path, req) => {
    requests.push(path);
    if (path === "/complaints") return {json: []};
    if (path === "/tasks/delegated") return {json: completed ? [] : [47]};
    if (path === "/complaints/47/tasks") {
      return {json:{can_create:false, editable:completed ? [] : [12], tasks:[
        {id:12, department_id:1, title:"Inspect pump", status:completed?"done":"ready",
         required:true, blocked_by_task_ids:[], transfers:[]},
        {id:13, department_id:1, title:"Escalated repair", status:"escalated",
         required:true, loop_flagged:true, blocked_by_task_ids:[], transfers:[]},
      ]}};
    }
    if (path === "/tasks/12/status" && req.method() === "PATCH" && req.postDataJSON().status === "done") {
      completed = true;
      return {json:{id:12,status:"done"}};
    }
  });
  await page.locator("#delegated-case").selectOption("47");
  await page.getByText("Inspect pump").waitFor();
  assert.equal(await page.getByRole("button",{name:"Add task"}).count(),0);
  await page.getByRole("button",{name:"Mark done",exact:true}).click();
  await page.locator("#delegated-case").waitFor({state:"detached"});
  assert.ok(completed);
  assert.ok(!requests.includes("/complaints/47"));
});

test("administrator filters security events",async t=>{
  const page=await open(t,"/staff/security","admin",(path,req)=>{
    if(path!=="/security/events") return;
    const severity=new URL(req.url()).searchParams.get("severity");
    return {json:[{id:1,created_at:"2026-12-30T00:00:00Z",severity:severity||"low",
      reason_code:severity?"FILTERED_EVENT":"INITIAL_EVENT",source:"TEST",decision:"BLOCK_ACTION"}]};
  });
  await page.getByText("Initial event").waitFor();
  await page.locator("#sev").selectOption("high");
  await page.getByText("Filtered event").waitFor();
  assert.equal(await page.getByText("Initial event").count(),0);
});

test("session expiry clears token and redirects", async t=>{
  const page=await open(t,"/staff/security","admin",()=>({status:401,json:{detail:"Expired"}}));
  await page.locator("#username").waitFor();
  assert.equal(await page.evaluate(()=>sessionStorage.getItem("sara.token")),null);
});

for (const mode of ["skip","offline","validation","edit"]) test("report "+mode, async t => {
  const posts = [], turns = [];
  const location = {locality:"Chinchwad",taluka:"Pune",pincode:mode==="skip"?null:"411033"};
  const draft = {category_code:"C003",title:"Water leakage",description:"A pipeline is leaking.",
    language:"english",location,urgency:3};
  const handler = (path,req) => {
    if (path==="/intake/extract") {
      turns.push(req.postDataJSON().text);
      if (turns.length===1) return {status:422,json:{detail:{code:"NEEDS_DETAILS"}}};
      return {json:{draft,report_id:"synthetic-preview",requires_review:false,missing_fields:[]}};
    }
    if (path.endsWith("/submit")) {
      posts.push([path,req.headers()["idempotency-key"]]);
      if (posts.length===1 && mode==="offline") return "offline";
      if (posts.length===1 && mode==="validation") return {status:422,json:{detail:"Check test fields"}};
      return {status:201,json:{...draft,id:741,department:"Water",status:"Pending",created_at:"2026-12-30T00:00:00Z"}};
    }
    if (path.startsWith("/drafts")) return {json:{status:"draft"}};
  };
  const page = await open(t,"/report","citizen",handler);
  const click = name => page.getByRole("button",{name,exact:true}).first().click();
  const say = async msg => {await page.locator("#chat-input").fill(msg); await click("Send");};
  await say("Can I report something?");
  await page.getByText(/What happened, and where/).waitFor();
  const msg = "Water leaking in Chinchwad, Pune <b>synthetic</b>";
  await say(msg);
  if(mode==="skip") await click("I don't know the PIN code");
  await click("3. Moderate");
  if(mode==="skip") await checkAccess(page);
  assert.equal(await page.locator("b").filter({hasText:"synthetic"}).count(),0);
  assert.equal(turns[1],msg);
  assert.equal(posts.length,0);
  if(mode==="edit"){
    await click("Edit details");
    await page.locator("#e-pin").fill("000000");
    await click("Use these details");
    assert.equal(await page.locator("#e-pin").evaluate(el=>el.validity.valid),false);
    await page.locator("#e-pin").fill("411034");
    await click("Use these details");
    await page.getByText("411034",{exact:true}).waitFor();
  }
  await click("Confirm and submit");
  if(mode==="validation"){
    await page.getByText("Check test fields").waitFor();
    await click("Confirm and submit");
  }
  if(mode==="offline"){
    await click("Try now");
    await page.getByText("#741",{exact:true}).waitFor();
    assert.ok(posts[0][1]);
    assert.deepEqual(posts[0],posts[1]);
  }
  await page.getByText("#741",{exact:true}).waitFor();
  assert.equal(posts.length,["skip","edit"].includes(mode)?1:2);
  assert.equal(await page.evaluate(()=>localStorage.getItem("sara.pending.id:1")),"[]");
});

test("keyboard skip link and reduced motion", async t=>{
  const page=await open(t,"/report","citizen");
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.evaluate(()=>{
    const scroll=Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView=function(options){
      window.scrollMode=options?.behavior;
      scroll.call(this,options);
    };
  });
  await page.keyboard.press("Tab");
  assert.equal(await page.locator(":focus").getAttribute("href"),"#main");
  await page.keyboard.press("Enter");
  await page.waitForURL(base+"/report#main");
  await page.keyboard.press("Tab");
  assert.ok(await page.locator("main :focus").count());
  assert.notEqual(await page.locator(":focus").evaluate(el=>getComputedStyle(el).outlineStyle),"none");
  await page.locator("#chat-input").fill("Water leaking near school");
  await page.getByRole("button",{name:"Send",exact:true}).click();
  await page.waitForFunction(()=>window.scrollMode==="instant");
});

for(const mode of ["record","denied","leave","pending","constructor-error"]){
  test("microphone "+mode,async t=>{
    let uploads=0;
    const page=await open(t,"/report","citizen",(path,req)=>{
      if(path==="/intake/transcribe"){
        uploads++;
        return req.postDataBuffer().length>500 ? {json:{text:"Synthetic water report"}} : {status:422,json:{detail:"Empty audio"}};
      }
    });
    await page.evaluate(mode=>{
      navigator.mediaDevices.getUserMedia=async()=>{
        if(mode==="denied") throw new DOMException("Denied","NotAllowedError");
        const ctx=new AudioContext();
        const tone=ctx.createOscillator(), destination=ctx.createMediaStreamDestination();
        tone.connect(destination);
        tone.start();
        window.testTrack=destination.stream.getAudioTracks()[0];
        if(mode==="pending") await new Promise(r=>window.allowMic=r);
        return destination.stream;
      };
      if(mode==="constructor-error") MediaRecorder.isTypeSupported=()=>{throw new Error("codec unavailable");};
    },mode);
    await page.getByRole("button",{name:"Speak",exact:true}).click();
    if(mode==="record"){
      const stop=page.getByRole("button",{name:"Stop recording"});
      await stop.waitFor();
      await page.waitForTimeout(500);
      await stop.click();
      await page.waitForFunction(()=>document.querySelector("#chat-input").value==="Synthetic water report");
      assert.ok(await page.locator("#chat-input").isEditable());
    }else if(mode==="denied" || mode==="constructor-error"){
      await page.getByText(/cannot use your microphone/).waitFor();
      assert.ok(await page.locator("#chat-input").isEditable());
    }else{
      if(mode==="leave") await page.getByRole("button",{name:"Stop recording"}).waitFor();
      await page.locator("a[href='/help']").first().click();
      await page.waitForURL(base+"/help");
      await page.locator("#chat-input").waitFor({state:"detached"});
      if(mode==="pending") await page.evaluate(()=>window.allowMic());
    }
    if(mode!=="denied") await page.waitForFunction(()=>window.testTrack.readyState==="ended");
    assert.equal(uploads,mode==="record"?1:0);
  });
}
