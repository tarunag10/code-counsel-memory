# CodeCounsel Memory

**Why did we approve this exception, and can anyone still rely on it?**

A customer received an exception because a pilot used a particular hosting provider. A support team then relied on that exception. When the provider changed, someone remembered to replace the pilot approval. Who remembered the support rota?

CodeCounsel Memory connects decisions to their reasons, source references and earlier decisions. Replacing a premise marks downstream decisions for a fresh review. The original record remains available to explain the history.

## Try the fictional case

[Offline demonstration](apps/web/CodeCounsel-Memory.html) · [Workspace guide](apps/web/README.md) · [Ten-priority checkpoint](docs/priority-checkpoint.md)

For the maintainer walkthrough, download the HTML file from GitHub and open it in a browser. Review the supporting excerpt for order 42, switch matters or record a fictional decision. The portable edition makes no network requests and resets on refresh.

## A worked example

On 31 March 2026 the first three decisions below were current. On 1 April the fourth became effective.

| Record | Decision | Relies on | Result on 1 April |
|---|---|---|---|
| D1 | Singapore pilot | Original minute | Superseded by D4 |
| D2 | UK customer exception | D1 | Review required |
| D3 | Mumbai support rota | D2 | Review required |
| D4 | Replacement pilot approval | New minute | Current |
| D5 | São Paulo renewal | Independent minute | Current |

[Dive into the fictional ledger](examples/ledger.json) · [Inspect the projection algorithm](memory/core.py) · [Read expected results](evals/cases.json)

## Current scope

The offline Python demonstration performs historical search, date validation, supersession, direct or indirect impact analysis and a review queue listing decisions that require review. It runs without a model or network. Scope labels simulate visibility. Anyone with the files can read every example. Source IDs are fictional references without underlying documents. “Current” means that no modelled review condition has triggered. It says nothing about legal validity.

The [authenticated decision service](services/api/README.md) adds PostgreSQL matter isolation, source access checks, evidence versions, independent approvals, impact analysis, review queues, matter holds and human review of cited excerpts. [Follow a complete handover](services/api/test_app.py) or inspect the [multilingual evaluation](services/api/test_matrix.py).

**Use synthetic data only.** The service is an integration build. The browser workspace and database recovery drill are tested in CI. No live organisation, model provider or production deployment is configured.

## Maintainer walkthrough

From the repository root with Python 3.12, no packages required.

```sh
python3.12 -m memory --as-of 2026-03-31 --search pilot
python3.12 -m memory --as-of 2026-04-01 --impact D1
python3.12 -m memory --as-of 2026-04-01 --queue
python3.12 -m unittest discover -s tests -v
```

The second command returns D2 and D3 with their reasons and source IDs. The replacement itself is excluded because replacing a decision does not mean relying on it. The third command returns the same D2 and D3 as the review queue: records that need a fresh review on that date, ordered by review date then ID. `python3.12 -m memory --as-of 2026-04-01 --trace D3` explains that status through its non-current dependency chain (D3 → D2 → superseded D1). Use `--tenant` and `--group` to inspect another simulated scope (for example `--tenant demo --group disputes`), and `--version` for the CLI version.

## Engineering plan

| Start here | Purpose |
|---|---|
| [Implementation plan](IMPLEMENTATION_PLAN.md) | Build order, goals, deliverables and boundaries |
| [Service orders](docs/backend.md) | Data model, HTTP operations, atomic transitions and isolation |
| [Product orders](docs/product.md) | Global cases, interface behaviour, ingestion and human review |
| [Evaluation and release](docs/assurance.md) | Test design, deployment and incident procedures |
| [Developer handoff](AGENTS.md) | Rules for an authorised implementer working one ticket at a time |
| [Security](SECURITY.md) | Disclosure and data handling |

© 2026 Tarun Agarwal. Proprietary portfolio display. [All rights reserved](LICENSE). No additional reuse licence is granted. Please do not submit contributions or confidential information.
