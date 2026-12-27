"""Synthetic fixtures only. Run with python3.12 -m unittest discover -s tests."""
import json
import unittest
from dataclasses import FrozenInstanceError

from memory.core import Memory


def decision(key, month, **changes):
    return {
        "id": key, "tenant": "demo", "group": "legal",
        "title": "Evaluation terms", "reason": "Fictional trial",
        "source": "S-" + key, "effective": f"2026-{month:02}-01",
        "review": "2027-01-01", "depends_on": [], "supersedes": None,
        **changes,
    }


def snapshot(*rows):
    return Memory.from_json(json.dumps(rows))


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.a = decision("A", 1, review="2026-04-01")
        self.b = decision("B", 2, depends_on=["A"])
        self.c = decision("C", 3, depends_on=["B"])
        self.d = decision("D", 5, supersedes="A")
        self.memory = snapshot(self.c, self.d, self.b, self.a)

    def statuses(self, day):
        return {d["id"]: d["status"] for d in self.memory.search("demo", "legal", day)}

    def test_effective_and_review_boundaries(self):
        self.assertEqual(self.statuses("2025-12-31"), {})
        self.assertEqual(self.statuses("2026-01-01"), {"A": "current"})
        self.assertEqual(self.statuses("2026-03-31"), dict.fromkeys("ABC", "current"))
        self.assertEqual(self.statuses("2026-04-01"), dict.fromkeys("ABC", "review_required"))

    def test_replacement_does_not_silently_redirect_reliance(self):
        self.assertEqual(self.statuses("2026-05-01"), {
            "A": "superseded", "B": "review_required", "C": "review_required", "D": "current",
        })
        memory = snapshot(decision("A", 1), self.b, self.d)
        self.assertEqual(memory.search("demo", "legal", "2026-05-01")[1]["status"],
                         "review_required")

    def test_projection_before_filtering(self):
        rows = self.memory.search("demo", "legal", "2026-05-02", "b")
        self.assertEqual([(d["id"], d["status"]) for d in rows], [("B", "review_required")])
        self.assertEqual(len(self.memory.search("demo", "legal", "2026-05-02", "TRIAL")), 4)
        self.assertEqual(len(self.memory.search("demo", "legal", "2026-05-02", "terms")), 4)

    def test_review_queue_orders_by_review_date_then_id(self):
        self.assertEqual([(d["id"], d["review"]) for d in
                          self.memory.queue("demo", "legal", "2026-05-01")],
                         [("B", "2027-01-01"), ("C", "2027-01-01")])
        early = decision("E", 2, review="2026-03-15", depends_on=["A"])
        memory = snapshot(self.a, self.b, self.c, self.d, early)
        queue = memory.queue("demo", "legal", "2026-05-01")
        self.assertEqual([(d["id"], d["status"]) for d in queue],
                         [("E", "review_required"), ("B", "review_required"),
                          ("C", "review_required")])

    def test_review_queue_excludes_current_and_superseded(self):
        self.assertEqual(self.memory.queue("demo", "legal", "2026-03-31"), [])
        rows = self.memory.queue("demo", "legal", "2027-01-01")
        self.assertNotIn("A", [d["id"] for d in rows])
        self.assertTrue(all(d["status"] == "review_required" for d in rows))
        self.assertEqual(self.memory.queue("other", "legal", "2027-01-01"), [])
        with self.assertRaises(ValueError):
            self.memory.queue("demo", "legal", "2026-02-30")

    def test_trace_explains_review_chain(self):
        chain = self.memory.trace("demo", "legal", "2026-05-01", "C")
        self.assertEqual([(r["id"], r["status"], r["depth"], r["because"]) for r in chain],
                         [("C", "review_required", 0, "queried"),
                          ("B", "review_required", 1, "depends_on:C"),
                          ("A", "superseded", 2, "depends_on:B")])
        self.assertEqual(chain[0]["reasons"], ["depends_on:B"])
        self.assertEqual(chain[2]["reasons"], ["superseded_by:D", "review_due:2026-04-01"])
        self.assertEqual(self.memory.trace("demo", "legal", "2026-03-31", "C")[0]["reasons"], [])
        self.assertEqual(self.memory.trace("demo", "legal", "2027-01-01", "D")[0]["reasons"],
                         ["review_due:2027-01-01"])
        self.assertEqual(self.memory.trace("demo", "legal", "2026-05-01", "unknown"), [])
        with self.assertRaises(ValueError):
            self.memory.trace("demo", "legal", "2026-05-01", "*")

    def test_impact_deduplicates_and_excludes_replacement(self):
        memory = snapshot(self.d, self.a, self.b, decision("C", 3, depends_on=["B", "A"]))
        rows = memory.impact("demo", "legal", "2026-05-01", "A")
        self.assertEqual([d["id"] for d in rows], ["B", "C"])
        self.assertEqual([d["id"] for d in self.memory.impact("demo", "legal", "2026-03-01", "A")],
                         ["B", "C"])

    def test_scope_and_unknown_records(self):
        for scope in [("other", "legal"), ("demo", "sales"), ("DEMO", "legal")]:
            self.assertEqual(self.memory.search(*scope, "2026-05-01"), [])
            self.assertEqual(self.memory.impact(*scope, "2026-05-01", "A"), [])
        self.assertEqual(self.memory.impact("demo", "legal", "2026-05-01", "unknown"), [])

    def test_immutable_snapshot(self):
        with self.assertRaises(FrozenInstanceError):
            self.memory._records = ()
        rows = self.memory.search("demo", "legal", "2026-02-01")
        rows[1]["depends_on"].clear()
        rows[0]["reason"] = "Tampered"
        self.assertEqual(self.memory.search("demo", "legal", "2026-02-01")[0]["reason"],
                         self.a["reason"])
        self.assertEqual(len(self.memory.impact("demo", "legal", "2026-02-01", "A")), 1)

    def test_bad_records(self):
        for changes in [
            {"id": ""}, {"tenant": "*"}, {"group": 2}, {"source": None},
            {"review": "2026-02-30"}, {"review": "2026-01-01"}, {"review": "20270101"},
            {"title": "   "}, {"reason": "secret\x1b"}, {"depends_on": "A"},
            {"depends_on": [None]}, {"extra": True}, {"supersedes": False},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                snapshot({**self.a, **changes})

    def test_bad_links(self):
        for rows in [
            [self.a, self.a], [self.b], [self.a, self.d, decision("E", 6, supersedes="A")],
            [self.a, {**self.b, "group": "sales"}], [self.a, {**self.d, "tenant": "other"}],
            [self.a, {**self.b, "depends_on": ["A", "A"]}],
            [self.a, {**self.b, "supersedes": "A"}],
            [self.a, decision("E", 1, depends_on=["A"])],
            [{**self.a, "depends_on": ["B"]}, self.b],
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                snapshot(*rows)

    def test_bad_json(self):
        for raw in ["", "{}", "[null]", "[{}]", None, "[" * 2000,
                    "[" + json.dumps(self.a)[:-1] + ',"id":"B"}]']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                Memory.from_json(raw)

    def test_invalid_scope_date_or_query(self):
        for args in [("", "legal", "2026-02-01"), ("demo", "*", "2026-02-01"),
                     ("demo", "legal", "2026-02-29"), ("demo", "legal", "2026-01-01", " ")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.memory.search(*args)
