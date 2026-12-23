"""Matter-wide hold register and human review of synthetic quotation candidates."""
from dataclasses import asdict, replace
import json

import extraction
import domain as d
import suggestions as s
from protocol import digest

CREATES = {"hold", "quote_job"}
UPDATES = {"request_release", "release", "review_quote"}
READS = {"holds", "quotes"}


def execute(data, actor, roles, owners, today, action, body, revision, tenant, matter, context):
    d.require(actor in owners, 404)
    m = d.Matter(data, actor, roles, owners, today)
    epoch = int(context.split(":")[0])
    if action in {"hold", "request_release", "release", "holds"}:
        return holds(m, data.setdefault("holds", {}), action, body, revision, epoch)
    try:
        return quotes(m, data.setdefault("quote_jobs", {}), action, body, revision,
                      tenant, matter, epoch)
    except s.Refused:
        raise d.Error(409) from None


def holds(m, register, action, b, revision, epoch):
    m.role("custodian")
    if action == "holds":
        d.fields(b, "")
        return d.page(sorted(register.values(), key=lambda r: r["id"]))
    if action == "hold":
        d.fields(b, "reason")
        h = dict(id=d.fresh(), revision=1, active=True, events=[], request=None)
        register[h["id"]] = h
    else:
        d.fields(b, "id reason" + (" request_id" if action == "release" else ""))
        h = register.get(d.uid(b["id"]))
        d.require(h, 404)
        d.match(h, revision)
        d.require(h["active"], 409)
        if action == "release":
            proposal = h["request"]
            d.require(proposal and proposal["id"] == d.uid(b["request_id"])
                      and proposal["epoch"] == epoch, 409)
            d.require(proposal["actor"] != m.actor, 403)
            h.update(active=False, request=None)
        else:
            d.require(not h["request"] or h["request"]["epoch"] != epoch, 409)
            h["request"] = dict(id=d.fresh(), actor=m.actor, epoch=epoch)
        h["revision"] += 1
    h["events"].append(dict(action=action, reason=d.text(b["reason"]), actor=m.actor,
                            at=m.at, request_id=(h["request"] or {}).get("id") or b.get("request_id")))
    return dict(id=h["id"], revision=h["revision"], active=h["active"],
                request_id=(h["request"] or {}).get("id"))


def quotes(m, jobs, action, b, revision, tenant, matter, epoch):
    m.role("editor")
    now = int(m.now.timestamp())
    if action == "quote_job":
        d.fields(b, "evidence_ids language", "strategy")
        d.require(b.get("strategy","literal") in ("literal","minutes"))
        d.require(b["language"] in d.LANGUAGES)
        ids = [d.uid(i) for i in d.array(b["evidence_ids"], 1)]
        d.require(len(set(ids)) == len(ids) <= 8)
        job = dict(id=d.fresh(), actor=m.actor, ids=ids, language=b["language"],
                   strategy=b.get("strategy","literal"), created=now, expires=now+900, revision=1, reviews=[])
    else:
        d.fields(b, "id" if action == "quotes" else "id index disposition", "text" if action == "review_quote" else "")
        job = jobs.get(d.uid(b["id"]))
        d.require(job and job["actor"] == m.actor, 404)
    # Resolve the exact bytes and present-day access before exposing any review.
    evidence = [m.citation(i) for i in job["ids"]]
    segments = tuple(s.Segment(e["id"], str(m.sources[e["source_id"]]["revision"]),
                               e["quote"]) for e in evidence)
    model = "minutes-v1" if job.get("strategy") == "minutes" else "literal-v1"
    ctx = s.Context(tenant, matter, m.actor, "offline", model, epoch, segments, now)
    candidate = s.start(ctx, tuple(job["ids"]), job["language"], expires=job["expires"])
    fingerprint = digest(candidate.binding)
    d.require(job["created"] <= now and job.get("binding", fingerprint) == fingerprint, 409)
    # Only literal quotes. No claim about legal meaning, no remote inference.
    claims = [dict(kind="fact", text=seg.text, language=job["language"], uncertain=True,
                   citations=[dict(segment_id=seg.id, start=0, end=len(seg.text), quote=seg.text)])
              for seg in segments]
    if model == "minutes-v1":
        candidate = extraction.extract(candidate, lambda:ctx, extraction.labelled_minutes,
                                       {("offline","minutes-v1")})
    else:
        candidate = s.complete(candidate, ctx, json.dumps({"claims":claims}, ensure_ascii=False).encode())
    if action == "quote_job":
        job["binding"] = fingerprint
        jobs[job["id"]] = job
    elif action == "quotes":
        return dict(id=job["id"], revision=job["revision"], expires=job["expires"],
                    claims=[asdict(c) for c in s.read(candidate, ctx)], reviews=job["reviews"])
    else:
        d.match(job, revision)
        candidate = replace(candidate, revision=revision,
                            reviews=tuple(s.Review(**r) for r in job["reviews"]))
        reviewed = s.review(candidate, ctx, revision, b["index"], b["disposition"], b.get("text"))
        job.update(revision=reviewed.revision, reviews=[asdict(r) for r in reviewed.reviews])
    return dict(id=job["id"], revision=job["revision"])
