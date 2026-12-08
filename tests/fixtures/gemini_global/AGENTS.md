# Global Agent Instructions (Fixture)

## Swarm Model Routing Policy

Canonical routing rules are defined in `~/.gemini/config/rules/swarm-model-routing.md`.

- **Coordinator**: current main conversation model.
- **Lead Reviewer / Brainstorm / Planning / Heavy Logic**: Gemini 4 Neon Medium.
- **Coding / Implementation**: Gemini 4 Hydrogen Medium (default) / Hydrogen High (advanced).
- **Independent Audit / Verification**: Claude Sonnet (`FULL_VERIFICATION`), Gemini 4 Neon Medium fallback (`FALLBACK_USED=Neon-Medium`), or main model fallback (`DEGRADED_VERIFICATION`).
