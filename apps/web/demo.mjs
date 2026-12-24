import {failure,actions} from "./client.mjs";

export function demo() {
  const member_id="Ravi",roles=["editor","reviewer"];
  const matters=["Arbor · Order 42","Birch · Renewal"].map((title,i)=>({title,id:String(i),roles}));
  const ledgers=matters.map(()=>({rows:[],sources:new Map()}));
  const citations=[
    {supports:"outcome",explanation:"Order 42, clause 7",evidence_id:"E1"},
    {supports:"rationale",explanation:"Insurance confirmation",evidence_id:"E2"}
  ];
  const samples=[
    ["Why did we accept twice the fees?","The liability cap is twice the fees for order 42 only.",
     "The supplier confirmed additional insurance. Recheck the exception when cover ends.","pending","unpublished"],
    ["Can we transfer the insurance exception?","Review each new order separately.",
     "The supplier changed its cover. The original commercial justification requires reassessment.","approved","review_required"],
    ["May a subsidiary rely on this cap?","The exception only covers the contracting entity.",
     "The original agreement names Arbor UK and excludes affiliates. Confirm the new entity independently.","pending","unpublished"],
    ["Does the cap cover every renewal?","No. Each renewal needs a separate review.",
     "The order limits the cap to one term.","approved","current"]
  ];
  const first=ledgers[0];
  for(const [i,c] of citations.entries()) first.sources.set(c.evidence_id,{
    label:c.explanation,source_version:"1",locator:i?"Page 1":"Page 2",provenance:"fictional",
    quote:i?"Extra cover confirmed through 30 April 2027.":"Cap is twice the fees for order 42."
  });
  const additional=[
    ["E3","Policy change","The supplier withdrew additional cover. Recheck order 42."],
    ["E4","Parties clause","Only Arbor UK is a party. Subsidiaries are excluded."],
    ["E5","Renewal schedule","The exception expires at the end of this term. Review renewals separately."],
    ["E6","Committee minute","Each order and contracting entity requires separate approval."],
    ["E7","Order record","The contracting entity is Arbor UK alone."],
    ["E8","Term sheet","The negotiated cap applies for one term only."]
  ];
  for(const [id,label,quote] of additional) first.sources.set(id,{
    id,label,quote,source_version:"1",locator:"Section 1",provenance:"fictional"
  });
  function support(i){
    return i===0?citations:[i+2,i+5].map((n,j)=>({
      evidence_id:"E"+n, explanation:first.sources.get("E"+n).label,
      supports:j?"rationale":"outcome"
    }));
  }
  samples.forEach(([question,outcome,rationale,state,applicability],i)=>first.rows.push({
    decision_id:"D"+i,version_id:"V"+i,revision:1,number:1,question,outcome,rationale,state,applicability,
    author_id:"Ana",owner_id:"Ana",assumptions:["Arbor UK · Order 42 only"],alternatives:[],
    jurisdictions:["GB-ENG"],language:"en",effective_on:"2026-11-10",review_on:"2027-04-0"+(i+1),
    citations:support(i),dependencies:[],events:[{action:state,actor_id:state==="approved"?"Jia":"Ana",reason:"Committee review",recorded_at:"2026-11-10T10:00:00Z"}]
  }));
  let active=true;
  return {
    async me(){return {member_id,matters}},
    end(){active=false},
    async call(id,action,b,rev){
      const db=ledgers[id];
      if(!active||!db) throw failure(404);
      const row=db.rows.find(r=>r.decision_id===b.id);
      if(action==="queue"||action==="search"){
        const items=db.rows.filter(r=>action==="queue"?
          r.state==="pending"||r.applicability==="review_required":
          (b.mode==="history"||r.applicability===b.mode)&&
          [r.question,r.rationale,r.outcome].some(x=>x.toLowerCase().includes(b.query.toLowerCase())));
        return structuredClone({items,next_cursor:null});
      }
      if(action==="evidence"){
        const id=crypto.randomUUID();
        db.sources.set(id,{...b,id,provenance:"caller_asserted"});
        return {id};
      }
      if(action==="get_evidence"&&db.sources.has(b.id)) return structuredClone(db.sources.get(b.id));
      if(action==="draft"){
        if(!b.citations.every(c=>db.sources.has(c.evidence_id))) throw failure(404);
        const key=crypto.randomUUID();
        db.rows.unshift({...b,decision_id:key,version_id:key,revision:1,number:1,applicability:"unpublished",
          state:"draft",author_id:member_id,events:[{action:"draft",actor_id:member_id,reason:"Initial draft",recorded_at:new Date().toISOString()}]});
        return {id:key,version_id:key,revision:1};
      }
      if(!row) throw failure(404);
      if(action==="history") return structuredClone({items:[row],next_cursor:null});
      if(action==="detail") return structuredClone({revision:row.revision,
        [row.state==="approved"?"published":"working"]:row});
      if(rev!==row.revision||b.version_id!==row.version_id) throw failure(412);
      if(!b.reason.trim()||!actions(roles,member_id,row).includes(action)) throw failure(403);
      row.state={submit:"pending",approve:"approved",reject:"rejected"}[action];
      if(action==="approve") row.applicability="current";
      row.events.push({action:row.state,actor_id:member_id,reason:b.reason,recorded_at:new Date().toISOString()});
      row.revision++;
      return {id:b.id,revision:row.revision};
    }
  };
}
