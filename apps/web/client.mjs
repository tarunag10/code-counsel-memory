import {ROUTES, READ_ACTIONS} from "./contracts.generated.mjs";

const messages = new Map([
  [401,"Session expired. Sign in again."], [403,"Access changed. Refresh your session."],
  [404,"This item is unavailable."], [409,"The record or page changed. Refresh before continuing."],
  [412,"A newer revision exists. Reopen the record before continuing."],
  [422,"Check your fields, dates and evidence references."], [429,"Too many requests. Try again later."]
]);
export function failure(status) {
  return Object.assign(new Error(messages.get(status) || "Service unavailable. Check saved state before repeating a change."),{status});
}
export function session(token, fetcher=fetch) {
  let controller = new AbortController();
  async function send(url,body,write,revision) {
    if(!token) throw failure(401);
    const headers={Authorization:"Bearer "+token};
    if(body) headers["Content-Type"]="application/json";
    if(write) headers["Idempotency-Key"]=crypto.randomUUID();
    if(revision) headers["If-Match"]='"'+revision+'"';
    const {signal}=controller;
    const response=await fetcher(url,{headers,signal,method:body?"POST":"GET",
      body:JSON.stringify(body),mode:"same-origin",credentials:"omit",cache:"no-store",redirect:"error"});
    signal.throwIfAborted();
    if(!response.ok) throw failure(response.status);
    const result=await response.json();
    signal.throwIfAborted();
    return result;
  }
  return {
    me:()=>send(ROUTES.ME.path),
    async call(id,action,body,revision) {
      if(!/^[a-zA-Z0-9-]+$/.test(id)||!/^[a-z_]+$/.test(action)) throw failure(404);
      const write=!READ_ACTIONS.includes(action);
      return send(ROUTES.MATTER.path.replace("{matter}",id).replace("{action}",action),
        body,write,revision);
    },
    end(){token=""; controller.abort()}
  };
}
export const label = key=>new Map([
  ["current","Reviewed for the recorded scope"],["superseded","Historical decision"],
  ["withdrawn","Withdrawn"],["unpublished","Unapproved"]
]).get(key)||"Recheck before relying";

export function actions(roles,member,v) {
  if(v.author_id===member && v.state==="draft" && roles.includes("editor")) return ["submit"];
  if(v.author_id!==member && v.state==="pending" && roles.includes("reviewer")) return ["approve","reject"];
  if(v.author_id!==member && v.state==="approved" && roles.includes("reviewer")) return ["withdraw"];
  return [];
}

function parseDependencies(value) {
  if(value===undefined||value===null) return [];
  if(Array.isArray(value)) return value;
  const text=String(value).trim();
  if(!text) return [];
  return text.split(/\r?\n/).map(line=>line.trim()).filter(Boolean).map(line=>{
    const match=/^([^:\s]+)\s*:\s*(\d+)$/.exec(line);
    if(!match||Number(match[2])<1) throw failure(422);
    return {dependency_id:match[1], observed_revision:Number(match[2])};
  });
}

function lines(value) {
  return String(value??"").split(/\r?\n/).map(item=>item.trim()).filter(Boolean);
}

export function draft(f,member) {
  if(f.review_on<=f.effective_on) throw failure(422);
  const content = {
    question:f.question,outcome:f.outcome,rationale:f.rationale,
    assumptions:lines(f.assumptions),
    alternatives:lines(f.alternatives),
    jurisdictions:String(f.jurisdictions??"").split(/[,\n]/).map(item=>item.trim())
      .filter(Boolean),
    language:f.language,
    owner_id:f.owner_id && f.owner_id.trim() ? f.owner_id.trim() : member,
    effective_on:f.effective_on,review_on:f.review_on,
    expires_on:f.expires_on && f.expires_on.trim() ? f.expires_on.trim() : null,
    citations:[{supports:"outcome",evidence_id:f.outcome_id||"",explanation:f.outcome_note||""},
      {supports:"rationale",evidence_id:f.rationale_id||"",explanation:f.rationale_note||""}],
    dependencies:parseDependencies(f.dependencies)
  };
  if(f.assumption_id && f.assumption_id.trim()){
    content.citations.push({supports:"assumption",evidence_id:f.assumption_id.trim(),
      explanation:f.assumption_note||""});
  }
  if(f.entity!==undefined && f.entity!==null && String(f.entity).trim()){
    content.entity=String(f.entity).trim();
  }
  const language=String(f.translation_language??"").trim();
  const text=String(f.translation_text??"");
  const reviewer=String(f.translation_reviewer_id??"").trim();
  if(text.trim()){
    if(!language||!reviewer) throw failure(422);
    content.translation={language,text,reviewer_id:reviewer};
  } else if(language||reviewer) {
    throw failure(422);
  }
  return content;
}

const COMPARE_FIELDS = [
  ["question","Question"],["entity","Entity"],["outcome","Outcome"],["rationale","Rationale"],
  ["assumptions","Assumptions"],["alternatives","Alternatives"],["jurisdictions","Jurisdictions"],
  ["language","Language"],["translation","Translation"],["owner_id","Owner"],
  ["author_id","Author"],["effective_on","Effective date"],["review_on","Review date"],
  ["expires_on","Expiry date"],["state","State"],["applicability","Applicability"],
  ["citations","Citations"],["dependencies","Dependencies"],["version_id","Version ID"],
  ["number","Version number"],["base_id","Base version"]
];

function displayItem(item) {
  if(item.evidence_id) return item.supports+": "+item.evidence_id+" — "+item.explanation;
  if(item.dependency_id) return item.dependency_id+" @ revision "+item.observed_revision;
  if(item.reviewer_id) return item.language+": "+item.text+" (reviewed by "+item.reviewer_id+")";
  return JSON.stringify(item);
}

export function displayValue(value) {
  if(value===undefined||value===null) return "Unknown";
  if(Array.isArray(value)) return value.length ? value.map(x=>
    x&&typeof x==="object" ? displayItem(x) : String(x)).join(" · ") : "None";
  if(typeof value==="object") return displayItem(value);
  return String(value);
}

export function compareVersions(before,after) {
  const a=before||{}, b=after||{};
  return COMPARE_FIELDS.map(([field,title])=>{
    const left=displayValue(a[field]), right=displayValue(b[field]);
    return {field,label:title,before:left,after:right};
  }).filter(row=>row.before!==row.after);
}
