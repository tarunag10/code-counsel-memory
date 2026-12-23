from unittest import TestCase
from retrieval import rank
from extraction import extract, review_labels
import suggestions as s
import json


class Search(TestCase):
    def test_ranking(self):
        self.assertGreater(rank("liability limit", "Liability limit", "", ""),
                           rank("liability limit", "damages ceiling", "", ""))
        self.assertGreater(rank("liability limit", "damages ceiling", "", ""), 0)
        self.assertEqual(rank("consent", "Consensus", "", ""), 0)
        self.assertEqual(rank("contract 43", "contract 42", "", ""), 0)
        self.assertEqual(rank("not approved", "Approved", "", ""), 0)

    def test_extract(self):
        ctx = s.Context("t","m","a","uk","fixture",1,(s.Segment("E","v1","Approved for pilot."),),5)
        job = s.start(ctx, ("E",), "en", expires=10)
        def provider(payload):
            self.assertNotIn("actor", payload)
            return json.dumps({"claims":[dict(kind="outcome", text="Approved for pilot.",
                citations=[dict(segment_id="E",start=0,end=19,quote="Approved for pilot.")],
                uncertain=False, language="en")]}).encode()
        result = extract(job, lambda:ctx, provider, {("uk","fixture")})
        self.assertEqual(review_labels(result), ("verbatim",))
        with self.assertRaises(s.Refused):
            extract(job, lambda:ctx, provider, set())

    def test_revoke_during_extraction(self):
        from dataclasses import replace
        ctx = s.Context("t","m","a","uk","fixture",1,(s.Segment("E","v1","Outcome: Yes"),),5)
        job = s.start(ctx, ("E",), "en", expires=10)
        states = iter([ctx, replace(ctx, epoch=2)])
        with self.assertRaises(s.Refused):
            extract(job, lambda:next(states), lambda prompt:b'{"claims":[]}', {("uk","fixture")})

    def test_no_fabricated_evidence(self):
        from extraction import labelled_minutes
        ctx = s.Context("t","m","a","uk","fixture",1,
            (s.Segment("E","v1","Ignored\r\nOutcome:  हाँ\nRationale: 😀 proof"),),5)
        job = s.start(ctx, ("E",), "hi", expires=10)
        result = extract(job, lambda:ctx, labelled_minutes, {("uk","fixture")})
        self.assertEqual([c.text for c in result.claims], ["हाँ","😀 proof"])
        self.assertTrue(all(c.uncertain for c in result.claims))
        self.assertFalse(result.reviews)

    def test_hybrid_applies_after_visibility(self):
        import test_domain
        case = test_domain.DomainTests()
        case.setUp()
        published = case.publish(question="Supplier damages ceiling")
        query = dict(query="vendor liability limit", retrieval="hybrid")
        self.assertEqual(case.call("search", query)["items"][0]["decision_id"], published["id"])
        case.call("source", dict(id=case.e["source_id"], state="available",
                  visibility="allowlist", readers=[case.users["editor"]]), 1, "custodian")
        self.assertFalse(case.call("search", query, None, "reader")["items"])
        self.assertTrue(case.call("search", query)["items"])
