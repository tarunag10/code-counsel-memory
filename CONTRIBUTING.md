# Contributing

Proprietary portfolio research. External contributions are accepted by invitation
only; please do not submit confidential information. See [LICENSE](LICENSE) and
[SECURITY.md](SECURITY.md) before sharing anything.

## Local setup (offline demonstration)

No packages are required. Use CPython 3.12:

```sh
python3.12 -m memory --as-of 2026-03-31 --search pilot
python3.12 -m memory --as-of 2026-04-01 --impact D1
python3.12 -m memory --as-of 2026-04-01 --queue
python3.12 -m unittest discover -s tests -v
python3.12 ops/hardening.py
```

## Service checks (PostgreSQL 16)

The authenticated service needs PostgreSQL 16 provisioned from `schema.sql` and
migrations 002–004 on a disposable `test_memory` database. Follow
[services/api/README.md](services/api/README.md).

```sh
cd services/api
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-linux-py312.lock
.venv/bin/python contracts/generate.py --check
.venv/bin/python -m unittest discover -v
```

## Browser workspace

```sh
cd apps/web
node portable.mjs
node --test
node smoke.mjs
```

`smoke.mjs` needs a local Google Chrome (`google-chrome`).

## Rules

- Synthetic data only; never commit real matters, tokens or secrets.
- Keep generated files (`services/api/contracts/openapi.json`,
  `apps/web/contracts.generated.mjs`, `apps/web/CodeCounsel-Memory.html`) in sync
  with their generators.
- Add a failing positive-path test and a negative case before changing behaviour.
- Do not relicense or weaken existing assertions.
