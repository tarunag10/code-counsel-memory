// Temporary loopback-only browser test. No profile data or credentials.
import {createServer} from "node:http";
import {readFile,mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import assert from "node:assert/strict";
const dir=await mkdtemp(tmpdir()+"/memory-");
const server=createServer(async(req,res)=>{
  const file=req.url.slice(1);
  if(!["index.html","workspace.mjs","workspace.css","client.mjs","demo.mjs","contracts.generated.mjs","probe.mjs"].includes(file)) return res.writeHead(404).end();
  res.setHeader("Content-Type",file.endsWith(".mjs")?"text/javascript":file.endsWith(".css")?"text/css":"text/html");
  if(file==="probe.mjs") return res.end(`
    import "./workspace.mjs";
    const wait=()=>new Promise(resolve=>setTimeout(resolve,100));
    await wait();
    if(!document.querySelector("#detail h2").textContent.includes("twice")) throw Error();
    document.querySelector(".source").click();
    await wait();
    if(!document.querySelector("blockquote").textContent.includes("twice")) throw Error();
    if(document.documentElement.scrollWidth>innerWidth) throw Error();
    document.querySelector("#capture").click();
    if(!document.querySelector('[name="question"]')) throw Error();
    document.documentElement.dataset.passed="ok";
  `);
  const text=await readFile(file,"utf8");
  res.end(file==="index.html"?text.replace("workspace.mjs","probe.mjs"):text);
});
await new Promise((resolve,reject)=>server.on("error",reject).listen(0,"127.0.0.1",resolve));
try{
  for(const width of [1440,360,"portable"]){
    const chrome=process.platform==="darwin"?"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome":"google-chrome";
    const {stdout}=await promisify(execFile)(chrome,["--headless","--user-data-dir="+dir,"--no-first-run","--disable-background-networking","--window-size="+(width==="portable"?1100:width)+",1000","--virtual-time-budget=3000","--dump-dom",width==="portable"?new URL("CodeCounsel-Memory.html",import.meta.url).href:"http://127.0.0.1:"+server.address().port+"/index.html"],{timeout:20000});
    assert.ok(width==="portable"?stdout.includes("<h2>Why did we accept twice the fees?</h2>"):stdout.includes('data-passed="ok"'),"Workspace smoke check failed at width "+width);
    console.log("Browser passed",width);
  }
} finally {
  server.close();
  await rm(dir,{recursive:true,force:true,maxRetries:3});
}
