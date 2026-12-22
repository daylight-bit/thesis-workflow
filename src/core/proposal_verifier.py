"""广西开放大学开题报告的官方基线、内容和交付前验收。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Mapping

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

from .proposal_identity import resolve_proposal_identity
from .proposal_schedule import validate_locked_schedule_policy
from .task_contract import validate_task_contract


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_PROPOSAL_TEMPLATE = PROJECT_ROOT / "templates" / "guangxi_open_university_proposal_official_baseline.docx"
OFFICIAL_TEMPLATE_SHA256 = "742486e23066d777b20e606458943b5f4a2ce902b98f26b773182c8df5a5cc08"
# 当前档案中的桂平开放大学、贵港开放大学和桂平市学习中心都是正确值，
# 不能再作为历史示例清除。这里只保留已经确认不属于当前档案的旧值。
FORBIDDEN_EXAMPLE_LOCATIONS = ("贵港市学习中心",)
FIXED_SCHEDULE_DATES = (
    "2026年7月20日—7月29日", "2026年7月30日—8月7日", "2026年8月8日—8月17日",
    "2026年8月18日—8月27日", "2026年8月28日—9月5日",
)
PROPOSAL_OUTLINE_HEADING_PATTERN = re.compile(
    r"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)\S+"
)

# 刘舒静老师对护理学开题报告的核心要求：开题是“拟开展的计划”，
# 不能把尚未取得的调查资料写成已经证实的不足或结果。该门禁只对护理学启用，
# 防止把护理意见误套到行政管理等其他专业。
NURSING_PRESET_CONCLUSION_PATTERNS = (
    re.compile(r"(?:调查结果|研究结果|现状)显示"),
    re.compile(r"发现[^。；\n]{0,40}(?:不足|不够|不清|不完善|脱节|缺少|缺乏)"),
    re.compile(r"(?:找出|归纳|指出)[^。；\n]{0,40}(?:不足|不够|不清|不完善|脱节|缺少|缺乏)"),
    re.compile(r"分析[^。；\n]{0,45}(?:不足|不够|不清|不完善|脱节|缺少|缺乏)"),
)


class ProposalVerificationError(RuntimeError):
    """开题报告不符合交付要求。"""


def _compact(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _cell_text(row: Any, index: int) -> str:
    return str(row.cells[index].text or "") if len(row.cells) > index else ""


def _row_height(row: Any) -> tuple[str, str]:
    tr_pr = row._tr.find(qn("w:trPr"))
    height = tr_pr.find(qn("w:trHeight")) if tr_pr is not None else None
    return ((height.get(qn("w:val")) if height is not None else ""), (height.get(qn("w:hRule")) if height is not None else ""))


def _has_cant_split(row: Any) -> bool:
    tr_pr = row._tr.find(qn("w:trPr"))
    return tr_pr is not None and tr_pr.find(qn("w:cantSplit")) is not None


def _cell_has_manual_page_break(cell: Any) -> bool:
    return any(
        element.get(qn("w:type")) == "page"
        for element in cell._tc.iter(qn("w:br"))
    )


def _cell_has_page_break_before(cell: Any) -> bool:
    return any(True for _ in cell._tc.iter(qn("w:pageBreakBefore")))


def _grid_spans(table: Any) -> list[list[int]]:
    return [[int(cell._tc.tcPr.gridSpan.val) if cell._tc.tcPr.gridSpan is not None else 1 for cell in row.cells] for row in table.rows]


def _identity_value_cells_left_aligned(table: Any) -> bool:
    """身份值必须像指导教师姓名一样无缩进左对齐。"""
    for row_index, cell_index in ((0, 1), (0, 3), (1, 1), (1, 3)):
        paragraphs = table.rows[row_index].cells[cell_index].paragraphs
        if not paragraphs or paragraphs[0].alignment != WD_ALIGN_PARAGRAPH.LEFT:
            return False
        p_pr = paragraphs[0]._element.pPr
        if p_pr is not None and p_pr.find(qn("w:ind")) is not None:
            return False
    return True


def proposal_template_fingerprint(template_path: str | Path = OFFICIAL_PROPOSAL_TEMPLATE) -> dict[str, Any]:
    """提取允许填值外不应变化的官方主表结构签名。"""
    path = Path(template_path).resolve()
    document = Document(str(path))
    table = document.tables[0]
    section = document.sections[0]
    fixed_text = "\n".join(p.text for p in document.paragraphs)
    payload = {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "table_shape": [len(table.rows), len(table.columns)],
        "grid_spans": _grid_spans(table),
        "row_heights": [_row_height(row) for row in table.rows],
        "labels": [_compact(_cell_text(table.rows[i], 0)) for i in range(5)],
        "page": [section.top_margin, section.bottom_margin, section.left_margin, section.right_margin, section.header_distance, section.footer_distance],
        "note": "注：不够可另加附页。" in fixed_text,
        "title": "本科毕业论文（设计）开题报告" in fixed_text,
    }
    return payload


def _document_outline_lines(document: Document) -> list[str]:
    pattern = re.compile(r"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)")
    result: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text or "\t" in text:
            continue
        if pattern.match(text) and text not in result:
            result.append(text)
    return result


def _expected_outline(metadata: Mapping[str, Any]) -> list[str]:
    path = str(metadata.get("thesis_document_path", "") or "").strip()
    if path and Path(path).exists():
        return _document_outline_lines(Document(path))
    return [line.strip() for line in str(metadata.get("thesis_outline", "") or "").splitlines() if line.strip()]


def _nursing_plan_language_failures(metadata: Mapping[str, Any]) -> list[str]:
    """返回护理开题中把预设问题写成既成结论的字段和片段。"""
    if str(metadata.get("major", "") or "").strip() not in {"护理学", "护理"}:
        return []
    failures: list[str] = []
    for field in ("purpose_background", "purpose_objective", "research_content", "research_approach"):
        value = str(metadata.get(field, "") or "")
        for pattern in NURSING_PRESET_CONCLUSION_PATTERNS:
            match = pattern.search(value)
            if match:
                failures.append(f"{field}:{match.group(0)}")
                break
    return failures


def strict_proposal_outline_lines(value: Any) -> list[str]:
    """论文框架只能保存目录标题，禁止混入章节说明或套话。"""
    lines = [line.strip() for line in str(value or "").splitlines() if line.strip()]
    if not lines:
        raise ProposalVerificationError("论文框架不能为空，必须逐行列出论文目录标题。")
    invalid = [line for line in lines if not PROPOSAL_OUTLINE_HEADING_PATTERN.fullmatch(line)]
    if invalid:
        preview = "；".join(invalid[:2])
        raise ProposalVerificationError(
            "论文框架只能包含与论文目录逐行对应的一级、二级标题，"
            f"不得加入章节解释或空泛套话：{preview}"
        )
    return lines


def _normalized_outline_heading(level: int, title: str) -> str:
    compact = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(title or ""))
    return f"{int(level)}:{compact}" if compact else ""


def extract_approved_proposal_thesis_contract(proposal_path: str | Path) -> dict[str, Any]:
    """从已通过开题报告中提取学生、题目和逐级论文框架。"""
    path = Path(proposal_path).expanduser().resolve()
    if not path.exists() or path.suffix.lower() != ".docx":
        raise ProposalVerificationError(f"已通过开题报告不存在：{path}")
    document = Document(str(path))
    if not document.tables:
        raise ProposalVerificationError("已通过开题报告缺少身份与题目主表。")

    table = document.tables[0]
    student_id = _cell_text(table.rows[0], 1).strip() if len(table.rows) > 0 else ""
    student_name = _cell_text(table.rows[0], 3).strip() if len(table.rows) > 0 else ""
    thesis_title = _cell_text(table.rows[2], 1).strip() if len(table.rows) > 2 else ""

    lines: list[str] = []
    seen_cells: set[object] = set()
    for row in table.rows:
        for cell in row.cells:
            cell_key = cell._tc
            if cell_key in seen_cells:
                continue
            seen_cells.add(cell_key)
            lines.extend(line.strip() for line in str(cell.text or "").splitlines() if line.strip())

    framework_index = next(
        (index for index, line in enumerate(lines) if _compact(line) in {"四、论文框架", "四论文框架", "论文框架"}),
        -1,
    )
    outline_lines: list[str] = []
    normalized_outline: list[str] = []
    if framework_index >= 0:
        for line in lines[framework_index + 1:]:
            if re.match(r"^[一二三四五六七八九十]+、", line):
                outline_lines.append(line)
                normalized_outline.append(_normalized_outline_heading(1, line))
            elif re.match(r"^[（(][一二三四五六七八九十]+[）)]", line):
                outline_lines.append(line)
                normalized_outline.append(_normalized_outline_heading(2, line))

    return {
        "schema_version": 1,
        "proposal_path": str(path),
        "student_id": student_id,
        "student_name": student_name,
        "thesis_title": thesis_title,
        "outline_lines": outline_lines,
        "normalized_outline": [item for item in normalized_outline if item],
    }


def validate_approved_proposal_thesis_contract(
    proposal_path: str | Path,
    *,
    student_id: str,
    student_name: str,
    thesis_title: str,
    outline_headings: list[str],
) -> dict[str, Any]:
    """老师已通过时，仍须证明论文与该开题报告逐字段、逐标题一致。"""
    contract = extract_approved_proposal_thesis_contract(proposal_path)
    expected_outline = [
        _normalized_outline_heading(int(level), title)
        for raw in outline_headings
        for level, separator, title in [str(raw or "").partition(":")]
        if separator and level in {"1", "2"}
    ]
    failures: list[str] = []
    if contract["student_id"] != str(student_id or "").strip():
        failures.append("student_id_mismatch")
    if contract["student_name"] != str(student_name or "").strip():
        failures.append("student_name_mismatch")
    if _compact(contract["thesis_title"]) != _compact(thesis_title):
        failures.append("thesis_title_mismatch")
    if not contract["normalized_outline"]:
        failures.append("proposal_outline_missing")
    elif contract["normalized_outline"] != expected_outline:
        failures.append("proposal_outline_mismatch")
    return {
        **contract,
        "passed": not failures,
        "failures": failures,
        "expected_outline": expected_outline,
    }


def build_proposal_verification_report(
    proposal_path: str | Path,
    *,
    metadata: Mapping[str, Any] | None = None,
    render_validation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    path = Path(proposal_path).expanduser().resolve()
    metadata = dict(metadata or {})
    formal = str(metadata.get("delivery_mode", "formal") or "formal").strip().lower() != "draft"
    identity_resolution = dict(metadata.get("identity_resolution_report", {}) or {})
    if not identity_resolution:
        identity_resolution = dict(resolve_proposal_identity(metadata)["report"])
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    def check(name: str, passed: bool, message: str) -> None:
        checks.append({"name": name, "status": "PASS" if passed else "FAIL", "message": message})

    check("proposal_document_exists", path.exists() and path.suffix.lower() == ".docx", "开题报告 Word 存在。")
    if not path.exists() or path.suffix.lower() != ".docx":
        return {"overall_result": "FAIL", "checks": checks, "warnings": warnings}
    if not OFFICIAL_PROPOSAL_TEMPLATE.exists():
        check("official_template_exists", False, "官方开题报告基线不存在。")
        return {"overall_result": "FAIL", "checks": checks, "warnings": warnings}
    current_template_hash = hashlib.sha256(OFFICIAL_PROPOSAL_TEMPLATE.read_bytes()).hexdigest()
    check("official_template_integrity", current_template_hash == OFFICIAL_TEMPLATE_SHA256, "官方基线模板指纹必须未发生变化；变更后须重新核对并更新回归样本。")

    document = Document(str(path))
    table = document.tables[0] if document.tables else None
    baseline = proposal_template_fingerprint()
    check("proposal_table_shape", bool(table) and [len(table.rows), len(table.columns)] == baseline["table_shape"], "主表必须保持官方 7×4 结构。")
    if table is None:
        return {"overall_result": "FAIL", "checks": checks, "warnings": warnings}
    check("proposal_table_merge_fingerprint", _grid_spans(table) == baseline["grid_spans"], "主表合并单元格必须与官方基线一致。")
    baseline_heights = baseline["row_heights"]
    info_rows_match = all(
        _row_height(table.rows[index])[0] == baseline_heights[index][0]
        and _row_height(table.rows[index])[1] == "atLeast"
        for index in range(5)
    )
    check("proposal_info_row_height_fingerprint", info_rows_match, "顶部五行须保持官方高度并采用 WPS 兼容的最小高度规则。")
    check("proposal_content_rows_auto_height", all(_row_height(table.rows[index])[0] == "" for index in (5, 6)), "两块内容大行必须使用自动高度，避免内容截断。")
    check("proposal_rows_allow_page_split", not any(_has_cant_split(row) for row in table.rows), "表格行必须允许跨页，避免 WPS 留出大块空白。")
    content_cells = [table.rows[index].cells[0] for index in (5, 6)]
    check("proposal_content_cells_no_manual_page_break", not any(_cell_has_manual_page_break(cell) for cell in content_cells), "两块内容区不得插入手工分页符，避免 WPS 将整行推到下一页。")
    check("proposal_content_cells_no_page_break_before", not any(_cell_has_page_break_before(cell) for cell in content_cells), "两块内容区不得设置段前分页，避免 WPS 产生大面积空白。")
    section = document.sections[0]
    actual_page = [section.top_margin, section.bottom_margin, section.left_margin, section.right_margin, section.header_distance, section.footer_distance]
    check("proposal_page_fingerprint", actual_page == baseline["page"], "页边距、页眉和页脚距离必须与官方模板一致。")

    top_paragraphs = list(document.paragraphs)
    # 可选文献附页位于原有四个段落之后，不改变官方顶部版式。
    references = list(metadata.get("references", []) or [])
    if references:
        appendix = top_paragraphs[4:]
        appendix_valid = (
            len(appendix) == len(references) + 1
            and appendix[0].text.strip() == "参考文献"
            and appendix[0].paragraph_format.page_break_before is True
            and all(p.text == f"[{i}] {ref.strip()}" for i, (p, ref) in enumerate(zip(appendix[1:], references), 1))
        )
        check("proposal_reference_appendix_complete", appendix_valid, "参考文献附页须与输入逐条一致并另起一页。")
        format_valid = bool(appendix_valid) and all(
            p.paragraph_format.left_indent is not None
            and p.paragraph_format.left_indent > 0
            and p.paragraph_format.first_line_indent == -p.paragraph_format.left_indent
            and p.paragraph_format.line_spacing == 1.5
            and all(r.font.size is not None and r.font.size.pt == 12
                    and r.font.name == "宋体"
                    and r._element.get_or_add_rPr().find(qn("w:vertAlign")) is not None
                    and r._element.get_or_add_rPr().find(qn("w:vertAlign")).get(qn("w:val")) == "baseline"
                    for r in p.runs if r.text)
            for p in appendix[1:]
        )
        check("proposal_reference_appendix_format", format_valid, "参考文献须使用宋体小四、正常基线和统一悬挂缩进。")
        top_paragraphs = top_paragraphs[:4]
    blank_top_paragraphs = [index for index, paragraph in enumerate(top_paragraphs) if not paragraph.text.strip()]
    check("proposal_no_top_spacer_paragraph", not blank_top_paragraphs, "顶部机构栏与主表之间不得残留空白占位段落。")
    check(
        "proposal_approved_sample_top_layout",
        len(top_paragraphs) == 4
        and top_paragraphs[0].text.strip() == "广 西 开 放 大 学"
        and top_paragraphs[1].text.strip() == "本科毕业论文（设计）开题报告"
        and top_paragraphs[-1].text.strip() == "注：不够可另加附页。",
        "顶部标题、机构栏、主表和附页提示的衔接必须与两份手工修正版一致。",
    )

    text = "\n".join([item.text for item in document.paragraphs] + [cell.text for row in table.rows for cell in row.cells])
    compact = _compact(text)
    labels = ("学号", "姓名", "指导教师姓名", "职称", "论文(设计)题目", "题目来源", "是否来自学生的岗位实践")
    check("proposal_required_labels", all(_compact(label) in compact for label in labels), "官方字段和勾选提示必须保留。")
    check("proposal_note_retained", "注：不够可另加附页。" in text, "必须保留“注：不够可另加附页。”")
    first_content = _cell_text(table.rows[5], 0)
    second_content = _cell_text(table.rows[6], 0)
    if references:
        cited = {int(value) for value in re.findall(r"\[(\d+)\]", first_content + second_content)}
        check("proposal_reference_citations", cited == set(range(1, len(references) + 1)),
              "正文引用编号须与参考文献逐条对应，不得缺引或越界。")
    main_exact_values = [
        str(metadata.get(key, "") or "")
        for key in ("purpose_background", "purpose_objective", "purpose_significance_theory", "purpose_significance_practice", "research_content")
    ]
    second_exact_values = [str(metadata.get(key, "") or "") for key in ("research_approach", "research_methods", "thesis_outline")]
    second_exact_values.extend(str(item) for item in metadata.get("schedule", []) or [])
    check("proposal_main_cell_one_complete", all(not value.strip() or _compact(value) in _compact(first_content) for value in main_exact_values), "背景、目的、意义和研究内容必须完整写入主表第一内容区。")
    check("proposal_main_cell_two_complete", all(not value.strip() or _compact(value) in _compact(second_content) for value in second_exact_values), "基本思路、研究方法、进度和论文框架必须完整写入主表第二内容区。")
    check("proposal_no_summary_only_delivery", "见续页" not in first_content + second_content, "主表不得只写摘要或“见续页”后留下大面积空白。")

    title = str(metadata.get("thesis_title", "") or "").strip()
    check("proposal_title_matches_metadata", (not title) or title in text, "开题题目必须与元数据一致。")
    if title and len(re.sub(r"\s+", "", title)) > 25:
        warnings.append("已确认题目超长，待老师确认")
    for key in ("student_id", "student_name", "major"):
        expected = str(metadata.get(key, "") or "").strip()
        check(f"proposal_{key}_matches_metadata", (not expected) or expected in text, f"{key} 必须与真实学生信息一致。")
    resolved_identity = dict(identity_resolution.get("resolved_identity", {}) or {})
    for key in ("branch_school", "learning_center", "teacher_name", "teacher_title"):
        expected = str(resolved_identity.get(key) or metadata.get(key, "") or "").strip()
        check(
            f"proposal_{key}_displayed",
            bool(expected) and expected in text if formal else (not expected or expected in text),
            f"正式版必须显示已解析的 {key}，未知字段只能留在隐藏草稿。",
        )
    expected_header = str(resolved_identity.get("proposal_header") or metadata.get("proposal_header", "") or "").strip()
    check("proposal_identity_header_exact", bool(expected_header) and _compact(expected_header) in compact, "顶部机构、学习中心和专业栏必须与当前身份档案完全一致。")
    check("proposal_identity_formal_eligible", (not formal) or bool(identity_resolution.get("formal_eligible", False)), "正式版身份解析必须完整且无冲突。")
    check(
        "proposal_identity_values_left_aligned",
        _identity_value_cells_left_aligned(table),
        "学号、姓名、指导教师和职称值必须在各自单元格内无缩进左对齐。",
    )
    contract_validation = validate_task_contract(dict(metadata.get("task_contract", {}) or {}), metadata)
    check("proposal_task_contract_valid", (not formal) or bool(contract_validation.get("passed", False)), "正式版必须存在未被篡改且与 Word 身份字段一致的任务合同。")
    check("proposal_topic_source_checked", _cell_text(table.rows[3], 1).count("☑") == 1, "题目来源必须且只能勾选一项。")
    check("proposal_practice_checked", _cell_text(table.rows[4], 1).count("☑") == 1, "岗位实践必须且只能勾选一项。")

    required_content = ("选题背景", "研究目的", "理论意义", "实践意义", "研究内容", "研究重点", "研究难点", "基本思路", "研究方法", "论文工作进度安排", "论文框架")
    check("proposal_required_content_sections", all(term in text for term in required_content), "续页必须包含全部规定栏目。")
    nursing_plan_failures = _nursing_plan_language_failures(metadata)
    check(
        "proposal_nursing_plan_language",
        not nursing_plan_failures,
        "护理学开题只能使用计划性、中性表述，不得预设调查结论：" + "；".join(nursing_plan_failures[:3]),
    )
    if str(metadata.get("major", "") or "").strip() in {"护理学", "护理"}:
        outline_for_nursing = [line.strip() for line in str(metadata.get("thesis_outline", "") or "").splitlines()]
        check(
            "proposal_nursing_no_intro_structure_heading",
            not any(_compact(line) in {"（四）论文结构安排", "(四)论文结构安排"} for line in outline_for_nursing),
            "刘舒静老师要求护理学非学位开题报告不在绪论中单列“（四）论文结构安排”。",
        )
    background = str(metadata.get("purpose_background", "") or "")
    check("proposal_background_three_paragraphs", len([line for line in background.splitlines() if line.strip()]) >= 3, "选题背景至少应有三个实质段落。")
    methods = str(metadata.get("research_methods", "") or "")
    check("proposal_four_real_methods", len(re.findall(r"（[1-4]）", methods)) >= 4 and "访谈" not in methods and "问卷" not in methods, "必须列明四种实际采用的方法，不得虚写访谈或问卷。")
    schedule_text = "\n".join(str(item) for item in metadata.get("schedule", []) or [])
    schedule_policy = dict(metadata.get("schedule_policy", {}) or {})
    requires_locked_schedule = bool(metadata.get("schedule_evidence_required", False)) or (
        str(metadata.get("major", "") or "").strip() in {"护理学", "护理"}
        and str(metadata.get("teacher_name", "") or "").strip() == "刘舒静"
    )
    check(
        "proposal_school_schedule_lock_required",
        (not requires_locked_schedule)
        or str(schedule_policy.get("mode", "") or "").strip() == "school_evidence_locked",
        "已有学校/导师进度证据时必须绑定锁定进度表，禁止回退为项目默认日期或重新推算日期。",
    )
    if str(schedule_policy.get("mode", "") or "").strip() == "school_evidence_locked":
        locked_schedule = validate_locked_schedule_policy(metadata.get("schedule", []) or [], schedule_policy)
        check(
            "proposal_locked_school_schedule",
            bool(locked_schedule.get("passed", False))
            and all(term in text for term in list(locked_schedule.get("authoritative_schedule", []) or [])),
            "已获学校或导师认可的进度表必须逐字沿用；后续修订不得重新生成时间安排。",
        )
    elif str(schedule_policy.get("mode", "") or "").strip() == "teacher_exact":
        required_terms = [
            str(item or "").strip()
            for item in list(schedule_policy.get("required_terms", []) or [])
            if str(item or "").strip()
        ]
        expected_stage_count = int(schedule_policy.get("stage_count", len(metadata.get("schedule", []) or [])) or 0)
        check(
            "proposal_teacher_schedule",
            expected_stage_count > 0
            and len(list(metadata.get("schedule", []) or [])) == expected_stage_count
            and all(term in schedule_text and term in text for term in required_terms),
            "必须完整保留指导教师明确要求的学校进度安排。",
        )
    elif str(schedule_policy.get("mode", "") or "").strip() == "provisional_relative":
        stages = list(metadata.get("schedule", []) or [])
        check("proposal_provisional_schedule", not requires_locked_schedule
              and len(stages) >= 3 and "以学校" in schedule_text
              and all(str(stage) in text for stage in stages),
              "未取得学校时间表时可使用明确标注以学校通知为准的拟定进度，不得冒充教师确认日期。")
    else:
        check("proposal_fixed_five_stage_schedule", all(date in schedule_text and date in text for date in FIXED_SCHEDULE_DATES), "必须完整保留默认五阶段固定日期。")
    expected_outline = _expected_outline(metadata)
    try:
        strict_proposal_outline_lines(str(metadata.get("thesis_outline", "") or ""))
        outline_lines_only = True
    except ProposalVerificationError:
        outline_lines_only = False
    check(
        "proposal_outline_contains_headings_only",
        outline_lines_only,
        "论文框架只能逐行列出与论文目录一致的一级、二级标题，不得加入章节说明或空泛套话。",
    )
    check("proposal_outline_matches_thesis", bool(expected_outline) and all(item in text for item in expected_outline), "论文框架必须与对应论文目录逐章逐节一致。")
    advisor_required_headings = [
        str(item or "").strip()
        for item in list(metadata.get("advisor_required_outline_headings", []) or [])
        if str(item or "").strip()
    ]
    check(
        "proposal_advisor_required_outline_headings",
        all(_compact(item) in _compact(str(metadata.get("thesis_outline", "") or "")) for item in advisor_required_headings),
        "本次导师明确要求的章节必须完整进入论文框架。",
    )
    advisor_logic_terms = [
        str(item or "").strip()
        for item in list(metadata.get("advisor_required_logic_terms", []) or [])
        if str(item or "").strip()
    ]
    advisor_logic_text = "\n".join(
        str(metadata.get(key, "") or "")
        for key in ("research_content", "research_approach", "thesis_outline")
    )
    check(
        "proposal_advisor_required_logic_chain",
        all(_compact(item) in _compact(advisor_logic_text) for item in advisor_logic_terms),
        "研究内容、基本思路和论文框架必须共同形成导师要求的完整逻辑链。",
    )
    approved_values = {str(resolved_identity.get("branch_school", "") or ""), str(resolved_identity.get("learning_center", "") or "")}
    examples = [item for item in FORBIDDEN_EXAMPLE_LOCATIONS if item in text and item not in approved_values]
    check("proposal_no_example_location_leak", not examples, "不得残留与当前学校档案不一致的历史机构值。")
    # 有来源的引用编号、文献类型标识及访问日期不是占位符。
    unresolved = [token for token in re.findall(r"\{\{[^}]+\}\}|\[[^\]]+\]", text)
                  if not (references and re.fullmatch(r"\[(?:\d+|EB/OL|J|M|S|R|20\d{2}-\d{2}-\d{2})\]", token))]
    check("proposal_no_placeholder", not unresolved, "不得残留占位符。")
    if render_validation is not None:
        available = bool(render_validation.get("available", False))
        passed = bool(render_validation.get("passed", False))
        check("proposal_render_validation", available and passed, "必须完成实际 PDF 渲染且无空白页、溢出或遮挡。")
        page_metrics = list(render_validation.get("page_metrics", []) or [])
        visible_text = "\n".join(str(item.get("text", "") or "") for item in page_metrics if isinstance(item, Mapping))
        sparse_pages = [
            int(item.get("page_number", 0) or 0)
            for item in page_metrics
            if isinstance(item, Mapping) and int(item.get("line_count", 0) or 0) < 3
        ]
        check("proposal_no_sparse_content_pages", not sparse_pages, "实际渲染的每一页必须至少有三行可见内容，禁止只剩一两行文字和大面积空白。")
        note_only_page = any(
            int(item.get("line_count", 0) or 0) <= 1 and "注：不够可另加附页" in str(item.get("text", "") or "")
            for item in page_metrics if isinstance(item, Mapping)
        )
        check("proposal_no_note_only_page", not note_only_page, "附页提示不得单独占用一整页。")
        check("proposal_rendered_outline_complete", bool(visible_text) and all(_compact(item) in _compact(visible_text) for item in expected_outline), "实际 PDF 必须完整显示论文框架的每一章、每一节。")
        check("proposal_rendered_note_visible", "注：不够可另加附页。" in visible_text, "实际 PDF 必须显示官方附页提示。")
    overall = "PASS" if all(item["status"] == "PASS" for item in checks) else "FAIL"
    return {"overall_result": overall, "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "proposal_path": str(path), "official_template_fingerprint": baseline, "checks": checks, "warnings": warnings}


def require_proposal_verification(report: Mapping[str, Any]) -> None:
    failed = [str(item.get("name", "")) for item in report.get("checks", []) if item.get("status") != "PASS"]
    if failed:
        raise ProposalVerificationError("开题报告验收未通过：" + "、".join(failed))
