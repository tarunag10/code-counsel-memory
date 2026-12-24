from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import ops


def event():
    return dict(id=str(uuid4()), tenant_id=str(uuid4()), member_id=str(uuid4()),
                request_id=str(uuid4()), matter_id=None, revision=None, status=403,
                action="denied", operation="detail", recorded_at="2026-12-23T10:00:00+00:00")


class Audit(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.key = b"A" * 32
        self.one, self.two = event(), event()

    def send(self, *rows):
        return ops.export(self.root, self.key, rows)

    def test_reconcile(self):
        first = self.send(self.one)
        self.assertEqual(first, self.send(self.one))
        self.assertEqual(ops.verify(self.root, self.key, first), [self.one])
        second = self.send(self.two, self.one)
        self.assertEqual(ops.verify(self.root, self.key, second), [self.one, self.two])
        with self.assertRaises(ops.Refused):
            ops.verify(self.root, self.key, first)
        with self.assertRaises(ops.Refused):
            self.send(self.two)
        with self.assertRaises(ops.Refused):
            self.send(self.one, self.two | {"status": 404})

    def test_tamper_and_truncate(self):
        anchor = self.send(self.one, self.two)
        with self.assertRaises(ops.Refused):
            ops.verify(self.root, b"B"*32, anchor)
        a, b = sorted(self.root.glob("*.json"))
        b.unlink()
        with self.assertRaises(ops.Refused):
            ops.verify(self.root, self.key, anchor)
        a.write_bytes(a.read_bytes().replace(b"denied", b"replay"))
        with self.assertRaises(ops.Refused):
            self.send(self.one)

    def test_no_partial_batch_on_invalid_records(self):
        for overrides in (dict(reason="secret"), dict(operation="a query"),
                          dict(status=True), dict(id="bad"), dict(recorded_at="bad")):
            with self.assertRaises(ops.Refused):
                self.send(self.one, self.two | overrides)
        self.assertEqual(list(self.root.iterdir()), [])


class Retention(unittest.TestCase):
    def setUp(self):
        self.archive = ops.Inventory({"snapshots":(2, "a"*64)}, {"t/m":False})

    def test_live_hold_and_expiry(self):
        decision = ops.check
        self.assertEqual(decision(self.archive, self.archive, 10, 11, 10), "restore")
        self.assertEqual(decision(self.archive, self.archive, 10, 11, 11), "expired")
        for held in (True, None, 0):
            newer = replace(self.archive, holds={"t/m":held})
            self.assertEqual(decision(self.archive, newer, 10, 11, 12), "preserve")
        self.assertEqual(decision(self.archive, replace(self.archive, holds={}), 10, 11, 12), "preserve")

    def test_reject_stale_restore_and_missing_schedule(self):
        changed = replace(self.archive, tables={"snapshots":(2, "b"*64)})
        self.assertEqual(ops.check(self.archive, changed, 10, 11, 10), "preserve")
        for expire in (None, False, 10, 9):
            self.assertEqual(ops.check(self.archive, self.archive, 10, expire, 10), "preserve")
        self.assertEqual(ops.check(self.archive, self.archive, 10, 11, 9), "preserve")
