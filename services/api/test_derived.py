"""Integration checks for migration 003 derived-field isolation."""
import os
import time
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import psycopg
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import domain
import storage
from app import Tenant, create_app
from test_storage import seed


@unittest.skipUnless(os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL"), "requires PostgreSQL")
class DerivedIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public = cls.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def setUp(self):
        self.dsn = os.environ["DATABASE_URL"]
        self.admin = os.environ["ADMIN_URL"]
        self.tenant, self.issuer, _, self.matter, self.author = seed()
        self.limited = str(uuid4())
        with psycopg.connect(self.admin) as db:
            db.execute("UPDATE ccm.matters SET restricted=true WHERE tenant_id=%s AND id=%s",
                       (self.tenant, self.matter))
            db.execute("UPDATE ccm.grants SET restricted_ok=true WHERE tenant_id=%s", (self.tenant,))
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role,restricted_ok)
                          VALUES (%s,%s,%s,'custodian',true)""",
                       (self.tenant, self.matter, self.author))
            db.execute("INSERT INTO ccm.members(tenant_id,id,issuer,subject) VALUES (%s,%s,%s,'limited')",
                       (self.tenant, self.limited, self.issuer))
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role,restricted_ok)
                          VALUES (%s,%s,%s,'reader',false)""",
                       (self.tenant, self.matter, self.limited))
        cfg = Tenant(self.tenant, self.issuer, "ccm", self.public)
        self.client = TestClient(create_app(self.dsn, {"testserver": cfg}, os.urandom(32)))
        self.path = "/v1/matters/" + self.matter + "/"
        self.build_history()

    def auth(self, subject="author"):
        now = int(time.time())
        claims = dict(sub=subject, iss=self.issuer, aud="ccm", iat=now, nbf=now, exp=now + 120)
        token = jwt.encode(claims, self.key, algorithm="RS256", headers={"typ": "at+jwt"})
        return {"Authorization": "Bearer " + token}

    def read(self, action, body, subject="author"):
        reply = self.client.post(self.path + action, headers=self.auth(subject), json=body)
        return reply.status_code, reply.json()

    def command(self, action, body, revision=None, actor="author"):
        def apply(data, user, roles, owners, today, _):
            return domain.execute(data, user, roles, owners, today, action, body, revision)
        write = action not in domain.READ_ACTIONS
        return storage.run(self.dsn, self.tenant, self.issuer, actor, self.matter,
                           str(uuid4()) if write else None, "d" * 64, apply)

    def identity(self, db, subject):
        db.execute("""SELECT set_config('ccm.tenant',%s,true),
                             set_config('ccm.issuer',%s,true),
                             set_config('ccm.subject',%s,true)""",
                   (self.tenant, self.issuer, subject))

    def build_history(self):
        today = datetime.now(UTC).date()
        self.today = today
        self.evidence = self.command("evidence", dict(
            label="Label_canary", locator="Locator_canary", source_version="one",
            digest="a" * 64, quote="  Quote_canary \u03a9  "))
        self.source_id = self.evidence["source_id"]
        dep = self.command("dependency", dict(kind="policy", label="Label_dep_canary"))
        self.dependency_id = dep["id"]
        content = dict(
            question="Question_canary_v1", outcome="Outcome_canary_v1",
            rationale="Rationale_canary_v1", assumptions=["Assumption_canary"],
            alternatives=["Alternative_canary"], jurisdictions=["GB"], language="en",
            owner_id=self.author,
            effective_on=str(today - timedelta(days=1)),
            review_on=str(today + timedelta(days=10)),
            dependencies=[dict(dependency_id=dep["id"], observed_revision=dep["revision"])],
            citations=[dict(evidence_id=self.evidence["id"], supports=k,
                            explanation="Explanation_canary_" + k)
                       for k in ("outcome", "rationale")])
        self.first = self.command("draft", content)
        first_transition = dict(id=self.first["id"], version_id=self.first["version_id"],
                                reason="Submit_reason_canary")
        self.command("submit", first_transition, 1)
        self.command("approve", first_transition | {"reason": "Approve_reason_canary"},
                     2, "reviewer")
        change = self.command("change", dict(
            id=dep["id"], effective_on=str(today - timedelta(days=1)),
            summary="Summary_change_canary", evidence_id=self.evidence["id"]),
            dep["revision"], "reviewer")
        replacement = content | dict(
            question="Question_canary_v2", outcome="Outcome_canary_v2",
            rationale="Rationale_canary_v2",
            dependencies=[dict(dependency_id=dep["id"], observed_revision=change["revision"])])
        draft = self.command("revise", replacement | dict(
            id=self.first["id"], base_id=self.first["version_id"],
            reason="Revise_reason_canary"), 3)
        second_transition = dict(id=draft["id"], version_id=draft["version_id"],
                                 reason="Submit2_reason_canary")
        self.command("submit", second_transition, 4)
        self.second = self.command("approve",
                                   second_transition | {"reason": "Approve2_reason_canary"},
                                   5, "reviewer")

    def derived_text(self, subject):
        with psycopg.connect(self.dsn) as db:
            self.identity(db, subject)
            rows = db.execute("""SELECT kind,payload::text FROM ccm.derived_records
                                 WHERE matter_id=%s""", (self.matter,)).fetchall()
        return rows, " ".join(text for _, text in rows)

    def test_snapshot_strips_and_derived_preserves_replacement(self):
        with psycopg.connect(self.admin) as db:
            snapshots = db.execute("SELECT data::text,data FROM ccm.snapshots WHERE tenant_id=%s",
                                   (self.tenant,)).fetchall()
            canaries = ["Question_canary_v1", "Question_canary_v2", "Outcome_canary_v1",
                        "Outcome_canary_v2", "Rationale_canary_v1", "Rationale_canary_v2",
                        "Assumption_canary", "Alternative_canary", "Explanation_canary_outcome",
                        "Explanation_canary_rationale", "Submit_reason_canary",
                        "Submit2_reason_canary", "Approve_reason_canary", "Approve2_reason_canary",
                        "Revise_reason_canary",
                        "replacement approved", "Label_dep_canary", "Summary_change_canary",
                        "Quote_canary \u03a9", "Label_canary", "Locator_canary"]
            for text, data in snapshots:
                for canary in canaries:
                    self.assertNotIn(canary, text)
                self.assertFalse(set(data) & {"decisions", "versions", "dependencies", "tasks"})
            revision, = db.execute("""SELECT max(revision) FROM ccm.snapshots
                                      WHERE tenant_id=%s AND matter_id=%s""",
                                   (self.tenant, self.matter)).fetchone()
            rows = db.execute("""SELECT kind,object_id,payload,evidence_ids::text
                                 FROM ccm.derived_records WHERE tenant_id=%s AND matter_id=%s
                                   AND revision=%s""",
                              (self.tenant, self.matter, revision)).fetchall()
        kinds = {kind for kind, _, _, _ in rows}
        self.assertEqual(kinds, {"decision", "version", "dependency", "task"})
        versions = {oid: payload for kind, oid, payload, _ in rows if kind == "version"}
        self.assertEqual(versions[self.first["version_id"]]["rationale"], "Rationale_canary_v1")
        self.assertEqual(versions[self.second["version_id"]]["rationale"], "Rationale_canary_v2")
        self.assertEqual(versions[self.first["version_id"]]["events"][-1]["action"], "superseded")
        self.assertEqual(versions[self.first["version_id"]]["events"][-1]["reason"],
                         "replacement approved")
        self.assertEqual(versions[self.second["version_id"]]["events"][-1]["reason"],
                         "Approve2_reason_canary")
        dep = next(payload for kind, _, payload, _ in rows if kind == "dependency")
        self.assertEqual(dep["label"], "Label_dep_canary")
        self.assertEqual(dep["changes"][0]["summary"], "Summary_change_canary")
        self.assertTrue(all(payload["closed_by_version"] == self.second["version_id"]
                            for kind, _, payload, _ in rows if kind == "task"))
        self.assertTrue(any(str(self.evidence["id"]) in ids for kind, _, _, ids in rows
                            if kind == "version"))

        status, detail = self.read("detail", {"id": self.first["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(detail["published"]["rationale"], "Rationale_canary_v2")
        status, history = self.read("history", {"id": self.first["id"]}, "reader")
        self.assertEqual(status, 200)
        states = [item["state"] for item in history["items"]]
        self.assertEqual(states, ["approved", "superseded"])
        status, current = self.read("search", {"query": "Rationale_canary_v2"}, "reader")
        self.assertEqual(status, 200)
        self.assertEqual([item["version_id"] for item in current["items"]],
                         [self.second["version_id"]])
        status, old = self.read("search", {"query": "Rationale_canary_v1", "mode": "current"}, "reader")
        self.assertEqual((status, old["items"]), (200, []))
        status, historical = self.read("search", {"query": "Rationale_canary_v1", "mode": "history"},
                                       "reader")
        self.assertEqual([item["version_id"] for item in historical["items"]],
                         [self.first["version_id"]])

    def test_outsider_sql_api_audit_and_search_hide_text(self):
        with psycopg.connect(self.dsn) as db:
            for subject in ("outsider", "limited"):
                self.identity(db, subject)
                self.assertEqual(db.execute("""SELECT label,locator,excerpt FROM ccm.source_payloads
                                               WHERE matter_id=%s""", (self.matter,)).fetchall(), [])
                rows = db.execute("SELECT payload::text FROM ccm.derived_records WHERE matter_id=%s",
                                  (self.matter,)).fetchall()
                self.assertEqual(rows, [])
                function = db.execute("""SELECT payload::text FROM ccm.derived_snapshot(%s,%s,
                                         (SELECT max(revision) FROM ccm.snapshots
                                          WHERE tenant_id=%s AND matter_id=%s))""",
                                      (self.tenant, self.matter, self.tenant, self.matter)).fetchall()
                self.assertEqual(function, [])
        with psycopg.connect(self.admin) as db:
            revision, = db.execute("""SELECT max(revision) FROM ccm.snapshots
                                      WHERE tenant_id=%s AND matter_id=%s""",
                                   (self.tenant, self.matter)).fetchone()
            self.identity(db, "author")
            function = db.execute("""SELECT payload::text FROM ccm.derived_snapshot(%s,%s,%s)""",
                                  (self.tenant, self.matter, revision)).fetchall()
            self.assertTrue(any("Rationale_canary_v2" in row[0] for row in function))
            audit = " ".join(row[0] for row in db.execute(
                "SELECT to_jsonb(a)::text FROM ccm.audit a WHERE tenant_id=%s", (self.tenant,)))
            for canary in ("Question_canary", "Rationale_canary", "Quote_canary", "Label_canary"):
                self.assertNotIn(canary, audit)
        for subject, expected_search in (("outsider", 404), ("limited", 404)):
            status, detail = self.read("detail", {"id": self.first["id"]}, subject)
            self.assertEqual(status, 404)
            self.assertNotIn("Rationale_canary", str(detail))
            status, search = self.read("search", {"query": "Rationale_canary"}, subject)
            self.assertEqual(status, expected_search)
            self.assertNotIn("Rationale_canary", str(search))
            reply = self.client.get("/v1/me", headers=self.auth(subject))
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json()["matters"], [])
            self.assertNotIn("Rationale_canary", reply.text)

    def test_reader_source_permission_and_freshness_filter_derived_sql(self):
        _, text = self.derived_text("reader")
        self.assertIn("Rationale_canary_v2", text)
        status, detail = self.read("detail", {"id": self.first["id"]}, "reader")
        self.assertEqual((status, detail["published"]["rationale"]),
                         (200, "Rationale_canary_v2"))
        self.command("source", dict(id=self.source_id, state="available", visibility="allowlist",
                                    readers=[self.author]), 1)
        _, text = self.derived_text("reader")
        for canary in ("Rationale_canary_v1", "Rationale_canary_v2", "Question_canary_v2",
                       "Summary_change_canary"):
            self.assertNotIn(canary, text)
        status, _ = self.read("detail", {"id": self.first["id"]}, "reader")
        self.assertEqual(status, 404)
        status, search = self.read("search", {"query": "Rationale_canary"}, "reader")
        self.assertEqual((status, search["items"]), (200, []))
        _, author_text = self.derived_text("author")
        self.assertIn("Rationale_canary_v2", author_text)
        status, detail = self.read("detail", {"id": self.first["id"]}, "author")
        self.assertEqual((status, detail["published"]["rationale"]),
                         (200, "Rationale_canary_v2"))
        self.command("source", dict(id=self.source_id, state="available", visibility="matter",
                                    readers=[]), 2)
        with psycopg.connect(self.admin) as db:
            db.execute("""UPDATE ccm.snapshots
                          SET data = jsonb_set(data, ARRAY['sources',%s],
                              (data->'sources'->%s) || '{"provider":true,"fresh_until":1}'::jsonb)
                          WHERE tenant_id=%s AND matter_id=%s
                            AND revision=(SELECT max(revision) FROM ccm.snapshots
                                          WHERE tenant_id=%s AND matter_id=%s)""",
                       (self.source_id, self.source_id, self.tenant, self.matter,
                        self.tenant, self.matter))
        _, text = self.derived_text("reader")
        self.assertNotIn("Rationale_canary_v2", text)
        status, _ = self.read("detail", {"id": self.first["id"]}, "reader")
        self.assertEqual(status, 404)
        status, _ = self.read("detail", {"id": self.first["id"]}, "author")
        self.assertEqual(status, 404)

    def test_derived_table_forced_rls_and_append_only(self):
        with psycopg.connect(self.dsn, autocommit=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ccm.derived_records").fetchone()[0], 0)
            for sql in ("UPDATE ccm.derived_records SET payload='{}'::jsonb",
                        "DELETE FROM ccm.derived_records"):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(sql)
            row = db.execute("""SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
                                WHERE oid='ccm.derived_records'::regclass""").fetchone()
            self.assertEqual(row, (True,))
