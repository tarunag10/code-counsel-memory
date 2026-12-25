import {test} from "node:test";
import assert from "node:assert/strict";
import {session, label, draft, actions, compareVersions} from "./client.mjs";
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

test("structured entity, translation, owner and pinned dependencies are sent only when supplied", async () => {
  let body;
  const api = session("fixture", async (url, opts) => {
    body = JSON.parse(opts.body);
    return Response.json({id: "d"});
  });
  const fields = {question: "Exception?", outcome: "Yes", rationale: "Scope",
    assumptions: "Test", alternatives: "", jurisdictions: "IN", language: "hi",
    effective_on: "2027-01-02", review_on: "2027-05-02", outcome_id: "E1",
    rationale_id: "E2", outcome_note: "Clause", rationale_note: "Minute"};
  const base = draft(fields, "member-1");
  assert.equal(base.owner_id, "member-1");
  assert.equal(base.entity, undefined);
  assert.equal(base.translation, undefined);
  assert.deepEqual(base.dependencies, []);
  await api.call("01", "draft", base);
  assert.equal(body.owner_id, "member-1");
  assert.ok(!("entity" in body));
  const rich = draft({...fields, entity: "Arbor UK Ltd", owner_id: "owner-2",
    translation_language: "en", translation_text: "English minute",
    translation_reviewer_id: "reviewer-1",
    dependencies: "dep-1:2\n dep-2:3 "}, "member-1");
  assert.equal(rich.owner_id, "owner-2");
  assert.equal(rich.entity, "Arbor UK Ltd");
  assert.deepEqual(rich.translation,
    {language: "en", text: "English minute", reviewer_id: "reviewer-1"});
  assert.deepEqual(rich.dependencies,
    [{dependency_id: "dep-1", observed_revision: 2}, {dependency_id: "dep-2", observed_revision: 3}]);
  assert.throws(() => draft({...fields, translation_text: "Only text"}, "member-1"));
  assert.throws(() => draft({...fields, dependencies: "missing revision"}, "member-1"));
  assert.throws(() => draft({...fields, dependencies: "dep-1:0"}, "member-1"));
});

test("reviewer withdraw and version comparison follow displayed server fields", () => {
  const approved = {author_id: "Ana", state: "approved", version_id: "v1"};
  assert.deepEqual(actions(["reviewer"], "Ravi", approved), ["withdraw"]);
  assert.deepEqual(actions(["reviewer"], "Ana", approved), []);
  assert.deepEqual(actions(["editor"], "Ravi", approved), []);
  const a = {question: "Q", entity: "Arbor UK Ltd", outcome: "Cap", rationale: "Cover",
    assumptions: ["A"], alternatives: [], jurisdictions: ["GB-ENG"], language: "en",
    translation: null, owner_id: "Ana", author_id: "Ana", effective_on: "2027-01-01",
    review_on: "2027-02-01", expires_on: null, state: "superseded", applicability: "superseded",
    version_id: "v1", number: 1, base_id: null,
    citations: [{supports: "outcome", evidence_id: "E1", explanation: "Clause"}],
    dependencies: [{dependency_id: "D1", observed_revision: 1}]};
  const b = {...a, entity: "Arbor India Pvt Ltd", review_on: "2027-03-01",
    state: "approved", applicability: "current", version_id: "v2", number: 2, base_id: "v1",
    citations: [{supports: "outcome", evidence_id: "E2", explanation: "Amended clause"}],
    dependencies: [{dependency_id: "D1", observed_revision: 2}]};
  const changes = compareVersions(a, b);
  const fields = changes.map(item => item.field);
  assert.deepEqual(fields, ["entity", "review_on", "state", "applicability", "citations",
    "dependencies", "version_id", "number", "base_id"]);
  assert.equal(changes.find(item => item.field === "review_on").before, "2027-02-01");
  assert.match(changes.find(item => item.field === "citations").after, /E2/);
  const missing = compareVersions({}, {question: "Q"});
  assert.equal(missing.find(item => item.field === "question").after, "Q");
  assert.equal(missing.find(item => item.field === "question").before, "Unknown");
  const entity = compareVersions({question: "Q"}, {question: "Q", entity: "Arbor UK Ltd"});
  assert.equal(entity.find(item => item.field === "entity").before, "Unknown");
  assert.deepEqual(compareVersions(a, a).filter(item => item.field !== "version_id"), []);
});

test("demo parity covers revision, withdrawal, dependency pinning and history comparison", async () => {
  const api=demo(), me=await api.me(), matter=me.matters[0].id;
  const current=(await api.call(matter,"search",{query:"renewal",mode:"current"})).items[0];
  assert.ok(current);
  const detail=await api.call(matter,"detail",{id:current.decision_id});
  const history=await api.call(matter,"history",{id:current.decision_id});
  assert.ok(history.items.length>=2);
  const changed=compareVersions(history.items[1],history.items[0]).map(x=>x.field);
  assert.ok(changed.includes("rationale")&&changed.includes("state")&&changed.includes("applicability"));
  const dep=await api.call(matter,"dependency",{kind:"policy",label:"Renewal policy"});
  assert.equal(dep.revision,1);
  const fields={question:"Renewal exception?",outcome:"One term",rationale:"Term sheet",
    assumptions:"Synthetic",alternatives:"",jurisdictions:"GB-ENG",language:"en",
    effective_on:"2027-01-02",review_on:"2027-05-02",outcome_id:"E1",rationale_id:"E2",
    outcome_note:"Order",rationale_note:"Term sheet",
    dependencies:dep.id+":"+dep.revision, entity:"Arbor UK Ltd",
    translation_language:"en",translation_text:"English translation",
    translation_reviewer_id:"Ana"};
  const created=await api.call(matter,"draft",draft(fields,me.member_id));
  const saved=await api.call(matter,"revise",{...draft({...fields,question:"Revised?"},
    me.member_id),id:created.id,base_id:created.version_id,reason:"Clarify scope"}, 1);
  assert.equal(saved.state,"draft");
  const rec=await api.call(matter,"detail",{id:created.id});
  assert.equal(rec.working.question,"Revised?");
  const withdrawBody={id:current.decision_id,version_id:current.version_id,reason:"Superseded"};
  const withdrawn=await api.call(matter,"withdraw",withdrawBody,detail.revision);
  assert.equal(withdrawn.state,"withdrawn");
  assert.equal((await api.call(matter,"search",{query:"renewal",mode:"current"})).items.length,0);
  assert.ok((await api.call(matter,"search",{query:"renewal",mode:"history"})).items.length);
});
test("demo matter switch cannot reuse a source reference", async () => {
  const api=demo(), me=await api.me();
  const [first,second]=me.matters;
  assert.equal((await api.call(second.id,"queue",{})).items.length,0);
  await assert.rejects(api.call(second.id,"get_evidence",{id:"E1"}),{status:404});
  assert.ok((await api.call(first.id,"get_evidence",{id:"E1"})).quote);
});
