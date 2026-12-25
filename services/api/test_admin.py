"""Checks for the synthetic administrative CLI. No package or network needed."""
import os
import unittest
from uuid import UUID, uuid4

import admin_cli


class AdminCliArguments(unittest.TestCase):
    def test_uuid_and_text_validation(self):
        tenant = str(uuid4()).upper()
        parsed = admin_cli.parse(["create-tenant", "--id", tenant])
        self.assertEqual(parsed["command"], "create-tenant")
        self.assertEqual(parsed["id"], tenant.lower())
        self.assertEqual(UUID(admin_cli.parse(["create-tenant"])["id"]).version, 4)
        for argv in (["create-tenant", "--id", "not-a-uuid"],
                     ["create-tenant", "--id", "00000000-0000-0000-0000-00000000000g"]):
            with self.subTest(argv=argv), self.assertRaises(admin_cli.AdminError):
                admin_cli.parse(argv)

    def test_member_and_matter_arguments(self):
        tenant, member = str(uuid4()), str(uuid4())
        parsed = admin_cli.parse([
            "create-member", "--tenant", tenant, "--issuer", "https://issuer.example",
            "--subject", "ana", "--id", member])
        self.assertEqual(parsed, {"command": "create-member", "tenant": tenant, "id": member,
                                  "issuer": "https://issuer.example", "subject": "ana",
                                  "active": True})
        inactive = admin_cli.parse([
            "create-member", "--tenant", tenant, "--issuer", "https://issuer.example",
            "--subject", "ravi", "--inactive"])
        self.assertFalse(inactive["active"])
        matter = admin_cli.parse([
            "create-matter", "--tenant", tenant, "--title", "Order 42",
            "--zone", "Asia/Kolkata", "--restricted"])
        self.assertEqual(matter["title"], "Order 42")
        self.assertEqual(matter["zone"], "Asia/Kolkata")
        self.assertTrue(matter["restricted"])
        self.assertEqual(UUID(admin_cli.parse([
            "create-matter", "--tenant", tenant, "--title", "Order 42"])["id"]).version, 4)
        for argv in (
                ["create-member", "--tenant", "bad", "--issuer", "https://issuer.example",
                 "--subject", "ana"],
                ["create-member", "--tenant", tenant, "--issuer", "http://issuer.example",
                 "--subject", "ana"],
                ["create-member", "--tenant", tenant, "--issuer", "https://issuer.example",
                 "--subject", "   "],
                ["create-member", "--tenant", tenant, "--issuer", "https://issuer.example",
                 "--subject", "a" * 257],
                ["create-member", "--tenant", tenant, "--issuer", "https://issuer.example",
                 "--subject", "ana\0"]):
            with self.subTest(argv=argv), self.assertRaises(admin_cli.AdminError):
                admin_cli.parse(argv)
        for argv in (
                ["create-matter", "--tenant", tenant, "--title", " "],
                ["create-matter", "--tenant", tenant, "--title", "Order 42",
                 "--zone", "Mars/Olympus"],
                ["create-matter", "--tenant", tenant, "--title", "Order \0 42"]):
            with self.subTest(argv=argv), self.assertRaises(admin_cli.AdminError):
                admin_cli.parse(argv)
        self.assertEqual(admin_cli.parse(["create-matter", "--tenant", tenant,
                                          "--title", "Order 42"])["zone"], "UTC")

    def test_grant_arguments_and_flags(self):
        tenant, matter, member = str(uuid4()), str(uuid4()), str(uuid4())
        base = ["--tenant", tenant, "--matter", matter, "--member", member]
        granted = admin_cli.parse(["create-grant", *base, "--role", "custodian",
                                   "--restricted-ok"])
        self.assertEqual(granted["command"], "create-grant")
        self.assertEqual(granted["role"], "custodian")
        self.assertTrue(granted["restricted_ok"])
        updated = admin_cli.parse(["update-grant", *base, "--role", "reviewer",
                                   "--no-restricted-ok"])
        self.assertFalse(updated["restricted_ok"])
        revoked = admin_cli.parse(["revoke-grant", *base, "--role", "reader"])
        self.assertEqual(revoked["role"], "reader")
        owners = admin_cli.parse(["owners", "--tenant", tenant, "--matter", matter,
                                  "--issuer", "https://issuer.example", "--subject", "ana"])
        self.assertEqual(owners["command"], "owners")
        for argv in (
                ["create-grant", *base, "--role", "owner"],
                ["create-grant", *base],
                ["create-grant", "--tenant", tenant, "--matter", matter,
                 "--member", "bad", "--role", "reader"],
                ["update-grant", *base, "--role", "reader"],
                ["update-grant", *base, "--role", "reader", "--restricted-ok",
                 "--no-restricted-ok"],
                ["revoke-grant", *base, "--role", "owner"],
                ["owners", "--tenant", tenant, "--matter", matter, "--issuer", "",
                 "--subject", "ana"],
                ["unknown"]):
            with self.subTest(argv=argv), self.assertRaises((admin_cli.AdminError, SystemExit)):
                admin_cli.parse(argv)
        with self.assertRaises(admin_cli.AdminError):
            admin_cli.parse([])


@unittest.skipUnless(os.getenv("ADMIN_URL") and os.getenv("DATABASE_URL"), "requires PostgreSQL")
class AdminCliPostgres(unittest.TestCase):
    def setUp(self):
        self.admin = os.environ["ADMIN_URL"]
        self.tenant = str(uuid4())
        self.issuer = "https://issuer.example"

    def call(self, *argv):
        return admin_cli.run(list(argv), self.admin)

    def epoch(self, tenant):
        import psycopg
        with psycopg.connect(self.admin) as db:
            return db.execute("SELECT access_epoch FROM ccm.tenants WHERE id=%s",
                              (tenant,)).fetchone()[0]

    def test_create_grant_update_revoke_and_owners(self):
        import psycopg
        self.assertEqual(self.call("create-tenant", "--id", self.tenant), {"id": self.tenant})
        ana = self.call("create-member", "--tenant", self.tenant, "--issuer", self.issuer,
                        "--subject", "ana")["id"]
        ravi = self.call("create-member", "--tenant", self.tenant, "--issuer", self.issuer,
                         "--subject", "ravi")["id"]
        jia = self.call("create-member", "--tenant", self.tenant, "--issuer", self.issuer,
                        "--subject", "jia")["id"]
        other_tenant = self.call("create-tenant")["id"]
        other = self.call("create-member", "--tenant", other_tenant, "--id", str(uuid4()),
                          "--issuer", self.issuer, "--subject", "other")["id"]
        other_matter = self.call("create-matter", "--tenant", other_tenant,
                                 "--title", "Other")["id"]
        self.call("create-grant", "--tenant", other_tenant, "--matter", other_matter,
                  "--member", other, "--role", "reader")
        matter = self.call("create-matter", "--tenant", self.tenant, "--title", "Order 42",
                           "--zone", "Asia/Kolkata", "--restricted")["id"]
        self.call("create-grant", "--tenant", self.tenant, "--matter", matter,
                  "--member", ana, "--role", "editor", "--restricted-ok")
        self.call("create-grant", "--tenant", self.tenant, "--matter", matter,
                  "--member", ravi, "--role", "reviewer")
        with psycopg.connect(self.admin) as db:
            row = db.execute("""SELECT title,zone,restricted FROM ccm.matters
                                WHERE tenant_id=%s AND id=%s""",
                             (self.tenant, matter)).fetchone()
            self.assertEqual(row, ("Order 42", "Asia/Kolkata", True))
            self.assertEqual(db.execute("""SELECT role,restricted_ok FROM ccm.grants
                                           WHERE tenant_id=%s AND matter_id=%s AND member_id=%s""",
                                        (self.tenant, matter, ana)).fetchone(),
                             ("editor", True))
        def owners(subject="ana"):
            return self.call("owners", "--tenant", self.tenant, "--matter", matter,
                             "--issuer", self.issuer, "--subject", subject)["owners"]
        self.assertEqual(owners(), [ana])
        self.assertEqual(owners("jia"), [])
        self.assertEqual(owners("outsider"), [])
        before = self.epoch(self.tenant)
        self.call("update-grant", "--tenant", self.tenant, "--matter", matter,
                  "--member", ravi, "--role", "reviewer", "--restricted-ok")
        self.assertEqual(self.epoch(self.tenant), before + 1)
        self.assertEqual(owners(), sorted([ana, ravi]))
        before = self.epoch(self.tenant)
        self.assertEqual(self.call("revoke-grant", "--tenant", self.tenant, "--matter", matter,
                                   "--member", ravi, "--role", "reviewer"),
                         {"revoked": {"member_id": ravi, "matter_id": matter, "role": "reviewer"}})
        self.assertEqual(self.epoch(self.tenant), before + 1)
        self.assertEqual(owners(), [ana])
        with self.assertRaises(admin_cli.AdminError):
            admin_cli.run(["revoke-grant", "--tenant", self.tenant, "--matter", matter,
                           "--member", ravi, "--role", "reviewer"], self.admin)

    def test_revoke_removes_visibility_for_application_role(self):
        self.call("create-tenant", "--id", self.tenant)
        ana = self.call("create-member", "--tenant", self.tenant, "--issuer", self.issuer,
                        "--subject", "ana")["id"]
        matter = self.call("create-matter", "--tenant", self.tenant, "--title", "Alpha")["id"]
        self.call("create-grant", "--tenant", self.tenant, "--matter", matter,
                  "--member", ana, "--role", "reader")
        self.call("revoke-grant", "--tenant", self.tenant, "--matter", matter,
                  "--member", ana, "--role", "reader")
        self.assertEqual(self.call("owners", "--tenant", self.tenant, "--matter", matter,
                                   "--issuer", self.issuer, "--subject", "ana"),
                         {"owners": []})


if __name__ == "__main__":
    unittest.main()
