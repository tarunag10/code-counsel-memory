from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Plan(unittest.TestCase):
    def test_links(self):
        for path in [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if not link.startswith(("https://", "#")):
                    self.assertTrue((path.parent / link.split("#")[0]).is_file(), link)

    def test_orders(self):
        plan = (ROOT / "IMPLEMENTATION_PLAN.md").read_text(encoding="utf-8")
        schedule = "\n".join(s for s in plan.splitlines() if re.match(r"^[|] G[0-9]+ ", s))
        self.assertEqual(len(schedule.splitlines()), 8)
        for prefix, source, count in [("B", "docs/backend.md", 10),
                                      ("P", "docs/product.md", 10),
                                      ("X", "IMPLEMENTATION_PLAN.md", 2)]:
            body = (ROOT / source).read_text(encoding="utf-8")
            expected = [f"{prefix}{n:02}" for n in range(1, count + 1)]
            self.assertEqual(re.findall(rf"^## ({prefix}\d\d) ", body, re.M), expected)
            self.assertEqual(sorted(re.findall(rf"\b{prefix}\d\d\b", schedule)), expected)
