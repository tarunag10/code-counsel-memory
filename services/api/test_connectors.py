from unittest import TestCase
from connectors import Graph, Denied, validate_source, Source


class Connectors(TestCase):
    def test_graph(self):
        for kind, path in [("outlook","users/u/mailFolders/f/messages/delta"),
                           ("teams","users/u/chats/getAllMessages/delta"),
                           ("sharepoint","drives/u/root/delta")]:
            url = "https://graph.microsoft.com/v1.0/" + path
            feed = Graph(kind, "u", "f" if kind=="outlook" else None)
            pages = {url: {"value":[{"id":"a"},{"id":"b"}],"@odata.nextLink":url+"?skip=x"},
                     url+"?skip=x":{"value":[{"id":"a","deleted":{}}],"@odata.deltaLink":url+"?token=t"}}
            changes, cursor = feed.pull(pages.__getitem__)
            self.assertTrue(changes[0].deleted)
            self.assertEqual(cursor, url+"?token=t")

    def test_invalid_cursor_before_fetch(self):
        for bad in ("https://example.org/", "https://graph.microsoft.com/v1.0/drives/other/root/delta"):
            with self.assertRaises(Denied):
                Graph("sharepoint","u").pull(self.fail, bad)

    def test_missing_permission(self):
        doc = Source(1, b"test", frozenset({"x"}), False, 100)
        with self.assertRaises(Denied):
            validate_source(doc, {"x":"a"}, 100)

    def test_repeated_and_ambiguous_pages(self):
        feed = Graph("outlook","user","folder")
        for payload in [{"@odata.nextLink":feed.base}, {},
                        {"@odata.deltaLink":feed.base,"@odata.nextLink":feed.base}]:
            with self.assertRaises(Denied):
                feed.pull(lambda url: {"value":[],**payload})

    def test_stale_or_missing_principal(self):
        from dataclasses import replace
        d = Source(1, b"test", frozenset({"x"}), True, 100)
        self.assertEqual(validate_source(d, {"x":"a"}, 399).readers, {"a"})
        for now, doc in [(400,d),(99,d),(120,replace(d,principals=frozenset({"x","y"})))]:
            with self.assertRaises(Denied):
                validate_source(doc, {"x":"a"}, now)

    def test_checkpoint_waits_for_reconciliation(self):
        from connectors import Change, apply_round
        seen = []
        class Scripted:
            def sync(self, key, revision, checksum, fetch, *, removed):
                seen.append(key)
                return "revoked" if removed else "queued"
        with self.assertRaises(Denied):
            apply_round(Scripted(),[Change("late",False),Change("first",True)],
                        "checkpoint",lambda _: (2,"a"*64), self.fail)
        self.assertEqual(seen, ["first","late"])
