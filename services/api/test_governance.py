from dataclasses import replace
import unittest

from governance import Artifact, Governance, Rejected, Snapshot


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.gov = Governance("arbor", "deal")
        self.art = Artifact("record", "v1", ("index", "original"), 100,
                            frozenset({"ana", "ravi"}))
        self.ctx = Snapshot("arbor", "deal", "policy1", frozenset({"ana", "ravi"}),
                            frozenset({"auditor"}), (self.art,), 101)

    def propose(self, action="dispose", **kwargs):
        return self.gov.propose(self.ctx, "ana", action, ("record",), "secret reason", **kwargs)

    def approve(self, p, ctx=None, actor="ravi"):
        return self.gov.approve(ctx or self.ctx, actor, p.id, p.revision, p.digest)

    def test_proposal_approval_dry_run(self):
        p = self.propose()
        self.assertEqual(p.state, "pending")
        self.assertNotIn("secret", repr(p))
        with self.assertRaises(Rejected):
            self.gov.rehearse(self.ctx, p.id)
        approved = self.approve(p)
        self.assertEqual(approved.state, "approved")
        self.assertEqual(self.gov.rehearse(self.ctx, p.id), 2)
        self.assertEqual(self.gov.get(self.ctx, "ana", p.id), approved)
        with self.assertRaises(Rejected):
            self.approve(p)

    def test_access_and_audit(self):
        p = self.propose()
        for actor in ("reader", "revoked", "auditor"):
            with self.assertRaises(Rejected):
                self.gov.get(self.ctx, actor, p.id)
        with self.assertRaises(Rejected):
            self.gov.audit(self.ctx, "ana")
        log = self.gov.audit(self.ctx, "auditor")
        self.assertTrue(log)
        for text in ("secret", "index", "record"):
            self.assertNotIn(text, repr(log))

    def test_approval_checks(self):
        p = self.propose()
        for bad in (replace(p, digest="other"), replace(p, revision=True),
                    replace(p, revision=2)):
            with self.assertRaises(Rejected):
                self.approve(bad)
        for actor in ("ana", "reader"):
            with self.assertRaises(Rejected):
                self.approve(p, actor=actor)
        for ctx in (replace(self.ctx, custodians=frozenset({"ravi"})),
                    replace(self.ctx, policy="next"), replace(self.ctx, matter="wrong"),
                    replace(self.ctx, tenant="wrong"), replace(self.ctx, inventory=()),
                    replace(self.ctx, inventory=(replace(self.art, copies=("new",)),))):
            with self.assertRaises(Rejected):
                self.approve(p, ctx)

    def test_late_hold_and_release(self):
        p = self.approve(self.propose())
        h = self.propose("hold")
        self.assertEqual(h.state, "active")
        with self.assertRaises(Rejected):
            self.gov.rehearse(self.ctx, p.id)
        with self.assertRaises(Rejected):
            self.propose()
        release = self.propose("release_hold", prior_hold_id=h.id)
        with self.assertRaises(Rejected):
            self.propose()
        self.approve(release)
        self.assertEqual(self.gov.get(self.ctx, "ana", h.id).state, "released")
        with self.assertRaises(Rejected):
            self.gov.rehearse(self.ctx, p.id)
        self.assertEqual(self.propose().state, "pending")

    def test_invalid_and_mixed_manifest(self):
        for action, ids, reason in (("unknown", ("record",), "r"), ("dispose", (), "r"),
                                    ("release_hold", ("record",), "r"),
                                    ("dispose", ("record", "other"), "r"),
                                    ("dispose", ("record", "record"), "r"),
                                    ("dispose", ("record",), " ")):
            with self.assertRaises(Rejected):
                self.gov.propose(self.ctx, "ana", action, ids, reason)
        for art in (replace(self.art, due=102), replace(self.art, due=None),
                    replace(self.art, copies=())):
            with self.assertRaises(Rejected):
                self.gov.propose(replace(self.ctx, inventory=(art,)), "ana",
                                 "dispose", ("record",), "r")

    def test_export_denial_and_expiry(self):
        p = self.propose("export")
        restricted = replace(self.art, readers=frozenset({"ana"}))
        ctx = replace(self.ctx, inventory=(restricted,))
        with self.assertRaises(Rejected):
            self.approve(p, ctx)
        self.approve(p)
        for changed in (ctx, replace(self.ctx, now=101 + 900),
                        replace(self.ctx, custodians=frozenset({"ana"}))):
            with self.assertRaises(Rejected):
                self.gov.rehearse(changed, p.id)
