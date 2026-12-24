"""Durable single-object ingestion. Trusted host supplies credentials and provider."""
from dataclasses import dataclass, field
import time
from uuid import uuid4
from connectors import validate_source, Denied
import ingestion
from domain import require
from protocol import digest


@dataclass(frozen=True)
class Worker:
    dsn: str = field(repr=False)
    tenant: str
    issuer: str
    subject: str
    matter: str
    namespace: str
    identities: dict = field(repr=False)

    def _run(self, operation, callback):
        import storage
        return storage.run(self.dsn, self.tenant, self.issuer, self.subject, self.matter,
                           str(uuid4()), digest([operation, self.namespace]), callback,
                           operation=operation)

    def sync(self, external_id, revision, checksum, fetch, *, removed=False):
        """Call repeatedly for the same immutable revision after a retryable failure.

        fetch must return a new trusted Source with a complete current ACL, or
        raise Denied for a revoked object. Never accept client-provided metadata.
        """
        require(type(external_id) is str and 0 < len(external_id) <= 2048)
        require(type(revision) is int and revision > 0)
        external = digest([self.namespace, external_id])
        def begin(data, actor, roles, owners, today, context):
            require("editor" in roles, 403)
            kwargs = dict(actor=actor, roles=roles, owners=owners, today=today)
            if removed:
                ingestion.revoke(data, external, revision, **kwargs)
                return {"state":"revoked"}
            prev = data.get("highest_seen", {}).get(external, 0)
            if revision < prev:
                return {"state":"superseded"}
            if revision > prev and prev:
                ingestion.revoke(data, external, prev, **kwargs)
            key = ingestion.enqueue(data, external, revision, checksum, actor)
            job = data["imports"][key]
            now = int(time.time())
            if job["state"] == "complete":
                src = data["sources"][data["external_files"][external]["source"]]
                if src["state"] != "available":
                    return {"state":"quarantined"}
                if src["fresh_until"] <= now:
                    return {"state":"expired"}
            if job["state"] not in ("queued","processing") or job["due"] > now:
                return {"state":job["state"]}
            lease = ingestion.claim(data, key, now)
            return {"state":job["state"], "key":key, "lease":lease, "epoch":context.split(":")[0]}

        batch = self._run("import_claim", begin)
        if not batch.get("lease"):
            return batch["state"]
        # No database transaction while the provider is contacted.
        try:
            doc = fetch(external_id)
            file = validate_source(doc, self.identities, int(time.time()))
        except (TimeoutError, OSError):
            file = None
        except Denied:
            file = False

        def commit(data, actor, roles, owners, today, context):
            now = int(time.time())
            allowed = batch["epoch"] == context.split(":")[0]
            item = file if allowed and (not file or now < doc.observed+300) else False
            state = ingestion.finish(data,batch["key"],batch["lease"],now,item,
                                     actor=actor, roles=roles, owners=owners, today=today)
            if state == "complete":
                sid = data["external_files"][external]["source"]
                data["sources"][sid]["fresh_until"] = doc.observed+300
            return {"state":state}
        return self._run("import_commit", commit)["state"]

    def refresh(self, external_id, revision, fetch):
        """Reconfirm access to unchanged bytes. Any ACL change needs a new revision."""
        require(type(external_id) is str and 0 < len(external_id) <= 2048)
        require(type(revision) is int and revision > 0)
        external = digest([self.namespace, external_id])
        try:
            doc = fetch(external_id)
            item = validate_source(doc, self.identities, int(time.time()))
        except (Denied, TimeoutError, OSError):
            item = None

        def check(data, actor, roles, owners, today, context):
            require("editor" in roles, 403)
            ref = data.get("external_files", {}).get(external)
            require(ref and ref["revision"] == revision
                    and data["highest_seen"][external] == revision, 409)
            src = data["sources"][ref["source"]]
            if src["state"] != "available":
                return {"state":"quarantined"}
            job = next(j for j in data["imports"].values() if
                       j["external"] == external and j["revision"] == revision)
            require(job["actor"] == actor, 403)
            if (not item or item.revision != revision or job["digest"] != item.digest
                    or item.readers != set(src["readers"]) or not item.readers <= owners
                    or doc.observed + 300 <= time.time()):
                ingestion.revoke(data, external, revision, actor=actor, roles=roles,
                                 owners=owners, today=today)
                return {"state":"quarantined"}
            src["fresh_until"] = max(src["fresh_until"], doc.observed+300)
            return {"state":"fresh"}
        return self._run("import_refresh", check)["state"]
