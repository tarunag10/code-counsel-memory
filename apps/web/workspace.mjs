import {session, draft, actions, label, failure} from "./client.mjs";

const $=id=>document.getElementById(id);
const service=document.documentElement.hasAttribute("data-service");
const list=$("list"), detail=$("detail"), matter=$("matter"), status=$("status");
const query=$("search").querySelector("input");
const logout=service && "BroadcastChannel" in window ? new BroadcastChannel("ccm-test-logout"):null;
let api, user, current, generation=0, dirty=false, busy=false;

function el(tag,...children){
  const item=document.createElement(tag);
  item.append(...children);
  if(["p","blockquote","strong","span"].includes(tag)) item.dir="auto";
  return item;
}
function button(text,fn,style=""){
  const node=el("button",text);
  node.className=style;
  node.type="button";
  node.onclick=fn;
  return node;
}
function field(form,title,name,type="text",optional=false){
  const input=el(type==="area"?"textarea":"input");
  if(type!=="area") input.type=type;
  input.required=!optional;
  input.name=name;
  input.autocomplete="off";
  form.append(el("label",title,input));
  return input;
}
function guard(){
  return !busy && (!dirty||confirm("Discard unsaved changes?"));
}
function reset(){
  generation++;
  api?.end();
  user=current=api=null;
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
  $("scope").textContent="Synthetic records only · "+user.member_id+" · "+current.roles.join(", ");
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
function open(row,node,focus,historical){
  dirty=false;
  list.querySelector("[aria-current]")?.removeAttribute("aria-current");
  node.setAttribute("aria-current","true");
  detail.replaceChildren(el("p","Loading…"));
  run(async call=>{
    const id=row.decision_id;
    if(historical){
      let cursor=null;
      do{
        const result=await call("history",cursor?{id,cursor}:{id});
        const match=result.items.find(v=>v.version_id===row.version_id);
        if(match){
          detail.replaceChildren(el("strong","History · read only"));
          render(match);
          if(focus) detail.focus();
          return;
        }
        cursor=result.next_cursor;
      }while(cursor);
      throw failure(404);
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
    const choices=actions(current.roles,user.member_id,v);
    if(choices.length){
      const review=el("form",el("h3","Record a review"));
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
          browse("queue",{});
          status.textContent="Review recorded.";
        },true);
      };
      detail.append(review);
    }
    if(focus) detail.focus();
  });
}
function render(v){
  detail.append(el("h2",v.question),el("p",v.state+" · "+label(v.applicability)),
    Object.assign(el("div",el("strong","Outcome"),el("span",v.outcome)),{className:"outcome"}),
    el("h3","Rationale"),el("p",v.rationale),el("h3","Assumptions"),el("p",v.assumptions.join(" · ")),
    el("h3","Sources"));
  for(const c of v.citations){
    const panel=el("div");
    const link=button(c.supports+" · "+c.explanation,()=>{
      if(busy) return;
      panel.replaceChildren();
      run(async call=>{
        const e=await call("get_evidence",{id:c.evidence_id});
        panel.append(el("blockquote",e.quote),el("small",e.label+" · "+e.locator+" · Version "+e.source_version+" · "+e.provenance),
          button("Close excerpt",()=>{panel.replaceChildren();link.focus()}));
        panel.tabIndex=-1;
        panel.focus();
      });
    },"source");
    detail.append(link,panel);
  }
  const timeline=el("details",el("summary","Version "+v.number+" · Decision history"));
  for(const e of v.events) timeline.append(el("p",e.recorded_at+" · "+e.actor_id+" · "+e.action+" · "+e.reason));
  detail.append(el("small",v.jurisdictions.join(", ")+" · "+v.language+" · Owner "+v.owner_id),
    el("small","Effective "+v.effective_on+" · Review "+v.review_on+(v.expires_on?" · Expires "+v.expires_on:"")),timeline);
}

$("capture").onclick=()=>{
  if(!guard()) return;
  generation++;
  dirty=false;
  list.replaceChildren(el("h2","New decision"),el("p","Use fictional information only. You will own this draft. Record both supporting excerpts below or enter existing evidence IDs."));
  const form=el("form",el("h2","Question and scope"));
  detail.replaceChildren(form);
  for(const [key,title,type] of [["question","Question"],["jurisdictions","Jurisdiction code, e.g. GB-ENG"],["language","Language code, e.g. en"],
    ["assumptions","Assumptions and limitations","area"],["alternatives","Alternative considered (optional)"],
    ["outcome","Outcome","area"],["rationale","Commercial reason","area"],["effective_on","Effective date","date"],["review_on","Review date","date"]]){
    field(form,title,key,type,key==="alternatives");
  }
  for(const key of ["outcome","rationale"]){
    form.append(el("h3","Evidence for "+key));
    field(form,"Evidence ID",key+"_id");
    field(form,"How does it support this statement?",key+"_note");
  }
  const save=el("button","Save draft");
  save.className="primary";
  form.append(save);
  form.oninput=()=>{dirty=true};
  form.onsubmit=e=>{
    e.preventDefault();
    if(busy)return;
    const fields=Object.fromEntries(new FormData(form));
    run(async call=>{
      const data=draft(fields,user.member_id);
      const row=await call("draft",data);
      busy=false;
      const saved=el("button",data.question);
      list.replaceChildren(el("h2","Saved draft"),saved);
      saved.onclick=()=>{if(guard()) open({decision_id:row.id,version_id:row.version_id,state:"draft",applicability:"unpublished"},saved,true,false)};
      dirty=false;
      saved.click();
      status.textContent="Draft saved. Open your draft to submit it.";
    },true);
  };
  const source=el("form",el("h3","Capture an excerpt"));
  for(const [name,title] of [["label","Document"],["source_version","Version"],["locator","Page or paragraph"],["digest","Original SHA-256 digest"],["quote","Exact quotation"]]){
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
