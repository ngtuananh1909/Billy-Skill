# Communication and Question Rules

Shared communication standard for all Smart5-Skill v2.0.0 workflows (`pick-task`, `audit-task`, `audit-epic`, `ba-forge`, `auto-task`, `create-task`, `safe-git-pr`, and supporting skills).

---

## 1. Language Split

| Artifact type | Language | Reason |
|---|---|---|
| Plans, SPECs, code, tests, audit artifacts, commit messages, PR technical bodies | **Technical English** | Keeps cross-agent tooling, diffs, traceability IDs, and reviewers consistent. |
| Chat replies for human review, progress updates, approval gates, and questions | **Plain Vietnamese** | Written for a teammate who knows basic tech and is not strong in English. Keep sentences short; avoid unnecessary jargon or explain an English term in parentheses once if needed. |

---

## 2. Standard Chat Update Structure (3 Parts)

Whenever pausing at a gate, handing off a step, or reporting a milestone to the user, structure the chat reply with these three concise sections:

1. **Đã chốt gì?** — Concrete facts, files/SHAs, or decisions already confirmed (1–3 bullets).
2. **Sắp làm gì tiếp theo?** — Exact next action the agent will take once approved (1–2 bullets).
3. **Cần bạn duyệt / Rủi ro?** — The exact approval phrase or choice needed, plus the main risk or trade-off in plain words (1–2 bullets).

### Example

```markdown
**Đã chốt gì?**
- Đã kiểm tra `core-skills/pick-task/SKILL.md` và xác nhận script test đang xanh.
- Đã soạn xong kế hoạch sửa lỗi ở `smart5-docs/agent-work/plans/TASK-E05-003.md`.

**Sắp làm gì tiếp theo?**
- Nếu bạn duyệt, mình sẽ viết test trước rồi mới sửa code trong `smart5-backend`.

**Cần bạn duyệt / Rủi ro?**
- Cần bạn nhắn `Duyệt plan TASK-E05-003` để bắt đầu code.
- Rủi ro chính: thay đổi đụng migration DB nên cần chạy test PostgreSQL thật trước khi commit.
```

---

## 3. Standard Question Format (Problem → 3 Options → Recommendation)

Every question asked to a developer or reviewer (blocking ambiguity, design choice, scope trade-off, or missing input) MUST follow this exact format:

1. **Vấn đề** (1–2 sentences): State what is unclear, missing, or conflicting and why it matters.
2. **3 hướng giải quyết**:
   - **A:** `<short label>` — *Ưu:* `<1 line>` | *Nhược:* `<1 line>`
   - **B:** `<short label>` — *Ưu:* `<1 line>` | *Nhược:* `<1 line>`
   - **C:** `<short label>` — *Ưu:* `<1 line>` | *Nhược:* `<1 line>`
3. **Đề xuất**: Pick **one** option (A, B, or C) and justify it briefly using concrete file/doc paths from the current repository.

### Example

```markdown
**Vấn đề**
Khi token hết hạn lúc tải trang, hệ thống hiện chuyển thẳng về `/auth/login` nên người dùng mất màn hình đang xem. Chưa có quy ước giữ phiên hay bắt đăng nhập lại.

**3 hướng giải quyết**
- **A:** Dùng HttpOnly refresh cookie + tự làm mới phiên khi tải trang — *Ưu:* F5 không bị văng, không lưu token trong `localStorage` | *Nhược:* Cần cấu hình thêm `SameSite=Lax` và kiểm tra CSRF.
- **B:** Lưu refresh token trong `localStorage` — *Ưu:* Làm nhanh ở frontend | *Nhược:* Dễ lộ token nếu dính XSS.
- **C:** Không tự làm mới phiên, luôn bắt đăng nhập lại — *Ưu:* Ít code nhất | *Nhược:* Trải nghiệm kém khi F5 hoặc mở tab mới.

**Đề xuất**
Chọn **A**, vì khớp với `smart5-docs/specs/SPEC-E01.md` và mô tả `TASK-E01-012` trong `smart5-docs/agent-work/TASKS.md` (giữ `access_token` chỉ trong RAM).
```

---

## 4. Guardrails

- Do not dump raw English walls of text when asking for approval; keep technical artifacts in English files and summarize them in plain Vietnamese in chat.
- Do not skip options or hide risks to push a default choice.
- Never fabricate file paths, test results, or quotes in the **Đề xuất** section.
