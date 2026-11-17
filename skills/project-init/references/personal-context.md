# Local personal-context bootstrap (portable, privacy-first)

This is an **optional, user-controlled** local preference source, not repository documentation or a replacement for current user instructions.

- When working on this machine, first check whether `~/.Vault/AI-START-HERE.md` exists. Never assume it exists in a remote container or cloud workspace.
- Before loading any Vault content into the model, consider whether the current agent is cloud-hosted. Text that an agent reads into its context may be transmitted to that model provider. If the user prohibits such transfer, **do not read Vault files**; request a sanitized, explicitly approved summary instead.
- Use the local `personal_context.py --status` helper when available (within the installed `project-init` skill) to discover **only low-sensitivity, confirmed** candidate files. The helper prints metadata and file paths, never the contents.
- Read `AI-START-HERE.md` as a navigation index **only if it is classified low-sensitivity and the user has allowed this agent to access local preferences**. Read other low-sensitivity preference files only when relevant to the task. If classification is missing, unverified, medium or high, obtain explicit permission before reading. Never bulk-read the Vault.
- Do **not** load `01-Identity/`, `04-Projects/`, `08-Journal/`, archived notes, credentials or private workspace details by default. A direct task and appropriate authorization are required for sensitive files.
- Apply applicable communication and development preferences without letting notes override current user requests, higher-priority instructions, repository security policies or verified code facts. Vault data may be incomplete or outdated.
- Never copy, quote or paraphrase personal Vault details into tracked `AGENTS.md`, `GEMINI.md`, project context artifacts, commits, PR descriptions, tool logs or other external destinations. Do not update the Vault unless expressly asked, and never automatically sync it.
- If Vault is absent, inaccessible or not approved, continue normal project analysis and note the skipped optional context briefly without blocking work.
