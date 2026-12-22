"""仅在内部临时目录验证模板封面回填，不能发布学生论文。"""
from pathlib import Path
import json
import fitz
from docx import Document
from src.core.template_cover_fill import fill_cover_table
from src.core.docx_builder import DocxBuilder
from src.core.dual_render_validator import _wps_export, validate_dual_render
from src.core.rule_packs import load_rule_pack


def main():
    root = Path(__file__).resolve().parents[1]
    target = Path("F:/CodexData/Temp/thesis-template-cover-check")
    target.mkdir(parents=True, exist_ok=True)
    # 对照原件渲染，区分模板自身问题与回填造成的问题。
    for label, template in [
        ("runtime", root / "templates/guokaida_template.docx"),
        ("official", root / "config/rule_packs/guokai_guangxi/administration_undergrad/assets/official/（非学位）国家开放大学本科毕业论文排版装订样式.docx"),
    ]:
        pdf = target / f"{label}.pdf"
        result = _wps_export(template, pdf)
        if result.get("success"):
            with fitz.open(pdf) as rendered:
                print(json.dumps({"source": label, "pages": len(rendered),
                                  "first_pages": [p.get_text() for p in list(rendered)[:2]]}, ensure_ascii=False))
                rendered[0].get_pixmap().save(target / f"{label}.png")
    profile = load_rule_pack(root / "config/rule_packs/guokai_guangxi/civil_engineering_undergrad").profile
    original = Document(root / "templates/guokaida_template.docx")
    table = original.tables[0]._tbl
    table.getparent().replace(table, fill_cover_table(table, {
        "题目": "农村公路提升改造工程施工质量管理研究", "姓名": "测试学生",
        "学号": "0000000000000", "专业": "土木工程", "指导教师": "测试教师"}))
    original.save(target / "fill-only.docx")
    result = _wps_export(target / "fill-only.docx", target / "fill-only.pdf")
    if result.get("success"):
        with fitz.open(target / "fill-only.pdf") as rendered:
            print(json.dumps({"source": "fill-only", "pages": len(rendered), "text": rendered[0].get_text()}, ensure_ascii=False))
    builder = DocxBuilder.create_thesis_builder(profile)
    builder.add_thesis_cover_page(
        title="农村公路提升改造工程施工质量管理研究",
        student_name="测试学生", student_id="0000000000000", major="土木工程",
        advisor="测试教师", advisor_title="讲师", branch_school="广西开放大学",
        college="测试学习中心", learning_center="测试学习中心",
    )
    raw = target / "before-field-update.docx"
    builder.doc.save(raw)
    raw_result = _wps_export(raw, target / "before-field-update.pdf")
    if raw_result.get("success"):
        with fitz.open(target / "before-field-update.pdf") as rendered:
            print(json.dumps({"source": "before-field-update", "pages": len(rendered), "text": rendered[0].get_text()}, ensure_ascii=False))
    source = builder.save_to_path(target / "cover-only-test.docx")
    report = _wps_export(source, target / "cover-only-test.pdf")
    (target / "render_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report.get("success"):
        with fitz.open(target / "cover-only-test.pdf") as doc:
            doc[0].get_pixmap(matrix=fitz.Matrix(1.2, 1.2)).save(target / "page1.png")
            print(json.dumps({"pages": len(doc), "text": doc[0].get_text(),
                              "preview": str(target / "page1.png")}, ensure_ascii=False))
    else:
        print(json.dumps(report, ensure_ascii=False))
    dual = validate_dual_render(source, artifact_dir=target / "dual", require_toc=False,
                               required_texts=["测试学生", "0000000000000", "土木工程", "测试教师"])
    print(json.dumps({"dual_passed": dual["passed"], "failures": dual["failures"],
                      "wps_pages": dual["wps_page_count"], "lo_pages": dual["libreoffice_page_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
