"""CI smoke workload. Disposable database only. No customer input, no network clients."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import math
import os
from time import perf_counter
from uuid import uuid4

import domain
import storage
from ops_drill import local
from protocol import digest
from test_storage import seed


def workload(rounds=4):
    local("ADMIN_URL", "postgres")
    local("DATABASE_URL", "ccm_runtime")
    scopes = [seed() for _ in range(5)]
    dsn = os.environ["DATABASE_URL"]

    def call(scope, sub, action, body, rev=None):
        tenant, issuer, _, matter, _ = scope
        def apply(data, actor, roles, owners, day, epoch):
            payload = body(day) if callable(body) else body
            return domain.execute(data, actor, roles, owners, day, action, payload, rev)
        key = None if action in domain.READ_ACTIONS else str(uuid4())
        return storage.run(dsn, tenant, issuer, sub, matter, key,
                           digest([action, key]), apply, operation=action)

    def draft(scope, e):
        return call(scope, "author", "draft", lambda day: dict(
            question="Supplier damages ceiling "+scope[0], outcome="Restricted", rationale="Pilot",
            assumptions=["Test"], alternatives=[], jurisdictions=["GB"], language="en",
            owner_id=scope[-1], effective_on=str(day-timedelta(days=1)),
            review_on=str(day+timedelta(days=7)), dependencies=[],
            citations=[dict(evidence_id=e["id"], supports=k, explanation="Minutes")
                       for k in ("outcome","rationale")]))

    docs = []
    for scope in scopes:
        e = call(scope, "author", "evidence", dict(label="Benchmark", quote="Limit", locator="1",
                                                   source_version="1", digest="a"*64))
        docs.append(e)
        d = draft(scope, e)
        transition = dict(id=d["id"], version_id=d["version_id"], reason="Test")
        call(scope, "author", "submit", transition, 1)
        call(scope, "reviewer", "approve", transition, 2)

    def run(i):
        index = i % len(scopes)
        scope = scopes[index]
        start = perf_counter()
        if i < 20:
            hits = call(scope, "reader", "search", dict(query="vendor liability limit",
                                                        retrieval="hybrid"))["items"]
            if len(hits) != 1 or not hits[0]["question"].endswith(scope[0]):
                raise RuntimeError("Unexpected tenant or result count")
        else:
            if draft(scope, docs[index])["state"] != "draft":
                raise RuntimeError("Unexpected publication")
        return (perf_counter()-start)*1000

    timings = {"search":[], "draft":[]}
    with ThreadPoolExecutor(max_workers=25) as pool:
        for _ in range(rounds):
            samples = list(pool.map(run, range(25)))
            timings["search"].extend(samples[:20])
            timings["draft"].extend(samples[20:])
    for command, values in timings.items():
        percentiles = {f"p{n}":round(sorted(values)[math.ceil(n/100*len(values))-1],2)
                       for n in (50,95,99)}
        print("benchmark:", json.dumps(dict(operation=command, unit="ms",
                                            samples=len(values), **percentiles)))


if __name__ == "__main__":
    workload()
