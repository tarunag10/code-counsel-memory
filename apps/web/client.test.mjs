import {test} from "node:test";
import assert from "node:assert/strict";
import {session, label, draft, actions} from "./client.mjs";
import {demo} from "./demo.mjs";

test("authenticated client uses only same-origin paths and exact preconditions", async () => {
  const api = session("fixture", async (url, opts) => {
    assert.equal(url, "/v1/matters/01/approve");
    assert.equal(opts.headers.Authorization, "Bearer fixture");
    assert.equal(opts.headers["If-Match"], '"8"');
    assert.ok(opts.headers["Idempotency-Key"]);
    assert.equal(opts.cache, "no-store");
    assert.equal(opts.redirect, "error");
    return Response.json({revision:9});
  });
  assert.equal((await api.call("01","approve",{reason:"ok"},8)).revision,9);
  await assert.rejects(api.call("../x","approve",{},8));
  api.end();
  await assert.rejects(api.call("01","approve",{},8));
});

test("cancelled request discards late results even if the transport ignores abort", async () => {
  let finish;
  const api=session("synthetic",()=>new Promise(resolve=>{finish=resolve}));
  const old=api.call("01","search",{query:"Company",retrieval:"hybrid"});
  api.end();
  finish(Response.json({items:[{title:"never render"}]}));
  await assert.rejects(old, {name:"AbortError"});
});

test("messages omit backend details and unknown states fail closed", async () => {
  const api=session("synthetic",async()=>Response.json({title:"secret"},{status:404}));
  await assert.rejects(api.me(), error=>error.status===404 && !error.message.includes("secret"));
  assert.equal(label("constructor"),"Recheck before relying");
  assert.deepEqual(actions(["reviewer"],"r",{state:"pending",author_id:"r"}),[]);
});

test("demo runs without a server and cannot approve its own draft", async () => {
  const api=demo(), me=await api.me(), matter=me.matters[0].id;
  const rows=await api.call(matter,"queue",{});
  assert.ok(rows.items.length>=2);
  const entry=rows.items.find(x=>x.state==="pending");
  const {working,revision}=await api.call(matter,"detail",{id:entry.decision_id});
  assert.equal(working.citations.length,2);
  const source=await api.call(matter,"get_evidence",{id:working.citations[0].evidence_id});
  assert.match(source.quote,/twice/);
  const cmd={id:entry.decision_id,version_id:entry.version_id,reason:"reviewed"};
  await api.call(matter,"approve",cmd,revision);
  await assert.rejects(api.call(matter,"approve",cmd,revision));
  const query=await api.call(matter,"search",{query:"twice",mode:"current"});
  assert.ok(query.items.some(x=>x.decision_id===entry.decision_id));
  const fields={question:"Exception?",outcome:"No",rationale:"Scope",assumptions:"Test",
    alternatives:"",jurisdictions:"IN",language:"hi",effective_on:"2027-01-02",review_on:"2027-01-01",
    outcome_id:working.citations[0].evidence_id,rationale_id:working.citations[1].evidence_id,
    outcome_note:"Clause",rationale_note:"Minute"};
  assert.throws(()=>draft(fields,me.member_id));
  fields.review_on="2027-05-02";
  const d=await api.call(matter,"draft",draft(fields,me.member_id));
  const body={id:d.id,version_id:d.version_id,reason:"Check"};
  await api.call(matter,"submit",body,1);
  await assert.rejects(api.call(matter,"approve",body,2));
});

test("workspace read command passes hybrid filters without mutation headers",async()=>{
  const api=session("opaque",async(url,opts)=>{
    assert.equal(url,"/v1/matters/01/search");
    assert.equal(opts.headers["Idempotency-Key"],undefined);
    assert.equal(opts.body,JSON.stringify({query:"cap",retrieval:"hybrid"}));
    return Response.json({items:[]});
  });
  await api.call("01","search",{query:"cap",retrieval:"hybrid"});
});

test("demo matter switch cannot reuse a source reference",async()=>{
  const api=demo(), me=await api.me();
  const [first,second]=me.matters;
  assert.equal((await api.call(second.id,"queue",{})).items.length,0);
  await assert.rejects(api.call(second.id,"get_evidence",{id:"E1"}),{status:404});
  assert.ok((await api.call(first.id,"get_evidence",{id:"E1"})).quote);
});
