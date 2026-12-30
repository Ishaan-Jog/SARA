/** Built React app, isolated browser contexts. Only static assets reach the preview server. */
import {test, before, after} from "node:test";
import assert from "node:assert/strict";
import {chromium} from "playwright-core";
import {preview} from "vite";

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

const staff = ["","/grievances","/grievances/1","/review","/sla","/duplicates","/agents",
  "/outbox","/evidence","/hotspots","/followups","/policy","/security"].map(p=>"/staff"+p);
for (const path of ["/","/help","/signin","/report","/my","/my/1",...staff]) {
  test("mount with unavailable data "+path, async t => {
    const role = path.startsWith("/staff") ? "admin" : "citizen";
    const page = await open(t,path,path==="/signin"?null:role);
    assert.equal(new URL(page.url()).pathname,path);
    assert.ok((await page.locator("main").innerText()).trim().length>5);
  });
}

for (const [role,path,expected] of [
  [null,"/report","/signin"], [null,"/staff","/signin"], ["citizen","/staff/security","/"],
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
  assert.equal(await page.evaluate(()=>localStorage.getItem("sara.pending.qa")),"[]");
});
