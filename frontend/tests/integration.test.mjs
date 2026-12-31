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
    const result=await call({path:url.pathname+url.search,method:req.method(),headers,body64:(req.postDataBuffer() ?? Buffer.alloc(0)).toString("base64")});
    if(result.status>=400) console.log(req.method(),url.pathname.split("/")[1],result.status);
    await route.fulfill(result);
  });
  await page.goto(base+"/signin");
  const click=name=>page.getByRole("button",{name,exact:true}).first().click();
  await click("New here? Create an account");
  await page.locator("#username").fill("qa_before_rename");
  await page.locator("#full-name").fill("QA Citizen");
  await page.locator("#phone").fill("9000000001");
  await page.locator("#password").fill("synthetic-test-only");
  const preferred = page.locator("#preferred-language");
  assert.equal(await preferred.evaluate(el => el.validity.valueMissing), true);
  await preferred.selectOption("hi");
  await click("Create account");
  await page.locator("#chat-input").waitFor();
  await page.locator("html[lang=hi]").waitFor();
  await page.goto(base+"/profile");
  await page.locator("main select").selectOption("en");
  await page.locator("html[lang=en]").waitFor();
  await page.locator("#full-name").fill("QA Profile");
  await page.locator("#phone").fill("9000000010");
  await page.locator("#username").fill("test_water");
  await click("Save changes");
  await page.getByText("That username is taken. Choose another.").waitFor();
  await page.locator("#username").fill("qa_browser");
  await page.locator("#email").fill("profile@example.org");
  await click("Save changes");
  await page.getByText("Profile saved.").waitFor();
  await page.reload();
  assert.equal(await page.locator("#full-name").inputValue(),"QA Profile");
  assert.equal(await page.locator("#username").inputValue(),"qa_browser");
  assert.equal(await page.locator("#phone").inputValue(),"9000000010");
  assert.equal(await page.locator("#email").inputValue(),"profile@example.org");
  const png = await page.evaluate(() => document.createElement("canvas").toDataURL("image/png").split(",")[1]);
  await page.locator('main input[type=file]').setInputFiles({name:"test.png",mimeType:"image/png",buffer:Buffer.from(png,"base64")});
  await page.getByRole("img",{name:"Profile picture"}).waitFor();
  await page.locator('main input[type=file]').setInputFiles({name:"invalid.svg",mimeType:"image/svg+xml",buffer:Buffer.from("<svg/>")});
  await page.getByText("Choose a still JPEG, PNG or WebP image no larger than 16 megapixels.",{exact:true}).waitFor();
  await page.locator('main input[type=file]').setInputFiles({
    name:"large.png",mimeType:"image/png",buffer:Buffer.alloc(3*1024*1024+1)
  });
  await page.getByText("This image is larger than the 3 MB limit.",{exact:true}).waitFor();
  await page.reload();
  await page.getByRole("img",{name:"Profile picture"}).waitFor();
  await click("Remove photo");
  await page.getByRole("img",{name:"Profile picture"}).waitFor({state:"detached"});
  const reports = [
    ["en","411033","Water pipeline leaking in Chinchwad, Pune, 411033.","Send","Moderate","Confirm and submit","Your grievance has been registered.","Track this complaint",null],
    ["en",null,"Water pipeline leaking near the bus stand in Bhokar town.","Send","Moderate","Confirm and submit","Your grievance has been registered.","Track this complaint",null],
    ["en","411033","पानी की पाइपलाइन फट गई है, चिंचवड, पुणे, ४११०३३","Send","Moderate","Confirm and submit","Your grievance has been registered.","Track this complaint",["Chinchwad","Pune"]],
    ["en","411033","Water pipeline is leaking.","Send","Moderate","Confirm and submit","Your grievance has been registered.","Track this complaint",["Shivaji Nagar","Haveli"],"शिवाजी नगर, हवेली, ४११०३३"],
    ["mr","411033","पाण्याची पाईपलाईन फुटली आहे, चिंचवड, पुणे, ४११ ०३३","पाठवा","मध्यम","खात्री करा आणि पाठवा","तुमची तक्रार नोंदवली गेली आहे.","ही तक्रार पहा",["Chinchwad","Pune"]]
  ];
  for(const [index,[lang,pin,message,send,level,confirm,success,track,places,reply]] of reports.entries()){
    if (lang === "mr") {
      await page.goto(base+"/profile");
      await page.locator("main select").selectOption(lang);
      await page.locator("html[lang=mr]").waitFor();
      await page.evaluate(()=>localStorage.setItem("sara.lang","hi"));
    }
    await page.goto(base+"/report");
    await page.locator("#chat-input").fill(message);
    assert.equal(await page.locator("html").getAttribute("lang"),lang);
    await click(send);
    if(reply){
      await page.getByText("Which locality or landmark is it near?",{exact:true}).waitFor();
      await page.locator("#chat-input").fill(reply);
      await click(send);
    }
    if(places){
      for(const place of places) await page.locator("#understood").getByText(place,{exact:true}).waitFor();
    }
    if(!pin) await click("I don't know the PIN code");
    await click("3. "+level);
    assert.equal((await call({check:true})).length,index);
    await click(confirm);
    await page.getByText(success).waitFor();
    const rows=await call({check:true});
    assert.equal(rows.length,index+1);
    const row=rows[index];
    assert.equal(row.description,message);
    if(places) assert.deepEqual([row.locality,row.taluka],places);
    assert.deepEqual([row.pincode,row.urgency,row.role,row.status],[pin,3,"citizen","submitted"]);
    await page.getByText("#"+row.id,{exact:true}).waitFor();
    await page.getByRole("link",{name:track}).click();
    await page.waitForURL(base+"/my/"+row.id);
    await page.locator("main h1").waitFor();
    await page.waitForLoadState("networkidle");
  }
});
