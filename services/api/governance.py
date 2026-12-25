"""X01 synthetic, single-writer rehearsal. No storage, deletion or export."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from uuid import uuid4


class Rejected(ValueError):
    """Deliberately opaque to avoid identifying inaccessible objects."""


def _check(ok):
    if not ok:
        raise Rejected("governance request rejected")


def _label(value):
    return type(value) is str and 0 < len(value) <= 200 and bool(value.strip())


@dataclass(frozen=True)
class Artifact:
    id: str
    version: str
    copies: tuple[str, ...]
    due: int | None
    readers: frozenset[str]


@dataclass(frozen=True)
class Snapshot:
    """Trusted scope and complete copy inventory from the future repository."""
    tenant: str
    matter: str
    policy: str
    custodians: frozenset[str]
    auditors: frozenset[str]
    inventory: tuple[Artifact, ...]
    now: int


@dataclass(frozen=True)
class Proposal:
    id: str
    revision: int
    action: str
    state: str
    digest: str


@dataclass(frozen=True)
class _Record:
    public: Proposal
    actor: str
    objects: tuple[str, ...]
    prior: str | None
    reason: str
    at: int
    reviewer: str | None = None


class Governance:
    def __init__(self, tenant, matter):
        _check(_label(tenant) and _label(matter))
        self._scope = (tenant, matter)
        self._records = {}
        self._events = []
        self._hold_epoch = 0
        self._paused = False

    def pause(self):
        """Roll back new work while reads continue and active holds remain enforced."""
        self._paused = True

    def resume(self):
        self._paused = False

    def _access(self, ctx, actor, *, auditor=False):
        _check((ctx.tenant, ctx.matter) == self._scope and _label(actor))
        _check(type(ctx.now) is int and ctx.now >= 0)
        grants = ctx.auditors if auditor else ctx.custodians
        _check(type(grants) is frozenset and actor in grants)

    def get(self, ctx, actor, proposal_id):
        self._access(ctx, actor)
        _check(_label(proposal_id) and proposal_id in self._records)
        return self._records[proposal_id].public

    def audit(self, ctx, actor):
        self._access(ctx, actor, auditor=True)
        return tuple(self._events)

    def _manifest(self, ctx, actor, action, ids, prior, reason):
        self._access(ctx, actor)
        _check(action in ("dispose", "export", "hold", "release_hold"))
        _check(type(ids) is tuple and 1 <= len(ids) <= 100 and all(map(_label, ids)))
        _check(len(set(ids)) == len(ids) and type(reason) is str and
               0 < len(reason) <= 1000 and reason.strip())
        if action == "release_hold":
            h = self.get(ctx, actor, prior)
            _check(h.state == "active" and self._records[prior].objects == tuple(sorted(ids)))
        else:
            _check(prior is None)
        if action == "dispose":
            _check(_label(ctx.policy))
            for record in self._records.values():
                if record.public.state == "active":
                    _check(set(ids).isdisjoint(record.objects))
        index = {item.id: item for item in ctx.inventory}
        _check(len(index) == len(ctx.inventory))
        rows = []
        for key in sorted(ids):
            _check(key in index)
            art = index[key]
            _check(_label(art.version) and type(art.copies) is tuple and art.copies)
            _check(all(map(_label, art.copies)) and len(set(art.copies)) == len(art.copies))
            if action == "dispose":
                _check(type(art.due) is int and 0 <= art.due <= ctx.now)
            if action == "export":
                _check(type(art.readers) is frozenset and actor in art.readers)
            rows.append((key, art.version, sorted(art.copies), art.due))
        payload = [self._scope, ctx.policy, self._hold_epoch, action, prior, reason, rows]
        return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest(), rows

    def _store(self, record, actor):
        p = record.public
        self._records[p.id] = record
        self._events.append((p.id, actor, p.action, p.state, p.revision))
        return p

    def propose(self, ctx, actor, action, objects, reason, *, prior_hold_id=None):
        _check(not self._paused)
        digest, _ = self._manifest(ctx, actor, action, objects, prior_hold_id, reason)
        state = "active" if action == "hold" else "pending"
        p = Proposal(str(uuid4()), 1, action, state, digest)
        if action == "hold":
            self._hold_epoch += 1
        return self._store(_Record(p, actor, tuple(sorted(objects)), prior_hold_id,
                                   reason, ctx.now), actor)

    def _verify(self, ctx, record, reviewer):
        p = record.public
        _check(record.actor != reviewer and ctx.now >= record.at)
        if p.action == "export":
            _check(ctx.now < record.at + 900)
        for actor in (record.actor, reviewer):
            digest, rows = self._manifest(ctx, actor, p.action, record.objects,
                                          record.prior, record.reason)
            _check(digest == p.digest)
        return sum(len(row[2]) for row in rows)

    def approve(self, ctx, actor, proposal_id, revision, digest):
        _check(not self._paused)
        p = self.get(ctx, actor, proposal_id)
        _check(p.state == "pending" and type(revision) is int and
               revision == p.revision and digest == p.digest)
        record = self._records[p.id]
        self._verify(ctx, record, actor)
        if p.action == "release_hold":
            held = self._records[record.prior]
            released = replace(held.public, revision=held.public.revision + 1, state="released")
            self._store(replace(held, public=released), actor)
            self._hold_epoch += 1
        approved = replace(p, state="approved", revision=p.revision + 1)
        return self._store(replace(record, public=approved, reviewer=actor), actor)

    def rehearse(self, ctx, proposal_id):
        """Internal dry run. Recompute all gates, return only the copy count."""
        _check(_label(proposal_id) and proposal_id in self._records)
        record = self._records[proposal_id]
        _check(record.public.state == "approved" and
               record.public.action in ("dispose", "export"))
        return self._verify(ctx, record, record.reviewer)
