"""CI-only PostgreSQL restore drill on a fresh disposable local cluster."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from cryptography.exceptions import InvalidTag

import domain
import ops
import storage
from test_storage import seed


def local(name, expected):
    settings = conninfo_to_dict(os.environ[name])
    ops.require(set(settings) <= {"user","password","host","port","dbname"})
    ops.require(settings["host"] in ("localhost", "127.0.0.1")
                and settings["dbname"] == "test_memory" and settings["user"] == expected)
    return settings


def pg(settings, *command, raw=None):
    # Keep credentials out of command lines, output and inherited application settings.
    env = {"PATH":os.environ["PATH"], **{"PG"+("DATABASE" if k=="dbname" else k.upper()):v
                                      for k,v in settings.items()}}
    proc = subprocess.run(command, input=raw, capture_output=True, timeout=90, env=env)
    if proc.returncode:
        raise ops.Refused(f"{command[0]} failed with exit code {proc.returncode}")
    return proc.stdout


def snapshot(settings):
    with psycopg.connect(**settings) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return ops.inventory(db), list(ops.audit_events(db))


def drill(root):
    admin = local("ADMIN_URL", "postgres")
    runtime = local("DATABASE_URL", "ccm_runtime")
    ops.require(admin.get("port") == runtime.get("port") and admin["host"] == runtime["host"])
    tenant, issuer, subject, matter, _ = seed()
    fixture = dict(label="Drill", locator="p1", source_version="1", digest="b"*64,
                   quote="Fictional approval")
    item = storage.run(make_conninfo(**runtime), tenant, issuer, subject, matter,
                       str(uuid4()), "b"*64,
                       lambda data, actor, roles, owners, today, _: domain.execute(
                           data, actor, roles, owners, today, "evidence", fixture, None))

    # No parallel writers in this job. Reject any change across the backup window.
    start = int(time.time())
    expires = start + 600
    manifest, events = snapshot(admin)
    audit_key, backup_key = os.urandom(32), os.urandom(32)
    checkpoint = ops.export(root, audit_key, events)
    raw = pg(admin, "pg_dump", "--no-password", "--format=custom", "--schema=ccm")
    blob = ops.seal(raw, backup_key, manifest, start, expires)
    del raw
    current, _ = snapshot(admin)
    now = int(time.time())
    for candidate, deadline in [(blob[:-1] + bytes([blob[-1]^1]), expires), (blob, expires+1)]:
        try:
            ops.open_restore(candidate, backup_key, manifest, current, start, deadline, now)
        except InvalidTag:
            continue
        raise ops.Refused("Invalid archive accepted")

    began = time.monotonic()
    raw = ops.open_restore(blob, backup_key, manifest, current, start, expires, now)
    dest = "test_memory_restore_" + uuid4().hex
    with psycopg.connect(**admin, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(dest)))
    target = admin | {"dbname":dest}
    pg(target, "pg_restore", "--no-password", "--exit-on-error", "--single-transaction",
       "--dbname", dest, raw=raw)
    restored, rows = snapshot(target)
    ops.require(restored == manifest and rows == ops.verify(root, audit_key, checkpoint))
    restored_url = make_conninfo(**(runtime | {"dbname":dest}))
    ops.require(storage.ready(restored_url))

    def lookup(who):
        return storage.run(restored_url, tenant, issuer, who, matter, None, "a"*64,
                           lambda data, actor, roles, owners, today, _: domain.execute(
                               data, actor, roles, owners, today, "get_evidence",
                               {"id":item["id"]}, None))

    ops.require(lookup("reader")["quote"] == fixture["quote"])
    try:
        lookup("outsider")
    except storage.Error as exc:
        ops.require(exc.status == 404)
    else:
        raise ops.Refused("Unexpected restored permission")
    _, more = snapshot(target)
    after = ops.export(root, audit_key, more, prior=checkpoint)
    ops.require(after[0] == checkpoint[0]+2)
    ops.require(snapshot(admin)[0] == manifest)
    elapsed = time.monotonic() - began
    print(f"Disposable restore verified in {elapsed:.3f}s, "
          f"{len(restored.tables)} tables, {len(rows)} audit entries, 0 missing")
    print("restore:", json.dumps(dict(
        elapsed_seconds=round(elapsed, 3), tables=len(restored.tables),
        rows={name: count for name, (count, _) in sorted(restored.tables.items())},
        rows_total=sum(count for count, _ in restored.tables.values()),
        archive_bytes=len(blob),
        audit_entries=len(rows),
        audit_last_recorded_at=max((row["recorded_at"] for row in rows), default=None),
        audit_events_added=after[0] - checkpoint[0],
        reconciled=True, missing=0), sort_keys=True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as sink:
        drill(Path(sink))
