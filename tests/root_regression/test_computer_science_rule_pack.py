"""计算机科学与技术规则包与真实项目证据门禁回归。"""

from __future__ import annotations

import json
from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.computer_science_guard import (
    ComputerScienceProjectEvidenceError,
    validate_computer_science_project_evidence,
)
from src.core.final_build_service import flatten_build_metadata
from src.core.guokai_template_policy import file_sha256
from src.core.rule_packs import load_rule_pack, validate_rule_pack_scope
from src.tools.build_portable_package import CONFIG_DIRECTORIES


RULE_PACK_PATH = Path("config/rule_packs/guokai_guangxi/computer_science_undergrad")


def _headings(*, include_data_model: bool = False) -> list[str]:
    result = [
        "绪论",
        "系统需求分析",
        "关键技术介绍",
        "系统总体设计",
        "核心功能实现",
        "系统测试",
        "结论",
    ]
    if include_data_model:
        result.insert(4, "数据库设计")
    return result


def _write_evidence(base: Path, *, data_model_applicable: bool = False) -> dict:
    source = base / "source"
    source.mkdir()
    (source / "main.js").write_text("export const render = () => 'ok';", encoding="utf-8")
    (source / "profile.vue").write_text("<template><main>个人网页</main></template>", encoding="utf-8")
    screenshots = []
    png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL0GQAAAABJRU5ErkJggg==")
    function_diagram = base / "system_function.png"
    function_diagram.write_bytes(png)
    design_artifacts = {
        "system_function_diagram": {
            "path": str(function_diagram),
            "title": "个人网页系统功能结构图",
        },
        "database_tables": [],
    }
    for index in range(1, 4):
        path = base / f"screen_{index}.png"
        path.write_bytes(png)
        screenshots.append({"path": str(path), "module": f"模块{index}"})
    model = {"applicable": False, "reason": "本项目为纯前端个人网页，不持久化业务数据。"}
    if data_model_applicable:
        schema = base / "schema.sql"
        schema.write_text("create table profiles(id integer primary key);", encoding="utf-8")
        model = {"applicable": True, "path": str(schema)}
        er_diagram = base / "system_er.png"
        er_diagram.write_bytes(png)
        design_artifacts.update({
            "er_diagram": {
                "path": str(er_diagram),
                "title": "个人网页系统 E-R 图",
            },
            "database_tables": [
                {
                    "title": "用户资料表结构",
                    "headers": ["字段名", "数据类型", "说明"],
                    "rows": [["id", "integer", "主键"], ["display_name", "varchar", "展示名称"]],
                    "source_path": str(schema),
                }
            ],
        })
    return {
        "project_name": "个人网页设计",
        "project_type": "vue_single_page_application",
        "source_code": [{"path": str(source)}],
        "runtime_screenshots": screenshots,
        "data_model": model,
        "design_artifacts": design_artifacts,
        "core_modules": [
            {
                "name": f"模块{index}",
                "behavior": f"展示模块{index}的真实页面功能",
                "implementation_path": str(source / ("main.js" if index == 1 else "profile.vue")),
                "runtime_screenshot": str(base / f"screen_{index}.png"),
                "test_case_ids": [f"TC-{index:02d}"],
            }
            for index in range(1, 4)
        ],
        "test_cases": [
            {
                "id": f"TC-{index:02d}",
                "module": f"模块{index}",
                "environment": "本地浏览器开发环境",
                "steps": "启动项目并进入对应页面",
                "expected": "页面按设计展示对应内容",
                "actual": "截图所示页面按设计展示对应内容",
                "conclusion": "通过",
            }
            for index in range(1, 4)
        ],
        "security": {
            "no_plaintext_credentials": True,
            "personal_data_desensitized": True,
        },
    }


def test_computer_science_rule_pack_scope_and_portable_inclusion() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    assert rule_pack.profile.name == "guokai_guangxi_computer_science_undergrad"
    assert rule_pack.profile.major_scope_name == "计算机科学与技术"
    assert validate_rule_pack_scope(
        rule_pack,
        school_name="国家开放大学广西分部",
        major_name="计算机科学与技术",
        education_level="本科",
        strict=True,
    )["passed"] is True
    assert "config/rule_packs/guokai_guangxi/computer_science_undergrad" in CONFIG_DIRECTORIES


def test_computer_science_official_baseline_hashes_are_locked() -> None:
    manifest = json.loads((RULE_PACK_PATH / "official_template_manifest.json").read_text(encoding="utf-8"))
    for item in manifest["official_materials"]:
        assert file_sha256(RULE_PACK_PATH / item["file"]) == item["sha256"]


def test_computer_science_build_uses_real_media_and_enables_cross_reference_gate() -> None:
    workflow_source = Path("src/core/workflow.py").read_text(encoding="utf-8")
    final_build_source = Path("src/core/final_build_service.py").read_text(encoding="utf-8")
    assert "def _generate_cs_figures" not in workflow_source
    assert "software_project_evidence" in workflow_source
    assert "系统功能测试记录" in workflow_source
    assert "visual_requirement_plan.get(\"required\", False)" in final_build_source
    assert "validate_rendered_visual_plan" in final_build_source


def test_computer_science_project_evidence_blocks_missing_or_fabricated_system() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    try:
        validate_computer_science_project_evidence(
            evidence={},
            headings=_headings(),
            body_text="个人网页设计的系统实现内容。",
            thesis_title="基于Vue.js的个人网页设计与实现",
            policy=rule_pack.constraints["computer_science_project_policy"],
        )
    except ComputerScienceProjectEvidenceError as exc:
        assert "software_project_evidence" in str(exc)
    else:
        raise AssertionError("无项目证据时必须阻断系统设计与实现论文")


def test_computer_science_project_evidence_passes_real_local_artifacts() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    with TemporaryDirectory(prefix="computer_science_project_") as temp_dir:
        evidence = _write_evidence(Path(temp_dir))
        flattened = flatten_build_metadata(
            {
                "student": {"major": "计算机科学与技术", "level": "本科"},
                "thesis": {"title": "基于Vue.js的个人网页设计与实现"},
                "software_project_evidence": evidence,
            },
            rule_pack,
        )
        assert flattened["software_project_evidence"] == evidence
        report = validate_computer_science_project_evidence(
            evidence=flattened["software_project_evidence"],
            headings=_headings(),
            body_text="个人网页设计以Vue组件实现页面展示、导航和联系信息，并在本地浏览器中完成系统测试。",
            thesis_title="基于Vue.js的个人网页设计与实现",
            policy=rule_pack.constraints["computer_science_project_policy"],
        )
        assert report["passed"] is True
        assert report["core_module_count"] == 3
        assert report["data_model"]["applicable"] is False
        assert report["design_artifacts"]["system_function_diagram"]["title"] == "个人网页系统功能结构图"


def test_computer_science_database_project_requires_real_er_and_table() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    with TemporaryDirectory(prefix="computer_science_database_") as temp_dir:
        evidence = _write_evidence(Path(temp_dir), data_model_applicable=True)
        report = validate_computer_science_project_evidence(
            evidence=evidence,
            headings=_headings(include_data_model=True),
            body_text="个人网页设计包含用户资料数据模型，并依据真实结构完成数据库设计和系统测试。",
            thesis_title="基于Vue.js的个人网页设计与实现",
            policy=rule_pack.constraints["computer_science_project_policy"],
        )
        assert report["passed"] is True
        assert report["data_model"]["applicable"] is True
        assert report["design_artifacts"]["er_diagram"]["title"] == "个人网页系统 E-R 图"
        assert len(report["design_artifacts"]["database_tables"]) == 1


def test_computer_science_project_evidence_blocks_missing_engineering_chain_and_secret() -> None:
    rule_pack = load_rule_pack(RULE_PACK_PATH)
    with TemporaryDirectory(prefix="computer_science_project_") as temp_dir:
        evidence = _write_evidence(Path(temp_dir))
        try:
            validate_computer_science_project_evidence(
                evidence=evidence,
                headings=["绪论", "系统需求分析", "系统总体设计", "核心功能实现", "系统测试", "结论"],
                body_text="个人网页设计的代码示例：const token = 'very-secret-token';",
                thesis_title="基于Vue.js的个人网页设计与实现",
                policy=rule_pack.constraints["computer_science_project_policy"],
            )
        except ComputerScienceProjectEvidenceError as exc:
            assert "关键技术" in str(exc)
        else:
            raise AssertionError("缺少关键技术章节时必须阻断")

        try:
            validate_computer_science_project_evidence(
                evidence=evidence,
                headings=_headings(),
                body_text="个人网页设计的代码示例：const token = 'very-secret-token';",
                thesis_title="基于Vue.js的个人网页设计与实现",
                policy=rule_pack.constraints["computer_science_project_policy"],
            )
        except ComputerScienceProjectEvidenceError as exc:
            assert "明文口令、令牌或密钥" in str(exc)
        else:
            raise AssertionError("明文令牌示例必须阻断")


if __name__ == "__main__":
    test_computer_science_rule_pack_scope_and_portable_inclusion()
    test_computer_science_official_baseline_hashes_are_locked()
    test_computer_science_build_uses_real_media_and_enables_cross_reference_gate()
    test_computer_science_project_evidence_blocks_missing_or_fabricated_system()
    test_computer_science_project_evidence_passes_real_local_artifacts()
    test_computer_science_database_project_requires_real_er_and_table()
    test_computer_science_project_evidence_blocks_missing_engineering_chain_and_secret()
    print("test_computer_science_rule_pack: PASS")
