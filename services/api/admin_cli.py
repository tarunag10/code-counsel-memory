"""Synthetic administrative CLI for tenants, members, matters and grants.

Uses the administrative database connection (ADMIN_URL), outside the ccm_runtime
application role. Every command runs in one transaction holding the same
per-tenant advisory lock as the service so epoch changes and reads stay ordered.
No credentials are accepted or printed here; supply a disposable ADMIN_URL.
"""
import argparse
from contextlib import contextmanager
import json
import os
import re
import sys
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROLES = ("reader", "editor", "reviewer", "custodian")
UUID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class AdminError(Exception):
    """Invalid arguments or a rejected administrative change."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise AdminError(message)


def identifier(value, label):
    if not isinstance(value, str) or not UUID_PATTERN.fullmatch(value):
        raise AdminError(label + " must be a canonical UUID")
    return str(UUID(value))


def optional_identifier(value):
    return str(uuid4()) if value is None else identifier(value, "id")


def text_value(value, label, limit=8000):
    if not isinstance(value, str) or not value.strip():
        raise AdminError(label + " must not be blank")
    if len(value) > limit or "\0" in value:
        raise AdminError(label + " is invalid")
    return value


def issuer_value(value):
    value = text_value(value, "issuer")
    if not value.startswith("https://") or len(value) <= len("https://"):
        raise AdminError("issuer must be an https URI")
    return value


def subject_value(value):
    return text_value(value, "subject", 256)


def zone_value(value):
    value = text_value(value, "zone", 100)
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise AdminError("zone must be an IANA time zone name") from None
    return value


def build_parser():
    parser = Parser(prog="admin_cli.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", parser_class=Parser)

    tenant = sub.add_parser("create-tenant", help="create a synthetic tenant")
    tenant.add_argument("--id")

    member = sub.add_parser("create-member", help="create a synthetic member")
    member.add_argument("--tenant", required=True)
    member.add_argument("--issuer", required=True)
    member.add_argument("--subject", required=True)
    member.add_argument("--id")
    member.add_argument("--inactive", action="store_true")

    matter = sub.add_parser("create-matter", help="create a synthetic matter")
    matter.add_argument("--tenant", required=True)
    matter.add_argument("--title", required=True)
    matter.add_argument("--id")
    matter.add_argument("--zone", default="UTC")
    matter.add_argument("--restricted", action="store_true")

    grant = sub.add_parser("create-grant", help="grant a member a matter role")
    grant.add_argument("--tenant", required=True)
    grant.add_argument("--matter", required=True)
    grant.add_argument("--member", required=True)
    grant.add_argument("--role", required=True, choices=ROLES)
    grant.add_argument("--restricted-ok", action="store_true")

    update = sub.add_parser("update-grant", help="update restricted clearance on a grant")
    update.add_argument("--tenant", required=True)
    update.add_argument("--matter", required=True)
    update.add_argument("--member", required=True)
    update.add_argument("--role", required=True, choices=ROLES)
    update.add_argument("--restricted-ok", action="store_true")
    update.add_argument("--no-restricted-ok", action="store_true")

    revoke = sub.add_parser("revoke-grant", help="remove a grant")
    revoke.add_argument("--tenant", required=True)
    revoke.add_argument("--matter", required=True)
    revoke.add_argument("--member", required=True)
    revoke.add_argument("--role", required=True, choices=ROLES)

    owners = sub.add_parser("owners", help="list eligible owners visible to a member")
    owners.add_argument("--tenant", required=True)
    owners.add_argument("--matter", required=True)
    owners.add_argument("--issuer", required=True)
    owners.add_argument("--subject", required=True)
    return parser


def parse(argv):
    args = build_parser().parse_args(list(argv))
    if not args.command:
        raise AdminError("a command is required")
    if args.command == "create-tenant":
        return {"command": args.command, "id": optional_identifier(args.id)}
    if args.command == "create-member":
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "id": optional_identifier(args.id), "issuer": issuer_value(args.issuer),
                "subject": subject_value(args.subject), "active": not args.inactive}
    if args.command == "create-matter":
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "id": optional_identifier(args.id), "title": text_value(args.title, "title"),
                "zone": zone_value(args.zone), "restricted": bool(args.restricted)}
    if args.command == "create-grant":
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "matter": identifier(args.matter, "matter"),
                "member": identifier(args.member, "member"), "role": args.role,
                "restricted_ok": bool(args.restricted_ok)}
    if args.command == "update-grant":
        if args.restricted_ok and args.no_restricted_ok:
            raise AdminError("choose either --restricted-ok or --no-restricted-ok")
        if not args.restricted_ok and not args.no_restricted_ok:
            raise AdminError("--restricted-ok or --no-restricted-ok is required")
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "matter": identifier(args.matter, "matter"),
                "member": identifier(args.member, "member"), "role": args.role,
                "restricted_ok": not args.no_restricted_ok}
    if args.command == "revoke-grant":
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "matter": identifier(args.matter, "matter"),
                "member": identifier(args.member, "member"), "role": args.role}
    if args.command == "owners":
        return {"command": args.command, "tenant": identifier(args.tenant, "tenant"),
                "matter": identifier(args.matter, "matter"),
                "issuer": issuer_value(args.issuer), "subject": subject_value(args.subject)}
    raise AdminError("unknown command")


@contextmanager
def _transaction(dsn, tenant):
    try:
        import psycopg
    except ImportError:  # pragma: no cover - exercised only with database checks skipped
        raise AdminError("psycopg is required for database commands") from None
    try:
        with psycopg.connect(dsn, connect_timeout=3) as db:
            db.execute("SET LOCAL statement_timeout='8s'")
            db.execute("SET LOCAL lock_timeout='4s'")
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (tenant,))
            yield db
    except psycopg.Error:
        raise AdminError("database rejected the administrative command") from None


def execute(change, dsn):
    command = change["command"]
    tenant = change["id"] if command == "create-tenant" else change["tenant"]
    with _transaction(dsn, tenant) as db:
        if command == "create-tenant":
            db.execute("INSERT INTO ccm.tenants(id) VALUES (%s)", (tenant,))
            return {"id": tenant}
        if command == "create-member":
            db.execute("""INSERT INTO ccm.members(tenant_id,id,issuer,subject,active)
                          VALUES (%s,%s,%s,%s,%s)""",
                       (tenant, change["id"], change["issuer"], change["subject"],
                        change["active"]))
            return {"id": change["id"]}
        if command == "create-matter":
            db.execute("""INSERT INTO ccm.matters(tenant_id,id,title,zone,restricted)
                          VALUES (%s,%s,%s,%s,%s)""",
                       (tenant, change["id"], change["title"], change["zone"],
                        change["restricted"]))
            return {"id": change["id"]}
        if command in ("create-grant", "update-grant", "revoke-grant"):
            grant = {"member_id": change["member"], "matter_id": change["matter"],
                     "role": change["role"]}
        if command == "create-grant":
            db.execute("""INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role,restricted_ok)
                          VALUES (%s,%s,%s,%s,%s)""",
                       (tenant, change["matter"], change["member"], change["role"],
                        change["restricted_ok"]))
            return {"grant": grant | {"restricted_ok": change["restricted_ok"]}}
        if command == "update-grant":
            row = db.execute("""UPDATE ccm.grants SET restricted_ok=%s
                                WHERE tenant_id=%s AND matter_id=%s AND member_id=%s
                                  AND role=%s RETURNING restricted_ok""",
                             (change["restricted_ok"], tenant, change["matter"],
                              change["member"], change["role"])).fetchone()
            if not row:
                raise AdminError("grant not found")
            return {"updated": grant | {"restricted_ok": row[0]}}
        if command == "revoke-grant":
            row = db.execute("""DELETE FROM ccm.grants
                                WHERE tenant_id=%s AND matter_id=%s AND member_id=%s
                                  AND role=%s RETURNING role""",
                             (tenant, change["matter"], change["member"],
                              change["role"])).fetchone()
            if not row:
                raise AdminError("grant not found")
            return {"revoked": grant}
        if command == "owners":
            db.execute("""SELECT set_config('ccm.tenant',%s,true),
                                 set_config('ccm.issuer',%s,true),
                                 set_config('ccm.subject',%s,true)""",
                       (tenant, change["issuer"], change["subject"]))
            rows = db.execute(
                "SELECT owner::text FROM ccm.owners(%s) owner ORDER BY 1",
                (change["matter"],)).fetchall()
            return {"owners": [row[0] for row in rows]}
    raise AdminError("unknown command")


def run(argv, dsn):
    return execute(parse(argv), dsn)


def main(argv=None, dsn=None, out=None, err=None):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        dsn = dsn or os.environ.get("ADMIN_URL")
        if not dsn:
            raise AdminError("ADMIN_URL is required")
        print(json.dumps(run(sys.argv[1:] if argv is None else argv, dsn), sort_keys=True),
              file=out)
        return 0
    except AdminError as exc:
        print(str(exc), file=err)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
