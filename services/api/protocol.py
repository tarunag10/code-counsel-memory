"""Input boundaries shared by authenticated matter commands."""
import hashlib
import hmac
import json
import re
import time
from uuid import UUID


class Error(Exception):
    def __init__(self, status):
        self.status = status


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value):
        raise Error(422)
    return str(UUID(value))


def canonical(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def reject(_):
    raise Error(422)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Error(422)
    return obj


def validate(value, depth=0):
    if depth > 12:
        raise Error(422)
    if isinstance(value, dict):
        for k, v in value.items():
            validate(k, depth + 1)
            validate(v, depth + 1)
    elif isinstance(value, list):
        if len(value) > 100:
            raise Error(422)
        for v in value:
            validate(v, depth + 1)
    elif isinstance(value, str):
        if len(value) > 8000 or "\x00" in value:
            raise Error(422)
        value.encode("utf8")
    elif type(value) is int and not -(2**63) <= value < 2**63:
        raise Error(422)


def parse(raw):
    if len(raw) > 262144:
        raise Error(413)
    try:
        value = json.loads(raw.decode("utf8"), object_pairs_hook=unique,
                           parse_float=reject, parse_constant=reject)
        if not isinstance(value, dict):
            raise Error(422)
        validate(value)
        return value
    except (ValueError, RecursionError):
        raise Error(422) from None


def paginate(result, secret, binding, limit, cursor):
    """Never carry query text, identity or evidence inside a cursor."""
    def sign(prefix):
        return hmac.digest(secret, canonical([binding, limit, prefix]), "sha256").hex()

    if type(limit) is not int or not 1 <= limit <= 100:
        raise Error(422)
    now = int(time.time())
    offset = 0
    if cursor is not None:
        if not isinstance(cursor, str) or not re.fullmatch(r"[0-9]{1,9}\.[0-9]{1,12}\.[a-f0-9]{64}", cursor):
            raise Error(409)
        position, expires, signature = cursor.split(".")
        if int(expires) <= now or not hmac.compare_digest(signature, sign(position + "." + expires)):
            raise Error(409)
        offset = int(position)
    items = result["items"]
    end = offset + limit
    prefix = f"{end}.{now + 300}"
    return {**result, "items": items[offset:end],
            "next_cursor": prefix + "." + sign(prefix) if len(items) > end else None}


def digest(command):
    return hashlib.sha256(canonical(command)).hexdigest()
