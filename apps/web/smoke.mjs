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
    const wait=(ms=60)=>new Promise(resolve=>setTimeout(resolve,ms));
    const until=async(check,label)=>{for(let i=0;i<60;i++){if(check()) return; await wait(50)} throw Error("Timed out: "+label)};
    const visible=node=>node.getClientRects().length>0&&getComputedStyle(node).visibility!=="hidden";
    const labelled=control=>Boolean(control.getAttribute("aria-label")||control.getAttribute("aria-labelledby")||
      (control.closest("label")&&control.closest("label").textContent.trim())||
      (control.id&&document.querySelector('label[for="'+control.id+'"]')));
    const checkLabels=()=>{
      const controls=[...document.querySelectorAll("input,select,textarea")].filter(node=>node.type!=="hidden"&&visible(node));
      for(const control of controls) if(!labelled(control)) throw Error("Unlabelled control: "+control.outerHTML.slice(0,80));
    };
    const checkButtons=()=>{
      for(const node of document.querySelectorAll("button")){
        if(!visible(node)) continue;
        if(!(node.textContent.trim()||node.getAttribute("aria-label"))) throw Error("Unnamed button");
        if(![null,"button","submit"].includes(node.getAttribute("type"))) throw Error("Button type");
      }
    };
    const checkFocusOrder=()=>{
      if(document.querySelector('[tabindex]:not([tabindex="-1"]):not([tabindex="0"])')) throw Error("Positive tabindex");
      const focusable=[...document.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')]
        .filter(visible);
      if(focusable[0]!==document.querySelector(".skip")) throw Error("Skip link is not first in focus order");
      if(!focusable.some(node=>node.id==="matter")) throw Error("Matter selector missing from focus order");
    };
    try{
      await until(()=>document.querySelector("#detail h2")?.textContent.includes("twice"),"queue");
      if(!document.querySelector("header")) throw Error("Header landmark");
      if(!document.querySelector("main#main")) throw Error("Main landmark");
      if(!document.querySelector('nav[aria-label="Workspace"]')) throw Error("Nav label");
      if(document.querySelector(".skip").getAttribute("href")!=="#main") throw Error("Skip link target");
      const status=document.querySelector("#status");
      if(status.getAttribute("role")!=="status"||status.getAttribute("aria-live")!=="polite"||
        status.getAttribute("aria-atomic")!=="true") throw Error("Live region");
      checkLabels();
      checkButtons();
      checkFocusOrder();
      const metaTerms=[...document.querySelectorAll("dl.meta dt")].map(node=>node.textContent);
      for(const term of ["Owner","Your roles","Entity","Translation"]) if(!metaTerms.includes(term)) throw Error("Missing meta "+term);
      const styles=[...document.styleSheets].flatMap(sheet=>{try{return [...sheet.cssRules]}catch(e){return []}});
      if(!styles.some(rule=>rule.cssText.includes("prefers-reduced-motion"))) throw Error("Reduced motion rule");
      if(document.documentElement.scrollWidth>innerWidth) throw Error("Horizontal overflow before interactions");
      const source=document.querySelector(".source");
      source.click();
      await until(()=>document.querySelector("blockquote")?.textContent.includes("twice"),"source excerpt");
      if(source.getAttribute("aria-expanded")!=="true") throw Error("Source aria-expanded open");
      const close=[...document.querySelectorAll("button")].find(node=>node.textContent==="Close excerpt");
      close.click();
      if(document.activeElement!==source) throw Error("Focus did not return to source");
      if(source.getAttribute("aria-expanded")!=="false") throw Error("Source aria-expanded close");
      const rows=[...document.querySelectorAll("#list > button")];
      if(rows.length<2) throw Error("Need two queue rows");
      if(document.querySelectorAll("#list [aria-current]").length!==1) throw Error("aria-current count");
      rows[1].click();
      await until(()=>document.activeElement===document.querySelector("#detail"),"detail focus after row click");
      if(document.querySelectorAll("#list [aria-current]").length!==1) throw Error("aria-current after move");
      if(rows[1].getAttribute("aria-current")!=="true") throw Error("aria-current moved");
      const search=document.querySelector("#search");
      search.querySelector('input[type="search"]').value="renewal";
      search.requestSubmit();
      await until(()=>document.querySelector("#detail h2")?.textContent.includes("renewal"),"renewal search");
      const history=document.querySelector("section.history");
      if(!history) throw Error("History section");
      if(!history.querySelector('select[name="version_a"]')||!history.querySelector('select[name="version_b"]'))
        throw Error("History selectors");
      history.querySelector("form").requestSubmit();
      await until(()=>document.querySelector("section.history table.diff"),"history diff table");
      const table=document.querySelector("section.history table.diff");
      const headers=[...table.querySelectorAll("thead th")].map(node=>node.textContent);
      if(headers.join("|")!=="Field|Version 1|Version 2") throw Error("Diff reading order "+headers);
      const changed=[...table.querySelectorAll("tbody th")].map(node=>node.textContent);
      for(const field of ["Rationale","Review date","Citations","State","Applicability"])
        if(!changed.includes(field)) throw Error("Missing diff field "+field+" have "+changed.join(","));
      if(!document.activeElement.textContent.includes("Changes from version")) throw Error("Diff focus");
      const other=document.querySelector('input[name="other_id"]');
      if(!other) throw Error("Case comparison input");
      other.value="D0";
      other.closest("form").requestSubmit();
      await until(()=>[...document.querySelectorAll("article table.diff")]
        .some(node=>node.querySelector("caption").textContent.includes("Case comparison")),
        "case comparison");
      const second=[...document.querySelectorAll("article table.diff")]
        .find(node=>node.querySelector("caption").textContent.includes("Case comparison"));
      if(!document.activeElement.textContent.includes("Case comparison")) throw Error("Case focus");
      const capture=document.querySelector("#capture");
      capture.click();
      await until(()=>document.querySelector('#detail [name="question"]'),"capture form");
      if(document.activeElement!==document.querySelector('#detail [name="question"]')) throw Error("Question focus");
      if(document.querySelector("#detail form form")) throw Error("Nested form");
      if(!document.querySelector("#detail fieldset legend")) throw Error("Dependency fieldset");
      checkLabels();
      checkButtons();
      checkFocusOrder();
      if(document.documentElement.scrollWidth>innerWidth) throw Error("Horizontal overflow");
      document.documentElement.dataset.passed="ok";
    }catch(error){
      document.documentElement.dataset.error=String(error&&error.message||error);
      throw error;
    }
  `);
  const text=await readFile(file,"utf8");
  res.end(file==="index.html"?text.replace("workspace.mjs","probe.mjs"):text);
});
await new Promise((resolve,reject)=>server.on("error",reject).listen(0,"127.0.0.1",resolve));
try{
  for(const width of [1440,360,320,"portable"]){
    const chrome=process.platform==="darwin"?"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome":"google-chrome";
    const {stdout}=await promisify(execFile)(chrome,["--headless","--user-data-dir="+dir,"--no-first-run","--disable-background-networking","--window-size="+(width==="portable"?1100:width)+",1000","--virtual-time-budget=5000","--dump-dom",width==="portable"?new URL("CodeCounsel-Memory.html",import.meta.url).href:"http://127.0.0.1:"+server.address().port+"/index.html"],{timeout:20000});
    const error=/data-error="([^"]*)"/.exec(stdout);
    assert.ok(width==="portable"?stdout.includes("<h2>Why did we accept twice the fees?</h2>"):stdout.includes('data-passed="ok"'),"Workspace smoke check failed at width "+width+(error?" · "+error[1]:""));
    console.log("Browser passed",width);
  }
} finally {
  server.close();
  await rm(dir,{recursive:true,force:true,maxRetries:3});
}
