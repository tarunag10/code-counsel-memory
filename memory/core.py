"""Deterministic projection of a synthetic decision ledger.

Each decision has exactly one access group in one tenant. The caller supplies
both values for a simulation. This module does not authenticate the caller.
"""
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, fields
from datetime import date


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Invalid identifier")
    return value


def _day(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Expected YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid calendar day") from None
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValueError("Expected non-blank text up to 4096 characters")
    if any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value):
        raise ValueError("Control characters are forbidden")
    return value


def _unique_object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


@dataclass(frozen=True, slots=True)
class _Decision:
    id: str
    tenant: str
    group: str
    title: str
    reason: str
    source: str
    effective: str
    review: str
    depends_on: tuple[str, ...]
    supersedes: str | None

    @classmethod
    def parse(cls, row: object) -> "_Decision":
        if not isinstance(row, dict) or row.keys() != {f.name for f in fields(cls)}:
            raise ValueError("Unexpected decision fields")
        for key in ("id", "tenant", "group", "source"):
            _identifier(row[key])
        for key in ("title", "reason"):
            _text(row[key])
        if _day(row["effective"]) >= _day(row["review"]):
            raise ValueError("Review must follow effective date")
        links = row["depends_on"]
        if not isinstance(links, list):
            raise ValueError("Expected a list of dependencies")
        dependencies = tuple(_identifier(item) for item in links)
        if len(set(dependencies)) != len(dependencies):
            raise ValueError("Duplicate dependency")
        if row["supersedes"] is not None:
            if _identifier(row["supersedes"]) in dependencies:
                raise ValueError("A decision cannot depend on its predecessor")
        return cls(**{**row, "depends_on": dependencies})


@dataclass(frozen=True, slots=True, init=False, repr=False)
class Memory:
    """Validated snapshot. Query results are detached, JSON-compatible copies."""

    _records: tuple[_Decision, ...]

    def __init__(self, text: str):
        if not isinstance(text, str) or len(text) > 2_000_000:
            raise ValueError("Expected a JSON string up to two million characters")
        try:
            rows = json.loads(text, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            raise ValueError("Malformed or ambiguous JSON") from None
        if not isinstance(rows, list):
            raise ValueError("Expected an array of decisions")
        records = sorted(map(_Decision.parse, rows), key=lambda d: (d.effective, d.id))
        seen = {}
        replaced = set()
        for d in records:
            if d.id in seen:
                raise ValueError("Duplicate decision ID")
            # Strict chronological edges make cycles impossible. Requiring
            # identical scope also prevents disclosure through links or status.
            links = d.depends_on
            if d.supersedes:
                if d.supersedes in replaced:
                    raise ValueError("Competing replacements")
                replaced.add(d.supersedes)
                links += (d.supersedes,)
            for key in links:
                prior = seen.get(key)
                if (prior is None or prior.effective >= d.effective
                        or (prior.tenant, prior.group) != (d.tenant, d.group)):
                    raise ValueError("Invalid decision reference")
            seen[d.id] = d
        object.__setattr__(self, "_records", tuple(records))

    @classmethod
    def from_json(cls, text: str) -> "Memory":
        return cls(text)

    def _project(self, tenant: str, group: str, as_of: str) -> list[dict]:
        scope = (_identifier(tenant), _identifier(group))
        _day(as_of)
        visible = [d for d in self._records
                   if (d.tenant, d.group) == scope and d.effective <= as_of]
        replaced = {d.supersedes for d in visible if d.supersedes}
        statuses = {}
        result = []
        for d in visible:
            if d.id in replaced:
                status = "superseded"
            elif d.review <= as_of or any(statuses[k] != "current" for k in d.depends_on):
                status = "review_required"
            else:
                status = "current"
            statuses[d.id] = status
            result.append({**asdict(d), "depends_on": list(d.depends_on), "status": status})
        return result

    def search(self, tenant: str, group: str, as_of: str, query: str = "") -> list[dict]:
        """Return all matching history effective by the given date, oldest first."""
        term = "" if query == "" else _text(query).casefold()
        return [d for d in self._project(tenant, group, as_of)
                if any(term in d[k].casefold() for k in ("id", "title", "reason"))]

    def queue(self, tenant: str, group: str, as_of: str) -> list[dict]:
        """Return visible decisions requiring review, oldest review date first."""
        rows = [d for d in self._project(tenant, group, as_of)
                if d["status"] == "review_required"]
        return sorted(rows, key=lambda d: (d["review"], d["id"]))

    def trace(self, tenant: str, group: str, as_of: str, decision_id: str) -> list[dict]:
        """Explain why a decision has its status, following non-current dependencies."""
        rows = {d["id"]: d for d in self._project(tenant, group, as_of)}
        ident = _identifier(decision_id)
        if ident not in rows:
            return []
        superseding = {d["supersedes"]: d["id"] for d in rows.values() if d["supersedes"]}
        explained = {}
        pending = [(ident, "queried", 0)]
        while pending:
            key, because, depth = pending.pop(0)
            if key in explained or key not in rows:
                continue
            row = rows[key]
            reasons = []
            if row["status"] == "superseded" and key in superseding:
                reasons.append("superseded_by:" + superseding[key])
            if row["review"] <= as_of:
                reasons.append("review_due:" + row["review"])
            for dep in row["depends_on"]:
                if rows.get(dep, {}).get("status") != "current":
                    reasons.append("depends_on:" + dep)
                    pending.append((dep, "depends_on:" + key, depth + 1))
            explained[key] = {"tenant": row["tenant"], "group": row["group"],
                              "id": key, "source": row["source"], "status": row["status"],
                              "review": row["review"], "depth": depth,
                              "because": because, "reasons": reasons}
        return sorted(explained.values(), key=lambda r: (r["depth"], r["id"]))

    def impact(self, tenant: str, group: str, as_of: str, decision_id: str) -> list[dict]:
        """Return direct and indirect dependants. Replacement alone is not reliance."""
        reached = {_identifier(decision_id)}
        result = []
        for d in self._project(tenant, group, as_of):
            if reached.intersection(d["depends_on"]):
                reached.add(d["id"])
                result.append(d)
        return result
