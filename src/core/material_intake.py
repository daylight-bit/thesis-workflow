"""Word 材料分类与可参考维度白名单。"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Iterable
from zipfile import ZipFile

from .material_manifest import MaterialManifestError, inspect_material
from .word_document_models import WordDocumentAnalysisError, analyze_docx_models


ROLE_ALIASES = {
    "official_hard_template": "official_template",
    "writing_guideline": "official_guideline",
    "qualified_exemplar": "exemplar",
    "method_reference": "exemplar",
    "teacher_feedback": "advisor_feedback",
    "student_draft": "user_draft",
}


def _has_feedback_markup(path: Path) -> bool:
    if path.suffix.lower() != ".docx":
        return False
    try:
        with ZipFile(path) as archive:
            names = set(archive.namelist())
            if "word/comments.xml" in names:
                return True
            document_xml = archive.read("word/document.xml")
            return bool(
                re.search(
                    rb"<w:(?:ins|del|commentRangeStart)(?:\s|>)",
                    document_xml,
                )
            )
    except Exception:
        return False


def analyze_reference_document(
    path: str | Path,
    *,
    declared_role: str = "",
    allowed_dimensions: Iterable[str] = (),
    school: str = "",
    major: str = "",
    document_type: str = "",
) -> dict[str, Any]:
    """登记材料角色；只有批注/修订可自动识别，官方身份必须显式声明。"""
    resolved = Path(path).expanduser().resolve()
    role = ROLE_ALIASES.get(str(declared_role or "").strip(), str(declared_role or "").strip())
    detection = "declared"
    if not role:
        if _has_feedback_markup(resolved):
            role, detection = "advisor_feedback", "detected_review_markup"
        else:
            role, detection = "other", "unclassified_requires_confirmation"
    document_models: dict[str, Any] = {}
    if resolved.suffix.lower() == ".docx":
        try:
            document_models = analyze_docx_models(
                resolved,
                allowed_dimensions=allowed_dimensions if role == "exemplar" else (),
            )
        except WordDocumentAnalysisError as exc:
            if role in {"official_template", "exemplar", "user_draft", "advisor_feedback"}:
                raise MaterialManifestError(str(exc)) from exc
    if role == "exemplar" and document_models:
        document_models = {
            "schema_version": document_models.get("schema_version", 1),
            "source_sha256": document_models.get("source_sha256", ""),
            "content_model": document_models.get("content_model", {}),
            "layout_model": document_models.get("layout_model", {}),
            "reference_hints": document_models.get("reference_hints", {}),
            "privacy": document_models.get("privacy", {}),
        }
    record = inspect_material(
        resolved,
        role=role,
        school=school,
        major=major,
        document_type=document_type,
        parsing_status="classified" if role != "other" else "pending_confirmation",
        notes=(f"classification={detection}",),
        allowed_dimensions=allowed_dimensions,
        classification_method=detection,
        document_models=document_models,
    ).to_dict()
    dimensions = [str(item).strip() for item in allowed_dimensions if str(item).strip()]
    if role == "exemplar" and not dimensions:
        raise MaterialManifestError("范文必须提供可参考维度白名单。")
    record["allowed_dimensions"] = dimensions
    return record
