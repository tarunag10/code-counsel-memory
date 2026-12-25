# Synthetic service evaluation report

Configuration/corpus version: `2026-12-25.1`

Scope: synthetic PostgreSQL 16 service fixtures only. Expected results are authored separately in `evals/service/expected/`.

## Totals

| Family | Total | Pass | Fail | Unsupported |
|---|---:|---:|---:|---:|
| Dependencies | 12 | 12 | 0 | 0 |
| Evidence | 16 | 16 | 0 | 0 |
| Language | 12 | 12 | 0 | 0 |
| Optional suggestions | 16 | 15 | 0 | 1 |
| Race and recovery | 12 | 12 | 0 | 0 |
| Scope | 24 | 24 | 0 | 0 |
| Time | 18 | 18 | 0 | 0 |
| **Total** | **110** | **109** | **0** | **1** |

## Failure details

No failing cases.

## Unsupported features

| Case | Family |
|---|---|
| opt-009-unsupported-inference | Optional suggestions |

Per-case timings and outcomes are in `summary.json`; only synthetic case IDs, configuration version, outcome, timing and failure class are exported.
