"""End-to-end checks use real signatures and the restricted PostgreSQL login."""
import os
import time
import unittest
from uuid import uuid4
from datetime import datetime, timezone, timedelta

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import Tenant, create_app
from test_storage import seed



SKIP = os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL")


@unittest.skipUnless(SKIP, "requires PostgreSQL")
class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public = cls.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def setUp(self):
        tenant, self.iss, _, self.matter, self.author = seed()
        cfg = Tenant(tenant, self.iss, "ccm", self.public)
        self.client = TestClient(create_app(os.environ["DATABASE_URL"],
                                            {"testserver":cfg}, os.urandom(32)))
        self.path = "/v1/matters/" + self.matter + "/"

    def auth(self, sub="author", **changes):
        now = int(time.time())
        claims = dict(sub=sub, iss=self.iss, aud="ccm", iat=now, nbf=now, exp=now+120)
        token = jwt.encode(claims | changes, self.key, algorithm="RS256", headers={"typ":"at+jwt"})
        return {"Authorization":"Bearer " + token}

    def test_identity(self):
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        self.assertEqual(self.client.get("/v1/me", headers=self.auth()).json()["member_id"],
                         self.author)
        for headers in [{}, self.auth(exp=1), self.auth(aud="other"), self.auth(nbf=9999999999),
                        self.auth(iss="https://other.example"), self.auth() | {"host":"unknown"}]:
            result = self.client.get("/v1/me", headers=headers)
            self.assertEqual(result.status_code, 401)
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertNotIn(self.author, result.text)

    def test_rejection(self):
        headers = self.auth() | {"Content-Type":"application/json"}
        for raw, status in [(b'{"private":1,"private":2}',422), (b" " * 262145,413), (b"{}",428)]:
            result = self.client.post(self.path+"draft", headers=headers, content=raw)
            self.assertEqual(result.status_code, status)
            self.assertNotIn("private", result.text)
        self.assertEqual(self.client.post(self.path+"search", json={"query":"abc"},
                                          headers=self.auth("outsider")).status_code, 404)

    def test_handover(self):
        def write(action, body, sub="author", etag=None, key=None, expected=200):
            headers = self.auth(sub) | {"Idempotency-Key":key or str(uuid4())}
            if etag:
                headers["If-Match"] = etag
            reply = self.client.post(self.path+action, headers=headers, json=body)
            self.assertEqual(reply.status_code, expected, (action, reply.text))
            if expected < 300:
                self.assertEqual(reply.headers["etag"], '"%s"' % reply.json()["revision"])
            return reply.json()

        def search(mode):
            result = self.client.post(self.path+"search", headers=self.auth("reader"),
                                      json={"query":"trial", "mode":mode})
            self.assertEqual(result.status_code, 200)
            return result.json()["items"]

        key = str(uuid4())
        source = dict(label="Minutes", source_version="one", digest="a"*64,
                      locator="p1", quote="  Trial limited to test data.  ")
        item = write("evidence", source, key=key, expected=201)
        self.assertEqual(write("evidence", source, key=key, expected=201), item)
        write("evidence", source | {"label":"other"}, key=key, expected=409)
        today = datetime.now(timezone.utc).date()
        draft = dict(question="Trial?", outcome="Limited pilot", rationale="No customer data",
                     assumptions=["Synthetic"], alternatives=[], jurisdictions=["SG"],
                     language="en", owner_id=self.author, effective_on=str(today-timedelta(days=1)),
                     review_on=str(today+timedelta(days=7)), dependencies=[],
                     citations=[dict(evidence_id=item["id"], supports=k, explanation="Minutes")
                                for k in ("outcome", "rationale")])
        d = write("draft", draft, expected=201)
        transition = dict(id=d["id"], version_id=d["version_id"], reason="Confirmed scope")
        write("submit", transition, etag='"1"')
        self.assertEqual(search("current"), [])
        write("approve", transition, "reviewer", '"1"', expected=412)
        write("approve", transition, "reviewer", '"2"')
        self.assertEqual(search("current")[0]["decision_id"], d["id"])
        write("add_evidence", {k:v for k,v in source.items() if k != "label"} |
              {"id":item["source_id"], "source_version":"two", "digest":"b"*64}, etag='"1"')
        self.assertEqual(search("current"), [])
        self.assertEqual(search("review_required")[0]["decision_id"], d["id"])

    def test_hold_replay_and_dual_control(self):
        import psycopg
        with psycopg.connect(os.environ["ADMIN_URL"]) as db:
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role)
                          SELECT tenant_id,matter_id,member_id,'custodian' FROM ccm.grants
                          WHERE matter_id=%s AND role IN ('editor','reviewer')""", (self.matter,))

        def post(action, body, user="author", revision=None):
            headers = self.auth(user) | {"Idempotency-Key":str(uuid4())}
            if revision:
                headers["If-Match"] = f'"{revision}"'
            return self.client.post(self.path+action, headers=headers, json=body)
        held = post("hold", {"reason":"Investigation"})
        self.assertEqual(held.status_code, 201)
        body = {"id":held.json()["id"], "reason":"Closed"}
        proposal = post("request_release", body, revision=1)
        self.assertEqual(proposal.status_code, 200)
        body.update(request_id=proposal.json()["request_id"])
        self.assertEqual(post("release", body, revision=2).status_code, 403)
        self.assertEqual(post("release", body, "reviewer", 2).status_code, 200)
        self.assertEqual(post("release", body, "reviewer", 2).status_code, 412)
        result = self.client.post(self.path+"holds", headers=self.auth("reader"), json={})
        self.assertEqual(result.status_code, 403)
        self.assertNotIn("Investigation", result.text)

    def test_quote_job_and_source_revocation(self):
        def post(action, payload, revision=None):
            headers = self.auth()
            if action not in {"quotes", "search"}:
                headers["Idempotency-Key"] = str(uuid4())
            if revision:
                headers["If-Match"] = f'"{revision}"'
            return self.client.post(self.path+action, headers=headers, json=payload)
        source = dict(label="Minutes", source_version="one", digest="a"*64,
                      locator="p1", quote="  Trial limited to test data.  ")
        item = post("evidence", source).json()
        task = post("quote_job", dict(evidence_ids=[item["id"]], language="en")).json()
        identity = dict(id=task["id"])
        result = post("quotes", identity).json()
        self.assertEqual(result["claims"][0]["text"], source["quote"])
        self.assertEqual(post("review_quote", identity | dict(index=0, disposition="accept"),
                              1).status_code, 200)
        self.assertEqual(post("search", {"query":"Trial"}).json()["items"], [])
        updated = dict(id=item["source_id"], source_version="two", locator="p2",
                       digest="b"*64, quote="New terms")
        self.assertEqual(post("add_evidence", updated, 1).status_code, 200)
        self.assertEqual(post("quotes", identity).status_code, 409)

    def test_revision_withdrawal_dependency_and_translation(self):
        def write(action, body, sub="author", etag=None, expected=200):
            headers = self.auth(sub)
            if action not in {"detail", "history", "search", "queue", "impact",
                              "holds", "get_evidence"}:
                headers["Idempotency-Key"] = str(uuid4())
            if etag:
                headers["If-Match"] = etag
            reply = self.client.post(self.path + action, headers=headers, json=body)
            self.assertEqual(reply.status_code, expected, (action, reply.text))
            return reply.json()

        item = write("evidence", dict(label="Minutes", source_version="one", digest="a" * 64,
                                      locator="p1", quote="  Trial limited to test data.  "),
                     expected=201)
        dependency = write("dependency", dict(kind="policy", label="Trial policy"), expected=201)
        self.assertEqual(dependency["revision"], 1)
        today = datetime.now(timezone.utc).date()
        content = dict(question="Trial?", entity="Arbor UK Ltd", outcome="Limited pilot",
                       rationale="No customer data", assumptions=["Synthetic"], alternatives=[],
                       jurisdictions=["SG"], language="en", owner_id=self.author,
                       effective_on=str(today - timedelta(days=1)),
                       review_on=str(today + timedelta(days=7)),
                       translation=dict(language="en", text="Synthetic translation",
                                        reviewer_id=self.author),
                       dependencies=[dict(dependency_id=dependency["id"], observed_revision=1)],
                       citations=[dict(evidence_id=item["id"], supports=k, explanation="Minutes")
                                  for k in ("outcome", "rationale")])
        draft = write("draft", content, expected=201)
        transition = dict(id=draft["id"], version_id=draft["version_id"], reason="Submit")
        write("submit", transition, etag='"1"')
        write("approve", transition, "reviewer", '"2"')
        detail = write("detail", {"id": draft["id"]}, "reader")
        self.assertEqual(detail["revision"], 3)
        self.assertEqual(detail["published"]["entity"], "Arbor UK Ltd")
        self.assertEqual(detail["published"]["translation"]["text"], "Synthetic translation")
        revised = write("revise", content | dict(id=draft["id"], base_id=detail["published"]["version_id"],
                                                 reason="Clarify scope"), etag='"3"')
        self.assertEqual((revised["state"], revised["revision"]), ("draft", 4))
        replacement = dict(id=draft["id"], version_id=revised["version_id"], reason="Submit revision")
        write("submit", replacement, etag='"4"')
        write("approve", replacement, "reviewer", '"5"')
        detail = write("detail", {"id": draft["id"]}, "reader")
        self.assertEqual(detail["revision"], 6)
        self.assertEqual([v["entity"] for v in write("history", {"id": draft["id"]}, "reader")["items"]],
                         ["Arbor UK Ltd", "Arbor UK Ltd"])
        withdrawn = write("withdraw", dict(id=draft["id"],
                                           version_id=detail["published"]["version_id"],
                                           reason="Superseded"), "reviewer", '"6"')
        self.assertEqual((withdrawn["state"], withdrawn["applicability"]), ("withdrawn", "withdrawn"))
        self.assertEqual(write("search", {"query": "Trial", "mode": "current"}, "reader")["items"], [])
        history = write("search", {"query": "Trial", "mode": "history"}, "reader")["items"]
        self.assertEqual([row["state"] for row in history], ["withdrawn", "superseded"])

    def test_assets(self):
        for file in ("index.html","workspace.html","workspace.mjs","workspace.css","client.mjs","demo.mjs","contracts.generated.mjs"):
            reply = self.client.get("/ui/"+file)
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.headers["x-frame-options"], "DENY")
            self.assertIn("no-store", reply.headers["cache-control"])
        self.assertEqual(self.client.get("/ui/client.test.mjs").status_code, 404)
