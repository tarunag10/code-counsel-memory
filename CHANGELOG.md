# Changelog

All notable changes to this repository are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
calendar dates without semantic-release automation.

## [Unreleased]

### Fixed

- Contract generation no longer requires an uncommitted `.pem` fixture in
  `services/api/contracts/fixtures/`; `generate.py` embeds a fixed synthetic
  RS256 test public key, so the `Check generated contracts` CI step is
  reproducible from a clean checkout.
- Service tests that require PostgreSQL (`test_app`, `test_migration`,
  `test_worker`) now skip cleanly instead of raising `KeyError` when
  `ADMIN_URL`/`DATABASE_URL` are absent.
- Removed unused variables/imports reported by `ruff` in `benchmark.py`,
  `evals/service/runner.py`, `test_admin.py` and `test_migration.py`.

### Added

- Offline review queue: `python3.12 -m memory --as-of DATE --queue` lists
  decisions requiring review (ordered by review date, then ID).
- Offline status trace: `python3.12 -m memory --as-of DATE --trace ID` explains a
  decision's status through its non-current dependency chain.
- Offline CLI `--tenant`/`--group` scope flags, `--version`, and a stable
  `memory` program name for `--help`.
- Deterministic eval cases for the review-queue and status-trace contracts in
  `evals/cases.json`.
- Contract generator reproducibility tests in `services/api/test_contracts.py`.
- Repository hygiene: `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, this changelog,
  `.editorconfig`, `.github/dependabot.yml`, pull request template and issue
  templates.

## [0.1.0]

- Initial synthetic decision memory: offline projection, authenticated FastAPI
  service, PostgreSQL RLS schema, browser workspace, synthetic evaluations,
  release/restore evidence and CI checks.
