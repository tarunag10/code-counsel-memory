"""Bounded candidate extraction with fresh permission checks around inference."""
import json
from dataclasses import replace
import suggestions as s


def review_labels(job):
    return tuple("verbatim" if any(c.text == r.quote for r in c.citations)
                 else "inference_requires_review" for c in job.claims or ())


def extract(job, resolve, provider, allowed):
    """Run outside DB locks. Caller supplies trusted provider and a fresh context reader."""
    ctx = resolve()
    if job.claims is not None or (ctx.region, ctx.model) not in allowed:
        raise s.Refused("unavailable")
    segments = s._refresh(job, ctx)
    prompt = dict(language=job.language, segments=[
        {"id":key, "text":segments[key].text} for key in job.ids])
    try:
        payload = provider(prompt)
    except Exception:
        raise s.Refused("unavailable") from None
    current = resolve()
    if (current.region, current.model) not in allowed:
        raise s.Refused("unavailable")
    result = s.complete(job, current, payload)
    claims = tuple(replace(c, uncertain=True) if label != "verbatim" else c
                   for c, label in zip(result.claims, review_labels(result)))
    return replace(result, claims=claims)


def labelled_minutes(payload):
    """Offline adapter for explicitly labelled minute lines, with Unicode offsets."""
    claims = []
    for seg in payload["segments"]:
        start = 0
        for line in seg["text"].splitlines(keepends=True):
            label, sep, rest = line.partition(":")
            kind = label.strip().casefold()
            value = rest.strip()
            if sep and value and kind in ("question", "fact", "outcome", "rationale"):
                lo = start + len(label) + 1 + len(rest) - len(rest.lstrip())
                claims.append(dict(kind=kind, text=value, language=payload["language"],
                                   uncertain=True, citations=[dict(segment_id=seg["id"],
                                   start=lo, end=lo+len(value), quote=value)]))
            start += len(line)
    return json.dumps({"claims":claims}, ensure_ascii=False).encode()
