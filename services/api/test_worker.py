from unittest import TestCase
import os
import time
from hashlib import sha256
from worker import Worker
from connectors import Source
from test_storage import seed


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
