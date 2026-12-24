"""Synthetic database recovery gates and a single-writer external audit sink."""
from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import hmac
import json
import os
import re
from tempfile import NamedTemporaryFile
from uuid import UUID


class Refused(ValueError):
    pass


def require(ok):
    if not ok:
        raise Refused("Operational verification failed")


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def validate(row):
    require(type(row) is dict and set(row) == set(
        "id tenant_id member_id request_id matter_id revision status action operation recorded_at".split()))
    for field in ("id", "tenant_id", "member_id", "request_id", "matter_id"):
        value = row[field]
        if field == "matter_id" and value is None:
            continue
        require(type(value) is str and re.fullmatch(
            "[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", value))
        require(str(UUID(value)) == value)
    require(row["action"] in ("me", "read", "write", "replay", "denied"))
    require(type(row["status"]) is int and 200 <= row["status"] < 600)
    require(row["revision"] is None or type(row["revision"]) is int and row["revision"] >= 0)
    require(type(row["operation"]) is str and re.fullmatch("[a-z_]{1,32}", row["operation"]))
    try:
        stamp = datetime.fromisoformat(row["recorded_at"])
    except (ValueError, TypeError):
        raise Refused("Invalid time") from None
    require(stamp.tzinfo is not None and stamp.isoformat() == row["recorded_at"])


def frame(key, prior, number, row):
    require(type(key) is bytes and len(key) >= 32)
    payload = dict(sequence=number, previous=prior, event=row)
    tag = hmac.digest(key, encode(payload), "sha256").hex()
    return tag, encode(dict(payload, tag=tag))


def scan(root, key):
    require(root.is_dir() and not root.is_symlink())
    previous = "0"*64
    rows = {}
    for i, path in enumerate(sorted(root.glob("*.json")), 1):
        require(path.name == f"{i:012}.json" and path.is_file() and not path.is_symlink())
        raw = path.read_bytes()
        try:
            row = json.loads(raw)["event"]
        except (ValueError, KeyError, TypeError, RecursionError):
            raise Refused("Unreadable audit entry") from None
        validate(row)
        require(row["id"] not in rows)
        previous, expected = frame(key, previous, i, row)
        require(hmac.compare_digest(raw, expected))
        rows[row["id"]] = row
    return rows, previous


def verify(root, key, checkpoint):
    """The verifier obtains the expected checkpoint from separate trusted storage."""
    rows, previous = scan(root, key)
    require((len(rows), previous) == checkpoint)
    return list(rows.values())


def export(root, key, source, *, prior=None):
    """Reconcile the complete source. IDs handle late commits and restart after a partial batch."""
    rows, previous = scan(root, key)
    if prior is not None:
        require(prior == (len(rows), previous))
    incoming = {}
    for row in source:
        validate(row)
        require(row["id"] not in incoming)
        incoming[row["id"]] = row
    require(all(incoming.get(k) == v for k, v in rows.items()))
    count = len(rows)
    for event_id, row in incoming.items():
        if event_id in rows:
            continue
        count += 1
        previous, raw = frame(key, previous, count, row)
        with NamedTemporaryFile(dir=root) as temp:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, root / f"{count:012}.json")
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    checkpoint = count, previous
    verify(root, key, checkpoint)
    return checkpoint


@dataclass(frozen=True)
class Inventory:
    tables: dict
    holds: dict


def check(archive, current, created, expires, now):
    """Conservative whole-backup gate. No operation in this module disposes of a file."""
    if (any(type(n) is not int for n in (created, expires, now))
            or not 0 <= created < expires or now < created or not archive.tables
            or not archive.holds or archive.holds.keys() != current.holds.keys()
            or any(value is not False for value in current.holds.values())
            or any(value is not False for value in archive.holds.values())
            or current.tables != archive.tables):
        return "preserve"
    return "expired" if expires <= now else "restore"


def inventory(db):
    """Run in a quiescent, read-only, repeatable-read snapshot as the drill administrator."""
    from psycopg import sql
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    names = db.execute("SELECT tablename FROM pg_tables WHERE schemaname='ccm' ORDER BY 1")
    tables = {}
    for name, in names.fetchall():
        query = sql.SQL('SELECT line FROM (SELECT to_jsonb(t)::text AS line FROM ccm.{} t) s '
                        'ORDER BY line COLLATE "C"').format(sql.Identifier(name))
        h = hashlib.sha256()
        count = 0
        for line, in db.execute(query):
            count += 1
            h.update(line.encode() + b"\n")
        tables[name] = (count, h.hexdigest())
    require({"tenants", "members", "matters", "snapshots", "receipts", "grants", "audit"} <= tables.keys())
    holds = {}
    for tenant, matter, data in db.execute("""
        SELECT m.tenant_id,m.id,s.data
        FROM ccm.matters m LEFT JOIN LATERAL (
            SELECT data FROM ccm.snapshots
            WHERE tenant_id=m.tenant_id AND matter_id=m.id ORDER BY revision DESC LIMIT 1
        ) s ON true
    """):
        register = (data or {}).get("holds", {})
        require(isinstance(register, dict))
        holds[f"{tenant}/{matter}"] = any(
            not isinstance(h, dict) or h.get("active") is not False for h in register.values())
    return Inventory(tables, holds)


def audit_events(db):
    """No timestamps or IDs from request text. PostgreSQL supplies the recorded event."""
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    for row, in db.execute("SELECT to_jsonb(a) FROM ccm.audit a ORDER BY recorded_at,id"):
        row["recorded_at"] = datetime.fromisoformat(row["recorded_at"]).isoformat()
        yield row


def seal(raw, key, manifest, created, expires):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    require(type(raw) is bytes and raw and len(key) == 32)
    require(type(created) is int and type(expires) is int and 0 <= created < expires)
    nonce = os.urandom(12)
    aad = encode(["ccm-backup-v1", asdict(manifest), created, expires])
    return nonce + AESGCM(key).encrypt(nonce, raw, aad)


def open_restore(blob, key, manifest, current, created, expires, now):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    require(check(manifest, current, created, expires, now) == "restore")
    require(len(key) == 32 and len(blob) > 28)
    aad = encode(["ccm-backup-v1", asdict(manifest), created, expires])
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)
