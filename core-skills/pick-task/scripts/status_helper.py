"""Smart5 status normalization and formatting helper.

Maintains bidirectional compatibility between canonical text lifecycle states
(e.g. 'DONE', 'IN_PROGRESS', 'READY_TO_PUBLISH') and icon-prefixed display states
(e.g. '✅ DONE', '🔄 IN_PROGRESS', '🚀 READY_TO_PUBLISH').
"""

from __future__ import annotations

import re

# Canonical lifecycle states with authoritative emojis
STATUS_ICON_MAP: dict[str, str] = {
    "BACKLOG": "📥 BACKLOG",
    "BLOCKED": "⛔ BLOCKED",
    "READY": "🟢 READY",
    "SPEC_DRAFT": "📝 SPEC_DRAFT",
    "AWAITING_APPROVAL": "⏳ AWAITING_APPROVAL",
    "APPROVED": "🆗 APPROVED",
    "IN_PROGRESS": "🔄 IN_PROGRESS",
    "IMPLEMENTED_AWAITING_AUDIT": "🧪 IMPLEMENTED_AWAITING_AUDIT",
    "AUDIT_FAIL": "❌ AUDIT_FAIL",
    "READY_TO_PUBLISH": "🚀 READY_TO_PUBLISH",
    "DONE": "✅ DONE",
    "MERGED": "⏭️ MERGED",
    "PAUSED": "⏸️ PAUSED",
}

# Reverse lookup from lone emojis to canonical strings
ICON_TO_CANONICAL: dict[str, str] = {
    "📥": "BACKLOG",
    "⛔": "BLOCKED",
    "🛑": "BLOCKED",
    "🟢": "READY",
    "📝": "SPEC_DRAFT",
    "⏳": "AWAITING_APPROVAL",
    "🆗": "APPROVED",
    "🔄": "IN_PROGRESS",
    "🧪": "IMPLEMENTED_AWAITING_AUDIT",
    "❌": "AUDIT_FAIL",
    "🚀": "READY_TO_PUBLISH",
    "✅": "DONE",
    "⏭️": "MERGED",
    "⏭": "MERGED",
    "⏸️": "PAUSED",
    "⏸": "PAUSED",
}


def normalize_status(raw: str | None) -> str:
    """Normalize any raw status input to its canonical uppercase string.

    Examples:
        '✅ DONE' -> 'DONE'
        'DONE' -> 'DONE'
        '✅' -> 'DONE'
        '`🚀 READY_TO_PUBLISH`' -> 'READY_TO_PUBLISH'
        '📥 BACKLOG' -> 'BACKLOG'
        '🧪 IMPLEMENTED_AWAITING_AUDIT' -> 'IMPLEMENTED_AWAITING_AUDIT'
    """
    if not raw:
        return "BACKLOG"

    s = raw.replace("`", "").strip()
    s_upper = s.upper()

    # Exact canonical match
    if s_upper in STATUS_ICON_MAP:
        return s_upper

    # Check lone emoji match
    if s in ICON_TO_CANONICAL:
        return ICON_TO_CANONICAL[s]

    # Check known canonical substrings (longest first to avoid prefix collisions)
    for canon in sorted(STATUS_ICON_MAP.keys(), key=len, reverse=True):
        if canon in s_upper:
            return canon

    # Strip leading non-alphanumeric/emoji symbols
    cleaned = re.sub(r"^[^\w]+", "", s).strip().upper()
    return cleaned if cleaned else s_upper


def format_status(raw: str | None) -> str:
    """Format any raw status into its official icon-prefixed display form.

    Examples:
        'DONE' -> '✅ DONE'
        '✅ DONE' -> '✅ DONE'
        'READY_TO_PUBLISH' -> '🚀 READY_TO_PUBLISH'
    """
    canon = normalize_status(raw)
    return STATUS_ICON_MAP.get(canon, canon)


def is_done(status_str: str | None) -> bool:
    """Check if task status represents completed work."""
    return normalize_status(status_str) == "DONE"
