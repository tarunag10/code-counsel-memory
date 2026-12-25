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
  return [];
}

export function draft(f,member) {
  if(f.review_on<=f.effective_on) throw failure(422);
  return {
    question:f.question,outcome:f.outcome,rationale:f.rationale,
    assumptions:[f.assumptions],alternatives:f.alternatives?[f.alternatives]:[],
    jurisdictions:[f.jurisdictions],language:f.language,owner_id:member,
    effective_on:f.effective_on,review_on:f.review_on,expires_on:null,
    citations:["outcome","rationale"].map(supports=>({
      supports,evidence_id:f[supports+"_id"],explanation:f[supports+"_note"]
    })),dependencies:[]
  };
}
