"""Matter-local commands for the synthetic service.

The caller establishes one matter, authenticates the actor, checks grants and
serialises the snapshot transaction. No network, database or identity lookup here.
"""
from collections import defaultdict, deque
from copy import deepcopy
from datetime import UTC, date, datetime
import re
import unicodedata
import retrieval
from uuid import UUID, uuid4

READ_ACTIONS = frozenset({"get_evidence", "impact", "queue", "detail", "history", "search"})
JURISDICTIONS = "GB GB-ENG GB-WLS GB-SCT GB-NIR US US-CA US-NY IN SG AE DE FR CA AU JP BR EU".split()
LANGUAGES = "en en-GB en-US en-IN de fr hi ar ja es pt-BR".split()
CONTENT = ("question outcome rationale assumptions alternatives jurisdictions language "
           "owner_id effective_on review_on citations dependencies")


class Error(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(status)


def require(condition, status=422):
    if not condition:
        raise Error(status)


def fields(obj, required, optional=""):
    keys = set(required.split())
    require(type(obj) is dict and keys <= obj.keys() <= keys.union(optional.split()))


def uid(value):
    require(type(value) is str and len(value) == 36)
    try:
        require(str(UUID(value)) == value)
    except ValueError:
        raise Error(422) from None
    return value


def text(value, limit=8000, exact=False):
    require(type(value) is str and value.strip() and len(value) <= limit)
    require("\0" not in value and not re.search(r"[\ud800-\udfff]", value))
    return value if exact else unicodedata.normalize("NFC", value)


def day(value):
    require(type(value) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value))
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise Error(422) from None


def array(value, minimum=0):
    require(type(value) is list and minimum <= len(value) <= 100)
    return value


def fresh():
    return str(uuid4())


def page(items):
    return {"items": items, "next_cursor": None}


def match(record, revision):
    require(revision is not None, 428)
    require(type(revision) is int and revision == record["revision"], 412)


def state(version):
    return version["events"][-1]["action"]


class Matter:
    def __init__(self, data, actor, roles, owners, today):
        self.actor = uid(actor)
        self.roles = roles
        self.owners = owners
        self.today = today.isoformat()
        self.now = datetime.now(UTC)
        self.at = self.now.isoformat()
        self.sources = data.setdefault("sources", {})
        self.evidence = data.setdefault("evidence", {})
        self.decisions = data.setdefault("decisions", {})
        self.versions = data.setdefault("versions", {})
        self.deps = data.setdefault("dependencies", {})
        self.tasks = data.setdefault("tasks", {})
        self.hidden = set()
        self.stale = set()
        self.project()

    def role(self, name):
        require(name in self.roles, 403)

    def can_read(self, source):
        if source and source.get("provider") and source.get("fresh_until", 0) <= self.now.timestamp():
            return False
        return source and source["state"] in ("available", "retired") and (
            source["visibility"] == "matter" or
            source["visibility"] == "allowlist" and self.actor in source["readers"])

    def citation(self, key, available=True):
        item = self.evidence.get(uid(key))
        require(item and self.can_read(self.sources.get(item["source_id"])), 404)
        src = self.sources[item["source_id"]]
        if available:
            require(src["state"] == "available" and item["source_version"] == src["latest"], 409)
        return item

    def capture(self, action, b, rev, *, provider=False):
        if action == "get_evidence":
            fields(b, "id")
            item = self.citation(b["id"], False)
            src = self.sources[item["source_id"]]
            return dict(item, revision=src["revision"], label=src["label"], state=src["state"])
        if action == "source":
            fields(b, "id state visibility readers")
            self.role("custodian")
            src = self.sources.get(uid(b["id"]))
            require(src and not src.get("provider"), 404)
            match(src, rev)
            readers = [uid(r) for r in array(b["readers"])]
            require(len(set(readers)) == len(readers) and set(readers) <= self.owners)
            require(b["state"] in ("available", "retired", "quarantined"))
            require(b["visibility"] in ("matter", "allowlist"))
            require(not readers or b["visibility"] == "allowlist")
            src.update(readers=readers, state=b["state"], visibility=b["visibility"],
                       revision=rev+1)
            if src["state"] != "available":
                self.invalidate_source(src["id"])
            return {"id": src["id"], "revision": src["revision"]}
        self.role("editor")
        create = action == "evidence"
        fields(b, "source_version digest locator quote " + ("label" if create else "id"))
        require(type(b["digest"]) is str and re.fullmatch("[0-9a-f]{64}", b["digest"]))
        version, locator = text(b["source_version"]), text(b["locator"])
        quote = text(b["quote"], 2000, True)
        if create:
            src = dict(id=fresh(), revision=1, state="available", label=text(b["label"]),
                       visibility="matter", readers=[], latest=version)
            self.sources[src["id"]] = src
        else:
            src = self.sources.get(uid(b["id"]))
            require(self.can_read(src) and (provider or not src.get("provider")), 404)
            match(src, rev)
            require(src["state"] == "available", 409)
            for item in self.evidence.values():
                if item["source_id"] == src["id"] and item["source_version"] == version:
                    require(item["digest"] == b["digest"] and item["locator"] != locator, 409)
                    require(version == src["latest"], 409)
            src["revision"] += 1
            if src["latest"] != version:
                src["latest"] = version
                self.invalidate_source(src["id"])
        item = dict(id=fresh(), source_id=src["id"], source_version=version,
                    digest=b["digest"], locator=locator, quote=quote, captured_by=self.actor,
                    captured_at=self.at, provenance="caller_asserted")
        self.evidence[item["id"]] = item
        return dict(item, revision=src["revision"], label=src["label"])

    def project(self):
        """Propagate denial and review through pinned and live dependency edges."""
        reverse = defaultdict(set)
        for key, v in self.versions.items():
            if state(v) in ("draft", "pending", "rejected") and (
                    v["author_id"] != self.actor and "reviewer" not in self.roles):
                self.hidden.add(key)
            if (v["owner_id"] not in self.owners or self.today < v["effective_on"]
                    or self.today >= v["review_on"] or
                    v["expires_on"] and self.today >= v["expires_on"]):
                self.stale.add(key)
            evidence = [c["evidence_id"] for c in v["citations"]]
            for binding in v["dependencies"]:
                dep = self.deps.get(binding["dependency_id"])
                if not dep:
                    self.hidden.add(key)
                    continue
                if dep["revision"] != binding["observed_revision"]:
                    self.stale.add(key)
                for previous in dep["changes"][:-1]:
                    source = self.evidence.get(previous["evidence_id"])
                    if not source or not self.can_read(self.sources.get(source["source_id"])):
                        self.hidden.add(key)
                evidence.extend(c["evidence_id"] for c in dep["changes"][-1:])
                if dep["kind"] == "decision":
                    target = self.decisions.get(dep["target_id"], {})
                    pinned = binding.get("pinned")
                    if not pinned or pinned not in self.versions:
                        self.hidden.add(key)
                    reverse[pinned].add(key)
                    live = target.get("published")
                    if not live or live != pinned:
                        self.stale.add(key)
                    if live:
                        reverse[live].add(key)
            for eid in evidence:
                item = self.evidence.get(eid)
                src = self.sources.get(item["source_id"]) if item else None
                if not self.can_read(src):
                    self.hidden.add(key)
                elif src["state"] != "available" or src["latest"] != item["source_version"]:
                    self.stale.add(key)
        # Valid commands cannot create cycles. Reject reliance on a legacy
        # cycle (or missing endpoint) and on every node reached from it.
        incoming = dict.fromkeys(self.versions, 0)
        for children in reverse.values():
            for child in children:
                incoming[child] += 1
        roots = deque(k for k, n in incoming.items() if not n)
        while roots:
            for child in reverse[roots.popleft()]:
                incoming[child] -= 1
                if not incoming[child]:
                    roots.append(child)
        self.stale.update(k for k, n in incoming.items() if n)
        for task in self.tasks.values():
            if not task.get("closed_at"):
                self.stale.add(task["version_id"])
        for marks in (self.hidden, self.stale):
            queue = deque(marks)
            while queue:
                for child in reverse[queue.popleft()]:
                    if child not in marks:
                        marks.add(child)
                        queue.append(child)

    def applicability(self, v):
        label = state(v)
        if label == "approved":
            return "review_required" if v["version_id"] in self.stale else "current"
        return label if label in ("superseded", "withdrawn") else "unpublished"

    def visible(self, key):
        return key in self.versions and key not in self.hidden

    def dependency(self, key):
        dep = self.deps.get(uid(key))
        require(dep, 404)
        if dep["kind"] == "decision":
            target = self.decisions[dep["target_id"]]
            require(self.visible(target["published"]), 404)
        for change in dep["changes"]:
            self.citation(change["evidence_id"], False)
        return dep

    def validate(self, b, decision_id):
        for k in ("question", "outcome", "rationale"):
            b[k] = text(b[k])
        for k in ("assumptions", "alternatives", "jurisdictions"):
            b[k] = [text(x) for x in array(b[k], 0 if k == "alternatives" else 1)]
        require(all(code in JURISDICTIONS for code in b["jurisdictions"]))
        require(b["language"] in LANGUAGES and uid(b["owner_id"]) in self.owners)
        require(day(b["review_on"]) > day(b["effective_on"]))
        b.setdefault("expires_on", None)
        if b["expires_on"] is not None:
            require(day(b["expires_on"]) > b["effective_on"])
        b.setdefault("entity", None)
        if b["entity"] is not None:
            b["entity"] = text(b["entity"])
        b.setdefault("translation", None)
        if b["translation"] is not None:
            translation = b["translation"]
            fields(translation, "language text reviewer_id")
            require(translation["language"] in LANGUAGES
                    and uid(translation["reviewer_id"]) in self.owners)
            translation["text"] = text(translation["text"])
        seen = set()
        for c in array(b["citations"], 2):
            fields(c, "evidence_id supports explanation")
            self.citation(c["evidence_id"])
            require(c["supports"] in ("outcome", "rationale", "assumption"))
            pair = c["evidence_id"], c["supports"]
            require(pair not in seen)
            seen.add(pair)
            c["explanation"] = text(c["explanation"])
        require({"outcome", "rationale"} <= {support for _, support in seen})
        seen.clear()
        for link in array(b["dependencies"]):
            fields(link, "dependency_id observed_revision")
            dep = self.dependency(link["dependency_id"])
            require(dep["id"] not in seen)
            seen.add(dep["id"])
            require(type(link["observed_revision"]) is int)
            require(link["observed_revision"] == dep["revision"], 409)
            if dep["kind"] == "decision":
                target = dep["target_id"]
                link["pinned"] = self.decisions[target]["published"]
                require(link["pinned"] not in self.stale, 409)
                self.no_cycle(decision_id, target)
            for change in dep["changes"][-1:]:
                self.citation(change["evidence_id"])

    def no_cycle(self, decision_id, start):
        stack = [start]
        seen = set()
        while stack:
            target = stack.pop()
            require(target != decision_id, 409)
            if target in seen:
                continue
            seen.add(target)
            v = self.versions.get(self.decisions[target]["published"])
            if v:
                for binding in v["dependencies"]:
                    dep = self.deps[binding["dependency_id"]]
                    if dep["kind"] == "decision":
                        stack.append(dep["target_id"])

    def event(self, v, action, reason):
        v["events"].append(dict(action=action, reason=reason, actor_id=self.actor,
                                ordinal=len(v["events"])+1, recorded_at=self.at))

    def result(self, d, v):
        return dict(id=d["id"], revision=d["revision"], version_id=v["version_id"],
                    state=state(v), applicability=self.applicability(v))

    def draft(self, action, b, rev):
        self.role("editor")
        initial = action == "draft"
        fields(b, CONTENT + ("" if initial else " id base_id reason"), "expires_on entity translation")
        if initial:
            require(len(self.decisions) < 1000, 409)
            d = dict(id=fresh(), revision=0, published=None, working=None, versions=[])
            self.decisions[d["id"]] = d
            base, reason = None, "initial draft"
        else:
            d = self.record(b.pop("id"))
            base = uid(b.pop("base_id"))
            reason = text(b.pop("reason"))
            require(self.visible(base) and base == (d["working"] or d["published"]), 409)
            match(d, rev)
            if d["working"]:
                old = self.versions[base]
                require(old["author_id"] == self.actor, 403)
                require(state(old) == "draft", 409)
                self.event(old, "rejected", "replaced by author")
        self.validate(b, d["id"])
        v = dict(b, decision_id=d["id"], version_id=fresh(), author_id=self.actor,
                 recorded_at=self.at, number=len(d["versions"])+1, base_id=base, events=[])
        self.event(v, "draft", reason)
        self.versions[v["version_id"]] = v
        d["versions"].append(v["version_id"])
        d["working"] = v["version_id"]
        d["revision"] += 1
        return self.result(d, v)

    def record(self, key, history=False):
        d = self.decisions.get(uid(key))
        require(d and any(self.visible(x) for x in (
            d["versions"] if history else (d["published"], d["working"]))), 404)
        return d

    def transition(self, action, b, rev):
        fields(b, "id version_id reason")
        d = self.record(b["id"])
        key = uid(b["version_id"])
        require(key in d["versions"] and self.visible(key), 404)
        match(d, rev)
        reason = text(b["reason"])
        v = self.versions[key]
        self.role("editor" if action == "submit" else "reviewer")
        require((action == "submit") == (v["author_id"] == self.actor), 403)
        prior = d["published"]
        if action == "withdraw":
            require(key == prior and not d["working"], 409)
        else:
            require(key == d["working"], 409)
            require(state(v) == ("draft" if action == "submit" else "pending"), 409)
        if action in ("submit", "approve"):
            require(key not in self.stale, 409)
            if prior:
                require(self.visible(prior), 404)
            for binding in v["dependencies"]:
                dep = self.deps[binding["dependency_id"]]
                if dep["kind"] == "decision":
                    self.no_cycle(d["id"], dep["target_id"])
        if action in ("approve", "withdraw"):
            if prior:
                if action == "approve":
                    self.event(self.versions[prior], "superseded", "replacement approved")
                for task in self.tasks.values():
                    if task["version_id"] == prior and not task.get("closed_at"):
                        task.update(closed_at=self.at, closed_by_version=key)
            d["published"] = key if action == "approve" else None
            related = [dep for dep in self.deps.values() if dep.get("target_id") == d["id"]]
            for dep in related:
                dep["revision"] += 1
            self.invalidate({dep["id"] for dep in related}, "dependency", key)
        if action != "submit":
            d["working"] = None
        self.event(v, {"approve": "approved", "submit": "pending", "reject": "rejected",
                       "withdraw": "withdrawn"}[action], reason)
        d["revision"] += 1
        return self.result(d, v)

    def affected(self, start, preview=False, direct=()):
        reverse, links = defaultdict(list), defaultdict(list)
        for dep in self.deps.values():
            if dep["kind"] == "decision":
                links[dep["target_id"]].append(dep["id"])
        for d in self.decisions.values():
            v = self.versions.get(d["published"])
            if v:
                for binding in v["dependencies"]:
                    reverse[binding["dependency_id"]].append(d["id"])
        pending = deque((did, 1) for did in direct)
        for dep_id in start:
            pending.extend((did, 1) for did in reverse[dep_id])
        seen = set()
        while pending:
            did, depth = pending.popleft()
            if did in seen:
                continue
            seen.add(did)
            require(len(seen) <= 1000, 409)
            key = self.decisions[did]["published"]
            if preview and not self.visible(key):
                continue
            yield dict(decision_id=did, version_id=key, depth=depth)
            for link in links[did]:
                pending.extend((child, depth+1) for child in reverse[link] if child not in seen)

    def invalidate(self, start, cause, ref, direct=()):
        for row in self.affected(start, direct=direct):
            key = row["version_id"]
            self.tasks.setdefault(f"{key}/{cause}/{ref}", dict(
                version_id=key, cause=cause, cause_ref=ref, opened_at=self.at))
            for dep in self.deps.values():
                if dep.get("target_id") == row["decision_id"]:
                    dep["revision"] += 1

    def invalidate_source(self, source_id):
        ids = {item["id"] for item in self.evidence.values() if item["source_id"] == source_id}
        direct = {d["id"] for d in self.decisions.values() if d["published"] and any(
            c["evidence_id"] in ids for c in self.versions[d["published"]]["citations"])}
        via = {dep["id"] for dep in self.deps.values() if any(
            c["evidence_id"] in ids for c in dep["changes"])}
        self.invalidate(via, "source", fresh(), direct)

    def graph(self, action, b, rev):
        if action == "dependency":
            self.role("editor")
            fields(b, "kind label", "target_id")
            require(b["kind"] in ("decision", "authority", "policy", "contract", "fact"))
            if b["kind"] == "decision":
                target = self.record(b.get("target_id"))["published"]
                require(self.visible(target), 404)
                require(target not in self.stale, 409)
            else:
                require("target_id" not in b)
            dep = dict(b, id=fresh(), revision=1, changes=[], label=text(b["label"]))
            self.deps[dep["id"]] = dep
            return dep
        if action == "impact":
            fields(b, "dependency_id")
            dep = self.dependency(b["dependency_id"])
            return page(sorted(self.affected([dep["id"]], True),
                               key=lambda row: (row["depth"], row["decision_id"])))
        self.role("reviewer")
        fields(b, "id effective_on summary evidence_id")
        dep = self.dependency(b["id"])
        require(dep["kind"] != "decision", 409)
        match(dep, rev)
        self.citation(b["evidence_id"])
        change = dict(id=fresh(), actor_id=self.actor, recorded_at=self.at,
                      summary=text(b["summary"]), evidence_id=b["evidence_id"],
                      effective_on=day(b["effective_on"]), revision=rev+1)
        dep["revision"] += 1
        dep["changes"].append(change)
        self.invalidate([dep["id"]], "dependency", change["id"])
        return dict(id=dep["id"], revision=dep["revision"], change_id=change["id"])

    def describe(self, key):
        if not self.visible(key):
            return None
        v = self.versions[key]
        item = dict(v, state=state(v), applicability=self.applicability(v))
        item.setdefault("entity", None)
        item.setdefault("translation", None)
        if not self.visible(item["base_id"]):
            item["base_id"] = None
        return item

    def read(self, action, b):
        if action in ("history", "detail"):
            fields(b, "id")
            d = self.record(b["id"], action == "history")
            if action == "history":
                return page([self.describe(k) for k in reversed(d["versions"]) if self.visible(k)])
            return dict(id=d["id"], revision=d["revision"],
                        published=self.describe(d["published"]), working=self.describe(d["working"]))
        cutoff = self.now
        if action == "queue":
            fields(b, "")
            mode = "queue"
            query = ""
        else:
            fields(b, "query", "mode jurisdiction language known_at retrieval")
            strategy = b.get("retrieval", "literal")
            require(strategy in ("literal", "hybrid"))
            mode = b.get("mode", "current")
            require(mode in ("current", "history", "review_required"))
            query = text(b["query"], 256).strip().casefold()
            if "jurisdiction" in b:
                require(b["jurisdiction"] in JURISDICTIONS)
            if "language" in b:
                require(b["language"] in LANGUAGES)
            if "known_at" in b:
                stamp = text(b["known_at"], 40)
                require(mode == "history" and re.fullmatch(
                    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", stamp))
                try:
                    cutoff = datetime.fromisoformat(stamp)
                except ValueError:
                    raise Error(422) from None
                require(cutoff <= self.now)
        entries = []
        for key, v in self.versions.items():
            if not self.visible(key):
                continue
            if "jurisdiction" in b and b["jurisdiction"] not in v["jurisdictions"]:
                continue
            if "language" in b and b["language"] != v["language"]:
                continue
            events = [e for e in v["events"] if datetime.fromisoformat(e["recorded_at"]) <= cutoff]
            if not events:
                continue
            then = events[-1]["action"]
            if then in ("pending", "draft", "rejected") and (
                    self.actor != v["author_id"] and "reviewer" not in self.roles):
                continue
            applicable = self.applicability(v)
            if mode == "queue":
                if then != "pending" and applicable != "review_required":
                    continue
                order = (v["review_on"], v["decision_id"], -v["number"])
            else:
                if mode != "history" and mode != applicable:
                    continue
                count = sum(v[k].casefold().count(query) for k in ("question", "outcome", "rationale"))
                if strategy == "hybrid":
                    count = retrieval.rank(query, v["question"], v["outcome"], v["rationale"])
                if query in (key, v["decision_id"]):
                    count += 100000
                if not count:
                    continue
                order = (-count, v["decision_id"], -v["number"])
            item = {k: v[k] for k in ("decision_id", "version_id", "question",
                                     "review_on", "jurisdictions", "language")}
            entries.append((order, dict(item, state=then, applicability=applicable)))
        return page([item for _, item in sorted(entries, key=lambda pair: pair[0])])


def _clone(value):
    """Fast JSON-shaped copy (dict/list/str/int/float/bool/None)."""
    kind = type(value)
    if kind is dict:
        return {key: _clone(item) for key, item in value.items()}
    if kind is list:
        return [_clone(item) for item in value]
    return value


def execute(data: dict, actor: str, roles: set[str], owners: set[str], today: date,
            action: str, body: dict, revision: int | None) -> dict:
    """Commit locally only on success. Callers must commit storage and audit together."""
    require(roles and roles <= {"reader", "editor", "reviewer", "custodian"}, 404)
    require(actor in owners, 404)
    require(type(body) is dict)
    # Reads never mutate the matter, so skip copying the whole snapshot.
    snapshot = data if action in READ_ACTIONS else _clone(data)
    matter = Matter(snapshot, actor, roles, owners, today)
    b = deepcopy(body)
    if action in ("evidence", "add_evidence", "source", "get_evidence"):
        result = matter.capture(action, b, revision)
    elif action in ("draft", "revise"):
        result = matter.draft(action, b, revision)
    elif action in ("submit", "approve", "reject", "withdraw"):
        result = matter.transition(action, b, revision)
    elif action in ("dependency", "change", "impact"):
        result = matter.graph(action, b, revision)
    elif action in ("queue", "history", "detail", "search"):
        result = matter.read(action, b)
    else:
        raise Error(404)
    if action not in READ_ACTIONS:
        data.update(snapshot)
        return deepcopy(result)
    return result
