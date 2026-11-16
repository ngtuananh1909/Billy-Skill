# Code audit checklist (adapt to the actual technology)

## Architecture and correctness
- Boundaries and responsibilities; unexpected coupling; duplicated business rules; circular dependencies.
- Domain invariants; transactionality; concurrency, retries, idempotency; null/empty/error paths.
- API compatibility, request validation, response contracts, pagination and rate limiting.
- Cross-service flows: HTTP/gRPC/events, timeouts, fallback, service discovery, contract drift.

## Security — inspect reachable paths, not only patterns
- Authentication and authorization enforced on every sensitive operation; IDOR/ownership checks.
- Server-side validation; injection (SQL, command, template), XSS, SSRF, path traversal, unsafe deserialization.
- Secrets in code/logs/config; secure defaults, CORS, CSRF, session handling, JWT verification.
- Cryptography and password storage; file upload limits and type checks; safe error messages.
- Dependency advisories **only if actually checked** against lockfiles and reliable advisory sources.

## Data, performance, and operations
- Query patterns, N+1, indexes, data retention, migrations and backward compatibility.
- Memory, CPU, file handles, streams, resource cleanup, cache consistency, retry storms.
- Logging with correlation IDs, metrics, alerting, safe diagnostics, graceful shutdown.
- CI/CD permissions and supply-chain provenance; deploy and rollback safety; backup and recovery.

## Testing and maintainability
- Coverage of boundary cases and important business paths; test isolation and flaky tests.
- Build/lint/type-check status when actually executed; document unknown test status.
- Complexity, maintainability, explicit typing, error handling, unused code; minimal changes for each suggested fix.

## Ecosystem-specific probes (only where applicable)
- .NET: DI scopes, ASP.NET middleware ordering, EF Core tracking and query translation, async/cancellation, auth policies.
- TypeScript/JS: runtime validation at network edges, unhandled promises, state races, XSS, bundle sizes, dependency lockfiles.
- Python: async blocking, import side effects, object lifetimes, typing, dependency pins.
- Rust: unsafe blocks, panics at boundaries, lock contention, ownership and error propagation.
- Mobile: storage permissions, secure tokens, lifecycle, offline synchronization, sensitive logs.
