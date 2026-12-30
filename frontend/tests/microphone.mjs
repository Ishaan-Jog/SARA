// Explicit opt-in. Only track state and byte count leave this isolated page.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const browser = await chromium.launch(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {channel:"chrome"});
try {
  const page = await browser.newPage({permissions:["microphone"]});
  await page.route("**/*", r=>r.fulfill({contentType:"text/html",body:"<title>Local microphone test</title>"}));
  await page.goto("http://localhost:8765/");
  const metrics = await page.evaluate(async()=>{
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    const track=stream.getAudioTracks()[0];
    const live = track.readyState==="live";
    let bytes=0;
    try {
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = e=>{bytes+=e.data.size;};
      await new Promise((resolve,reject)=>{
        rec.onstop=resolve;
        rec.onerror=reject;
        rec.start();
        setTimeout(()=>rec.stop(),900);
      });
    } finally {stream.getTracks().forEach(t=>t.stop());}
    return {live,bytes,ended:track.readyState==="ended"};
  });
  console.log(metrics);
  assert.ok(metrics.live && metrics.bytes>0 && metrics.ended);
} finally {await browser.close();}
