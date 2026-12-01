## Infrastructure Objective
<!-- Specific goal for Traefik routing, reverse proxy middleware, Docker Compose, or service orchestration -->

## Network Boundary & Isolation Constraints
- Reverse proxy routes `/api` directly to backend without prefix stripping.
- Frontend container resides strictly on `gateway_net` and must NEVER access `internal_net`.
- Internal services (PostgreSQL, Redis, MinIO) must NEVER expose ports on the host.

## Quality Gates
- [ ] All required tests and quality gates pass.
- [ ] Docker compose configuration validates cleanly (`docker compose config --quiet`).
- [ ] Traefik routing labels match approved architecture.
