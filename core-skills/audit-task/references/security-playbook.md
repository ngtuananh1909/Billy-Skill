# Security Audit Playbook & Fallback Policy

This playbook defines the standardized procedure for **Phase 5 (Security Audit)** of the `/audit-task` workflow.

---

## 1. Built-in Threat Modeling & Verification Procedure

Every audit touching authentication, authorization, APIs, database, evidence uploads, or student data must execute this 9-step threat modeling sequence:

1. **Identify Actors**:
   - `Unauthenticated Anonymous Visitor`
   - `Authenticated Student Applicant`
   - `Authenticated Reviewer (Teacher / Faculty Member)`
   - `Authenticated System Administrator`
   - `Autonomous Background Worker / Celery / Cron`
2. **Identify Assets**:
   - Student Personally Identifiable Information (PII) — Name, Student ID, Email, Phone
   - Five-Good Student evaluation evidence (transcripts, certificates, achievement documents)
   - Authentication credentials (passwords, OTP codes, session tokens, refresh tokens)
   - Audit trail and evaluation decision narratives
3. **Identify Entry Points**:
   - Traefik reverse proxy routes (`/api/v1/...`)
   - HTTP request headers (`Authorization`, `Cookie`, `X-Correlation-ID`)
   - Multipart file upload handlers (MinIO presigned endpoints)
   - WebSocket streams (Chatbot / RAG)
4. **Identify Trust Boundaries**:
   - Client Browser $\leftrightarrow$ Traefik Gateway (`gateway_net`)
   - Traefik Gateway $\leftrightarrow$ FastAPI Backend (`internal_net`)
   - FastAPI Backend $\leftrightarrow$ PostgreSQL 16 DB & Redis & MinIO
   - Frontend container is completely isolated from `internal_net`.
5. **Construct Abuse Cases**:
   - Brute-force guessing of OTP challenges.
   - Insecure Direct Object Reference (IDOR) to access other students' evidence documents.
   - Forged multipart file uploads containing HTML/SVG with embedded XSS or shell executables.
   - Parameter tampering on evaluation scores or approval states.
   - Replay attacks on expired tokens.
6. **Select Applicable Security Domains**:
   - Domain 3: Authentication & Sessions
   - Domain 4: Authorization & RBAC
   - Domain 5: Input & Output Safety
   - Domain 6: Evidence & File Handling
   - Domain 7: Data & Privacy (PII)
   - Domain 8: AI & Model Security
7. **Audit via Built-in Security Checklist**:
   - Inspect code against the 22-domain security policies in `references/audit-domains.md`.
8. **Run Approved Security Skill (Optional)**:
   - If an external security skill was discovered via `find-skill`, passed the 10-Point Candidate Gate, and received explicit human approval, execute it in read-only mode.
9. **Adversarial Verification of Findings**:
   - Main auditor verifies all findings directly against source code and contracts. Rejects unconfirmed automated false positives.

---

## 2. External Skills Integration & Fallback Rule

### 10-Point Candidate Gate for Security Tools
Before recommending or executing any external security analysis tool:
1. **Identity**: Clear vendor/author.
2. **Ownership**: Actively maintained source.
3. **License**: Permissive (MIT, Apache 2.0).
4. **Contents**: Safe shell/Python scripts without obfuscation.
5. **Permissions**: Read-only workspace inspection only.
6. **Dependencies**: Zero unapproved external dependencies.
7. **Side Effects**: Zero disk mutation or external network transmission.
8. **Security Status**: No reported CVEs.
9. **Compatibility**: Runs in the configured Linux/WSL development environment.
10. **Decision**: Explicit human sign-off obtained in chat.

### The Mandatory Fallback Rule
When no external security skill is approved or installed:
```text
Security Skill Mode: SECURITY_SKILL_FALLBACK
```
The audit automatically executes the built-in 22-domain checklist. Fallback mode does NOT reduce rigor or coverage; it ensures self-contained, reproducible, zero-dependency security verification.
