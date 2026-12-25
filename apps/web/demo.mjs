import {failure,actions} from "./client.mjs";

export function demo() {
  const member_id="Ravi",roles=["editor","reviewer"];
  const matters=["Arbor · Order 42","Birch · Renewal"].map((title,i)=>({title,id:String(i),roles}));
  const ledgers=matters.map(()=>({decisions:new Map(),sources:new Map(),dependencies:new Map()}));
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
  function event(action,actor,reason){
    return {action,actor_id:actor,reason,recorded_at:new Date().toISOString()};
  }
  function version(row,extra){
    return {...row,base_id:row.base_id??null,entity:row.entity??null,translation:row.translation??null,
      dependencies:row.dependencies??[],citations:row.citations||support(row.index),
      events:[event(row.state,row.state==="approved"?"Jia":"Ana","Committee review")],
      ...extra};
  }
  samples.forEach(([question,outcome,rationale,state,applicability],i)=>{
    const base={index:i,decision_id:"D"+i,version_id:"V"+i,number:1,question,outcome,rationale,
      state,applicability,author_id:"Ana",owner_id:"Ana",assumptions:["Arbor UK · Order 42 only"],
      alternatives:[],jurisdictions:["GB-ENG"],language:"en",effective_on:"2026-11-10",
      review_on:"2027-04-0"+(i+1),expires_on:null};
    const versions=[version(base)];
    if(i===3){
      const older=version({...base,version_id:"V3a",number:1,rationale:
        "The order limited the cap to one term; renewals were reviewed separately.",
        review_on:"2027-03-15",state:"superseded",applicability:"superseded",
        citations:[{supports:"outcome",explanation:"Order record",evidence_id:"E7"},
          {supports:"rationale",explanation:"Term sheet",evidence_id:"E8"}]},{
        events:[event("draft","Ana","Initial draft"),event("pending","Ana","Ready for review"),
          event("approved","Jia","Committee review"),event("superseded","Jia","Replacement approved")]
      });
      const current=version({...base,version_id:"V3",number:2,base_id:"V3a",
        entity:"Arbor UK Ltd"},{
        events:[event("draft","Ana","Clarify renewal scope"),event("pending","Ana","Ready for review"),
          event("approved","Jia","Reviewed scope")]
      });
      versions.splice(0,1,older,current);
      first.decisions.set("D3",{id:"D3",revision:1,versions,published:current,working:null});
      return;
    }
    const v=versions[0];
    first.decisions.set("D"+i,{id:"D"+i,revision:1,versions:[v],
      published:state==="approved"?v:null,working:state==="approved"?null:v});
  });
  let active=true;
  function ledger(id){const db=ledgers[id]; if(!active||!db) throw failure(404); return db;}
  function decision(db,id){const d=db.decisions.get(id); if(!d) throw failure(404); return d;}
  function validate(db,fields){
    if(!fields.citations.every(c=>db.sources.has(c.evidence_id))) throw failure(404);
    for(const link of fields.dependencies){
      const dep=db.dependencies.get(link.dependency_id);
      if(!dep) throw failure(404);
      if(link.observed_revision!==dep.revision) throw failure(409);
    }
  }
  function result(d,v){
    return {id:d.id,revision:d.revision,version_id:v.version_id,state:v.state,
      applicability:v.applicability};
  }
  function newVersion(db,fields,base,reason,number,author,baseId){
    const v={...fields,decision_id:base.id,version_id:crypto.randomUUID(),author_id:author,
      recorded_at:new Date().toISOString(),number,base_id:baseId,
      entity:fields.entity??null,translation:fields.translation??null,
      state:"draft",applicability:"unpublished",events:[event("draft",author,reason)]};
    db.decisions.get(base.id).versions.push(v);
    return v;
  }
  return {
    async me(){return {member_id,matters}},
    end(){active=false},
    async call(id,action,b,rev){
      const db=ledger(id);
      if(action==="queue"||action==="search"){
        const items=[];
        for(const d of db.decisions.values()){
          for(const v of [...d.versions].reverse()){
            const inMode=action==="queue"?
              (v.state==="pending"||v.applicability==="review_required"):
              (b.mode==="history"||v.applicability===b.mode)&&
              [v.question,v.rationale,v.outcome].some(x=>x.toLowerCase().includes(b.query.toLowerCase()));
            if(inMode) items.push(v);
          }
        }
        return structuredClone({items,next_cursor:null});
      }
      if(action==="evidence"){
        if(!roles.includes("editor")) throw failure(403);
        if(!b.label||!b.quote) throw failure(422);
        const key=crypto.randomUUID();
        db.sources.set(key,{...b,id:key,provenance:"caller_asserted"});
        return {id:key};
      }
      if(action==="get_evidence") {
        if(!db.sources.has(b.id)) throw failure(404);
        return structuredClone(db.sources.get(b.id));
      }
      if(action==="dependency"){
        if(!roles.includes("editor")) throw failure(403);
        if(!b.kind||!b.label||!b.label.trim()) throw failure(422);
        if(b.kind==="decision"){
          const target=decision(db,b.target_id);
          if(!target.published) throw failure(404);
        } else if("target_id" in b) throw failure(422);
        const dep={id:crypto.randomUUID(),kind:b.kind,label:b.label,revision:1,changes:[]};
        if(b.kind==="decision") dep.target_id=b.target_id;
        db.dependencies.set(dep.id,dep);
        return structuredClone(dep);
      }
      if(action==="draft"){
        if(!roles.includes("editor")) throw failure(403);
        validate(db,b);
        const id=crypto.randomUUID();
        const d={id,revision:1,versions:[],published:null,working:null};
        db.decisions.set(id,d);
        const v=newVersion(db,b,d,"Initial draft",1,member_id,null);
        d.working=v;
        return result(d,v);
      }
      if(action==="revise"){
        if(!roles.includes("editor")) throw failure(403);
        const d=decision(db,b.id);
        if(rev!==d.revision) throw failure(412);
        const baseId=b.base_id;
        const expected=d.working?.version_id||d.published?.version_id;
        if(!baseId||baseId!==expected) throw failure(409);
        if(d.working){
          if(d.working.author_id!==member_id) throw failure(403);
          if(d.working.state!=="draft") throw failure(409);
          d.working.events.push(event("rejected",member_id,"replaced by author"));
          d.working.state="rejected";
          d.working.applicability="unpublished";
        }
        validate(db,b);
        const v=newVersion(db,b,d,b.reason||"Revision",d.versions.length+1,member_id,baseId);
        d.working=v;
        d.revision++;
        return result(d,v);
      }
      if(action==="change"||action==="impact") throw failure(404);
      if(action==="history"){
        const d=decision(db,b.id);
        return structuredClone({items:[...d.versions].sort((x,y)=>y.number-x.number),
          next_cursor:null});
      }
      if(action==="detail"){
        const d=decision(db,b.id);
        if(!d.published&&!d.working) throw failure(404);
        return structuredClone({id:d.id,revision:d.revision,
          published:d.published,working:d.working});
      }
      if(!["submit","approve","reject","withdraw"].includes(action)) throw failure(404);
      const d=decision(db,b.id);
      if(rev!==d.revision) throw failure(412);
      const v=d.versions.find(x=>x.version_id===b.version_id);
      if(!v) throw failure(404);
      if(!b.reason||!String(b.reason).trim()) throw failure(422);
      const choices=actions(roles,member_id,v);
      if(!choices.includes(action)) throw failure(403);
      if(action==="withdraw"&&(!d.published||d.working||d.published.version_id!==v.version_id))
        throw failure(409);
      if(["submit","approve","reject"].includes(action)&&
        (!d.working||d.working.version_id!==v.version_id)) throw failure(409);
      const map={submit:"pending",approve:"approved",reject:"rejected",withdraw:"withdrawn"};
      const prior=d.published;
      if(action==="approve"&&prior){
        prior.events.push(event("superseded","Jia","Replacement approved"));
        prior.state="superseded";
        prior.applicability="superseded";
      }
      v.events.push(event(map[action],member_id,b.reason));
      v.state=map[action];
      if(action==="submit") v.applicability="unpublished";
      if(action==="approve") v.applicability="current";
      if(action==="reject") v.applicability="unpublished";
      if(action==="withdraw") v.applicability="withdrawn";
      if(action==="approve") d.published=v;
      if(action==="withdraw") d.published=null;
      if(action!=="submit") d.working=null;
      if(action==="approve"||action==="withdraw"){
        for(const dep of db.dependencies.values())
          if(dep.target_id===d.id) dep.revision++;
      }
      d.revision++;
      return result(d,v);
    }
  };
}
