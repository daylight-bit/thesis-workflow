from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn

from src.core.proposal_builder import ProposalBuilder
from src.core.output_organization import publish_official_proposal
from src.core.proposal_identity import resolve_proposal_identity
from src.core.proposal_schedule import build_locked_schedule_policy, validate_locked_schedule_policy
from src.core.proposal_verifier import (
    build_proposal_verification_report,
    extract_approved_proposal_thesis_contract,
    strict_proposal_outline_lines,
    validate_approved_proposal_thesis_contract,
)


SCHEDULE = [
    "第一阶段：2026年7月20日—7月29日。资料收集。",
    "第二阶段：2026年7月30日—8月7日。开题修改。",
    "第三阶段：2026年8月8日—8月17日。论文初稿。",
    "第四阶段：2026年8月18日—8月27日。中期修改。",
    "第五阶段：2026年8月28日—9月5日。终稿验收。",
]


def sample_data() -> dict:
    return {
        "student_id": "2545001202000", "student_name": "测试学生", "major": "行政管理",
        "teacher_name": "李岸", "teacher_title": "讲师",
        "thesis_title": "乡村振兴背景下特色农产品质量安全监管协同机制研究——以北流市荔枝产业为例",
        "topic_confirmed": True, "outline_confirmed": True,
        "approval_note": "回归样本已确认题目和大纲。",
        "is_self_picked": True, "is_practice_related": False,
        "purpose_background": "第一段从公开政策说明研究背景，并明确治理问题形成的制度环境、责任要求和研究边界。" * 3 + "\n第二段围绕真实案例对象说明生产、流通和日常监管中的具体场景及参与主体。" * 3 + "\n第三段从行政管理角度分析部门协同、信息传递、责任落实和问题处置之间的关系。" * 3,
        "purpose_objective": "明确责任主体、运行环节和协同问题，依据公开资料识别具体堵点，并形成与责任主体相对应的改进建议。" * 4,
        "purpose_significance_theory": "补充协同治理在具体产业链中的分析，把制度责任与实际治理环节结合起来。" * 3,
        "purpose_significance_practice": "为责任清单、信息共享、巡查处置和反馈流程设计提供可执行参考。" * 3,
        "research_content": "第一，梳理制度依据和责任主体。\n第二，分析案例运行环节。\n第三，识别协同监管中的具体问题。\n第四，分析问题成因和责任衔接。\n第五，提出对应措施。\n研究重点在于责任衔接和流程落实；研究难点在于公开资料边界。",
        "research_approach": "按照提出问题、制度分析、案例分析、识别成因、形成建议的顺序推进研究，并使问题、成因、措施和责任主体相互对应。" * 3,
        "research_methods": "（1）文献研究法。梳理相关国内研究和理论。\n（2）政策文本分析法。核对法律政策中的职责要求。\n（3）案例分析法。分析真实对象的运行环节。\n（4）归纳分析法。归纳问题、成因与措施。",
        "schedule": SCHEDULE,
        "thesis_outline": "一、绪论\n（一）研究背景与意义\n（二）国内外研究现状\n（三）研究内容与方法\n（四）论文结构安排\n二、制度基础与责任边界\n（一）制度依据\n（二）责任主体\n（三）分析维度\n三、案例运行场景与协同问题\n（一）运行场景\n（二）责任落实\n（三）信息传递\n（四）主要问题\n四、协同机制完善路径\n（一）责任清单\n（二）信息共享\n（三）处置反馈\n（四）监督保障\n五、结论",
    }


def main() -> None:
    locked_schedule = [
        "（1）8月上旬—8月21日：确定选题。",
        "（2）8月下旬—9月22日：收集资料并完成初稿。",
        "（3）9月下旬—10月24日：根据意见修改并完成定稿。",
        "（4）10月下旬—12月6日：配合评审与答辩。",
    ]
    locked_policy = build_locked_schedule_policy(
        locked_schedule,
        authority_id="platform_test_schedule",
        evidence_description="平台老师原始意见截图",
    )
    assert validate_locked_schedule_policy(locked_schedule, locked_policy)["passed"] is True
    assert validate_locked_schedule_policy([*locked_schedule[:-1], "（4）9月5日：自行生成。"], locked_policy)["passed"] is False

    with TemporaryDirectory(prefix="official_proposal_") as temp:
        output = Path(temp) / "开题报告正式版.docx"
        data = sample_data()
        actual = ProposalBuilder().build(data, str(output))
        report = build_proposal_verification_report(actual, metadata=data)
        assert report["overall_result"] == "PASS", report

        approved_contract = extract_approved_proposal_thesis_contract(actual)
        expected_outline = []
        for line in data["thesis_outline"].splitlines():
            if line.startswith(tuple("一二三四五六七八九十")):
                expected_outline.append("1:" + "".join(char for char in line if char.isalnum()))
            elif line.startswith(("（", "(")):
                expected_outline.append("2:" + "".join(char for char in line if char.isalnum()))
        assert approved_contract["thesis_title"] == data["thesis_title"]
        assert approved_contract["normalized_outline"] == expected_outline
        aligned = validate_approved_proposal_thesis_contract(
            actual,
            student_id=data["student_id"],
            student_name=data["student_name"],
            thesis_title=data["thesis_title"],
            outline_headings=expected_outline,
        )
        assert aligned["passed"] is True
        with_third_level = validate_approved_proposal_thesis_contract(
            actual,
            student_id=data["student_id"],
            student_name=data["student_name"],
            thesis_title=data["thesis_title"],
            outline_headings=[*expected_outline, "3:1新增的正文三级标题"],
        )
        assert with_third_level["passed"] is True
        mismatched = validate_approved_proposal_thesis_contract(
            actual,
            student_id=data["student_id"],
            student_name=data["student_name"],
            thesis_title=data["thesis_title"],
            outline_headings=[*expected_outline[:-1], "2:错误标题"],
        )
        assert mismatched["passed"] is False
        assert "proposal_outline_mismatch" in mismatched["failures"]

        document = Document(actual)
        assert len(document.tables[0].rows) == 7
        all_text = "\n".join([p.text for p in document.paragraphs] + [cell.text for row in document.tables[0].rows for cell in row.cells])
        assert "桂平开放大学、学习中心: 贵港开放大学、桂平市学习中心 专业：行政管理" in all_text
        assert "李岸" in all_text and "讲师" in all_text
        for row_index, cell_index in ((0, 1), (0, 3), (1, 1), (1, 3)):
            paragraph = document.tables[0].rows[row_index].cells[cell_index].paragraphs[0]
            assert paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT
            assert paragraph._element.pPr.find(qn("w:ind")) is None
        assert "注：不够可另加附页。" in "\n".join(p.text for p in document.paragraphs)
        assert "见续页" not in document.tables[0].rows[5].cells[0].text
        assert all(item["name"] != "proposal_no_example_location_leak" or item["status"] == "PASS" for item in report["checks"])

        resolved = resolve_proposal_identity({"student_id": "2545001202074", "student_name": "岳河川", "major": "行政管理", "thesis_title": data["thesis_title"]})
        assert resolved["data"]["branch_school"] == "贵港开放大学"
        assert resolved["data"]["learning_center"] == "桂平市学习中心"
        assert resolved["data"]["teacher_name"] == "李岸"
        assert resolved["data"]["teacher_title"] == "讲师"

        blank_doc = Document(actual)
        blank_doc.tables[0].rows[1].cells[1].text = ""
        blank_doc.tables[0].rows[1].cells[3].text = ""
        for paragraph in blank_doc.paragraphs:
            if "桂平开放大学、学习中心" in paragraph.text:
                paragraph.text = "桂平开放大学、学习中心:  专业：行政管理"
        blank_path = Path(temp) / "已知身份字段空白.docx"
        blank_doc.save(blank_path)
        assert build_proposal_verification_report(blank_path, metadata=data)["overall_result"] == "FAIL"

        other_teacher = sample_data()
        other_teacher.update({"student_id": "999", "student_name": "其他学生", "teacher_name": "王老师", "teacher_title": "副教授"})
        other_teacher_path = Path(temp) / "非李岸学生.docx"
        ProposalBuilder().build(other_teacher, str(other_teacher_path))
        other_teacher_text = "\n".join([p.text for p in Document(other_teacher_path).paragraphs] + [cell.text for row in Document(other_teacher_path).tables[0].rows for cell in row.cells])
        assert "李岸" not in other_teacher_text and "王老师" in other_teacher_text

        missing_contract = Path(temp) / "缺合同发布.docx"
        missing_contract.write_bytes(Path(actual).read_bytes())
        try:
            publish_official_proposal(missing_contract, delivery_dir=Path(temp) / "发布目录")
        except RuntimeError as exc:
            assert "禁止发布正式版" in str(exc)
        else:
            raise AssertionError("缺少 delivery_gate_report 时不应发布正式开题报告")

        document.tables[0].rows[5].height = 1
        broken = Path(temp) / "改坏行高.docx"
        document.save(broken)
        assert build_proposal_verification_report(broken, metadata=data)["overall_result"] == "FAIL"

        document = Document(actual)
        for paragraph in document.paragraphs:
            if paragraph.text == "注：不够可另加附页。":
                paragraph._element.getparent().remove(paragraph._element)
                break
        broken_note = Path(temp) / "删除附页提示.docx"
        document.save(broken_note)
        assert build_proposal_verification_report(broken_note, metadata=data)["overall_result"] == "FAIL"

        document = Document(actual)
        document.tables[0].rows[6].cells[0].add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        broken_page_break = Path(temp) / "内容区手工分页.docx"
        document.save(broken_page_break)
        broken_report = build_proposal_verification_report(broken_page_break, metadata=data)
        assert broken_report["overall_result"] == "FAIL"
        assert any(
            item["name"] == "proposal_content_cells_no_manual_page_break" and item["status"] == "FAIL"
            for item in broken_report["checks"]
        )

        sparse_render = {
            "available": True,
            "passed": True,
            "page_metrics": [
                {"page_number": 1, "line_count": 20, "text": data["thesis_outline"]},
                {"page_number": 2, "line_count": 2, "text": "五、结论\n注：不够可另加附页。"},
            ],
        }
        sparse_report = build_proposal_verification_report(actual, metadata=data, render_validation=sparse_render)
        assert sparse_report["overall_result"] == "FAIL"
        assert any(
            item["name"] == "proposal_no_sparse_content_pages" and item["status"] == "FAIL"
            for item in sparse_report["checks"]
        )

        bad_dates = dict(data)
        bad_dates["schedule"] = bad_dates["schedule"][:4]
        assert build_proposal_verification_report(actual, metadata=bad_dates)["overall_result"] == "FAIL"

        bad_methods = dict(data)
        bad_methods["research_methods"] = "（1）文献研究法。\n（2）访谈法。\n（3）案例分析法。\n（4）归纳分析法。"
        assert build_proposal_verification_report(actual, metadata=bad_methods)["overall_result"] == "FAIL"

        bad_outline = dict(data)
        bad_outline["thesis_outline"] = "一、完全不同的论文框架"
        assert build_proposal_verification_report(actual, metadata=bad_outline)["overall_result"] == "FAIL"

        advisor_required = dict(data)
        advisor_required["advisor_required_outline_headings"] = ["五、协同堵点成因分析"]
        advisor_required["advisor_required_logic_terms"] = ["现状", "问题", "成因", "对策"]
        advisor_report = build_proposal_verification_report(actual, metadata=advisor_required)
        assert advisor_report["overall_result"] == "FAIL"
        assert any(
            item["name"] == "proposal_advisor_required_outline_headings" and item["status"] == "FAIL"
            for item in advisor_report["checks"]
        )

        generic_framework = dict(data)
        generic_framework["thesis_outline"] += "\n第一章说明研究背景。"
        generic_report = build_proposal_verification_report(actual, metadata=generic_framework)
        assert generic_report["overall_result"] == "FAIL"
        assert any(
            item["name"] == "proposal_outline_contains_headings_only" and item["status"] == "FAIL"
            for item in generic_report["checks"]
        )
        try:
            strict_proposal_outline_lines(generic_framework["thesis_outline"])
        except Exception as exc:
            assert "不得加入" in str(exc)
        else:
            raise AssertionError("论文框架混入章节说明时必须阻断构建。")


if __name__ == "__main__":
    main()
