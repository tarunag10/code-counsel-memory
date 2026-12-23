"""X02 offline candidate validation. No model, tools or automatic actions."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
from uuid import uuid4


class Refused(ValueError):
    """Generic rejection without source or provider content."""


def _check(ok):
    if not ok:
        raise Refused("suggestion unavailable")


def _text(value, limit=2000):
    _check(type(value) is str and 1 <= len(value) <= limit and value.strip())
    _check(not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]', value))
    return value


@dataclass(frozen=True)
class Segment:
    id: str
    version: str
    text: str


@dataclass(frozen=True)
class Context:
    """Trusted, freshly authorised input. Epoch covers all source grants."""
    tenant: str
    matter: str
    actor: str
    region: str
    model: str
    epoch: int
    segments: tuple[Segment, ...]
    now: int


@dataclass(frozen=True)
class Citation:
    segment_id: str
    start: int
    end: int
    quote: str


@dataclass(frozen=True)
class Claim:
    kind: str
    text: str
    language: str
    uncertain: bool
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class Review:
    index: int
    actor: str
    disposition: str
    text: str | None


@dataclass(frozen=True)
class Job:
    id: str
    binding: tuple
    ids: tuple[str, ...]
    language: str
    created: int
    expires: int
    revision: int = 1
    claims: tuple[Claim, ...] | None = None
    reviews: tuple[Review, ...] = ()


def _bind(ctx, ids):
    scope = (ctx.tenant, ctx.matter, ctx.actor, ctx.region, ctx.model)
    for value in scope:
        _text(value, 200)
    _check(type(ctx.epoch) is int and ctx.epoch >= 0)
    _check(type(ctx.now) is int and ctx.now >= 0)
    _check(type(ids) is tuple and 1 <= len(ids) <= 8)
    for value in ids:
        _text(value, 200)
    _check(len(set(ids)) == len(ids))
    segments = {s.id: s for s in ctx.segments if s.id in ids}
    _check(len(segments) == len(ids) == sum(s.id in ids for s in ctx.segments))
    versions = tuple((key, _text(segments[key].version, 200),
                      sha256(_text(segments[key].text).encode()).hexdigest()) for key in ids)
    return (scope, ctx.epoch, versions), segments


def start(ctx, ids, language, *, expires):
    binding, _ = _bind(ctx, ids)
    _check(type(expires) is int and ctx.now < expires)
    _check(re.fullmatch(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*", _text(language, 64)))
    return Job(str(uuid4()), binding, ids, language, ctx.now, expires)


def _refresh(job, ctx):
    binding, segments = _bind(ctx, job.ids)
    _check(job.created <= ctx.now < job.expires and binding == job.binding)
    return segments


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs))
    return result


def _citation(item, segments):
    _check(type(item) is dict and item.keys() == {"segment_id", "start", "end", "quote"})
    key = _text(item["segment_id"], 200)
    lo, hi = item["start"], item["end"]
    _check(key in segments and type(lo) is int and type(hi) is int)
    text = segments[key].text
    _check(0 <= lo < hi <= len(text) and _text(item["quote"]) == text[lo:hi])
    return Citation(**item)


def _claim(item, segments, language):
    _check(type(item) is dict and
           item.keys() == {"kind", "text", "language", "uncertain", "citations"})
    _check(item["kind"] in ("question", "fact", "rationale", "outcome"))
    _check(item["language"] == language and type(item["uncertain"]) is bool)
    spans = item["citations"]
    _check(type(spans) is list and 1 <= len(spans) <= 4)
    citations = tuple(_citation(s, segments) for s in spans)
    _check(len(set(citations)) == len(citations))
    return Claim(item["kind"], _text(item["text"]), language, item["uncertain"], citations)


def complete(job, ctx, raw):
    segments = _refresh(job, ctx)
    _check(job.claims is None and type(raw) is bytes and len(raw) <= 131072)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise Refused("suggestion unavailable") from None
    _check(type(data) is dict and data.keys() == {"claims"})
    items = data["claims"]
    _check(type(items) is list and len(items) <= 12)
    claims = tuple(_claim(item, segments, job.language) for item in items)
    return replace(job, revision=job.revision + 1, claims=claims)


def read(job, ctx):
    _refresh(job, ctx)
    _check(job.claims is not None)
    return job.claims


def review(job, ctx, revision, index, disposition, text=None):
    claims = read(job, ctx)
    _check(type(revision) is int and revision == job.revision)
    _check(type(index) is int and 0 <= index < len(claims))
    _check(not any(r.index == index for r in job.reviews))
    _check(disposition in ("accept", "edit", "dismiss"))
    if disposition == "edit":
        _text(text)
    else:
        _check(text is None)
    event = Review(index, ctx.actor, disposition, text)
    return replace(job, revision=revision + 1, reviews=job.reviews + (event,))
