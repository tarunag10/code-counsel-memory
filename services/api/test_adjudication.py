from unittest import TestCase
from adjudication import reconcile, packets


class Review(TestCase):
    def setUp(self):
        self.cases = packets()
        self.rows = {p["id"]:dict(answer="refer", references=list(p["sources"]), reason="Fixture only")
                     for p in self.cases}

    def test_disputed_and_incomplete(self):
        other = self.rows | {"A01":dict(self.rows["A01"],answer="outside")}
        r = reconcile(self.cases, "A", self.rows, "B", other, self.rows)
        self.assertEqual(r["unresolved"], ["A01"])
        self.assertFalse(r["eligible"])
        self.assertEqual(r["scored"], 11)
        with self.assertRaises(ValueError):
            reconcile(self.cases, "A", self.rows, "A", self.rows, self.rows)
        with self.assertRaises(ValueError):
            reconcile(self.cases, "A", self.rows, "B", {}, self.rows)

    def test_false_reliance_and_citations(self):
        wrong = self.rows | {"A02":dict(self.rows["A02"],answer="supported"),
                             "A03":dict(self.rows["A03"],references=["M1"])}
        r = reconcile(self.cases, "A", self.rows, "B", self.rows, wrong)
        self.assertEqual(r["false_reliance"],["A02"])
        self.assertEqual(r["unsupported"],["A03"])
        self.assertEqual(r["exact"],10)
        self.assertFalse(r["eligible"])
