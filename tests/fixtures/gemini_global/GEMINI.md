<!-- BEGIN PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->
## Personal Context Fixture

Minimal hermetic fixture for personal context markers.
<!-- END PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->

## Global Swarm Model Routing Policy

| Role | Preferred Model | Fallback |
|---|---|---|
| **Coordinator** | Current main model | Current main model |
| **Lead Reviewer / Planning / Heavy Logic** | Gemini 4 Neon Medium | Current main model |
| **Coding / Implementation** | Gemini 4 Hydrogen Medium / High | Current main model |
| **Independent Audit / Verification** | Claude Sonnet (`FULL_VERIFICATION`) | Gemini 4 Neon Medium (`FALLBACK_USED=Neon-Medium`) / Main model (`DEGRADED_VERIFICATION`) |
