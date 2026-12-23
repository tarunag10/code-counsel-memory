# Security and data handling

The offline demonstration reads a bundled example without authentication. The separate integration service authenticates synthetic test users. Neither component is qualified for production or privileged material. See the [service boundaries](services/api/README.md). Do not use real matters, even in tests, issue reports, screenshots, traces, branches or CI artifacts. Keep secrets and customer environments outside this repository.

Report concerns privately to the maintainer using GitHub private vulnerability reporting if available, otherwise a private contact channel listed by the maintainer. If none is available, request a private channel without describing the issue publicly. Include the revision, affected component and a minimal synthetic reproduction. Never send tokens or client material.

For a suspected exposure stop processing, restrict access to affected systems, preserve minimum incident evidence privately, invalidate affected credentials, and involve the security and privacy owners. Removing a file from the current branch cannot recall forks or prior copies. Follow the recovery checks in docs/assurance.md before restarting.
