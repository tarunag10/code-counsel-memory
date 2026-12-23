"""Independent expected states for three linked decisions in four languages."""
import json
from datetime import date
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

import domain

CORPUS = Path(__file__).resolve().parents[2] / "evals/service/handover.json"


class HandoverMatrix(TestCase):
    def test_handover(self):
        corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
        self.assertEqual(corpus["version"], 1)
        self.assertEqual(len(corpus["examples"]), 4)
        self.assertEqual(len(corpus["conditions"]), 8)
        for sample in corpus["examples"]:
            for condition, expected in corpus["conditions"].items():
                for role in ("reader", "reviewer", "editor", "custodian"):
                    with self.subTest(language=sample[0], change=condition, actor=role):
                        self.exercise(sample, condition, role, expected)

    def exercise(self, sample, condition, reader, expected):
        language, country, question, outcome, rationale, assumption = sample
        people = {k:str(uuid4()) for k in ("editor","reader","reviewer","custodian","owner")}
        active = set(people.values())
        data = {}
        today = date(2026, 1, 15)

        def command(action, body, revision=None, role="editor"):
            return domain.execute(data, people[role], {role}, active, today, action, body, revision)

        def transition(d, action, role):
            return command(action, dict(id=d["id"], version_id=d["version_id"], reason="Fixture"),
                           d["revision"], role)

        policy = dep = command("dependency", dict(kind="policy", label="SYNTHETIC"))
        docs, decisions = [], []
        for i in range(3):
            e = command("evidence", dict(label="Minutes", source_version="1", digest="a"*64,
                                         locator="§1", quote=question))
            docs.append(e)
            d = command("draft", dict(
                question=question + " " + str(i), outcome=outcome, rationale=rationale,
                assumptions=[assumption], alternatives=[], language=language,
                jurisdictions=[country], owner_id=people["editor" if i else "owner"],
                effective_on="2026-01-01", review_on="2027-01-01" if i else "2026-02-01",
                dependencies=[dict(dependency_id=dep["id"], observed_revision=dep["revision"])],
                citations=[dict(evidence_id=e["id"], supports=k, explanation=assumption)
                           for k in ("outcome","rationale")]))
            approved = transition(transition(d, "submit", "editor"), "approve", "reviewer")
            decisions.append(approved["id"])
            dep = command("dependency", dict(kind="decision", label="Related", target_id=approved["id"]))
            if i == 0:
                root = approved
        if condition == "before_due":
            today = date(2026, 1, 31)
        elif condition == "due":
            today = date(2026, 2, 1)
        elif condition == "owner_left":
            active.remove(people["owner"])
        elif condition.startswith("source_"):
            command("source", dict(id=docs[0]["source_id"], visibility="matter", readers=[],
                    state="retired" if condition == "source_retired" else "quarantined"), 1, "custodian")
        elif condition == "withdrawn":
            transition(root, "withdraw", "reviewer")
        elif condition == "policy_changed":
            command("change", dict(id=policy["id"], effective_on="2026-02-10",
                                  evidence_id=docs[0]["id"], summary="Updated"), 1, "reviewer")
        else:
            self.assertEqual(condition, "unchanged")

        def rows(mode):
            return command("search", dict(query=question, language=language,
                           jurisdiction=country, mode=mode), role=reader)["items"]
        expected_map = dict(zip(decisions, expected, strict=True))
        history = rows("history")
        self.assertEqual({r["decision_id"]:r["applicability"] for r in history},
                         {k:v for k,v in expected_map.items() if v != "hidden"})
        for mode in ("current", "review_required"):
            hits = rows(mode)
            self.assertCountEqual([r["decision_id"] for r in hits],
                                  [k for k, v in expected_map.items() if v == mode])
        queue = command("queue", {}, role=reader)["items"]
        self.assertCountEqual([r["decision_id"] for r in queue],
                              [k for k, v in expected_map.items() if v == "review_required"])
