<!-- BEGIN PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->
## Personal Context Fixture

Minimal hermetic fixture for personal context markers.
<!-- END PORTABLE-AGENT-SKILLS PERSONAL-CONTEXT (MANAGED) -->

## Global Swarm Model Routing Policy

| Role | Preferred Model | Fallback |
|---|---|---|
| **Coordinator** | Current main model | Current main model |
| **Lead Reviewer / Planning** | Gemini 4 Argon | Current main model |
| **Coding / Implementation** | Gemini 4 Hydrogen | Current main model |
| **Independent Audit / Verification** | Claude Sonnet (`FULL_VERIFICATION`) | Current main model (`DEGRADED_VERIFICATION`) |
