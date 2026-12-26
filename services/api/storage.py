"""PostgreSQL snapshot adapter for synthetic, matter-wide access.

The application authenticates identity before entry. Do not expose the database
role to clients. RLS protects excerpts and derived records. The domain keeps
review and publication guards over hydrated content.
"""
import gc
import time
from collections import OrderedDict
from threading import Lock
import psycopg
from uuid import UUID, uuid4
import domain
from psycopg.types.json import Jsonb

# Memoised matter graphs are long-lived and acyclic; default GC thresholds
# repeatedly rescan them under read load. Fewer, larger collections keep
# reference counting responsible for short-lived rows and cut tail latency.
gc.set_threshold(20000, 100, 100)

# Decoded derived rows are immutable per (tenant, matter, revision). One
# bounded entry per matter (latest revision) keeps memory flat as revisions
# grow while avoiding re-decoding a 1,000-decision matter on every read.
_DERIVED_CACHE = OrderedDict()
_DERIVED_CACHE_LIMIT = 256
_DERIVED_CACHE_LOCK = Lock()
_DERIVED_KINDS = {"decision": "decisions", "version": "versions",
                  "dependency": "dependencies", "task": "tasks"}

from protocol import Error, identifier


def _check(db):
    valid = db.execute("""
        SELECT current_user='ccm_runtime' AND session_user=current_user
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb)
          AND current_setting('row_security')='on'
          AND obj_description('ccm'::regnamespace,'pg_namespace')='ccm-004'
          AND (SELECT count(*)=9 AND bool_and(c.relrowsecurity AND c.relforcerowsecurity
                  AND c.relowner<>r.oid AND row_security_active(c.oid)
                  AND NOT has_table_privilege(c.oid,'UPDATE,DELETE,TRUNCATE')
                  AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid=c.oid))
               FROM pg_class c WHERE c.relnamespace='ccm'::regnamespace
                 AND c.relname IN ('tenants','members','matters','grants',
                                   'receipts','snapshots','audit','source_payloads',
                                   'derived_records') AND c.relkind='r')
        FROM pg_roles r WHERE r.rolname=current_user
    """).fetchone()
    if not valid or not valid[0]:
        raise Error(503)


def ready(dsn: str) -> bool:
    try:
        with psycopg.connect(dsn, connect_timeout=3) as db:
            _check(db)
        return True
    except (psycopg.Error, Error):
        return False


def _fresh(source, now):
    if "provider" not in source:
        return True
    return (source["provider"] is True and type(source.get("fresh_until")) is int
            and source["fresh_until"] > now)


def _derived(db, tenant, matter, revision):
    key = (str(tenant), str(matter))
    with _DERIVED_CACHE_LOCK:
        entry = _DERIVED_CACHE.get(key)
        if entry is not None and entry[0] == revision:
            _DERIVED_CACHE.move_to_end(key)
            return entry[1]
    grouped = {}
    for kind, oid, payload in db.execute(
            """SELECT kind,object_id,payload FROM ccm.derived_snapshot(%s,%s,%s)""",
            (tenant, matter, revision)):
        grouped.setdefault(_DERIVED_KINDS[kind], {})[oid] = payload
    with _DERIVED_CACHE_LOCK:
        _DERIVED_CACHE[key] = (revision, grouped)
        _DERIVED_CACHE.move_to_end(key)
        while len(_DERIVED_CACHE) > _DERIVED_CACHE_LIMIT:
            _DERIVED_CACHE.popitem(last=False)
    return grouped


def _remember(tenant, matter, revision, derived):
    grouped = {}
    for kind, oid, payload, _ in derived:
        grouped.setdefault(_DERIVED_KINDS[kind], {})[oid] = payload
    key = (str(tenant), str(matter))
    with _DERIVED_CACHE_LOCK:
        _DERIVED_CACHE[key] = (revision, grouped)
        _DERIVED_CACHE.move_to_end(key)
        while len(_DERIVED_CACHE) > _DERIVED_CACHE_LIMIT:
            _DERIVED_CACHE.popitem(last=False)


def _hydrate(db, tenant, matter, actor, data, revision=0):
    """Require agreement between DB source RLS and the domain ACL."""
    if revision:
        for field, rows in _derived(db, tenant, matter, revision).items():
            data.setdefault(field, {}).update(rows)
    sources = data.get("sources", {})
    evidence = data.get("evidence", {})
    now = time.time()
    allowed = {sid for sid, src in sources.items()
               if _fresh(src, now) and src["state"] in ("available", "retired") and
               (src["visibility"] == "matter" or
                src["visibility"] == "allowlist" and actor in src["readers"])}
    expected = {eid for eid, item in evidence.items() if item["source_id"] in allowed}
    for eid, sid, label, locator, quote in db.execute("""
        SELECT evidence_id::text,source_id::text,label,locator,excerpt
        FROM ccm.source_payloads WHERE tenant_id=%s AND matter_id=%s
    """, (tenant, matter)):
        if eid not in expected or sid != evidence[eid]["source_id"]:
            raise Error(503)
        expected.remove(eid)
        if sources[sid].setdefault("label", label) != label:
            raise Error(503)
        evidence[eid].update(locator=locator, quote=quote)
    if expected:
        raise Error(503)
    # The synthetic provider always uses this fixed label when restoring access.
    for src in sources.values():
        if src.get("provider"):
            src.setdefault("label", "Synthetic import")
    return set(evidence)


def _detach(data, previous):
    sources = data.get("sources", {})
    evidence = data.get("evidence", {})
    if not previous.issubset(evidence):
        raise Error(503)
    payloads = []
    for eid, item in evidence.items():
        sid = item["source_id"]
        if eid not in previous:
            payloads.append((eid, sid, sources[sid]["label"], item["locator"], item["quote"]))
        item.pop("locator", None)
        item.pop("quote", None)
    for source in sources.values():
        source.pop("label", None)
    return payloads


def _detach_derived(data):
    """Move decision, version, event, dependency and task data out of the snapshot."""
    dependencies = data.get("dependencies", {}) or {}
    rows = []
    for kind, key in (("decision","decisions"), ("version","versions"),
                      ("dependency","dependencies"), ("task","tasks")):
        for oid, payload in (data.pop(key, {}) or {}).items():
            ids = set()
            if kind == "version":
                ids.update(c.get("evidence_id") for c in payload.get("citations", []))
                for binding in payload.get("dependencies", []):
                    dep = dependencies.get(binding.get("dependency_id"), {})
                    ids.update(c.get("evidence_id") for c in dep.get("changes", []))
            elif kind == "dependency":
                ids.update(c.get("evidence_id") for c in payload.get("changes", []))
            evidence = [UUID(e) for e in sorted(x for x in ids if x)]
            rows.append((kind, str(oid), payload, evidence))
    return rows


def _receipt(result):
    if "source_id" in result and "quote" in result:
        return {k:v for k,v in result.items() if k not in ("locator", "quote", "label")}
    return result


def _restore_result(result, data):
    # A previously valid write receipt may outlive provider visibility, even
    # without a revision or access epoch change. Refuse stale replays wholesale.
    now = time.time()
    if any(not _fresh(src, now) for src in data.get("sources", {}).values()):
        raise Error(409)
    if "source_id" in result and "id" in result:
        evidence = data["evidence"].get(result["id"])
        if not evidence or "quote" not in evidence or evidence["source_id"] != result["source_id"]:
            raise Error(409)
        return dict(result, locator=evidence["locator"], quote=evidence["quote"],
                    label=data["sources"][evidence["source_id"]]["label"])
    return result


def _audit(db, tenant, actor, matter, revision, action, request_id, operation, status=200):
    db.execute("""INSERT INTO ccm.audit(tenant_id,member_id,matter_id,revision,action,
                                     request_id,operation,status)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
               (tenant, actor, matter, revision, action, request_id, operation, status))


def run(dsn: str, tenant: str, issuer: str, subject: str, matter: str | None,
        key: str | None, command_hash: str, callback, request_id=None, operation="internal") -> dict:
    request_id = request_id or str(uuid4())
    try:
        return _transaction(dsn, tenant, issuer, subject, matter, key, command_hash,
                            callback, request_id, operation)
    except (Error, domain.Error) as exc:
        # The first transaction has rolled back. Record only a verified active
        # member, never a supplied target identifier or the submitted text.
        if exc.status in (403, 404, 409, 412, 422, 428):
            try:
                _transaction(dsn, tenant, issuer, subject, None, None, command_hash,
                             None, request_id, operation, denied=exc.status)
            except Error as failure:
                if failure.status != 403:
                    raise Error(503) from None
        raise


def _transaction(dsn, tenant, issuer, subject, matter, key, command_hash, callback,
                 request_id, operation, denied=None):
    """Commit successful callbacks and their audit before disclosing the result."""
    identifier(tenant)
    if matter is not None:
        identifier(matter)
    if key is not None:
        identifier(key)
        if matter is None:
            raise Error(422)
    if not issuer or not subject:
        raise Error(401)
    try:
        with psycopg.connect(dsn, connect_timeout=3) as db:
            # Writes serialise per tenant (access epoch and receipt invariants).
            # Reads take a consistent REPEATABLE READ snapshot and never queue
            # behind a writer's advisory lock.
            if key:
                db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            else:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            db.execute("SET LOCAL statement_timeout='8s'")
            db.execute("SET LOCAL lock_timeout='4s'")
            _check(db)
            if key:
                # A shared tenant lock excludes grant/epoch changes (which take
                # the tenant lock exclusively in the admin triggers) while
                # allowing unrelated matters to be written concurrently.
                db.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,0))", (tenant,))
                db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                           ("matter:" + tenant + ":" + matter,))
            db.execute("""SELECT set_config('ccm.tenant',%s,true),
                                 set_config('ccm.issuer',%s,true),
                                 set_config('ccm.subject',%s,true)""", (tenant, issuer, subject))
            identity = db.execute("""
                SELECT m.id::text,t.access_epoch FROM ccm.members m
                JOIN ccm.tenants t ON m.tenant_id=t.id
                WHERE t.id=%s AND m.issuer=%s AND m.subject=%s AND t.active AND m.active
            """, (tenant, issuer, subject)).fetchone()
            if not identity:
                raise Error(403)
            actor, epoch = identity
            if denied:
                _audit(db, tenant, actor, None, None, "denied", request_id, operation, denied)
                return {}
            if matter is None:
                rows = db.execute("""
                    SELECT m.id::text,m.title,m.zone,m.restricted,array_agg(g.role ORDER BY g.role)
                    FROM ccm.matters m JOIN ccm.grants g
                    ON g.tenant_id=m.tenant_id AND g.matter_id=m.id
                    WHERE m.tenant_id=%s AND g.member_id=%s AND (NOT m.restricted OR g.restricted_ok)
                    GROUP BY m.tenant_id,m.id ORDER BY m.id
                """, (tenant, actor)).fetchall()
                _audit(db, tenant, actor, None, None, "me", request_id, operation)
                return {"tenant_id": tenant, "member_id": actor, "access_epoch": epoch,
                        "matters": [dict(id=i, title=t, zone=z, restricted=r, roles=roles)
                                    for i, t, z, r, roles in rows]}

            scope = db.execute("""
                SELECT g.role,(statement_timestamp() AT TIME ZONE m.zone)::date
                FROM ccm.matters m JOIN ccm.grants g
                ON g.tenant_id=m.tenant_id AND g.matter_id=m.id
                WHERE m.tenant_id=%s AND m.id=%s AND g.member_id=%s
                  AND (NOT m.restricted OR g.restricted_ok)
            """, (tenant, matter, actor)).fetchall()
            if not scope:
                raise Error(404)
            today = scope[0][1]
            roles = {row[0] for row in scope}
            if key and not roles.intersection({"editor", "reviewer", "custodian"}):
                raise Error(403)
            revision, data = db.execute("""
                SELECT revision,data FROM ccm.snapshots WHERE tenant_id=%s AND matter_id=%s
                ORDER BY revision DESC LIMIT 1
            """, (tenant, matter)).fetchone() or (0, {})
            previous = _hydrate(db, tenant, matter, actor, data, revision)
            if key:
                receipt = db.execute("""
                    SELECT matter_id::text,revision,access_epoch,local_day,command_hash,result
                    FROM ccm.receipts WHERE tenant_id=%s AND member_id=%s AND request_key=%s
                """, (tenant, actor, key)).fetchone()
                if receipt:
                    if receipt[:5] != (matter, revision, epoch, today, command_hash):
                        raise Error(409)
                    _audit(db, tenant, actor, matter, revision, "replay", request_id, operation)
                    return _restore_result(receipt[5], data)

            owners = {str(row[0]) for row in db.execute("SELECT * FROM ccm.owners(%s)", (matter,))}
            result = callback(data, actor, roles, owners, today, f"{epoch}:{revision}:{today}")
            if key:
                revision += 1
                derived = _detach_derived(data)
                payloads = _detach(data, previous)
                db.execute("""INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
                              VALUES (%s,%s,%s,%s)""", (tenant, matter, revision, Jsonb(data)))
                with db.cursor() as cur:
                    if derived:
                        cur.execute("SELECT ccm.append_derived_revision(%s,%s,%s,%s)",
                                    (tenant, matter, revision, Jsonb([
                                        dict(kind=kind, object_id=oid, payload=payload,
                                             evidence_ids=[str(e) for e in evidence])
                                        for kind, oid, payload, evidence in derived])))
                    if payloads:
                        cur.executemany("""INSERT INTO ccm.source_payloads
                                          (tenant_id,matter_id,evidence_id,source_id,label,locator,excerpt)
                                          VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                                        [(tenant, matter, *payload) for payload in payloads])
                db.execute("""INSERT INTO ccm.receipts
                              (tenant_id,member_id,request_key,matter_id,revision,access_epoch,
                               local_day,command_hash,result)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                           (tenant, actor, key, matter, revision, epoch, today, command_hash, Jsonb(_receipt(result))))
            _audit(db, tenant, actor, matter, revision, "write" if key else "read", request_id, operation)
            if key:
                db.commit()
                if derived:
                    _remember(tenant, matter, revision, derived)
            return result
    except psycopg.Error:
        raise Error(503) from None
