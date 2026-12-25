"""Integration tests. Only use a disposable CI database provisioned with schema.sql."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4

import psycopg

import storage


def seed():
    tenant, matter, member = [str(uuid4()) for _ in range(3)]
    issuer = "https://issuer.example"
    with psycopg.connect(os.environ["ADMIN_URL"]) as db:
        db.execute("INSERT INTO ccm.tenants(id) VALUES (%s)", (tenant,))
        db.execute("INSERT INTO ccm.matters(tenant_id,id,title) VALUES (%s,%s,'Alpha')",
                   (tenant, matter))
        for sub, role in (("author", "editor"), ("reviewer", "reviewer"),
                          ("reader", "reader"), ("outsider", None)):
            actor = member if sub == "author" else str(uuid4())
            db.execute("INSERT INTO ccm.members(tenant_id,id,issuer,subject) VALUES (%s,%s,%s,%s)",
                       (tenant, actor, issuer, sub))
            if role:
                db.execute("INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role) VALUES (%s,%s,%s,%s)",
                           (tenant, matter, actor, role))
    return tenant, issuer, "author", matter, member


def increment(data, actor, roles, owners, today, context):
    assert actor in owners and isinstance(today, date)
    data["count"] = data.get("count", 0) + 1
    return dict(data)


@unittest.skipUnless(os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL"), "requires PostgreSQL")
class StorageTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ["DATABASE_URL"]
        self.admin = os.environ["ADMIN_URL"]
        self.tenant, self.issuer, self.subject, self.matter, self.actor = seed()

    def call(self, key=None, callback=increment, subject="author", digest="a"*64, matter="own"):
        return storage.run(self.dsn, self.tenant, self.issuer, subject,
                           self.matter if matter == "own" else matter, key, digest, callback)

    def assert_status(self, status, *args, **kwargs):
        with self.assertRaises(storage.Error) as exc:
            self.call(*args, **kwargs)
        self.assertEqual(exc.exception.status, status)

    def test_ready_me_and_invisible(self):
        self.assertTrue(storage.ready(self.dsn))
        self.assertFalse(storage.ready(self.admin))
        me = self.call(matter=None)
        self.assertEqual(me["member_id"], self.actor)
        self.assertEqual(me["matters"][0]["roles"], ["editor"])
        self.assertEqual(self.call(subject="outsider", matter=None)["matters"], [])
        self.assert_status(404, subject="outsider")
        self.assert_status(404, matter=seed()[3])
        self.assert_status(403, str(uuid4()), subject="reader")

    def test_no_context_and_no_update(self):
        with psycopg.connect(self.dsn, autocommit=True) as db:
            for table in ("members", "matters", "grants", "snapshots", "receipts"):
                self.assertEqual(db.execute("SELECT count(*) FROM ccm." + table).fetchone()[0], 0)
            for sql in ("UPDATE ccm.snapshots SET revision=1", "DELETE FROM ccm.audit",
                        "UPDATE ccm.grants SET role='reviewer'"):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(sql)

    def test_repeat_and_races(self):
        key = str(uuid4())
        with ThreadPoolExecutor(8) as pool:
            responses = list(pool.map(self.call, [key]*20))
            self.assertEqual(responses, [{"count": 1}]*20)
            counts = [r["count"] for r in pool.map(self.call, [str(uuid4()) for _ in range(8)])]
            self.assertEqual(sorted(counts), list(range(2, 10)))
        self.assert_status(409, key)
        with psycopg.connect(self.admin) as db:
            for table in ("snapshots", "receipts"):
                total = db.execute("SELECT count(*) FROM ccm." + table + " WHERE tenant_id=%s",
                                   (self.tenant,)).fetchone()[0]
                self.assertEqual(total, 9)
            total = db.execute("SELECT count(*) FROM ccm.audit WHERE tenant_id=%s AND action='write'",
                               (self.tenant,)).fetchone()[0]
            self.assertEqual(total, 9)

    def test_rollback_read_and_receipt(self):
        def fail(data, *args):
            data["count"] = 77
            raise ValueError("domain error")
        key = str(uuid4())
        with self.assertRaises(ValueError):
            self.call(key, fail)
        self.assertEqual(self.call(), {"count": 1})
        self.assertEqual(self.call(key), {"count": 1})
        self.assert_status(409, key, digest="b"*64)

    def test_epoch_and_access(self):
        key = str(uuid4())
        self.call(key)
        with psycopg.connect(self.admin) as db:
            db.execute("UPDATE ccm.members SET active=false WHERE tenant_id=%s AND subject='reader'",
                       (self.tenant,))
        self.assert_status(409, key)
        with psycopg.connect(self.admin) as db:
            db.execute("DELETE FROM ccm.grants WHERE tenant_id=%s AND member_id=%s",
                       (self.tenant, self.actor))
        self.assert_status(404, key)

    def test_restricted_roles_and_restore_invalidate_receipts(self):
        key = str(uuid4())
        self.call(key)
        with psycopg.connect(self.admin) as db:
            db.execute("UPDATE ccm.matters SET restricted=true WHERE tenant_id=%s", (self.tenant,))
        self.assert_status(404, key)
        self.assertEqual(self.call(matter=None)["matters"], [])
        with psycopg.connect(self.admin) as db:
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role,restricted_ok)
                          VALUES (%s,%s,%s,'reader',true)""", (self.tenant, self.matter, self.actor))
        self.assertEqual(self.call(matter=None)["matters"][0]["roles"], ["reader"])
        self.assert_status(403, key)
        with psycopg.connect(self.admin) as db:
            db.execute("UPDATE ccm.grants SET restricted_ok=true WHERE tenant_id=%s AND member_id=%s",
                       (self.tenant, self.actor))
        self.assert_status(409, key)
        self.assertEqual(self.call(callback=lambda data, actor, roles, owners, *rest: {"ids": sorted(owners)}),
                         {"ids": [self.actor]})

    def test_failing_audit_rolls_back_revision_and_receipt(self):
        # Inject a sink failure *after* both inserts, without changing schema or permissions.
        from unittest.mock import patch
        key = str(uuid4())
        with patch.object(storage, "_audit", side_effect=psycopg.OperationalError("offline")):
            self.assert_status(503, key)
        with psycopg.connect(self.admin) as db:
            for table in ("snapshots", "receipts", "audit"):
                total = db.execute("SELECT count(*) FROM ccm." + table + " WHERE tenant_id=%s",
                                   (self.tenant,)).fetchone()[0]
                self.assertEqual(total, 0)
        self.assertEqual(self.call(key), {"count": 1})

    def test_approval_race(self):
        from threading import Barrier
        from datetime import timedelta
        import domain

        def command(action, body, revision=None, sub="author"):
            def apply(data, actor, roles, owners, today, context):
                payload = body(today) if callable(body) else body
                return domain.execute(data, actor, roles, owners, today, action, payload, revision)
            return self.call(str(uuid4()), apply, subject=sub)

        e = command("evidence", dict(label="Pilot", locator="p1", source_version="1",
                                     digest="a"*64, quote="Pilot only"))
        draft = command("draft", lambda today: dict(
            question="Pilot?", outcome="Yes", rationale="Limited", assumptions=["Fictional"],
            alternatives=[], jurisdictions=["GB"], language="en", owner_id=self.actor,
            effective_on=str(today-timedelta(days=1)), review_on=str(today+timedelta(days=10)),
            dependencies=[], citations=[dict(evidence_id=e["id"], supports=k, explanation="Minutes")
                                        for k in ("outcome", "rationale")]))
        transition = dict(id=draft["id"], version_id=draft["version_id"], reason="Review")
        command("submit", transition, 1)
        barrier = Barrier(2)

        def compete(action):
            barrier.wait(timeout=5)
            try:
                return command(action, transition, 2, "reviewer")["state"]
            except domain.Error as exc:
                return exc.status

        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(compete, ["approve", "reject"]))
        self.assertEqual(len([v for v in outcomes if v in ("approved", "rejected")]), 1)
        self.assertTrue(412 in outcomes or 404 in outcomes)
        with psycopg.connect(self.admin) as db:
            row = db.execute("""SELECT data FROM ccm.snapshots WHERE tenant_id=%s
                              ORDER BY revision DESC LIMIT 1""", (self.tenant,)).fetchone()[0]
        self.assertFalse(set(row) & {"decisions", "versions", "dependencies", "tasks"})
        with psycopg.connect(self.admin) as db:
            revision, = db.execute("""SELECT max(revision) FROM ccm.snapshots
                                      WHERE tenant_id=%s""", (self.tenant,)).fetchone()
            payload, = db.execute("""SELECT payload FROM ccm.derived_records
                                     WHERE tenant_id=%s AND revision=%s AND kind='version'
                                       AND object_id=%s""",
                                  (self.tenant, revision, draft["version_id"])).fetchone()
        self.assertEqual(len(payload["events"]), 3)

    def test_minimal_denial_survives_rollback(self):
        request = str(uuid4())
        with self.assertRaises(storage.Error):
            storage.run(self.dsn, self.tenant, self.issuer, self.subject, str(uuid4()), None,
                        "a"*64, None, request, "detail")
        with psycopg.connect(self.admin) as db:
            audit = db.execute("""SELECT matter_id, action, status, operation FROM ccm.audit
                                  WHERE request_id=%s""", (request,)).fetchall()
            self.assertEqual(audit, [(None, "denied", 404, "detail")])
