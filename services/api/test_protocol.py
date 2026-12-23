import unittest
from unittest.mock import patch
from protocol import Error, digest, parse, paginate


class Boundary(unittest.TestCase):
    def test_ambiguous(self):
        for raw in (b'{"x":{"a":0,"a":1}}', b'[]', b'{"x":NaN}', b'{"x":1.0}',
                    b'{"x":"\\ud800"}', b'{"x":"\\u0000"}', b'{"x":9223372036854775808}',
                    b'{"x":' + b'[' * 5000, b' '*262145):
            with self.subTest(raw=raw[:16]), self.assertRaises(Error):
                parse(raw)

    def test_canonical(self):
        self.assertEqual(digest(parse(b'{"a":3, "b":2}')), digest({"b":2,"a":3}))
        self.assertNotEqual(digest({"a":3}), digest({"a":"3"}))

    def test_pages(self):
        result = {"items":[1, 2, 3]}
        def page(cursor=None, scope="reader", limit=2):
            return paginate(result, b"x"*32, scope, limit, cursor)
        token = page()["next_cursor"]
        self.assertEqual(page(token), {"items":[3],"next_cursor":None})
        for args in [(token, "other"), (token+"a",), (token, "reader", 1), (None, "reader", True)]:
            with self.assertRaises(Error):
                page(*args)
        with patch("protocol.time.time", return_value=9999999999), self.assertRaises(Error):
            page(token)
