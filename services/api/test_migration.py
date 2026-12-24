"""Integration checks for migration 002. Run only on disposable PostgreSQL."""
import os
import unittest
from uuid import uuid4

import psycopg

import domain
import storage
from test_storage import seed


class SourcePolicies(unittest.TestCase):
    def setUp(self):
        self.tenant, self.issuer, _, self.matter, self.author = seed()
        self.dsn = os.environ["DATABASE_URL"]
        self.admin = os.environ["ADMIN_URL"]
        with psycopg.connect(self.admin) as db:
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role)
                          VALUES (%s,%s,%s,'custodian')""",
                       (self.tenant, self.matter, self.author))
        self.payload = dict(label="Label_canary", locator="Locator_canary", source_version="one",
                            quote="  क्वेरी_canary  ", digest="a"*64)
        self.key = str(uuid4())
        self.initial = self.call("evidence", self.payload, key=self.key)

    def call(self, action, body, revision=None, actor="author", key=None):
        def apply(data, user, roles, owners, today, _):
            return domain.execute(data, user, roles, owners, today, action, body, revision)
        write = action not in domain.READ_ACTIONS
        return storage.run(self.dsn, self.tenant, self.issuer, actor, self.matter,
                           (key or str(uuid4())) if write else None, "a"*64, apply)

    def identity(self, db, actor):
        db.execute("""SELECT set_config('ccm.tenant',%s,true),
                             set_config('ccm.issuer',%s,true),
                             set_config('ccm.subject',%s,true)""", (self.tenant, self.issuer, actor))

    def visible(self, actor):
        with psycopg.connect(self.dsn) as db:
            self.identity(db, actor)
            return db.execute("""SELECT label,locator,excerpt FROM ccm.source_payloads
                                 WHERE matter_id=%s""", (self.matter,)).fetchall()

    def test_replay_mixed_access_and_revocation(self):
        lookup = dict(id=self.initial["id"])
        self.assertEqual(self.initial, self.call("evidence", self.payload, key=self.key))
        self.assertEqual(self.visible("reader"), [("Label_canary","Locator_canary","  क्वेरी_canary  ")])
        self.assertEqual(self.visible("outsider"), [])
        source = dict(id=self.initial["source_id"], state="available",
                      visibility="allowlist", readers=[self.author])
        self.call("source", source, 1)
        self.assertEqual(self.visible("reader"), [])
        with self.assertRaises(domain.Error) as hidden:
            self.call("get_evidence", lookup, actor="reader")
        self.assertEqual(hidden.exception.status, 404)
        self.assertEqual(self.call("get_evidence", lookup)["quote"], self.payload["quote"])
        self.call("source", source | {"state":"quarantined"}, 2)
        self.assertEqual(self.visible("author"), [])
        self.call("source", source | {"state":"retired"}, 3)
        self.assertEqual(self.visible("author")[0][2], self.payload["quote"])
        with psycopg.connect(self.admin) as db:
            for sql in ("SELECT data::text FROM ccm.snapshots", "SELECT result::text FROM ccm.receipts"):
                for row in db.execute(sql + " WHERE tenant_id=%s", (self.tenant,)):
                    self.assertNotIn("_canary", row[0])

    def test_sql_denies_mutation_and_missing_context(self):
        with psycopg.connect(self.dsn, autocommit=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ccm.source_payloads").fetchone()[0], 0)
            for sql in ("UPDATE ccm.source_payloads SET excerpt='other'", "DELETE FROM ccm.source_payloads"):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(sql)

    def test_missing_visible_payload_stops_reads(self):
        with psycopg.connect(self.admin) as db:
            db.execute("DELETE FROM ccm.source_payloads WHERE tenant_id=%s", (self.tenant,))
        with self.assertRaises(storage.Error) as missing:
            self.call("get_evidence", dict(id=self.initial["id"]))
        self.assertEqual(missing.exception.status, 503)

    def test_reviewer_cannot_reinsert_old_acl(self):
        source = dict(id=self.initial["source_id"], state="available",
                      visibility="allowlist", readers=[self.author])
        self.call("source", source, 1)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with psycopg.connect(self.dsn) as db:
                self.identity(db, "reviewer")
                db.execute("""INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
                              SELECT tenant_id,matter_id,3,data FROM ccm.snapshots
                              WHERE tenant_id=%s AND matter_id=%s AND revision=1""",
                           (self.tenant, self.matter))
        self.assertEqual(self.visible("reviewer"), [])

    def test_provider_expiry_hides_old_payloads_and_blocks_receipts(self):
        def execute(callback, key):
            return storage.run(self.dsn, self.tenant, self.issuer, "author", self.matter,
                               key, "c"*64, callback)

        def add(data, actor, roles, owners, today, _):
            result = domain.execute(data, actor, roles, owners, today, "evidence",
                                    dict(self.payload, label="Synthetic import", quote="provider"), None)
            data["sources"][result["source_id"]].update(provider=True, fresh_until=4102444800,
                                                         visibility="allowlist", readers=[actor])
            return result

        created = execute(add, str(uuid4()))
        self.assertEqual(len(self.visible("author")), 2)
        self.assertEqual(len(self.visible("reader")), 1)

        def lapse(data, *_):
            data["sources"][created["source_id"]]["fresh_until"] = 1
            return {"id": created["id"]}

        key = str(uuid4())
        execute(lapse, key)
        self.assertEqual(len(self.visible("author")), 1)
        with self.assertRaises(storage.Error) as stale:
            execute(lapse, key)
        self.assertEqual(stale.exception.status, 409)
