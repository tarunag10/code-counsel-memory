# Reviewed contract examples

Each JSON file is a synthetic request/response pair validated against the generated
`services/api/contracts/openapi.json` schemas by `services/api/test_contracts.py`.
Errors are shown through the generated `ErrorResponse` schema.

| Family | Files | Status |
|---|---|---|
| me | `me.json` | Served by `GET /v1/me` |
| health | `health_live.json`, `health_ready.json` | Served by `GET /health/live` and `GET /health/ready` |
| ui | `ui_file.json` | Served by `GET /ui/{file}` |
| commands | `command_*.json` (16 actions) | Served by `POST /v1/matters/{matter}/{action}` |
| reads | `read_*.json` (8 actions) | Served by `POST /v1/matters/{matter}/{action}` |
| governance | `governance_propose.json`, `governance_approve.json`, `governance_get.json`, `governance_audit_search.json` | `reference_only`: X01 routes are not registered in `app.py`; schemas describe the `governance.py` rehearsal contract |
| suggestions | `suggestion_create.json`, `suggestion_status.json`, `suggestion_review.json` | `reference_only`: X02 routes are not registered in `app.py`; schemas describe the `suggestions.py` contract |

The service currently serves `/v1/me` and the command transport
`/v1/matters/{matter}/{action}`. It does not serve the individual target-design
resource routes in `docs/backend.md` such as `GET /v1/matters`; the `me` example
includes the visible matter summaries returned by the service. Governance and
suggestion routes remain planned transport over the isolated Python references.
No production data or credentials appear in these examples.
