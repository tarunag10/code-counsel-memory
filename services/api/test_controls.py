import json
from unittest import TestCase
from uuid import uuid4
from datetime import date

import controls
import domain


class Controls(TestCase):
    def setUp(self):
        self.users = [str(uuid4()) for _ in range(3)]
        self.db = {}
        self.today = date(2026, 1, 1)

    def call(self, command, body, rev=None, user=0, epoch=1, role="custodian"):
        # Round-trip like JSONB, commit only on success.
        working = json.loads(json.dumps(self.db))
        result = controls.execute(working, self.users[user], {role}, set(self.users), self.today,
                                  command, body, rev, "tenant", "matter", f"{epoch}:3")
        self.db = working
        return result

    def test_release(self):
        h = self.call("hold", dict(reason="Inquiry"))
        self.call("hold", dict(reason="Other"))
        body = dict(id=h["id"], reason="Closed")
        request = self.call("request_release", body, 1)
        confirm = body | dict(request_id=request["request_id"])
        with self.assertRaises(domain.Error):
            self.call("release", confirm, 2)
        with self.assertRaises(domain.Error):
            self.call("release", confirm, 2, user=1, epoch=2)
        new_request = self.call("request_release", body, 2, epoch=2)
        self.assertNotEqual(request["request_id"], new_request["request_id"])
        self.call("release", body | dict(request_id=new_request["request_id"]), 3, user=1, epoch=2)
        self.assertEqual(sum(h["active"] for h in self.call("holds", {})["items"]), 1)
        with self.assertRaises(domain.Error):
            self.call("holds", {}, role="reviewer")

    def test_quote_review(self):
        args = self.db, self.users[0], {"editor"}, set(self.users), self.today
        e = domain.execute(*args, "evidence", dict(label="p", locator="1", quote="कानून",
                           source_version="1", digest="a"*64), None)
        j = self.call("quote_job", dict(evidence_ids=[e["id"]], language="hi"), role="editor")
        body = {"id":j["id"]}
        with self.assertRaises(domain.Error):
            self.call("quotes", body, user=1, role="editor")
        with self.assertRaises(domain.Error):
            self.call("quotes", body, epoch=2, role="editor")
        review = dict(**body, index=0, disposition="edit", text="Request review")
        self.call("review_quote", review, 1, role="editor")
        result = self.call("quotes", body, role="editor")
        self.assertEqual(result["claims"][0]["text"], "कानून")
        self.assertEqual(result["reviews"][0]["text"], "Request review")
        self.assertFalse(self.db["decisions"])
        with self.assertRaises(domain.Error):
            self.call("review_quote", review, 2, role="editor")
        self.db["sources"][e["source_id"]]["state"] = "quarantined"
        with self.assertRaises(domain.Error):
            self.call("quotes", body, role="editor")
