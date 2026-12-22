"""外发包正式支持专业清单与打包阻断回归。"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory

from _bootstrap import ensure_repo_root_on_path

ROOT = ensure_repo_root_on_path()

from src.core.portable_governance import PortableGovernanceError
from src.core.supported_majors import (
    resolve_supported_major,
    validate_supported_major_catalog,
)
from src.tools.build_portable_package import CONFIG_DIRECTORIES, build_portable_package


IMAGE_REQUIRED_MAJORS = {
    "行政管理",
    "护理学",
    "计算机科学与技术",
    "法学",
    "汉语言文学（师范方向）",
    "水利水电工程",
}


def _copy_support_config(destination: Path) -> None:
    config = destination / "config"
    config.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "config" / "supported_majors.json", config / "supported_majors.json")
    shutil.copytree(
        ROOT / "config" / "rule_packs",
        config / "rule_packs",
        dirs_exist_ok=True,
    )
    for path in (config / "rule_packs").rglob("*"):
        path.chmod(stat.S_IWRITE)


def test_image_required_majors_have_formal_complete_rule_packs() -> None:
    report = validate_supported_major_catalog(ROOT)
    assert report["passed"] is True, report["failures"]
    names = {item["display_name"] for item in report["supported_majors"]}
    assert IMAGE_REQUIRED_MAJORS <= names
    # 已登记工商管理；会计学仍由专门用例验证正式构建禁用。
    assert names == {"会计学", "行政管理", "护理学", "计算机科学与技术", "法学",
                     "汉语言文学（师范方向）", "土木工程", "工程管理", "水利水电工程", "工商管理"}
    assert report["formal_major_count"] == 10
    for item in report["supported_majors"]:
        assert item["passed"] is True
        assert item["strict_scope_match"] is True
        assert item["portable_required"] is True


def test_chinese_literature_teacher_direction_aliases_route_to_one_pack() -> None:
    expected = "config/rule_packs/guokai_guangxi/chinese_literature_undergrad"
    for name in ("汉语言文学（师范方向）", "汉语言文学(师范方向)", "汉语言文学"):
        resolved = resolve_supported_major(name, repo_root=ROOT)
        assert resolved["rule_pack"] == expected

def test_accounting_routes_for_content_but_not_formal_build_until_template_is_ready() -> None:
    resolved = resolve_supported_major("会计", repo_root=ROOT, purpose="content")
    assert resolved["major_id"] == "accounting"
    try:
        resolve_supported_major("会计学", repo_root=ROOT, purpose="formal_build")
    except Exception as exc:
        assert "模板" in str(exc)
    else:
        raise AssertionError("会计专用官方模板未登记时不应放行正式构建")


def test_catalog_rule_pack_directories_match_portable_copy_list() -> None:
    report = validate_supported_major_catalog(ROOT)
    catalog_paths = {item["rule_pack"] for item in report["supported_majors"]}
    assert catalog_paths == {item.replace("\\", "/") for item in CONFIG_DIRECTORIES}


def test_missing_required_major_blocks_package_build() -> None:
    with TemporaryDirectory(prefix="portable_major_missing_") as temp_dir:
        source = Path(temp_dir) / "source"
        destination = Path(temp_dir) / "release"
        _copy_support_config(source)
        shutil.rmtree(source / "config" / "rule_packs" / "guokai_guangxi" / "nursing_undergrad")
        try:
            build_portable_package(source_root=source, destination=destination)
        except PortableGovernanceError as exc:
            assert "nursing" in str(exc) or "护理" in str(exc)
        else:
            raise AssertionError("缺少护理学正式规则包时仍然生成了外发包")


def test_trellis_observation_directory_cannot_be_promoted_as_formal_pack() -> None:
    with TemporaryDirectory(prefix="portable_trellis_reject_") as temp_dir:
        source = Path(temp_dir) / "source"
        _copy_support_config(source)
        catalog_path = source / "config" / "supported_majors.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        catalog["majors"][0]["rule_pack"] = "config/rule_packs/trellis_generated/administration"
        catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        report = validate_supported_major_catalog(source)
        assert report["passed"] is False
        assert any("observational_rule_pack_not_formal" in item for item in report["failures"])
