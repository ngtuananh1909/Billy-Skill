# Global Agent Instructions (Fixture)

## Swarm Model Routing Policy

Canonical routing rules are defined in `~/.gemini/config/rules/swarm-model-routing.md`.

- **Coordinator**: current main conversation model.
- **Lead Reviewer / Brainstorm / Planning**: Gemini 4 Argon.
- **Coding / Implementation**: Gemini 4 Hydrogen.
- **Independent Audit / Verification**: Claude Sonnet (`FULL_VERIFICATION`), or main model fallback (`DEGRADED_VERIFICATION`).
