"""Provider boundaries. No global credentials, arbitrary URL fetch or implicit ACLs."""
from dataclasses import dataclass
import hashlib
import json
import re
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

from ingestion import File


class Denied(ValueError):
    pass


def check(ok):
    if not ok:
        raise Denied("incomplete provider state")


@dataclass(frozen=True)
class Source:
    revision: int
    content: bytes
    principals: frozenset[str]
    complete: bool
    observed: int


def validate_source(doc, identities, now):
    """Map all effective principals or deny the whole import."""
    check(type(doc) is Source and doc.complete is True)
    check(type(doc.observed) is int and 0 <= now - doc.observed < 300)
    check(type(doc.principals) is frozenset and 0 < len(doc.principals) <= 100)
    check(doc.principals <= identities.keys())
    readers = frozenset(identities[x] for x in doc.principals)
    check(len(readers) == len(doc.principals))
    check(type(doc.content) is bytes and 0 < len(doc.content) <= 8000)
    check(type(doc.revision) is int and doc.revision > 0)
    return File(doc.revision, hashlib.sha256(doc.content).hexdigest(), readers, doc.content)


@dataclass(frozen=True)
class Change:
    external_id: str
    deleted: bool


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Denied("unexpected redirect")


class Graph:
    """Read-only change discovery for one fixed Microsoft Graph resource."""
    def __init__(self, kind, resource, folder=None):
        def segment(v):
            check(type(v) is str and re.fullmatch(r"[A-Za-z0-9_!@.+:=-]{1,512}", v)
                  and v not in (".",".."))
            return quote(v, safe="")

        value = segment(resource)
        if kind == "outlook":
            path = f"users/{value}/mailFolders/{segment(folder)}/messages/delta"
        elif kind == "teams":
            path = f"users/{value}/chats/getAllMessages/delta"
        elif kind == "sharepoint":
            path = f"drives/{value}/root/delta"
        else:
            raise Denied("unsupported resource")
        self.base = "https://graph.microsoft.com/v1.0/" + path

    def _url(self, url):
        check(type(url) is str and len(url) < 16384 and url.isascii()
              and url.isprintable() and "#" not in url and " " not in url
              and (url == self.base or url.startswith(self.base+"?")))
        return url

    def read(self, token, cursor=None):
        """Explicit opt-in only. No credentials or response contents in error messages."""
        opener = build_opener(NoRedirect())
        def fetch(url):
            try:
                req = Request(self._url(url), headers={"Authorization":"Bearer "+token,
                              "Accept":"application/json"})
                with opener.open(req, timeout=10) as r:
                    check(r.status == 200 and r.headers.get_content_type() == "application/json")
                    body = r.read(4194305)
                    check(len(body) <= 4194304)
                    return json.loads(body)
            except Exception:
                raise Denied("provider unavailable") from None
        return self.pull(fetch, cursor)

    def pull(self, fetch, cursor=None):
        url = self.base if cursor is None else self._url(cursor)
        seen, final = set(), {}
        for _ in range(100):
            check(url not in seen)
            seen.add(url)
            page = fetch(url)
            check(type(page) is dict and type(page.get("value")) is list)
            check(("@odata.nextLink" in page) != ("@odata.deltaLink" in page))
            for row in page["value"]:
                check(type(row) is dict and type(row.get("id")) is str and 0 < len(row["id"]) <= 2048)
                removed = "deleted" in row or "@removed" in row or row.get("deletedDateTime") is not None
                final[row["id"]] = Change(row["id"], removed)
                check(len(final) <= 10000)
            if "@odata.deltaLink" in page:
                return sorted(final.values(), key=lambda c: not c.deleted), self._url(page["@odata.deltaLink"])
            url = self._url(page["@odata.nextLink"])
        raise Denied("provider pagination limit")


def apply_round(worker, changes, cursor, resolve_revision, fetch):
    """Return checkpoint only after every event is reconciled.

    The trusted revision resolver assigns durable monotone revisions for both
    content and permission changes. Never use opaque vendor tags as integers.
    A retry must map the same event to the same local revision.
    """
    for event in sorted(changes, key=lambda c: not c.deleted):
        revision, checksum = resolve_revision(event)
        state = worker.sync(event.external_id, revision, checksum, fetch, removed=event.deleted)
        if not event.deleted and state in ("complete","expired"):
            state = worker.refresh(event.external_id, revision, fetch)
        check(state in ("fresh","revoked","superseded"))
    return cursor
