import unittest
from datetime import date
from uuid import uuid4
import domain


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.data = {}
        self.users = {role: str(uuid4()) for role in ("editor", "reviewer", "reader", "custodian")}
        self.active = set(self.users.values())
        self.today = date(2026, 1, 1)
        self.seed = dict(label="Minutes", source_version="1", digest="a"*64,
                         locator="Paragraph 2", quote="  cité  ")
        self.e = self.call("evidence", self.seed)

    def call(self, action, body, revision=None, role="editor"):
        return domain.execute(self.data, self.users[role], {role}, self.active,
                              self.today, action, body, revision)

    def failed(self, status, *args):
        with self.assertRaises(domain.Error) as exc:
            self.call(*args)
        self.assertEqual(exc.exception.status, status)

    def content(self, evidence=None, deps=(), **kwargs):
        payload = dict(question="Trial? हिंदी", outcome="Yes", rationale="Limited",
                       assumptions=["Test only"], alternatives=[], jurisdictions=["IN"],
                       language="hi", owner_id=self.users["editor"], effective_on="2026-01-01",
                       review_on="2026-02-01", expires_on=None,
                       citations=[dict(evidence_id=(evidence or self.e)["id"], supports=k,
                                       explanation="Minutes") for k in ("outcome", "rationale")],
                       dependencies=[dict(dependency_id=d["id"], observed_revision=d["revision"])
                                     for d in deps])
        return payload | kwargs

    def transition(self, item, action, role="reviewer"):
        return self.call(action, dict(id=item["id"], version_id=item["version_id"],
                                      reason="Test"), item["revision"], role)

    def publish(self, **kwargs):
        draft = self.call("draft", self.content(**kwargs))
        return self.transition(self.transition(draft, "submit", "editor"), "approve")

    def test_first_approval(self):
        item = self.publish()
        self.assertEqual(item["applicability"], "current")
        self.assertEqual(self.call("search", {"query": "trial"})["items"][0]["decision_id"],
                         item["id"])

    def test_unknown_citation(self):
        self.failed(404, "draft", self.content(evidence={"id": str(uuid4())}))
