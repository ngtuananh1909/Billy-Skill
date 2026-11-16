# Source-backed project understanding checklist

For every repository record **evidence** (`relative/path:line`), **confidence** (verified/probable/unknown), and the responsible owner or boundary when known.

1. **Repository topology**: independent Git root, branch, HEAD, submodules, worktrees, upstream/shared knowledge-base, tooling boundaries.
2. **Runtime and entry points**: actual start commands, container processes, controllers, CLI endpoints, UI routes, worker schedules, event consumers.
3. **Domain and design**: bounded contexts, service responsibilities, API and message contracts, invariants, exception handling, transaction boundaries.
4. **Security**: trust boundaries, authN/authZ, secrets handling without revealing secrets, roles and service credentials.
5. **State and integration**: databases, migrations, external integrations, gateways, retries/timeouts, caches, data ownership, API clients.
6. **Build/testing**: inspected scripts/CI jobs, supported runtimes, fixture isolation, local smoke, unit, integration, E2E, type checks and lint.
7. **Operations**: telemetry, feature flags, deployment environments, rollback, config names, incident procedures; **never deploy without fresh approval**.
8. **Knowledge drift**: documentation claims (intent) versus actual code (behavior); unknowns do not count as mismatches.
9. **Opportunity discovery**: repetitive and error-prone workflows that need safeguards, preconditions, sequencing and result interpretation.
10. **Coverage**: module/file inventory, read paths, sampled paths, unvisited areas and reasons; don't use percentage unless a defensible denominator exists.

Evidence matrix template:

| Claim / business invariant | Source and lines | Evidence type | Status | Notes |
|---|---|---|---|---|
| Example requirement (not a fact) | `src/example.cs:17` | code + spec | UNVERIFIED | Replace after inspection |
