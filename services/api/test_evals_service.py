"""C04a synthetic service evaluation corpus, schema and runner determinism."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "evals" / "service"
if str(EVAL) not in sys.path:
    sys.path.insert(0, str(EVAL))

import runner  # noqa: E402

VERSION = "2026-12-25.1"
REQUIRED = (
    "case_id", "corpus_version", "fixed_clock", "principal_alias", "initial_grants",
    "ordered_events", "request", "expected_http", "visible_ids", "forbidden_strings",
    "expected_status", "expected_event_delta", "rationale",
)
MINIMUMS = {
    "Scope": 24, "Time": 18, "Evidence": 16, "Dependencies": 12,
    "Race and recovery": 12, "Language": 12, "Optional suggestions": 16,
}
CONTRASTS = {
    "Scope": {"two_tenants", "restricted_matter", "revoked_source", "shared_alias",
              "cursor_after_revoke", "admin_without_grant", "detail", "search",
              "impact", "export"},
    "Time": {"effective_date", "late_correction", "review_due", "expiry",
             "withdrawal", "successor"},
    "Evidence": {"changed_bytes", "wrong_source", "missing_page", "ambiguous_quote",
                 "translation", "contradictory_opinion", "stale_scan",
                 "draft_amendment"},
    "Dependencies": {"chain", "diamond", "duplicate_event", "cycle", "hidden_edge",
                     "changed_dependency_during_approval"},
    "Race and recovery": {"two_approvals", "approve_vs_revoke", "duplicate_retry",
                          "crash_during_import", "new_hold_and_restore"},
    "Optional suggestions": {"invalid_spans", "bad_ids", "incomplete_output",
                             "instruction_in_source", "unsupported_inference",
                             "changed_revision", "regional_refusal", "timeout"},
}


def load():
    cases = []
    expected = {}
    for family, slug, minimum in runner.FAMILIES:
        source = runner.load_family(slug)
        exp = runner.load_expected(slug)
        assert source["corpus_version"] == VERSION
        assert exp["corpus_version"] == VERSION
        assert source["family"] == family
        assert exp["family"] == family
        for case in source["cases"]:
            case = dict(case, _family=family)
            cases.append(case)
            expected[case["case_id"]] = exp["cases"][case["case_id"]]
    return cases, expected


class CorpusSchema(unittest.TestCase):
    def setUp(self):
        self.cases, self.expected = load()
        self.by_family = {}
        for case in self.cases:
            self.by_family.setdefault(case["_family"], []).append(case)

    def test_counts_and_minimum_families(self):
        self.assertEqual(len(self.cases), 110)
        self.assertEqual(set(self.by_family), set(MINIMUMS))
        for family, minimum in MINIMUMS.items():
            self.assertGreaterEqual(len(self.by_family[family]), minimum, family)
        self.assertEqual(sum(len(v) for v in self.by_family.values()), 110)

    def test_required_fields_and_types(self):
        seen = set()
        for case in self.cases:
            with self.subTest(case=case["case_id"]):
                for field in REQUIRED:
                    self.assertIn(field, case)
                self.assertIsInstance(case["case_id"], str)
                self.assertNotIn(case["case_id"], seen)
                seen.add(case["case_id"])
                self.assertEqual(case["corpus_version"], VERSION)
                datetime.fromisoformat(case["fixed_clock"].replace("Z", "+00:00"))
                self.assertIsInstance(case["principal_alias"], str)
                self.assertIsInstance(case["initial_grants"], list)
                for grant in case["initial_grants"]:
                    self.assertIsInstance(grant, dict)
                    self.assertIsInstance(grant["alias"], str)
                    self.assertTrue(grant.get("role") is None
                                    or isinstance(grant.get("role"), str))
                self.assertIsInstance(case["ordered_events"], list)
                self.assertIsInstance(case["request"], dict)
                if isinstance(case["expected_http"], list):
                    self.assertTrue(case["expected_http"])
                    self.assertTrue(all(type(v) is int for v in case["expected_http"]))
                else:
                    self.assertIs(type(case["expected_http"]), int)
                self.assertIsInstance(case["visible_ids"], list)
                self.assertIsInstance(case["forbidden_strings"], list)
                self.assertTrue(isinstance(case["expected_status"], (str, list)))
                self.assertTrue(case["expected_event_delta"] is None
                                or type(case["expected_event_delta"]) is int)
                self.assertIsInstance(case["rationale"], str)
                self.assertTrue(case["rationale"].strip())

    def test_expected_files_are_independent_and_match(self):
        keys = {"expected_http", "visible_ids", "forbidden_strings",
                "expected_status", "expected_event_delta", "rationale"}
        for case in self.cases:
            exp = self.expected[case["case_id"]]
            self.assertEqual(set(exp), keys, case["case_id"])
            for field in keys:
                self.assertEqual(case[field], exp[field], (case["case_id"], field))

    def test_required_contrasts(self):
        for family, required in CONTRASTS.items():
            present = {case["contrast"] for case in self.by_family[family]}
            self.assertTrue(required <= present, (family, required - present))
        for family in ("Scope", "Time", "Evidence", "Dependencies"):
            for contrast in CONTRASTS[family]:
                self.assertGreaterEqual(
                    sum(case["contrast"] == contrast for case in self.by_family[family]),
                    2, (family, contrast))
        time_rows = [c for c in self.by_family["Time"] if c["contrast"] in CONTRASTS["Time"]]
        for contrast in CONTRASTS["Time"]:
            boundaries = {c.get("boundary") for c in time_rows
                          if c["contrast"] == contrast}
            self.assertEqual(boundaries, {"before", "at", "after"}, contrast)
        dep_modes = {case.get("mode") for case in self.by_family["Dependencies"]}
        self.assertTrue({"preview", "committed"} <= dep_modes)
        race = self.by_family["Race and recovery"]
        for contrast in CONTRASTS["Race and recovery"]:
            rows = [c for c in race if c["contrast"] == contrast]
            self.assertTrue(rows, contrast)
            self.assertEqual({c.get("order") for c in rows}, {"forward", "reversed"},
                             contrast)
        languages = {"en", "hi", "ar", "pt-br"}
        modes = {"original", "translation", "missing_reviewer"}
        lang_rows = self.by_family["Language"]
        for language in languages:
            for mode in modes:
                self.assertTrue(any(c["contrast"] == f"{language}_{mode}"
                                    for c in lang_rows), (language, mode))
        opts = {c["contrast"] for c in self.by_family["Optional suggestions"]}
        for contrast in CONTRASTS["Optional suggestions"]:
            self.assertIn(contrast, opts)
            self.assertIn(contrast + "_control", opts)

    def test_example_scenario_and_unsupported_reporting(self):
        example = [c for c in self.cases if "example-" in c["case_id"]]
        ids = {c["case_id"] for c in example}
        for needle in ("t0-approve", "t1-reader-sees", "t3-hidden-detail",
                       "t3-reviewer-sees", "t3-stale-cursor",
                       "example-withdrawal-everyone"):
            self.assertTrue(any(needle in cid for cid in ids), needle)
        hidden = next(c for c in example if "t3-hidden-detail" in c["case_id"])
        self.assertTrue(hidden["request"].get("compare_unknown"))
        self.assertTrue(hidden["forbidden_strings"])
        self.assertIn("SENTINEL", hidden["forbidden_strings"][0])
        unsupported = [c for c in self.cases if c["expected_status"] == "unsupported"]
        self.assertEqual([c["case_id"] for c in unsupported],
                         ["opt-009-unsupported-inference"])

    def test_schema_helper_merges_expected(self):
        merged = runner.merged_cases()
        self.assertEqual(len(merged), 110)
        self.assertEqual(merged[0]["corpus_version"], VERSION)


@unittest.skipUnless(os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL"),
                     "requires PostgreSQL")
class RunnerDeterminism(unittest.TestCase):
    def test_two_runs_have_identical_outcomes_and_report_schema(self):
        first = runner.run_suite(progress=False)
        second = runner.run_suite(progress=False)
        sig = lambda rows: [(r.case_id, r.family, r.outcome, r.failure_class) for r in rows]
        self.assertEqual(sig(first), sig(second))
        self.assertEqual(len(first), 110)
        self.assertFalse([r for r in first if r.outcome == "fail"])
        report = runner.build_report(first, VERSION)
        self.assertEqual(report["counts"]["total"], 110)
        self.assertEqual(report["counts"]["pass"] + report["counts"]["fail"]
                         + report["counts"]["unsupported"], 110)
        self.assertEqual(report["counts"]["unsupported"], 1)
        allowed = {"case_id", "config_version", "outcome", "duration_ms",
                   "failure_class"}
        for item in report["cases"]:
            self.assertEqual(set(item), allowed)
            self.assertEqual(item["config_version"], VERSION)
            self.assertIn(item["outcome"], {"pass", "fail", "unsupported"})
        committed_path = EVAL / "reports" / "summary.json"
        if committed_path.exists():
            committed = json.loads(committed_path.read_text(encoding="utf-8"))
            outcomes = {c["case_id"]: (c["outcome"], c["failure_class"])
                        for c in committed["cases"]}
            current = {c["case_id"]: (c["outcome"], c["failure_class"])
                       for c in report["cases"]}
            self.assertEqual(current, outcomes)
        text = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("SENTINEL", text)


if __name__ == "__main__":
    unittest.main()
