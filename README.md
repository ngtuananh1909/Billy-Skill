# Smart5 Agent Skills Pack (Dành cho Thành Viên Team Smart5)

Gói công cụ kỹ năng Agent chuẩn hóa cho dự án **Smart5** (NCKH-Ethostech). Gói này giúp các thành viên (Duy Tân & Tấn Phát) thiết lập toàn bộ kỹ năng Agent và danh tính chỉ với **1 cú click**, tương thích hoàn toàn trên Windows.

---

## 1. Yêu cầu trước khi cài đặt (Prerequisites)
Đảm bảo máy tính đã cài đặt:
1. **Git** (khuyên dùng Git for Windows)
2. **Python 3.10+** (đã tích chọn "Add Python to PATH" khi cài đặt)
3. **Node.js LTS** (để chạy `npx` nếu muốn cài đặt thêm các skill từ cộng đồng)
4. IDE/Agent: **Antigravity IDE**, **Claude Code**, hoặc **Cursor**

---

## 2. Hướng dẫn cài đặt 1-Click trên Windows

### Cách 1: Sử dụng PowerShell (Khuyên dùng)
1. Mở thư mục chứa gói này.
2. Click chuột phải vào chỗ trống -> chọn **Open in Terminal** (hoặc mở PowerShell).
3. Chạy lệnh:
   ```powershell
   .\install.ps1
   ```
   *(Nếu PowerShell báo lỗi Execution Policy, chạy lệnh: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` rồi chạy lại `.\install.ps1`)*
4. Script sẽ tự động:
   - Copy toàn bộ 8 kỹ năng cốt lõi (`pick-task`, `audit-task`, `safe-git-pr`, `code-review`, v.v.) vào thư mục của Antigravity, Claude, Cursor.
   - Copy toàn bộ kỹ năng BMAD.
   - Cài đặt `find-skills` qua `npx`.
   - Hỏi bạn là ai (`DuyTan` hay `TanPhat`) để tự tạo file `.agent/member.local.yaml`.

---

### Cách 2: Sử dụng Git Bash
1. Mở **Git Bash** tại thư mục giải nén.
2. Chạy lệnh:
   ```bash
   bash install.sh
   ```
3. Làm theo hướng dẫn trên màn hình.

---

## 3. Các kỹ năng chính trong bộ công cụ

| Lệnh Skill | Mô tả & Cách sử dụng |
| :--- | :--- |
| `pick-task <TASK-ID>` | Nhận và bắt đầu một task (VD: `pick-task TASK-E00-006`). Đã được tối ưu **Scoped Reading** (chỉ đọc đúng Epic & Task liên quan, không nuốt toàn bộ backlog giúp tiết kiệm tối đa token). |
| `audit-task <TASK-ID>` | Kiểm toán commit theo 22 tiêu chí (bảo mật, logic, test, UI...) trước khi publish. |
| `safe-git-pr` | Đẩy commit lên branch tính năng an toàn theo quy trình 2 pha (không bao giờ đẩy thẳng main). |
| `code-review` | Yêu cầu AI kiểm tra chất lượng code độc lập. |
| `code-audit` | Kiểm toán toàn diện module/repository. |

---

## 4. Quy trình làm việc chuẩn cho thành viên
1. Mở chat với Agent trong IDE (Antigravity hoặc Cursor/Claude).
2. Gõ lệnh nhận task:
   ```text
   pick-task TASK-E00-006
   ```
3. Agent sẽ tự động:
   - Kiểm tra trạng thái Git sạch.
   - Tạo branch `task/<id>-<slug>`.
   - Đọc SPEC của Epic tương ứng (không đọc tràn lan các Epic cũ).
   - Soạn Implementation Plan và hỏi bạn duyệt.
4. Khi code xong:
   ```text
   audit-task TASK-E00-006
   ```
5. Khi audit đạt (`PASS`):
   ```text
   safe-git-pr
   ```
   -> Chờ Tech Lead (**Billy**) review và merge vào `main`.
