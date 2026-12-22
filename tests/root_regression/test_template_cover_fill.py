"""模板封面回填不得改变合并关系、宽度或段落/单元格属性。"""
from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
import pytest
from src.core.template_cover_fill import fill_cover_table
from src.core.format_contract import build_format_contract, verify_format_contract


def structure(node):
    # 忽略文字和值 run；精确比较表格、合并、宽度、行高、单元格及段落属性。
    return [(element.tag, tuple(sorted(element.attrib.items())))
            for element in node.iter()
            if element.tag not in {qn("w:t"), qn("w:r"), qn("w:rPr")} and
            not any(parent.tag == qn("w:rPr") for parent in element.iterancestors())]


def test_official_cover_values_only():
    root = Path(__file__).resolve().parents[2]
    table = Document(root / "templates/guokaida_template.docx").tables[0]._tbl
    before = deepcopy(table)
    values = {"题目": "桂平市农村公路质量管理测试", "姓名": "测试",
              "学号": "000000", "专业": "土木工程", "指导教师": "教师"}
    result = fill_cover_table(table, values)
    assert structure(result) == structure(before)
    assert structure(table) == structure(before)
    visible = "".join(node.text or "" for node in result.iter(qn("w:t")))
    assert all(value in visible for value in values.values())
    # 页宽外的旧“题目”标签不得再次填入长标题，否则行高撑开封面。
    assert visible.count(values["题目"]) == 1


def test_ambiguous_cover_field_is_blocked():
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "姓名"
    table.cell(1, 0).text = "姓名"
    with pytest.raises(ValueError, match="映射不唯一"):
        fill_cover_table(table._tbl, {"姓名": "测试"})


def test_missing_fields_never_creates_fallback_cover():
    doc = Document()
    table = doc.add_table(rows=1, cols=2)._tbl
    with pytest.raises(ValueError, match="缺少"):
        fill_cover_table(table, {"姓名": "测试"})


def test_contract_accepts_filled_template_and_rejects_nested_cover_changes(tmp_path):
    root = Path(__file__).resolve().parents[2]
    template = root / "templates/guokaida_template.docx"
    contract = build_format_contract(template)
    doc = Document(template)
    table = doc.tables[0]._tbl
    filled = fill_cover_table(table, {"题目": "质量管理研究", "姓名": "测试",
                                    "学号": "000000", "专业": "土木工程", "指导教师": "教师"})
    table.getparent().replace(table, filled)
    target = tmp_path / "filled.docx"
    doc.save(target)
    assert verify_format_contract(target, contract)["passed"]
    # 外层行列和宽度不变，只损坏嵌套表；旧检查曾漏过这种情况。
    nested = next(node for node in filled.iter(qn("w:tbl")) if node is not filled)
    nested.find(qn("w:tblGrid"))[0].set(qn("w:w"), "20")
    doc.save(target)
    assert "cover_template_structure_mismatch" in verify_format_contract(target, contract)["failures"]


def test_contract_rejects_deleted_front_matter_sections(tmp_path):
    root = Path(__file__).resolve().parents[2]
    template = root / "templates/guokaida_template.docx"
    doc = Document(template)
    for paragraph in doc.paragraphs:
        for section in paragraph._p.xpath("./w:pPr/w:sectPr"):
            section.getparent().remove(section)
    target = tmp_path / "missing-sections.docx"
    doc.save(target)
    report = verify_format_contract(target, build_format_contract(template))
    assert any(item.startswith("section_count_too_few") for item in report["failures"])
