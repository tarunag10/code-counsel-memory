"""CI smoke workload and B10 scale benchmark. Disposable database only.

Default mode is a short CI smoke over five seeded tenants. ``--b10`` seeds the
B10 dataset (default 10 synthetic tenants x 10,000 decisions, 20 concurrent
readers and 5 writers) and records measured latency distributions, advisory
lock waits, denied reads and failures. No customer input, no network clients.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
import math
import os
import platform
import random
import subprocess
from threading import Barrier, Lock, Thread
from time import monotonic, perf_counter, sleep
from uuid import NAMESPACE_URL, uuid4, uuid5

import psycopg
from psycopg.types.json import Jsonb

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


# --- B10 scale benchmark -----------------------------------------------------

SOURCES_PER_MATTER = 12
RETIRED_SOURCE = 11          # retired after approval; decisions citing it need review
ALLOWLIST_EVERY = 5          # sources 0, 5, 10 are reader-allowlisted (limited reader excluded)
SAMPLED_PERCENT = 1          # sampled decisions receive five approved versions
WRITER_DECISIONS_PER_MATTER = 20
PUBLIC_ROLES = (("author", "editor", True), ("reviewer", "reviewer", True),
                ("custodian", "custodian", True), ("reader", "reader", True),
                ("limited", "reader", False))
ISSUER = "https://issuer.example"
QUERY = "supplier liability ceiling"


def _uuid(*parts):
    return str(uuid5(NAMESPACE_URL, "/".join(("ccm-b10",) + tuple(map(str, parts)))))


def _stats(values):
    if not values:
        return dict(samples=0, mean=None, p50=None, p95=None, p99=None, max=None)
    ordered = sorted(values)
    pick = lambda n: round(ordered[min(len(ordered) - 1, math.ceil(n / 100 * len(ordered)) - 1)], 2)
    return dict(samples=len(ordered), mean=round(sum(ordered) / len(ordered), 2),
                p50=pick(50), p95=pick(95), p99=pick(99), max=round(ordered[-1], 2))


def _hardware():
    info = dict(machine=platform.machine(), processor=platform.processor() or None,
                system=platform.system(), release=platform.release(), python=platform.python_version(),
                cpu_count=os.cpu_count())
    try:
        info["memory_bytes"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        info["memory_bytes"] = None
    try:
        if platform.system() == "Darwin":
            info["cpu_model"] = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True, text=True, timeout=5).stdout.strip() or None
        elif platform.system() == "Linux":
            with open("/proc/cpuinfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("model name"):
                        info["cpu_model"] = line.split(":", 1)[1].strip()
                        break
    except (OSError, subprocess.SubprocessError):
        pass
    return info


def _postgres(admin):
    with psycopg.connect(admin) as db:
        version = db.execute("SELECT version()").fetchone()[0]
        marker = db.execute(
            "SELECT obj_description('ccm'::regnamespace,'pg_namespace')").fetchone()[0]
        settings = dict(db.execute(
            "SELECT name,setting FROM pg_settings WHERE name IN "
            "('server_version','shared_buffers','max_connections','work_mem','fsync',"
            "'synchronous_commit','effective_cache_size','max_parallel_workers')").fetchall())
    return dict(version=version, schema_marker=marker, settings=settings)


def _content(t_short, m_short, index, owner_id, evidence_a, evidence_b, today):
    return dict(
        question=f"B10 {t_short} {m_short} supplier liability ceiling decision {index}",
        outcome="Cap at fees paid", rationale="Approved clause 8", assumptions=["Synthetic"],
        alternatives=[], jurisdictions=["GB"], language="en", owner_id=owner_id,
        effective_on=str(today - timedelta(days=1)), review_on=str(today + timedelta(days=365)),
        dependencies=[],
        citations=[dict(evidence_id=evidence_a, supports="outcome", explanation="Minutes"),
                   dict(evidence_id=evidence_b, supports="rationale", explanation="Minutes")])


def _build_matter(tenant, matter, members, decisions_per_matter, seed_value, rng):
    """Build one valid logical snapshot with domain.Matter, then detach for storage.

    Uses domain.Matter methods directly to avoid one full snapshot deepcopy per
    command during seeding; the structure is identical to domain.execute output.
    """
    today = datetime.now(UTC).date()
    owners = set(members.values())
    author, reviewer, custodian = members["author"], members["reviewer"], members["custodian"]
    reader = members["reader"]
    data = {}
    m = domain.Matter(data, author, {"editor"}, owners, today)

    sources = []
    for s in range(SOURCES_PER_MATTER):
        e = m.capture("evidence", dict(
            label=f"Minute {tenant[:8]} {matter[:8]} {s}",
            quote=f"Approved ceiling clause {s}", locator=f"p{s}",
            source_version="1", digest="a" * 64), None)
        src, rev = e["source_id"], e["revision"]
        if s % ALLOWLIST_EVERY == 0:
            m.actor, m.roles = custodian, {"custodian"}
            rr = m.capture("source", dict(
                id=src, state="available", visibility="allowlist",
                readers=[author, reviewer, reader]), rev)
            rev = rr["revision"]
            m.actor, m.roles = author, {"editor"}
        sources.append(dict(id=src, rev=rev, evidence=e["id"]))

    sampled = set(rng.sample(range(decisions_per_matter),
                             max(1, decisions_per_matter * SAMPLED_PERCENT // 100)))
    versions = 0
    eligible = []
    t_short = f"T{tenant[:4]}"
    m_short = f"M{matter[:4]}"
    for i in range(decisions_per_matter):
        a, b = sources[i % SOURCES_PER_MATTER], sources[(i + 1) % SOURCES_PER_MATTER]
        content = _content(t_short, m_short, i, author, a["evidence"], b["evidence"], today)
        m.actor, m.roles = author, {"editor"}
        d = m.draft("draft", dict(content), None)
        did, ver = d["id"], d["version_id"]
        m.transition("submit", dict(id=did, version_id=ver, reason="Ready"), 1)
        m.actor, m.roles = reviewer, {"reviewer"}
        approved = m.transition("approve", dict(id=did, version_id=ver, reason="OK"), 2)
        rev, base = approved["revision"], ver
        versions += 1
        if i in sampled:
            m.actor, m.roles = author, {"editor"}
            for _ in range(4):
                r = m.draft("revise", dict(content, id=did, base_id=base,
                                           reason="Sampled revision"), rev)
                ver, rev = r["version_id"], r["revision"]
                m.transition("submit", dict(id=did, version_id=ver, reason="Ready"), rev)
                m.actor, m.roles = reviewer, {"reviewer"}
                ap = m.transition("approve", dict(id=did, version_id=ver, reason="OK"), rev + 1)
                rev, base = ap["revision"], ver
                versions += 1
                m.actor, m.roles = author, {"editor"}
        # Eligible writers cite only sources that stay available and public to all readers.
        if i % SOURCES_PER_MATTER in (1, 2, 3) and i not in sampled:
            eligible.append(dict(id=did, revision=rev, version=base, content=content))

    m.actor, m.roles = custodian, {"custodian"}
    m.capture("source", dict(id=sources[RETIRED_SOURCE]["id"], state="retired",
                             visibility="matter", readers=[]), sources[RETIRED_SOURCE]["rev"])
    rng.shuffle(eligible)
    return data, versions, eligible[:WRITER_DECISIONS_PER_MATTER]


def _persist(admin, tenant, matter, data):
    """Replicate storage persistence for a seeded snapshot revision 1."""
    derived = storage._detach_derived(data)
    payloads = storage._detach(data, set())
    with psycopg.connect(admin) as db:
        db.execute("INSERT INTO ccm.snapshots(tenant_id,matter_id,revision,data) "
                   "VALUES (%s,%s,1,%s)", (tenant, matter, Jsonb(data)))
        with db.cursor() as cur:
            cur.executemany(
                "INSERT INTO ccm.derived_records"
                "(tenant_id,matter_id,revision,kind,object_id,payload,evidence_ids) "
                "VALUES (%s,%s,1,%s,%s,%s,%s)",
                [(tenant, matter, kind, oid, Jsonb(payload), ev)
                 for kind, oid, payload, ev in derived])
            cur.executemany(
                "INSERT INTO ccm.source_payloads"
                "(tenant_id,matter_id,evidence_id,source_id,label,locator,excerpt) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                [(tenant, matter, *row) for row in payloads])
    return len(derived), len(payloads)


def _call(dsn, tenant, issuer, subject, matter, action, body, revision=None, operation=None):
    def apply(data, actor, roles, owners, day, epoch):
        return domain.execute(data, actor, roles, owners, day, action, body, revision)
    key = None if action in domain.READ_ACTIONS else str(uuid4())
    return storage.run(dsn, tenant, issuer, subject, matter, key,
                       digest([action, key]), apply, operation=operation or action)


def _seed_b10(admin, args):
    tenants, matters_per_tenant = args.tenants, args.matters
    per_matter = max(1, args.decisions // matters_per_tenant)
    started = monotonic()
    layout = []
    with psycopg.connect(admin) as db:
        for t in range(tenants):
            tenant = _uuid(args.seed, "tenant", t)
            db.execute("INSERT INTO ccm.tenants(id) VALUES (%s)", (tenant,))
            members = {name: _uuid(args.seed, "member", t, name)
                       for name in ("author", "reviewer", "custodian", "reader", "limited", "outsider")}
            for name, member in members.items():
                db.execute("INSERT INTO ccm.members(tenant_id,id,issuer,subject) VALUES (%s,%s,%s,%s)",
                           (tenant, member, ISSUER, name))
            matters = []
            for j in range(matters_per_tenant):
                matter = _uuid(args.seed, "matter", t, j)
                restricted = j % 3 == 0
                db.execute("INSERT INTO ccm.matters(tenant_id,id,title,restricted) "
                           "VALUES (%s,%s,%s,%s)",
                           (tenant, matter, f"B10 {args.seed} T{t} M{j}", restricted))
                for name, role, ok in PUBLIC_ROLES:
                    db.execute("INSERT INTO ccm.grants(tenant_id,matter_id,member_id,role,restricted_ok) "
                               "VALUES (%s,%s,%s,%s,%s)",
                               (tenant, matter, members[name], role, ok))
                matters.append((matter, restricted))
            layout.append((t, tenant, members, matters))
    build_started = monotonic()
    dataset = dict(tenants=tenants, matters_per_tenant=matters_per_tenant,
                   decisions_per_matter=per_matter, decisions_total=tenants * matters_per_tenant * per_matter,
                   versions_total=0, sampled_five_version_decisions=0, sources=0, payloads=0,
                   restricted_matters=0, allowlist_sources_per_matter=3,
                   retired_sources_per_matter=1, writer_decisions=0)
    writers = [[] for _ in range(args.writers)]
    for t, tenant, members, matters in layout:
        for j, (matter, restricted) in enumerate(matters):
            rng = random.Random(f"{args.seed}:{t}:{j}")
            data, versions, eligible = _build_matter(
                tenant, matter, members, per_matter, args.seed, rng)
            derived, payloads = _persist(admin, tenant, matter, data)
            dataset["versions_total"] += versions
            dataset["sources"] += len(data.get("sources", {}))
            dataset["payloads"] += payloads
            dataset["restricted_matters"] += int(restricted)
            dataset["writer_decisions"] += len(eligible)
            if args.writers:
                writers[j % args.writers].append(dict(
                    tenant=tenant, matter=matter, issuer=ISSUER, members=members,
                    decisions=eligible, pointer=0))
    dataset["seeding_seconds"] = round(monotonic() - started, 2)
    dataset["build_seconds"] = round(monotonic() - build_started, 2)
    dataset["sampled_five_version_decisions"] = sum(
        max(1, per_matter * SAMPLED_PERCENT // 100) for _ in range(len(layout) * matters_per_tenant))
    dataset["tenant_ids"] = [row[1] for row in layout]
    return writers, dataset


def _run_b10(admin, args, writers, dataset):
    dsn = os.environ["DATABASE_URL"]
    records = []
    lock = Lock()
    denied = [0]
    failures = []
    failure_count = [0]

    def reader(worker, barrier, holder):
        barrier.wait()
        start = holder["start"]
        end = start + args.duration
        local_records = []
        n = 0
        while monotonic() < end:
            t = (n + worker) % args.tenants
            tenant = _uuid(args.seed, "tenant", t)
            m = (n * 3 + worker) % args.matters
            matter = _uuid(args.seed, "matter", t, m)
            restricted = m % 3 == 0
            if n % 5 == 4:
                # Limited reader lacks restricted clearance: restricted matters must deny.
                subject = "limited"
                restricted_count = (args.matters - 1) // 3 + 1
                target = min(3 * ((n // 5 + worker) % restricted_count), args.matters - 1)
                matter = _uuid(args.seed, "matter", t, target)
                began = perf_counter()
                offset = began - start
                try:
                    try:
                        _call(dsn, tenant, ISSUER, subject, matter, "search",
                              dict(query=QUERY, retrieval="literal"), operation="search")
                    except (storage.Error, domain.Error) as exc:
                        if exc.status != 404:
                            raise
                        local_records.append(("denied_search", offset,
                                              (perf_counter() - began) * 1000))
                        with lock:
                            denied[0] += 1
                    else:
                        local_records.append(("denied_search_miss", offset,
                                              (perf_counter() - began) * 1000))
                except Exception as exc:  # noqa: BLE001
                    with lock:
                        failure_count[0] += 1
                        if len(failures) < 50:
                            failures.append(f"reader {worker} denied: {type(exc).__name__}: {exc}")
                n += 1
                continue
            subject = "reader"
            began = perf_counter()
            offset = began - start
            try:
                result = _call(dsn, tenant, ISSUER, subject, matter, "search",
                               dict(query=QUERY, retrieval="literal"), operation="search")
                items = result["items"]
                if not items:
                    raise RuntimeError(f"Expected current results, got {len(items)}")
                if not all(item["question"].startswith(f"B10 T{tenant[:4]} M{matter[:4]} ") for item in items):
                    raise RuntimeError("Unexpected tenant result")
                page = items[:25]
                if len(page) != min(25, len(items)):
                    raise RuntimeError("Missing first page")
                local_records.append(("search", offset, (perf_counter() - began) * 1000))
            except Exception as exc:  # noqa: BLE001 - benchmark records every failure
                with lock:
                    failure_count[0] += 1
                    if len(failures) < 50:
                        failures.append(f"reader {worker}: {type(exc).__name__}: {exc}")
            n += 1
        with lock:
            records.extend(local_records)

    def writer(worker, barrier, holder):
        barrier.wait()
        start = holder["start"]
        end = start + args.duration
        states = writers[worker] if worker < len(writers) else []
        local_records = []
        cycle = 0
        while monotonic() < end and states:
            state = states[cycle % len(states)]
            cycle += 1
            if not state["decisions"]:
                continue
            index = state["pointer"] % len(state["decisions"])
            state["pointer"] += 1
            decision = state["decisions"][index]
            tenant, matter, issuer = state["tenant"], state["matter"], state["issuer"]
            author = "author"
            attempt = 0
            cycle_started = perf_counter()
            while attempt < 2:
                began = perf_counter()
                offset = began - start
                try:
                    r = _call(dsn, tenant, issuer, author, matter, "revise",
                              dict(decision["content"], id=decision["id"],
                                   base_id=decision["version"], reason="B10 writer cycle"),
                              decision["revision"], operation="revise")
                    if r["state"] != "draft":
                        raise RuntimeError("Unexpected revise state")
                    local_records.append(("revise", offset, (perf_counter() - began) * 1000))
                    decision["revision"], decision["version"] = r["revision"], r["version_id"]
                except Exception as exc:  # noqa: BLE001
                    with lock:
                        failure_count[0] += 1
                        if len(failures) < 50:
                            failures.append(f"writer {worker} revise: {type(exc).__name__}: {exc}")
                    attempt += 1
                    cycle_started = perf_counter()
                    continue
                break
            else:
                continue
            try:
                began = perf_counter()
                offset = began - start
                sub = _call(dsn, tenant, issuer, author, matter, "submit",
                            dict(id=decision["id"], version_id=decision["version"], reason="Ready"),
                            decision["revision"], operation="submit")
                if sub["state"] != "pending":
                    raise RuntimeError("Unexpected submit state")
                local_records.append(("submit", offset, (perf_counter() - began) * 1000))
                decision["revision"], decision["version"] = sub["revision"], sub["version_id"]
                began = perf_counter()
                offset = began - start
                ap = _call(dsn, tenant, issuer, "reviewer", matter, "approve",
                           dict(id=decision["id"], version_id=decision["version"], reason="OK"),
                           decision["revision"], operation="approve")
                if ap["state"] != "approved":
                    raise RuntimeError("Unexpected approval state")
                local_records.append(("approve", offset, (perf_counter() - began) * 1000))
                local_records.append(("approval_cycle", cycle_started - start,
                                      (perf_counter() - cycle_started) * 1000))
                decision["revision"], decision["version"] = ap["revision"], ap["version_id"]
            except Exception as exc:  # noqa: BLE001
                with lock:
                    failure_count[0] += 1
                    if len(failures) < 50:
                        failures.append(f"writer {worker} post-revise: {type(exc).__name__}: {exc}")
                try:
                    detail = _call(dsn, tenant, issuer, author, matter, "detail",
                                   {"id": decision["id"]}, operation="detail")
                    if detail.get("published"):
                        decision["revision"] = detail["revision"]
                        decision["version"] = detail["published"]["version_id"]
                except Exception:  # noqa: BLE001
                    pass
        with lock:
            records.extend(local_records)

    barrier = Barrier(args.readers + args.writers + 1)
    holder = {}
    samples = []
    stop = [False]

    def monitor():
        with psycopg.connect(admin, autocommit=True) as db:
            while not stop[0]:
                waiting, longest = db.execute(
                    "SELECT count(*) FILTER (WHERE NOT l.granted), "
                    "COALESCE(max(EXTRACT(EPOCH FROM (clock_timestamp() - a.state_change))) "
                    "FILTER (WHERE NOT l.granted), 0) "
                    "FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid "
                    "WHERE a.datname=current_database() AND l.locktype='advisory'").fetchone()
                samples.append((float(waiting), float(longest)))
                sleep(0.2)

    threads = [Thread(target=reader, args=(w, barrier, holder)) for w in range(args.readers)]
    threads += [Thread(target=writer, args=(w, barrier, holder)) for w in range(args.writers)]
    for thread in threads:
        thread.start()
    watcher = Thread(target=monitor)
    watcher.start()
    barrier.wait()
    started = monotonic()
    holder["start"] = started
    for thread in threads:
        thread.join()
    stop[0] = True
    watcher.join()
    elapsed = monotonic() - started

    def collect(name):
        return [row for row in records if row[0] == name]

    cold_cut = min(args.cold_seconds, elapsed)
    spans = {"overall": elapsed, "cold": cold_cut, "warm": elapsed - cold_cut}
    runs = {}
    for label, predicate in (("overall", lambda offset: True),
                             ("cold", lambda offset: offset < cold_cut),
                             ("warm", lambda offset: offset >= cold_cut)):
        buckets = {}
        total = 0
        for name in ("search", "revise", "submit", "approve", "approval_cycle"):
            values = [row[2] for row in collect(name) if predicate(row[1])]
            buckets[name] = _stats(values)
            total += len(values)
        span = spans[label]
        runs[label] = dict(elapsed_seconds=round(span, 2), operations=total,
                           ops_per_second=round(total / span, 2) if span else None,
                           latency_ms=buckets)
    waiting_total = sum(count for count, _ in samples) * 0.2
    locks = dict(samples=len(samples),
                 samples_with_waiters=sum(1 for count, _ in samples if count),
                 max_concurrent_waiters=int(max((count for count, _ in samples), default=0)),
                 max_observed_wait_seconds=round(max((longest for _, longest in samples), default=0), 3),
                 approximate_wait_session_seconds=round(waiting_total, 1))
    return runs, locks, denied[0], failures, failure_count[0]


def b10(args):
    local("ADMIN_URL", "postgres")
    local("DATABASE_URL", "ccm_runtime")
    admin = os.environ["ADMIN_URL"]
    generated = datetime.now(UTC).isoformat()
    hardware = _hardware()
    postgres = _postgres(admin)
    writers, dataset = _seed_b10(admin, args)
    runs, locks, denied, failures, failure_count = _run_b10(admin, args, writers, dataset)
    report = dict(
        mode="b10", generated_at=generated, hardware=hardware, postgres=postgres,
        dataset=dataset,
        workload=dict(readers=args.readers, writers=args.writers,
                      duration_seconds=args.duration, cold_window_seconds=args.cold_seconds,
                      operations="search (first page of 25) for readers; revise->submit->approve for writers"),
        runs=runs, lock_waits=locks, denied_reads=denied, failures=failures,
        failure_count=failure_count)
    print("benchmark:", json.dumps({key: report[key] for key in ("mode", "dataset", "workload")},
                                  sort_keys=True))
    for label in ("overall", "cold", "warm"):
        print("benchmark:", json.dumps(dict(run=label, **runs[label]), sort_keys=True))
    print("benchmark:", json.dumps(dict(lock_waits=locks, denied_reads=denied,
                                        failure_count=failure_count), sort_keys=True))
    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    if failure_count:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--b10", action="store_true", help="run the B10 scale benchmark")
    parser.add_argument("--smoke", action="store_true", help="short CI subset of B10")
    parser.add_argument("--duration", type=float, default=None, help="measured seconds (default 900)")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--tenants", type=int, default=None)
    parser.add_argument("--matters", type=int, default=None)
    parser.add_argument("--decisions", type=int, default=None,
                        help="decisions per tenant (default 10000)")
    parser.add_argument("--readers", type=int, default=20)
    parser.add_argument("--writers", type=int, default=5)
    parser.add_argument("--cold-seconds", type=float, default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.b10:
        if args.tenants is None:
            args.tenants = 10
        if args.matters is None:
            args.matters = 10
        if args.decisions is None:
            args.decisions = 500 if args.smoke else 10000
        if args.duration is None:
            args.duration = 5 if args.smoke else 900
        if args.cold_seconds is None:
            args.cold_seconds = 2 if args.smoke else 60
        b10(args)
    else:
        workload()


if __name__ == "__main__":
    main()
