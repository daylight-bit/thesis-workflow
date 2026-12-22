"""统一三层质量严重性策略。真实性和交付安全问题不可降级。"""

from __future__ import annotations

from typing import Any, Mapping

HARD_BLOCK_CODES = {"named_entity_missing", "entity_missing_in_body", "financial_table_missing", "financial_source_cards_missing", "original_data_method_without_evidence", "metric_term_error", "subject_alias_conflict", "duplicate_table_caption", "document_corrupt", "render_failed", "identity_missing"}
AUTO_REVISE_CODES = {"short_paragraph", "repeated_disclaimer", "mechanical_transition", "title_body_misaligned", "reference_format"}


def classify_severity(code: str, *, count: int = 1, default: str = "warning", overrides: Mapping[str, Any] | None = None) -> str:
    code = str(code or "").strip()
    if code in HARD_BLOCK_CODES:
        return "hard_block"
    if code == "fragmented_paragraph":
        return "hard_block" if count >= 5 else "auto_revise"
    if code in AUTO_REVISE_CODES:
        return "auto_revise"
    value = str((overrides or {}).get(code, default) or default).strip().lower()
    return value if value in {"hard_block", "auto_revise", "warning"} else "warning"
