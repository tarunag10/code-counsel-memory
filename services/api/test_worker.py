import os
from unittest import TestCase, skipUnless
import time
from hashlib import sha256
from worker import Worker
from connectors import Source
from test_storage import seed



@skipUnless(os.getenv("DATABASE_URL") and os.getenv("ADMIN_URL"), "requires PostgreSQL")
class Durable(TestCase):
    def test_replay_then_revoke(self):
        tenant, issuer, subject, matter, actor = seed()
        worker = Worker(os.environ["DATABASE_URL"],tenant,issuer,subject,matter,"dms",{"u":actor})
        raw = b"Decision"
        checksum = sha256(raw).hexdigest()
        def fetch(name):
            return Source(1,raw,frozenset({"u"}),True,int(time.time()))
        self.assertEqual(worker.sync("A",1,checksum,fetch), "complete")
        self.assertEqual(worker.sync("A",1,checksum,self.fail), "complete")
        self.assertEqual(worker.sync("A",2,checksum,self.fail,removed=True), "revoked")
        self.assertEqual(worker.sync("A",3,checksum,fetch), "quarantined")

    def test_lease_and_retry(self):
        tenant, issuer, subject, matter, actor = seed()
        worker = Worker(os.environ["DATABASE_URL"],tenant,issuer,subject,matter,"dms",{"u":actor})
        def timeout(name):
            raise TimeoutError()
        self.assertEqual(worker.sync("A",1,"a"*64,timeout), "queued")
        self.assertEqual(worker.sync("A",1,"a"*64,self.fail), "queued")

    def test_refresh_rechecks_acl_and_cannot_reactivate_revocation(self):
        tenant, issuer, subject, matter, actor = seed()
        w = Worker(os.environ["DATABASE_URL"],tenant,issuer,subject,matter,"demo",{"u":actor})
        raw = b"Draft consent"
        def source(name):
            return Source(1,raw,frozenset({"u"}),True,int(time.time()))
        checksum = sha256(raw).hexdigest()
        self.assertEqual(w.sync("x",1,checksum,source), "complete")
        self.assertEqual(w.refresh("x",1,source), "fresh")
        revoked = lambda name: Source(1,raw,frozenset(),True,int(time.time()))
        self.assertEqual(w.refresh("x",1,revoked), "quarantined")
        self.assertEqual(w.refresh("x",1,source), "quarantined")
        self.assertEqual(w.sync("x",1,checksum,self.fail), "quarantined")
