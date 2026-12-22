"""统一任务包、Word 双模型和冲突确认门禁回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.shared import Cm

from src.core.material_intake import analyze_reference_document
from src.core.task_package import build_task_package, validate_task_package
from src.core.word_document_models import analyze_docx_models
from src.core.rule_packs import load_rule_pack


def _sample_docx(path: Path) -> Path:
    document = Document()
    section = document.sections[0]
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.4)
    section.left_margin = Cm(3.1)
    section.right_margin = Cm(2.1)
    document.add_heading("不可复制的样稿标题", level=1)
    document.add_paragraph("首先分析问题，因此提出措施[1]。")
    table = document.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "结构字段"
    document.save(path)
    return path


def test_docx_dual_models_capture_layout_without_body_text() -> None:
    with TemporaryDirectory(prefix="word_models_") as temp_dir:
        sample = _sample_docx(Path(temp_dir) / "sample.docx")
        models = analyze_docx_models(
            sample,
            allowed_dimensions=["format", "structure", "content_density", "argumentation_method"],
        )
        assert models["content_model"]["heading_count_by_level"]["1"] == 1
        assert abs(models["layout_model"]["sections"][0]["margins_cm"]["top"] - 2.2) < 0.01
        assert models["layout_model"]["tables"][0]["row_count"] == 2
        assert models["reference_hints"]["argumentation_method"]["citation_marker_count"] == 1
        serialized = json.dumps(models, ensure_ascii=False)
        assert "不可复制的样稿标题" not in serialized
        assert "首先分析问题" not in serialized
        assert models["privacy"]["stores_body_text"] is False


def test_task_package_keeps_official_layout_and_blocks_unconfirmed_conflicts() -> None:
    with TemporaryDirectory(prefix="task_package_") as temp_dir:
        official_path = _sample_docx(Path(temp_dir) / "official.docx")
        exemplar_path = _sample_docx(Path(temp_dir) / "exemplar.docx")
        exemplar_document = Document(exemplar_path)
        exemplar_document.add_paragraph("仅用于区分文件指纹。")
        exemplar_document.save(exemplar_path)
        official = analyze_reference_document(official_path, declared_role="official_template")
        exemplar = analyze_reference_document(
            exemplar_path,
            declared_role="exemplar",
            allowed_dimensions=["format", "structure", "content_density", "argumentation_method"],
        )
        blocked = build_task_package(
            mode="thesis",
            user_request="把上边距改成 1 厘米",
            school="回归学校",
            major="行政管理",
            document_type="thesis",
            materials=[official, exemplar],
            profile="guokai_default",
            task_rules={"page": {"margins_cm": {"top": 1.0}}},
            formal_requested=True,
        )
        assert blocked["formal_ready"] is False
        assert blocked["unresolved"]["confirmations_required"]
        conflict_id = blocked["unresolved"]["rule_conflicts"][0]["conflict_id"]
        confirmed = build_task_package(
            mode="thesis",
            user_request="保留官方上边距",
            school="回归学校",
            major="行政管理",
            document_type="thesis",
            materials=[official, exemplar],
            profile="guokai_default",
            task_rules={"page": {"margins_cm": {"top": 1.0}}},
            spec_confirmations={conflict_id: "keep_official"},
            formal_requested=True,
        )
        assert validate_task_package(confirmed, require_formal=True)["passed"] is True
        assert abs(confirmed["document_spec"]["resolved"]["page"]["margins_cm"]["top"] - 2.2) < 0.01
        assert confirmed["document_spec"]["reference_hints"]


def test_formal_revision_requires_explicit_confirmation() -> None:
    with TemporaryDirectory(prefix="formal_revision_") as temp_dir:
        source = _sample_docx(Path(temp_dir) / "source.docx")
        material = analyze_reference_document(source, declared_role="user_draft")
        package = build_task_package(
            mode="revision",
            user_request="修改正式稿",
            school="回归学校",
            major="行政管理",
            document_type="revision",
            materials=[material],
            profile="guokai_default",
            formal_requested=True,
            modifies_existing_formal_doc=True,
        )
        assert "modify_existing_formal_document" in package["unresolved"]["confirmations_required"]


def test_guokai_rule_pack_uses_portable_official_assets() -> None:
    root = Path(__file__).resolve().parents[2]
    pack_root = root / "config" / "rule_packs" / "guokai_guangxi" / "administration_undergrad"
    pack = load_rule_pack(pack_root)
    baseline = Path(pack.profile.official_baseline_docx).resolve()
    assert baseline.is_relative_to(pack_root.resolve())
    assert baseline.name == "（非学位）国家开放大学本科毕业论文排版装订样式.docx"
    manifest = json.loads((pack_root / "official_template_manifest.json").read_text(encoding="utf-8"))
    assert all(not Path(item["path"]).is_absolute() for item in manifest["templates"])
    assert all(len(item["sha256"]) == 64 for item in manifest["templates"])


if __name__ == "__main__":
    test_docx_dual_models_capture_layout_without_body_text()
    test_task_package_keeps_official_layout_and_blocks_unconfirmed_conflicts()
    test_formal_revision_requires_explicit_confirmation()
    test_guokai_rule_pack_uses_portable_official_assets()
    print("test_task_package_word_models: PASS")
