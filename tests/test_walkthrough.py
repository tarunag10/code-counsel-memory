import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Walkthrough(unittest.TestCase):
    def cli(self, day, *args):
        return subprocess.run([sys.executable, "-m", "memory", "--as-of", day, *args],
                              cwd=ROOT, text=True, capture_output=True, timeout=10)

    def test_cases(self):
        cases = json.loads((ROOT / "evals/cases.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 10)
        for name, day, args, expected in cases:
            with self.subTest(case=name):
                result = self.cli(day, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = json.loads(result.stdout)
                self.assertEqual(len(rows), len(expected))
                self.assertEqual({r["id"]: r["status"] for r in rows}, expected)
                for row in rows:
                    self.assertEqual((row["tenant"], row["group"]), ("demo", "commercial"))
                    self.assertEqual(row["source"], "MINUTES-" + row["id"])

    def test_version(self):
        result = subprocess.run([sys.executable, "-m", "memory", "--version"],
                                cwd=ROOT, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"^memory \d+\.\d+\.\d+\n$")

    def test_scope_flags_select_tenant_and_group(self):
        for args, ids in [(("--tenant", "demo", "--group", "disputes", "--search", ""), ["D6"]),
                          (("--tenant", "other", "--search", "audit"), ["D7"]),
                          (("--tenant", "demo", "--search", "pilot"), ["D1", "D2", "D4"])]:
            with self.subTest(args=args):
                result = self.cli("2026-05-01", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([row["id"] for row in json.loads(result.stdout)], ids)

    def test_reject(self):
        for args in [("2026-02-29",), ("2026-03-01", "--impact", "D1", "--search", "x")]:
            result = self.cli(*args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
