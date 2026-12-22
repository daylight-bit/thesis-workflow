"""行政管理论文大纲门禁回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.outline_policy import OutlinePolicyError, validate_outline_contract


TITLE = "乡村振兴背景下高标准农田建后管护协同机制研究——以南宁市隆安县为例"
POLICY = {
    "standard_intro_subheadings": ["研究背景与意义", "国内外研究现状", "研究内容与方法", "论文结构安排"],
    "min_second_level_per_case_chapter": 3,
    "max_second_level_per_chapter": 4,
}
VALID_OUTLINE = [
    "1:绪论", "2:研究背景与意义", "2:国内外研究现状", "2:研究内容与方法", "2:论文结构安排",
    "1:高标准农田建后管护的制度基础", "2:建设移交要求", "2:管护责任边界", "2:协同治理逻辑",
    "1:隆安县高标准农田建后管护运行现状与问题", "2:项目移交", "2:设施维护", "2:资金保障", "2:巡查反馈",
    "1:隆安县高标准农田建后管护协同机制完善", "2:责任清单", "2:部门联动", "2:资金监督",
    "1:结论",
]


def test_standard_intro_and_case_specific_chapters_pass() -> None:
    report = validate_outline_contract(VALID_OUTLINE, thesis_title=TITLE, policy=POLICY)
    assert report["passed"] is True
    assert report["second_level_counts"] == [4, 3, 4, 3, 0]


def test_case_suffix_in_intro_is_rejected() -> None:
    invalid = [*VALID_OUTLINE]
    invalid[0] = "1:绪论隆安县高标准农田建后管护协同的研究背景与研究设计"
    try:
        validate_outline_contract(invalid, thesis_title=TITLE, policy=POLICY)
    except OutlinePolicyError as exc:
        assert "第一章" in str(exc)
        return
    raise AssertionError("案例化绪论标题必须被阻断")


def test_nonstandard_intro_subheadings_are_rejected() -> None:
    invalid = [*VALID_OUTLINE]
    invalid[1] = "2:隆安县高标准农田建设与建后管护的现实场景"
    try:
        validate_outline_contract(invalid, thesis_title=TITLE, policy=POLICY)
    except OutlinePolicyError as exc:
        assert "绪论" in str(exc)
        return
    raise AssertionError("非标准绪论二级标题必须被阻断")


def test_excessive_second_level_headings_are_rejected() -> None:
    invalid = [*VALID_OUTLINE]
    insert_at = invalid.index("1:隆安县高标准农田建后管护协同机制完善") + 4
    invalid.insert(insert_at, "2:协同评估")
    invalid.insert(insert_at, "2:信息共享")
    try:
        validate_outline_contract(invalid, thesis_title=TITLE, policy=POLICY)
    except OutlinePolicyError as exc:
        assert "二级标题" in str(exc)
        return
    raise AssertionError("超过四个二级标题必须被阻断")


if __name__ == "__main__":
    test_standard_intro_and_case_specific_chapters_pass()
    test_case_suffix_in_intro_is_rejected()
    test_nonstandard_intro_subheadings_are_rejected()
    test_excessive_second_level_headings_are_rejected()
    print("test_outline_policy: PASS")
