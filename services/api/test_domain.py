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

    def test_evidence_integrity_and_access(self):
        self.assertEqual(self.call("get_evidence", {"id": self.e["id"]})["quote"], "  cité  ")
        more = {k:v for k,v in self.seed.items() if k != "label"}
        more["id"] = self.e["source_id"]
        self.failed(409, "add_evidence", more, 1)
        self.failed(409, "add_evidence", dict(more, locator="Changed", digest="b"*64), 1)
        self.failed(403, "add_evidence", more, 1, "reader")
        self.assertEqual(self.call("add_evidence", dict(more, locator="3"), 1)["revision"], 2)
        self.failed(412, "add_evidence", dict(more, locator="4"), 1)

    def test_permissions_and_conflict(self):
        draft = self.call("draft", self.content())
        self.failed(404, "detail", {"id":draft["id"]}, None, "reader")
        b = dict(id=draft["id"], version_id=draft["version_id"], reason="Submit")
        self.failed(428, "submit", b)
        pending = self.transition(draft, "submit", "editor")
        self.failed(412, "submit", b, 1)
        with self.assertRaises(domain.Error) as err:
            domain.execute(self.data, self.users["editor"], {"reviewer", "editor"},
                           self.active, self.today, "approve", b, 2)
        self.assertEqual(err.exception.status, 403)
        self.transition(pending, "approve")
        self.failed(412, "reject", b, 2, "reviewer")
        self.assertEqual(len(self.call("history", {"id":draft["id"]})["items"][0]["events"]), 3)

    def test_structured_entity_and_translation_round_trip(self):
        translation = dict(language="en", text="English translation of the minute",
                           reviewer_id=self.users["reviewer"])
        item = self.publish(entity="Arbor UK Ltd", translation=translation)
        detail = self.call("detail", {"id": item["id"]}, None, "reader")
        self.assertEqual(detail["published"]["entity"], "Arbor UK Ltd")
        self.assertEqual(detail["published"]["translation"], translation)
        plain = self.publish(question="Plain?")
        detail = self.call("detail", {"id": plain["id"]}, None, "reader")
        self.assertIsNone(detail["published"]["entity"])
        self.assertIsNone(detail["published"]["translation"])
        self.call("revise", self.content(entity="Arbor India Pvt Ltd", translation=translation,
                                         id=item["id"], base_id=item["version_id"],
                                         reason="Entity correction"), item["revision"])
        history = self.call("history", {"id": item["id"]}, None, "editor")["items"]
        self.assertEqual([v["entity"] for v in history],
                         ["Arbor India Pvt Ltd", "Arbor UK Ltd"])

    def test_structured_entity_and_translation_validation(self):
        bad = [
            dict(entity="   "),
            dict(entity=7),
            dict(translation=dict(language="en", text="Missing reviewer")),
            dict(translation=dict(language="xx", text="Unknown language",
                                  reviewer_id=self.users["reviewer"])),
            dict(translation=dict(language="en", text="Unknown reviewer",
                                  reviewer_id=str(uuid4()))),
            dict(translation=dict(language="en", text=" ", reviewer_id=self.users["reviewer"])),
            dict(translation=dict(language="en", text="Extra", reviewer_id=self.users["reviewer"],
                                  extra=1)),
        ]
        for changes in bad:
            with self.subTest(changes=changes):
                self.failed(422, "draft", self.content(**changes))
                self.assertEqual(self.data["decisions"], {})

    def test_bad_contract(self):
        for changes in [dict(assumptions=[]), dict(jurisdictions=["XX"]),
                        dict(citations=[]), dict(language="klingon"), dict(state="approved"),
                        dict(owner_id=str(uuid4())), dict(review_on="2026-01-01"),
                        dict(expires_on="2025-02-29"), dict(author_id=str(uuid4())),
                        dict(dependencies=[None])]:
            with self.subTest(changes=changes):
                self.failed(422, "draft", self.content(**changes))
                self.assertEqual(self.data["decisions"], {})

    def test_date_boundaries_and_inactive_owner(self):
        for dates in [dict(effective_on="2026-01-02"),
                      dict(effective_on="2025-01-01", review_on="2026-01-01"),
                      dict(effective_on="2025-01-01", expires_on="2026-01-01")]:
            draft = self.call("draft", self.content(**dates))
            with self.assertRaises(domain.Error) as exc:
                self.transition(draft, "submit", "editor")
            self.assertEqual(exc.exception.status, 409)
        item = self.publish(owner_id=self.users["custodian"])
        self.publish(deps=[self.link(item)], review_on="2027-01-01")
        self.active.remove(self.users["custodian"])
        self.assertEqual(len(self.call("queue", {})["items"]), 2)
        self.active.add(self.users["custodian"])
        self.today = date(2026,2,1)
        self.assertEqual(len(self.call("queue", {})["items"]), 2)

    def link(self, item):
        return self.call("dependency", dict(kind="decision", label="Trial", target_id=item["id"]))

    def revise(self, item, **kwargs):
        return self.call("revise", dict(self.content(**kwargs), id=item["id"],
                         base_id=item["version_id"], reason="Revision"), item["revision"])

    def test_rejection_keeps_approval(self):
        original = self.publish()
        replacement = self.revise(original, outcome="No")
        pending = self.transition(replacement, "submit", "editor")
        self.transition(pending, "reject")
        detail = self.call("detail", {"id":original["id"]}, None, "reader")
        self.assertIsNone(detail["working"])
        self.assertEqual(detail["published"]["outcome"], "Yes")
        self.assertEqual(detail["published"]["applicability"], "current")

    def test_history_and_reliance_after_replacement(self):
        original = self.publish()
        child = self.publish(deps=[self.link(original)])
        t = self.data["versions"][child["version_id"]]["events"][-1]["recorded_at"]
        replacement = self.revise(original, effective_on="2025-03-15")
        self.transition(self.transition(replacement,"submit","editor"),"approve")
        items = self.call("search", dict(query=original["id"], mode="history", known_at=t))["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["state"], items[0]["applicability"]), ("approved","superseded"))
        self.assertEqual(self.call("queue", {})["items"][0]["decision_id"], child["id"])
        self.failed(422, "search", dict(query="trial", mode="history", known_at="2001-12-01"))
        self.failed(422, "search", dict(query="trial", known_at=t))
        self.assertFalse(self.call("search", {"query": "' OR 1=1"})["items"])

    def test_cycle_and_withdrawal(self):
        original = self.publish()
        child = self.publish(deps=[self.link(original)])
        with self.assertRaises(domain.Error) as exc:
            self.revise(original, deps=[self.link(child)])
        self.assertEqual(exc.exception.status, 409)
        self.transition(original, "withdraw")
        self.failed(404, "detail", {"id":original["id"]})
        self.assertEqual(self.call("history", {"id":original["id"]})["items"][0]["state"],
                         "withdrawn")
        self.assertEqual(self.call("queue", {})["items"][0]["decision_id"], child["id"])

    def test_diamond_and_hidden_branch(self):
        p = self.call("dependency", dict(kind="policy", label="Policy"))
        restricted = self.call("evidence", dict(self.seed, label="Private"))
        a = self.publish(deps=[p])
        anchor = self.link(a)
        b = self.publish(deps=[anchor], evidence=restricted)
        c = self.publish(deps=[anchor])
        d = self.publish(deps=[self.link(b),self.link(c)])
        impact = {"dependency_id":p["id"]}
        self.assertEqual([x["depth"] for x in self.call("impact", impact)["items"]], [1,2,2,3])
        self.call("source", dict(id=restricted["source_id"], state="available",
                  visibility="allowlist", readers=[self.users["editor"]]), 1, "custodian")
        for hidden in (b,d):
            self.failed(404, "history", {"id":hidden["id"]}, None, "reviewer")
        self.assertEqual([x["decision_id"] for x in self.call("impact", impact, None,
                         "reviewer")["items"]], [a["id"],c["id"]])
        self.call("change", dict(id=p["id"], effective_on="2030-01-01", summary="New",
                  evidence_id=self.e["id"]), 1, "reviewer")
        self.assertEqual(len(self.data["tasks"]), 4)
        self.assertEqual(len(self.call("queue", {}, None, "reader")["items"]), 2)
        self.assertEqual(len(self.call("queue", {})["items"]), 4)
        self.failed(409, "draft", self.content(deps=[p]))

    def test_new_source_invalidates_pending_and_approved(self):
        self.publish()
        pending = self.transition(self.call("draft", self.content()), "submit", "editor")
        self.call("add_evidence", dict(id=self.e["source_id"], source_version="2",
                  digest="b"*64, locator="Section", quote="Updated"), 1)
        self.assertFalse(self.call("search", {"query":"trial"})["items"])
        with self.assertRaises(domain.Error) as exc:
            self.transition(pending, "approve")
        self.assertEqual(exc.exception.status,409)

    def test_legacy_cycle_never_current(self):
        a = self.publish()
        dep = self.link(a)
        b = self.publish(deps=[dep])
        back = self.link(b)
        self.data["versions"][a["version_id"]]["dependencies"].append(
            dict(dependency_id=back["id"], pinned=b["version_id"], observed_revision=1))
        self.assertEqual(len(self.call("impact", {"dependency_id":dep["id"]})["items"]), 2)
        self.assertFalse(self.call("search", {"query": "trial"})["items"])

    def test_restriction_of_pinned_source_after_replacement(self):
        original = self.publish()
        other = self.call("evidence", dict(self.seed, label="Other"))
        child = self.publish(evidence=other, deps=[self.link(original)])
        revised = self.revise(original, evidence=other)
        self.transition(self.transition(revised, "submit", "editor"), "approve")
        self.call("source", dict(id=self.e["source_id"], state="quarantined",
                  visibility="matter", readers=[]), 1, "custodian")
        self.failed(404, "detail", {"id":child["id"]})
        self.assertFalse(self.call("queue", {})["items"])
        detail = self.call("detail", {"id":original["id"]})
        self.assertIsNone(detail["published"]["base_id"])
        self.assertEqual(detail["published"]["applicability"], "current")

    def test_matter_limit(self):
        self.data["decisions"] = {str(i): {} for i in range(1000)}
        self.failed(409, "draft", self.content())

    def test_revoked_identity(self):
        self.active.remove(self.users["reader"])
        self.failed(404, "get_evidence", {"id":self.e["id"]}, None, "reader")
