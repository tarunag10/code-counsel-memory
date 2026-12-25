// Deterministic offline demo. No network, service identity or third-party library.
import {readFile,writeFile} from "node:fs/promises";
import {createHash} from "node:crypto";
const read=name=>readFile(new URL(name,import.meta.url),"utf8");
const [template,contracts,client,demo,workspace,style]=await Promise.all(
  ["index.html","contracts.generated.mjs","client.mjs","demo.mjs","workspace.mjs","workspace.css"].map(read));
const plain=text=>text.replace(/^import .*$/gm,"").replace(/^export /gm,"");
const js = [plain(contracts),
            plain(client.replace(/export function session[\s\S]+?(?=export const label)/,"")),
            plain(demo),plain(workspace).replace('const service=document.documentElement.hasAttribute("data-service");',
            "const service=false;").replace('else start((await import("./demo.mjs")).demo());',"else start(demo());")].join("\n");
if(/<\/script|\bfetch\b|import\(/i.test(js)) throw Error("Unresolved dependency");
const hash=text=>"'sha256-"+createHash("sha256").update(text).digest("base64")+"'";
const html=template.replace("script-src 'self'; style-src 'self'; connect-src 'self'",
  "script-src "+hash(js)+"; style-src "+hash(style)+"; connect-src 'none'")
  .replace('<link rel="stylesheet" href="workspace.css">',()=>"<style>"+style+"</style>")
  .replace('<script type="module" src="workspace.mjs"></script>',()=>'<script type="module">'+js+'</script>')
  .replace("<!doctype html>","<!doctype html>\n<!-- Copyright 2026 Tarun Agarwal. All rights reserved. See repository LICENSE. -->");
await writeFile(new URL("CodeCounsel-Memory.html",import.meta.url),html);
