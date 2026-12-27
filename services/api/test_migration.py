"""Integration checks for migration 002. Run only on disposable PostgreSQL."""
import os
import unittest
from uuid import uuid4

import psycopg

import domain
import storage
from test_storage import seed



SKIP = os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL")


@unittest.skipUnless(SKIP, "requires PostgreSQL")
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



@unittest.skipUnless(SKIP, "requires PostgreSQL")
class DerivedMigration(unittest.TestCase):
    def test_003_marker_and_old_binary_readiness_fails(self):
        dsn, admin = os.environ["DATABASE_URL"], os.environ["ADMIN_URL"]
        self.assertTrue(storage.ready(dsn))
        with psycopg.connect(dsn) as db:
            marker, = db.execute(
                "SELECT obj_description('ccm'::regnamespace,'pg_namespace')").fetchone()
            self.assertEqual(marker, "ccm-004")
            old = db.execute("""
                SELECT current_user='ccm_runtime' AND session_user=current_user
                  AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb)
                  AND current_setting('row_security')='on'
                  AND obj_description('ccm'::regnamespace,'pg_namespace')='ccm-003'
                  AND (SELECT count(*)=9 AND bool_and(c.relrowsecurity AND c.relforcerowsecurity
                          AND c.relowner<>r.oid AND row_security_active(c.oid)
                          AND NOT has_table_privilege(c.oid,'UPDATE,DELETE,TRUNCATE')
                          AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid=c.oid))
                       FROM pg_class c WHERE c.relnamespace='ccm'::regnamespace
                         AND c.relname IN ('tenants','members','matters','grants',
                                           'receipts','snapshots','audit','source_payloads',
                                           'derived_records')
                         AND c.relkind='r')
                FROM pg_roles r WHERE r.rolname=current_user
            """).fetchone()[0]
            self.assertIs(old, False)
            current = db.execute("""
                SELECT (SELECT count(*)=9 AND bool_and(c.relrowsecurity AND c.relforcerowsecurity
                          AND c.relowner<>r.oid AND row_security_active(c.oid)
                          AND NOT has_table_privilege(c.oid,'UPDATE,DELETE,TRUNCATE')
                          AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid=c.oid))
                       FROM pg_class c WHERE c.relnamespace='ccm'::regnamespace
                         AND c.relname IN ('tenants','members','matters','grants','receipts',
                                           'snapshots','audit','source_payloads','derived_records')
                         AND c.relkind='r')
                FROM pg_roles r WHERE r.rolname=current_user
            """).fetchone()[0]
            self.assertTrue(current)
        with psycopg.connect(admin) as db:
            marker, = db.execute(
                "SELECT obj_description('ccm'::regnamespace,'pg_namespace')").fetchone()
            self.assertEqual(marker, "ccm-004")

    def test_004_append_helper_checks_writer_role(self):
        admin = os.environ["ADMIN_URL"]
        tenant, issuer, _, matter, _ = seed()
        with psycopg.connect(admin) as db:
            db.execute("""INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
                          VALUES (%s,%s,1,'{}'::jsonb)""", (tenant, matter))
            db.execute("SELECT set_config('ccm.tenant',%s,true),"
                       " set_config('ccm.issuer',%s,true),"
                       " set_config('ccm.subject','author',true)", (tenant, issuer))
            self.assertEqual(db.execute(
                "SELECT ccm.append_derived_revision(%s,%s,1,'[]'::jsonb)",
                (tenant, matter)).fetchone()[0], 0)
            db.execute("SELECT set_config('ccm.subject','outsider',true)", ())
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("SELECT ccm.append_derived_revision(%s,%s,1,'[]'::jsonb)",
                           (tenant, matter))

    def test_003_backfills_seeded_002_snapshot(self):
        import json
        from pathlib import Path
        from uuid import uuid4
        from psycopg import sql
        from psycopg.conninfo import conninfo_to_dict, make_conninfo

        admin = conninfo_to_dict(os.environ["ADMIN_URL"])
        name = "test_memory_mig_" + uuid4().hex[:8]
        target = admin | {"dbname": name}
        root = Path(__file__).resolve().parent
        schema = (root / "schema.sql").read_text().replace(
            "CREATE ROLE ccm_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;\n", "")
        ids = {key: str(uuid4()) for key in
               ("tenant", "matter", "source", "evidence", "decision", "version", "dependency")}
        fixture = {
            "sources": {ids["source"]: dict(
                id=ids["source"], revision=1, state="available", label="Legacy Label \u03a9",
                visibility="matter", readers=[], latest="1")},
            "evidence": {ids["evidence"]: dict(
                id=ids["evidence"], source_id=ids["source"], source_version="1",
                digest="a" * 64, locator="Legacy Locator", quote="  Legacy Quote \u03a9  ")},
            "decisions": {ids["decision"]: dict(
                id=ids["decision"], revision=1, published=ids["version"], working=None,
                versions=[ids["version"]])},
            "versions": {ids["version"]: dict(
                question="Legacy Question \u03a9", outcome="Legacy Outcome \u03a9",
                rationale="Legacy Rationale \u03a9", assumptions=["Legacy Assumption"],
                alternatives=[], jurisdictions=["GB"], language="en",
                effective_on="2026-01-01", review_on="2026-12-01", expires_on=None,
                owner_id=ids["decision"],
                citations=[dict(evidence_id=ids["evidence"], supports="outcome",
                                explanation="Legacy Explanation \u03a9")],
                dependencies=[], events=[dict(action="approved", reason="Legacy Reason \u03a9",
                                              actor_id=ids["decision"], ordinal=1,
                                              recorded_at="2026-01-01T00:00:00+00:00")])},
            "dependencies": {ids["dependency"]: dict(
                id=ids["dependency"], kind="policy", label="Legacy Policy \u03a9", revision=1,
                changes=[dict(id=str(uuid4()), actor_id=ids["decision"],
                              recorded_at="2026-01-01T00:00:00+00:00",
                              summary="Legacy Summary \u03a9", evidence_id=ids["evidence"],
                              effective_on="2026-01-01", revision=2)])},
            "tasks": {f"{ids['version']}/dependency/{uuid4()}": dict(
                version_id=ids["version"], cause="dependency", cause_ref=str(uuid4()),
                opened_at="2026-01-01T00:00:00+00:00")},
        }
        try:
            with psycopg.connect(os.environ["ADMIN_URL"], autocommit=True) as db:
                db.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name)))
            with psycopg.connect(make_conninfo(**target), autocommit=True) as db:
                db.execute(schema)
                db.execute("INSERT INTO ccm.tenants(id) VALUES (%s)", (ids["tenant"],))
                db.execute("""INSERT INTO ccm.matters(tenant_id,id,title) VALUES (%s,%s,'Migration')""",
                           (ids["tenant"], ids["matter"]))
                db.execute("""INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
                              VALUES (%s,%s,1,%s::jsonb)""",
                           (ids["tenant"], ids["matter"], json.dumps(fixture)))
                db.execute((root / "migrations" / "002_sources.sql").read_text())
                db.execute((root / "migrations" / "003_derived.sql").read_text())
                marker, = db.execute(
                    "SELECT obj_description('ccm'::regnamespace,'pg_namespace')").fetchone()
                self.assertEqual(marker, "ccm-003")
                db.execute((root / "migrations" / "004_derived_append.sql").read_text())
                marker, = db.execute(
                    "SELECT obj_description('ccm'::regnamespace,'pg_namespace')").fetchone()
                self.assertEqual(marker, "ccm-004")
                data, = db.execute("""SELECT data FROM ccm.snapshots WHERE tenant_id=%s""",
                                   (ids["tenant"],)).fetchone()
                self.assertFalse(set(data) & {"decisions", "versions", "dependencies", "tasks"})
                text = json.dumps(data)
                self.assertNotIn("\u03a9", text)
                quote, = db.execute("SELECT excerpt FROM ccm.source_payloads WHERE tenant_id=%s",
                                    (ids["tenant"],)).fetchone()
                self.assertEqual(quote, "  Legacy Quote \u03a9  ")
                rows = db.execute("""SELECT kind,payload,evidence_ids::text
                                     FROM ccm.derived_records WHERE tenant_id=%s""",
                                  (ids["tenant"],)).fetchall()
                self.assertEqual({kind for kind, _, _ in rows},
                                 {"decision", "version", "dependency", "task"})
                version = next(payload for kind, payload, _ in rows if kind == "version")
                self.assertEqual(version["rationale"], "Legacy Rationale \u03a9")
                self.assertEqual(version["events"][0]["reason"], "Legacy Reason \u03a9")
                dependency = next(payload for kind, payload, _ in rows if kind == "dependency")
                self.assertEqual(dependency["changes"][0]["summary"], "Legacy Summary \u03a9")
                evidence_text = next(ids for kind, _, ids in rows if kind == "version")
                self.assertIn(ids["evidence"], evidence_text)
                with self.assertRaises(psycopg.errors.CheckViolation):
                    db.execute("""INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data)
                                  SELECT tenant_id,matter_id,2,data || '{"decisions":{}}'::jsonb
                                  FROM ccm.snapshots WHERE tenant_id=%s AND matter_id=%s
                                    AND revision=1""",
                               (ids["tenant"], ids["matter"]))
        finally:
            with psycopg.connect(os.environ["ADMIN_URL"], autocommit=True) as db:
                db.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)))
