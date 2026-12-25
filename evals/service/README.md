# Synthetic service evaluation programme (C04a)

This directory contains the synthetic qualification corpus for the service build.
It is intentionally separate from the offline G0 demo corpus.

* `cases/<family>.json` — versioned inputs with `case_id`, corpus revision,
  fixed clock, principal alias, initial grants, ordered service events, request
  and contrast tag. Each case is seeded through service commands except
  administrative identity/grant setup; races use independent connections.
* `expected/<family>.json` — independently authored expected HTTP status,
  visible IDs, forbidden strings, status, audit-event delta and rationale.
  Expected files are not generated from the program under test.
* `runner.py` — in-process FastAPI TestClient, domain and storage against
  PostgreSQL 16. Governance export/hold and suggestion-validation reference
  paths use the service modules directly where no HTTP route exists. Worker
  import recovery uses the synthetic worker and storage.
* `reports/summary.json` and `reports/summary.md` — committed run for corpus
  `2026-12-25.1`. Export is limited to synthetic case IDs, configuration
  version, outcome, timing and failure class.

Counts: Scope 24, Time 18, Evidence 16, Dependencies 12, Race and recovery 12,
Language 12, Optional suggestions 16 = 110 cases. An unsupported case is
reported as `unsupported`, not `pass`; the external model-inference strategy
is not configured in the synthetic service.

Run from the repository root with a disposable PostgreSQL 16 database:

```sh
ADMIN_URL=postgresql://postgres@localhost:5432/test_memory \
DATABASE_URL=postgresql://ccm_runtime:...:5432/test_memory \
services/api/.venv/bin/python evals/service/runner.py
```

`services/api/test_evals_service.py` validates schema, counts, family minima,
required contrasts and runner determinism. CI runs both the test discovery and
the runner in the postgres job. No live data, model, or network call is used.
