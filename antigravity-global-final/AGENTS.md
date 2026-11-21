# Global Agent Contract — Antigravity

Use `~/.gemini/GEMINI.md` for shared lifecycle, safety, approvals and evidence requirements. Use `~/.gemini/config/rules/swarm-model-routing.md` as the **sole canonical source for model routing, fallback, audit depth and `/swarm` worker limits**. This file intentionally contains **no independent routing table**.

- **Coordinator:** the current main conversation model; do not force or pretend to change its model. Hydrogen High is optional, not mandatory.
- **Antigravity:** task specs/plans, approved implementation, tests, independent task audit and remediation.
- **Codex:** independent Epic audit by default. Codex task audit is an exception that the Coordinator must **propose** and the user must explicitly approve.
- **Before code:** read actual project docs/skills; observe separate spec and plan approvals (or an explicitly approved bounded batch), stop for new scope, blockers or unsafe actions.
- **During code:** use native `/swarm` only where work is independent; verify real worker models and ownership; prevent shared-file write collisions. Do not invent successful tests, quota readings or reviewer invocations.
- **After code:** run applicable tests, audit a stable snapshot with a separate read-only reviewer, remediate defects and preserve evidence for Epic audit. Code-running or self-review is not independent PASS.
- **Git and external systems:** preserve installed `safe-git-policy.md`, `safe-git-pr` and any stricter project approval gates. No unauthorized commit, push, PR, merge, deployment, destructive operation or tracker update.
- **Conflicts:** global and workspace rules load cumulatively. If another active rule disagrees on routing or approval, report it; do not silently override. Never duplicate the full routing policy into this file.
