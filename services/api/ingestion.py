"""Transactional import core for a synthetic UTF-8 provider.

Only trusted worker code may supply provider metadata and time. The caller
must serialize each operation in a matter transaction, including revocation.
There is deliberately no upload, URL fetching, archive parsing or live provider.
"""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from domain import Error, Matter, require, text, uid


@dataclass(frozen=True)
class File:
    revision: int
    digest: str
    readers: frozenset[str]
    content: bytes


def enqueue(data, external, revision, digest, actor):
    import re
    require(type(external) is str and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", external))
    require(type(revision) is int and revision > 0)
    require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest))
    uid(actor)
    jobs = data.setdefault("imports", {})
    for key, j in jobs.items():
        if j["external"] == external and j["revision"] == revision:
            require(j["digest"] == digest and j["actor"] == actor, 409)
            return key
    # A higher observed revision is authoritative even if its bytes fail validation.
    # A delayed worker must never reinstate a less restrictive predecessor.
    high = data.setdefault("highest_seen", {})
    require(revision > high.get(external, 0), 409)
    high[external] = revision
    key = str(uuid4())
    jobs[key] = dict(actor=actor, external=external, revision=revision, digest=digest,
                     state="queued", attempts=0, lease=None, due=0)
    return key


def claim(data, key, now):
    j = data["imports"][key]
    require(j["state"] in ("queued", "processing") and now >= j["due"], 409)
    if j["attempts"] >= 4:
        j.update(state="failed", lease=None)
        return None
    j.update(state="processing", lease=str(uuid4()), attempts=j["attempts"]+1, due=now+60)
    return j["lease"]


def finish(data, key, lease, now, file, *, actor, roles, owners, today):
    """Recheck the provider's current object and grants after acquiring the lock.

    Supply None only for transient provider failures. Prior imports remain
    quarantined until reconfirmed. A stale worker cannot commit after a reclaim.
    """
    work = deepcopy(data)
    j = work["imports"][key]
    require(j["state"] == "processing" and lease == j["lease"] and now < j["due"], 409)
    record = work.setdefault("external_files", {}).get(j["external"])
    m = Matter(work, actor, roles, owners, today)
    src = m.sources[record["source"]] if record else None
    if j["revision"] != work["highest_seen"][j["external"]] or (
            record and j["revision"] <= record["revision"]):
        j.update(state="quarantined", lease=None)
    else:
        if src:
            src.update(state="quarantined", revision=src["revision"]+1)
            m.invalidate_source(src["id"])
        if file is None:
            n = j["attempts"]
            j.update(state="queued" if n < 4 else "failed", lease=None,
                     due=now+(60, 300, 1800, 0)[n-1])
        else:
            try:
                require(j["actor"] == actor and "editor" in roles and actor in owners)
                require(type(file) is File and type(file.revision) is int)
                require(file.revision == j["revision"] and file.digest == j["digest"])
                require(type(file.readers) is frozenset and actor in file.readers
                        and file.readers <= owners and len(file.readers) <= 100)
                require(type(file.content) is bytes and len(file.content) <= 8000)
                require(sha256(file.content).hexdigest() == file.digest)
                quote = text(file.content.decode("utf8"), 2000, True)
                require(all(c.isprintable() or c in "\r\n\t" for c in quote))
            except (Error, UnicodeError):
                j.update(state="quarantined", lease=None)
            else:
                body = dict(source_version=str(file.revision), digest=file.digest,
                            locator="entire-text", quote=quote)
                if src:
                    src.update(state="available", readers=sorted(file.readers), fresh_until=int(m.now.timestamp())+300,
                               visibility="allowlist")
                    item = m.capture("add_evidence", dict(body, id=src["id"]), src["revision"], provider=True)
                else:
                    item = m.capture("evidence", dict(body, label="Synthetic import"), None)
                    src = m.sources[item["source_id"]]
                    src.update(visibility="allowlist", readers=sorted(file.readers), provider=True, fresh_until=int(m.now.timestamp())+300)
                m.evidence[item["id"]]["provenance"] = "synthetic_provider"
                work["external_files"][j["external"]] = dict(
                    source=src["id"], revision=file.revision)
                j.update(state="complete", lease=None, evidence=item["id"])
    data.update(work)
    return j["state"]


def revoke(data, external, revoked_through, *, actor, roles, owners, today):
    """Internal revocation event. Revoke before processing later additions."""
    work = deepcopy(data)
    m = Matter(work, actor, roles, owners, today)
    high = work.setdefault("highest_seen", {})
    require(type(revoked_through) is int and revoked_through >= high.get(external, 0), 409)
    high[external] = revoked_through
    for j in work.get("imports", {}).values():
        if j["external"] == external and j["state"] in ("queued", "processing"):
            j.update(state="quarantined", lease=None)
    ref = work.get("external_files", {}).get(external)
    if ref:
        src = m.sources[ref["source"]]
        src.update(state="quarantined", readers=[], revision=src["revision"]+1)
        m.invalidate_source(src["id"])
    data.update(work)
