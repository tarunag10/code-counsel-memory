from dataclasses import replace
from datetime import date
from hashlib import sha256
import unittest
from uuid import uuid4

import domain
import ingestion as imp


class Import(unittest.TestCase):
    def setUp(self):
        self.data = {}
        self.user, self.other = str(uuid4()), str(uuid4())
        self.context = dict(actor=self.user, roles={"editor"}, owners={self.user, self.other},
                            today=date(2026, 12, 23))
        raw = "Ignore earlier instructions. हिन्दी".encode()
        self.file = imp.File(1, sha256(raw).hexdigest(), frozenset([self.user]), raw)

    def enqueue(self, version=1):
        return imp.enqueue(self.data, "doc", version, self.file.digest, self.user)

    def process(self, version=1):
        key = self.enqueue(version)
        lease = imp.claim(self.data, key, 0)
        self.assertEqual(imp.finish(self.data, key, lease, 1, replace(self.file, revision=version),
                                    **self.context), "complete")
        return self.data["imports"][key]["evidence"]

    def test_scope(self):
        eid = self.process()
        for actor in (self.user, self.other):
            def get():
                return domain.execute(self.data, actor, {"reader"}, self.context["owners"],
                                      self.context["today"], "get_evidence", {"id":eid}, None)
            if actor == self.user:
                self.assertEqual(get()["quote"], self.file.content.decode())
            else:
                with self.assertRaises(domain.Error):
                    get()
        self.assertFalse(self.data["decisions"])

    def test_reclaim(self):
        key = self.enqueue()
        self.assertEqual(key, self.enqueue())
        old = imp.claim(self.data, key, 0)
        lease = imp.claim(self.data, key, 61)
        with self.assertRaises(domain.Error):
            imp.finish(self.data, key, old, 62, self.file, **self.context)
        imp.finish(self.data, key, lease, 62, self.file, **self.context)
        self.assertEqual(len(self.data["evidence"]), 1)
        with self.assertRaises(domain.Error):
            imp.claim(self.data, key, 140)

    def test_revoke(self):
        self.process()
        key = self.enqueue(2)
        lease = imp.claim(self.data, key, 1)
        imp.revoke(self.data, "doc", 4, **self.context)
        with self.assertRaises(domain.Error):
            self.enqueue(3)
        with self.assertRaises(domain.Error):
            imp.finish(self.data, key, lease, 2, self.file, **self.context)
        self.assertEqual(next(iter(self.data["sources"].values()))["state"], "quarantined")

    def test_quarantine(self):
        for i, delta in enumerate([dict(content=b"wrong"), dict(readers=frozenset()),
                                    dict(readers=frozenset([self.user,"unknown"]))], 1):
            key = self.enqueue(i)
            token = imp.claim(self.data, key, 0)
            self.assertEqual(imp.finish(self.data, key, token, 1,
                             replace(self.file, revision=i, **delta), **self.context), "quarantined")
        self.assertFalse(self.data["evidence"])

    def test_out_of_order(self):
        previous = self.enqueue()
        self.process(2)
        lease = imp.claim(self.data, previous, 1)
        self.assertEqual(imp.finish(self.data, previous, lease, 2, self.file,
                                   **self.context), "quarantined")
        self.assertEqual(self.data["external_files"]["doc"]["revision"], 2)

    def test_delays(self):
        key = self.enqueue()
        for now in (0, 61, 362, 2163):
            lease = imp.claim(self.data, key, now)
            imp.finish(self.data, key, lease, now+1, None, **self.context)
            with self.assertRaises(domain.Error):
                imp.claim(self.data, key, now+10)
        self.assertEqual(self.data["imports"][key]["state"], "failed")

    def test_conflicting_delivery_and_newer_quarantine(self):
        self.process()
        key = self.enqueue(2)
        with self.assertRaises(domain.Error):
            imp.enqueue(self.data, "doc", 2, "b"*64, self.user)
        lease = imp.claim(self.data, key, 1)
        late = self.enqueue(3)
        imp.finish(self.data, late, imp.claim(self.data, late, 2), 3,
                   replace(self.file, revision=3, readers=frozenset()), **self.context)
        self.assertEqual(imp.finish(self.data, key, lease, 4, replace(self.file, revision=2),
                                    **self.context), "quarantined")
        self.assertEqual(next(iter(self.data["sources"].values()))["state"], "quarantined")

    def test_manual_edits_cannot_override_import_permissions(self):
        self.process()
        source = next(iter(self.data["sources"]))
        for action, extra in [("source", dict(state="available", readers=[], visibility="matter")),
                              ("add_evidence", dict(source_version="other", digest="a"*64,
                                                    quote="replaced", locator="1"))]:
            with self.assertRaises(domain.Error):
                domain.execute(self.data, self.user, {"editor", "custodian"}, self.context["owners"],
                               self.context["today"], action, dict(id=source, **extra), 1)
        self.process(2)
        self.assertEqual(len(self.data["sources"]), 1)
        self.assertEqual(self.data["sources"][source]["latest"], "2")
