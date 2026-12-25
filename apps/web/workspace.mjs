import {session, draft, actions, label, failure, compareVersions} from "./client.mjs";

const $=id=>document.getElementById(id);
const service=document.documentElement.hasAttribute("data-service");
const list=$("list"), detail=$("detail"), matter=$("matter"), status=$("status");
const query=$("search").querySelector("input");
const logout=service && "BroadcastChannel" in window ? new BroadcastChannel("ccm-test-logout"):null;
let api, user, current, generation=0, dirty=false, busy=false, rows=[], nodeSeq=0;

function el(tag,...children){
  const item=document.createElement(tag);
  item.append(...children);
  if(["p","blockquote","strong","span","dd","td"].includes(tag)) item.dir="auto";
  return item;
}
function button(text,fn,style=""){
  const node=el("button",text);
  node.className=style;
  node.type="button";
  node.onclick=fn;
  return node;
}
function field(form,title,name,type="text",optional=false,value=""){
  const input=el(type==="area"?"textarea":"input");
  if(type!=="area") input.type=type;
  input.required=!optional;
  input.name=name;
  input.autocomplete="off";
  input.value=value??"";
  form.append(el("label",title,input));
  return input;
}
function select(labelText,name,options,value="",optional=false){
  const node=el("select");
  node.name=name;
  node.required=!optional;
  for(const [text,key] of options) node.append(new Option(text,key));
  if(value) node.value=value;
  return el("label",labelText,node);
}
function guard(){
  return !busy && (!dirty||confirm("Discard unsaved changes?"));
}
function reset(){
  generation++;
  api?.end();
  user=current=api=null;
  rows=[];
  dirty=busy=false;
  $("search").reset();
  for(const node of [matter,list,detail,status,$("scope"),$("auth")]) node.replaceChildren();
  $("identity").textContent=service?"Test service":"Synthetic demo";
  $("work").hidden=true;
  $("auth").hidden=false;
  $("exit").hidden=true;
}
function exit(){
  reset();
  if(!service){
    $("auth").append(button("Restart synthetic demo",()=>location.reload()));
    return;
  }
  const form=el("form",el("h2","Connect to the test service"),el("p","Use a short-lived synthetic access token on this origin only."));
  const token=field(form,"Access token","token","password");
  form.append(el("button","Connect"));
  form.onsubmit=e=>{
    e.preventDefault();
    if(!window.isSecureContext){status.textContent="Use HTTPS or localhost."; return}
    const client=session(token.value);
    token.value="";
    start(client);
  };
  $("auth").append(form);
}
if(logout) logout.onmessage=exit;
$("exit").onclick=()=>{if(guard()){logout?.postMessage("logout");exit()}};
window.addEventListener("pagehide",exit);
window.addEventListener("beforeunload",e=>{if(dirty||busy){e.preventDefault();e.returnValue=true}});

async function run(fn,writing=false){
  const n=++generation;
  status.replaceChildren();
  const check=()=>{if(n!==generation) throw new DOMException("Cancelled","AbortError")};
  const call=async (...args)=>{
    check();
    const result=await api.call(current.id,...args);
    check();
    return result;
  };
  if(writing) busy=true;
  try{await fn(call,check)}
  catch(e){
    if(n!==generation) return;
    if(!current||[401,403].includes(e.status)) exit();
    else if(!writing||![422,428].includes(e.status)){
      list.replaceChildren();
      detail.replaceChildren();
      dirty=false;
    }
    status.textContent=e.status?e.message:failure(503).message;
    status.focus();
  }finally{if(n===generation) busy=false}
}
function start(client){
  reset();
  api=client;
  $("auth").hidden=true;
  run(async(_,check)=>{
    const me=await api.me();
    check();
    user=me;
    $("work").hidden=false;
    $("exit").hidden=false;
    $("hybrid").hidden=!service;
    for(const m of me.matters) matter.add(new Option(m.title,m.id));
    if(!me.matters.length){
      $("work").hidden=true;
      status.textContent="No matters available.";
      return;
    }
    switchMatter();
  });
}
function switchMatter(){
  if(!guard()){matter.value=current.id;return}
  dirty=false;
  current=user.matters.find(m=>m.id===matter.value);
  $("scope").textContent="Synthetic records only · "+user.member_id+" · Roles: "+current.roles.join(", ");
  $("capture").hidden=!current.roles.includes("editor");
  $("search").reset();
  browse("queue",{});
}
matter.onchange=switchMatter;
$("queue").onclick=()=>{if(guard()) browse("queue",{})};
$("search").onsubmit=e=>{
  e.preventDefault();
  if(!guard()||!query.value.trim()) return;
  const b={query:query.value.trim(),mode:$("mode").value};
  if(service&&$("hybrid").querySelector("input").checked) b.retrieval="hybrid";
  browse("search",b);
};

function browse(action,b){
  dirty=false;
  list.replaceChildren(el("p","Loading…"));
  detail.replaceChildren();
  run(async call=>{
    const {items,next_cursor}=await call(action,b);
    rows=items;
    list.replaceChildren(el("h2",action==="queue"?"Review queue":"Search results"),
      el("p",items.length?items.length+" shown"+(next_cursor?" · More available":""):"No matching decisions available in this view"));
    for(const row of items){
      const node=button("",()=>{if(guard()) open(row,node,true,b.mode==="history")});
      node.append(el("strong",row.question),el("small",row.jurisdictions.join(", ")+" · "+row.language+" · Review "+row.review_on),
        Object.assign(el("span",row.state+" · "+label(row.applicability)),{className:"tag"}));
      list.append(node);
    }
    if(next_cursor) list.append(button("Next page",()=>{if(guard()) browse(action,{...b,cursor:next_cursor})}));
    if(items.length) open(items[0],list.querySelector("button"),false,b.mode==="history");
    else detail.append(el("p","Search another term or choose a different status."));
  });
}

async function loadHistory(call,id){
  const versions=[];
  let cursor=null;
  do{
    const result=await call("history",cursor?{id,cursor}:{id});
    versions.push(...result.items);
    cursor=result.next_cursor;
  }while(cursor);
  return versions;
}

function diffTable(before,after,title,leftLabel,rightLabel){
  const changes=compareVersions(before,after);
  const section=el("section");
  section.className="compare-result";
  const heading=el("h4",title);
  heading.id="compare-title-"+(++nodeSeq);
  heading.tabIndex=-1;
  section.setAttribute("aria-labelledby",heading.id);
  section.append(heading);
  if(!changes.length){
    section.append(el("p","No differences in the compared fields."));
    return {section,heading};
  }
  const table=el("table");
  table.className="diff";
  table.append(el("caption",title));
  const head=el("tr",el("th","Field"),el("th",leftLabel),el("th",rightLabel));
  for(const cell of head.children) cell.scope="col";
  const body=el("tbody");
  for(const row of changes){
    const tr=el("tr",el("th",row.label),el("td",row.before),el("td",row.after));
    tr.querySelector("th").scope="row";
    body.append(tr);
  }
  table.append(el("thead",head),body);
  const wrap=el("div",table);
  wrap.className="diff-wrap";
  wrap.tabIndex=0;
  wrap.setAttribute("role","group");
  wrap.setAttribute("aria-label",title+" changed fields table");
  section.append(wrap);
  return {section,heading};
}

function versionLabel(v){
  return "Version "+v.number+" · "+v.state+" · "+label(v.applicability);
}

function renderHistory(versions){
  const section=el("section");
  section.className="history";
  const heading=el("h3","Version history");
  heading.id="history-title-"+(++nodeSeq);
  section.setAttribute("aria-labelledby",heading.id);
  section.append(heading,el("p","Read only. Compare any two authorised versions field by field; citations, dates, state and applicability come from the service."));
  if(!versions.length){
    section.append(el("p","No visible versions."));
    return section;
  }
  const ordered=el("ol");
  for(const version of versions){
    ordered.append(el("li",versionLabel(version)+" · Recorded "+version.recorded_at));
  }
  section.append(ordered);
  if(versions.length<2){
    section.append(el("p","Only one version is available to compare."));
    return section;
  }
  const form=el("form");
  form.className="compare-form";
  const options=versions.map(v=>[versionLabel(v),v.version_id]);
  const before=select("Version A (base)","version_a",options,versions[1].version_id);
  const after=select("Version B (compare)","version_b",options,versions[0].version_id);
  const output=el("div");
  const trigger=el("button","Compare versions");
  trigger.className="primary";
  form.append(before,after,trigger);
  form.onsubmit=e=>{
    e.preventDefault();
    const a=versions.find(v=>v.version_id===form.elements.version_a.value);
    const b=versions.find(v=>v.version_id===form.elements.version_b.value);
    if(!a||!b) return;
    const result=diffTable(a,b,"Changes from version "+a.number+" to version "+b.number,
      "Version "+a.number,"Version "+b.number);
    output.replaceChildren(result.section);
    result.heading.focus();
  };
  section.append(form,output);
  return section;
}

function caseCompareForm(id,currentVersion){
  const form=el("form");
  form.className="compare-form";
  const heading=el("h3","Compare with another decision");
  const input=field(form,"Decision ID to compare","other_id");
  const optionsId="decision-options-"+(++nodeSeq);
  input.setAttribute("list",optionsId);
  const datalist=el("datalist");
  datalist.id=optionsId;
  for(const row of rows){
    if(row.decision_id===id) continue;
    datalist.append(new Option(row.question,row.decision_id));
  }
  const output=el("div");
  const trigger=el("button","Compare decisions");
  form.append(datalist,trigger,output);
  form.onsubmit=e=>{
    e.preventDefault();
    const other=input.value.trim();
    if(!other||busy) return;
    run(async call=>{
      const record=await call("detail",{id:other});
      const otherVersion=record.published||record.working;
      if(!otherVersion) throw failure(404);
      const result=diffTable(currentVersion,otherVersion,
        "Case comparison: this decision and "+other,"This decision","Other decision");
      output.replaceChildren(result.section);
      result.heading.focus();
    });
  };
  return el("section",heading,form);
}

function renderMeta(v){
  const meta=el("dl");
  meta.className="meta";
  const add=(term,value)=>{
    meta.append(el("dt",term),el("dd",value));
  };
  add("Lifecycle and applicability",v.state+" · "+label(v.applicability));
  add("Entity",v.entity??"Not recorded");
  add("Jurisdictions",v.jurisdictions.join(", "));
  add("Language",v.language);
  add("Translation",v.translation?
    v.translation.language+": "+v.translation.text+" (reviewed by "+v.translation.reviewer_id+")":
    "Not recorded");
  add("Owner",v.owner_id);
  add("Author",v.author_id);
  add("Your roles",current?.roles.join(", ")??"");
  add("Effective date",v.effective_on);
  add("Review date",v.review_on);
  add("Expiry date",v.expires_on??"None");
  return meta;
}

function render(v){
  detail.append(el("h2",v.question),el("p",v.state+" · "+label(v.applicability)),
    Object.assign(el("div",el("strong","Outcome"),el("span",v.outcome)),{className:"outcome"}),
    el("h3","Rationale"),el("p",v.rationale),el("h3","Assumptions"),el("p",v.assumptions.join(" · ")),
    el("h3","Scope"),renderMeta(v),el("h3","Sources"));
  if(v.alternatives.length){
    detail.append(el("h4","Alternatives considered"),el("p",v.alternatives.join(" · ")));
  }
  for(const c of v.citations){
    const panel=el("div");
    panel.tabIndex=-1;
    const panelId="excerpt-"+(++nodeSeq);
    panel.id=panelId;
    panel.setAttribute("role","region");
    panel.setAttribute("aria-label","Excerpt supporting "+c.supports);
    const link=button(c.supports+" · "+c.explanation,()=>{
      if(busy) return;
      panel.replaceChildren();
      link.setAttribute("aria-expanded","true");
      run(async call=>{
        const e=await call("get_evidence",{id:c.evidence_id});
        panel.append(el("blockquote",e.quote),el("small",e.label+" · "+e.locator+" · Version "+e.source_version+" · "+e.provenance),
          button("Close excerpt",()=>{panel.replaceChildren();link.setAttribute("aria-expanded","false");link.focus()}));
        panel.focus();
      });
    },"source");
    link.setAttribute("aria-expanded","false");
    link.setAttribute("aria-controls",panelId);
    detail.append(link,panel);
  }
  const timeline=el("details",el("summary","Version "+v.number+" · Decision history"));
  for(const e of v.events) timeline.append(el("p",e.recorded_at+" · "+e.actor_id+" · "+e.action+" · "+e.reason));
  detail.append(timeline);
}

function citationFor(version,supports){
  return version.citations.find(c=>c.supports===supports)||{evidence_id:"",explanation:""};
}
function prefillVersion(v){
  const outcome=citationFor(v,"outcome"), rationale=citationFor(v,"rationale"),
    assumption=citationFor(v,"assumption");
  return {
    question:v.question,entity:v.entity??"",jurisdictions:v.jurisdictions.join(", "),
    language:v.language,assumptions:v.assumptions.join("\n"),
    alternatives:(v.alternatives||[]).join("\n"),outcome:v.outcome,rationale:v.rationale,
    effective_on:v.effective_on,review_on:v.review_on,expires_on:v.expires_on??"",
    owner_id:v.owner_id,translation_language:v.translation?.language??"",
    translation_text:v.translation?.text??"",
    translation_reviewer_id:v.translation?.reviewer_id??"",
    outcome_id:outcome.evidence_id,outcome_note:outcome.explanation,
    rationale_id:rationale.evidence_id,rationale_note:rationale.explanation,
    assumption_id:assumption.evidence_id,assumption_note:assumption.explanation,
    dependencies:(v.dependencies||[]).map(d=>d.dependency_id+":"+d.observed_revision).join("\n")
  };
}

function decisionForm(prefill,submitLabel,reasonLabel,onSubmit){
  const form=el("form",el("h2",reasonLabel?"New revision":"Question and scope"));
  if(reasonLabel){
    form.append(el("p","Based on the selected version. The service validates the base revision and keeps history."));
    field(form,reasonLabel,"reason", "text", false);
  }
  for(const [key,title,type,optional] of [
    ["question","Question"],["entity","Entity (optional)","text",true],
    ["jurisdictions","Jurisdiction codes, e.g. GB-ENG"],["language","Language code, e.g. en"],
    ["assumptions","Assumptions and limitations","area"],
    ["alternatives","Alternatives considered (optional)","area",true],
    ["outcome","Outcome","area"],["rationale","Commercial reason","area"],
    ["effective_on","Effective date","date"],["review_on","Review date","date"],
    ["expires_on","Expiry date (optional)","date",true],
    ["owner_id","Owner member ID (optional, defaults to you)","text",true]]){
    field(form,title,key,type,optional,prefill[key]??"");
  }
  form.append(el("h3","Translation (optional)"));
  field(form,"Translation language code","translation_language","text",true,prefill.translation_language??"");
  field(form,"Translation text","translation_text","area",true,prefill.translation_text??"");
  field(form,"Translation reviewer ID","translation_reviewer_id","text",true,prefill.translation_reviewer_id??"");
  form.append(el("h3","Evidence"));
  for(const [key,title] of [["outcome","Outcome"],["rationale","Rationale"]]){
    form.append(el("h4","Evidence for "+key));
    field(form,"Evidence ID",key+"_id","text",false,prefill[key+"_id"]??"");
    field(form,"How does it support this statement?",key+"_note","text",false,prefill[key+"_note"]??"");
  }
  form.append(el("h4","Evidence for assumption (optional)"));
  field(form,"Evidence ID","assumption_id","text",true,prefill.assumption_id??"");
  field(form,"How does it support this statement?","assumption_note","text",true,prefill.assumption_note??"");
  form.append(el("h3","Dependencies (optional)"));
  const dependencies=field(form,"Dependency bindings, dependency ID:observed revision per line",
    "dependencies","area",true,prefill.dependencies??"");
  const hint=el("p","Pin each dependency at the revision shown by the service. Any difference requires review.");
  hint.className="hint";
  hint.id="dependency-hint-"+(++nodeSeq);
  dependencies.setAttribute("aria-describedby",hint.id);
  form.append(hint);
  const set=el("fieldset",el("legend","Create a dependency"));
  const kind=select("Kind","dep_kind",[["Policy","policy"],["Contract","contract"],
    ["Authority","authority"],["Fact","fact"],["Decision","decision"]]);
  const kindSelect=kind.querySelector("select");
  const labelInput=field(set,"Dependency label","dep_label","text",true);
  const targetInput=field(set,"Target decision ID (for decision kind)","dep_target","text",true);
  const syncTarget=()=>{
    const needed=kindSelect.value==="decision";
    targetInput.required=needed;
    targetInput.disabled=!needed;
  };
  kindSelect.onchange=syncTarget;
  const result=el("p");
  const createDependency=el("button","Create dependency");
  createDependency.type="button";
  createDependency.onclick=()=>{
    if(busy) return;
    const body={kind:kindSelect.value,label:labelInput.value};
    if(body.kind==="decision"){
      if(!targetInput.value.trim()) return;
      body.target_id=targetInput.value.trim();
    }
    run(async call=>{
      const created=await call("dependency",body);
      const line=created.id+":"+created.revision;
      dependencies.value=dependencies.value.trim()?dependencies.value.trim()+"\n"+line:line;
      result.textContent="Dependency created at revision "+created.revision+" and pinned above.";
      status.textContent="Dependency created. The decision is still unsaved.";
      dirty=true;
    },true);
  };
  set.prepend(kind);
  set.append(createDependency,result);
  syncTarget();
  form.append(set);
  const save=el("button",submitLabel);
  save.className="primary";
  form.append(save);
  form.oninput=()=>{dirty=true};
  form.onsubmit=e=>{
    e.preventDefault();
    if(busy) return;
    onSubmit(Object.fromEntries(new FormData(form)),form);
  };
  return form;
}

function open(row,node,focus,historical){
  dirty=false;
  list.querySelector("[aria-current]")?.removeAttribute("aria-current");
  node?.setAttribute("aria-current","true");
  detail.replaceChildren(el("p","Loading…"));
  run(async call=>{
    const id=row.decision_id;
    const versions=await loadHistory(call,id);
    if(historical){
      const match=versions.find(v=>v.version_id===row.version_id);
      if(!match) throw failure(404);
      detail.replaceChildren(el("strong","History · read only"));
      render(match);
      detail.append(renderHistory(versions));
      if(focus) detail.focus();
      return;
    }
    const record=await call("detail",{id});
    const v=[record.published,record.working].find(x=>x?.version_id===row.version_id);
    if(!v||v.state!==row.state||v.applicability!==row.applicability) throw failure(409);
    detail.replaceChildren();
    render(v);
    if(record.published && record.working && v===record.working){
      detail.append(el("h3","Previously approved"));
      render(record.published);
    }
    let choices=actions(current.roles,user.member_id,v);
    if(choices.includes("withdraw") && record.working) choices=choices.filter(a=>a!=="withdraw");
    if(choices.length){
      const review=el("form",el("h3","Record a review"));
      if(choices.includes("withdraw")){
        review.append(el("p","Withdrawal closes the published decision and preserves its history. A new decision is required to reinstate it."));
      }
      const reason=field(review,"Reason","reason");
      for(const action of choices) review.append(Object.assign(el("button",action[0].toUpperCase()+action.slice(1)),{value:action}));
      review.oninput=()=>{dirty=true};
      review.onsubmit=e=>{
        e.preventDefault();
        const action=e.submitter?.value;
        if(!action||busy||!reason.value.trim()||!confirm(action+" this exact version?"))return;
        run(async send=>{
          await send(action,{id,version_id:v.version_id,reason:reason.value},record.revision);
          busy=false;
          dirty=false;
          browse("queue",{});
          status.textContent="Review recorded.";
        },true);
      };
      detail.append(review);
    }
    if(current.roles.includes("editor") && (record.published||record.working)){
      const base=record.working||record.published;
      detail.append(button("Create revision",()=>openRevision(record,base)));
    }
    detail.append(caseCompareForm(id,v),renderHistory(versions));
    if(focus) detail.focus();
  });
}

function openRevision(record,base){
  generation++;
  dirty=false;
  list.replaceChildren(el("h2","New revision"),
    el("p","Draft a replacement based on version "+base.number+". The published version remains visible until independent review."));
  const form=decisionForm(prefillVersion(base),"Save revision","Revision reason",fields=>{
    run(async call=>{
      const data=draft(fields,user.member_id);
      const body={...data,id:record.id,base_id:base.version_id,reason:fields.reason};
      const row=await call("revise",body,record.revision);
      busy=false;
      dirty=false;
      const saved=button(data.question,()=>{
        if(guard()) open({decision_id:row.id,version_id:row.version_id,state:row.state,
          applicability:row.applicability},saved,true,false);
      });
      list.replaceChildren(el("h2","Saved revision"),saved);
      saved.click();
      status.textContent="Revision saved. Open your draft to submit it.";
    },true);
  });
  detail.replaceChildren(form);
  form.elements.question.focus();
}

$("capture").onclick=()=>{
  if(!guard()) return;
  generation++;
  dirty=false;
  list.replaceChildren(el("h2","New decision"),el("p","Use fictional information only. You own this draft by default. Record both supporting excerpts below or enter existing evidence IDs."));
  const form=decisionForm({owner_id:user.member_id},"Save draft",null,fields=>{
    run(async call=>{
      const data=draft(fields,user.member_id);
      const row=await call("draft",data);
      busy=false;
      dirty=false;
      const saved=el("button",data.question);
      list.replaceChildren(el("h2","Saved draft"),saved);
      saved.onclick=()=>{if(guard()) open({decision_id:row.id,version_id:row.version_id,state:"draft",applicability:"unpublished"},saved,true,false)};
      saved.click();
      status.textContent="Draft saved. Open your draft to submit it.";
    },true);
  });
  detail.replaceChildren(form);
  const source=el("form",el("h3","Capture an excerpt"));
  for(const [name,title] of [["label","Document"],["source_version","Version"],["locator","Page or paragraph"],["digest","Original SHA-256 digest"],["quote","Exact quotation"]]) {
    const input=field(source,title,name,name==="quote"?"area":"text");
    if(name==="digest") input.pattern="[0-9a-f]{64}";
  }
  const target=el("select",new Option("Outcome","outcome"),new Option("Rationale","rationale"));
  const result=el("p");
  source.append(el("label","Use for ",target),el("button","Save excerpt"),result);
  source.oninput=()=>{dirty=true};
  source.onsubmit=e=>{
    e.preventDefault();
    if(busy)return;
    const slot=target.value;
    run(async call=>{
      const item=await call("evidence",Object.fromEntries(new FormData(source)));
      form.elements[slot+"_id"].value=item.id;
      result.textContent="Saved for "+slot+" · "+item.id;
      status.textContent="Evidence saved separately. The draft is still unsaved.";
    },true);
  };
  list.append(source);
  form.elements.question.focus();
};
if(service) exit();
else start((await import("./demo.mjs")).demo());
