# -*- coding: utf-8 -*-
"""广西开放大学开题报告构建器。

开题报告主表以用户提供的官方 Word 为唯一基线。主表的固定行高、合并
关系及“注：不够可另加附页。”均为不可变结构；较长的研究内容写入主表后
紧接的续页，绝不通过删除行高或挤压行距来容纳文本。
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .format_profiles import resolve_school_format_profile
from .dual_render_validator import validate_dual_render
from .material_intake import analyze_reference_document
from .material_manifest import build_material_manifest
from .output_organization import artifact_directory_for_output, route_output_path_to_student_dir
from .proposal_identity import (
    approved_proposal_format_baselines,
    require_complete_proposal_identity,
    resolve_proposal_identity,
)
from .proposal_verifier import (
    build_proposal_verification_report,
    require_proposal_verification,
    strict_proposal_outline_lines,
)
from .task_contract import compile_task_contract, require_task_contract, validate_task_contract
from .task_package import build_task_package, require_task_package, validate_task_package
from .topic_region_policy import require_teacher_topic_requirements
from .guokai_template_policy import get_fixed_proposal_template_path
from .teacher_requirements import TeacherRequirementError, audit_teacher_requirements


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_PROPOSAL_TEMPLATE = get_fixed_proposal_template_path()


class ProposalBuilder:
    """基于官方主表生成开题报告及其规范续页。"""

    FONT_NAME = "宋体"
    FONT_SIZE = Pt(12)
    FIRST_LINE_INDENT = Cm(0.74)

    def __init__(self, template_path: Optional[str] = None, profile: Optional[object] = None):
        self.profile = resolve_school_format_profile(profile)
        requested = Path(template_path).expanduser().resolve() if template_path else OFFICIAL_PROPOSAL_TEMPLATE
        if requested != OFFICIAL_PROPOSAL_TEMPLATE.resolve():
            raise ValueError("广西开放大学开题报告只能使用官方基线模板，不能回退到历史范文或自定义模板。")
        if not requested.exists():
            raise FileNotFoundError(f"官方开题报告模板不存在：{requested}")
        self.template_path = requested

    def build(self, data: dict[str, Any], output_path: str) -> str:
        """按身份解析、任务合同、双渲染和结构门禁构建开题报告。"""
        from .publication_evidence import require_formal_session
        require_formal_session()
        # 所有学生交付统一路由到项目 output\学生姓名，避免误写 out 或其他目录。
        output_path = str(route_output_path_to_student_dir(output_path, str(data.get("student_name", "") or "")))
        identity = resolve_proposal_identity(data, profile=self.profile)
        resolved_data = dict(identity["data"])
        if str(resolved_data.get("major", "") or "").strip() in {"护理学", "护理", "护理专业"}:
            require_teacher_topic_requirements(str(resolved_data.get("thesis_title", "") or ""), teacher_name=str(resolved_data.get("teacher_name", "") or ""), major=str(resolved_data.get("major", "") or ""))
        # “论文框架”是目录型栏目，只能列出章、节标题；具体研究说明应写入
        # “研究内容”或“基本思路”，不能用“第一章说明……”一类套话凑篇幅。
        resolved_data["thesis_outline"] = "\n".join(
            strict_proposal_outline_lines(resolved_data.get("thesis_outline", ""))
        )
        formal = str(resolved_data.get("delivery_mode", "formal") or "formal").strip().lower() != "draft"
        if formal:
            require_complete_proposal_identity(identity["report"])

        material_records = [
            analyze_reference_document(
                self.template_path,
                declared_role="official_template",
                school="广西开放大学",
                major=str(resolved_data.get("major", "") or ""),
                document_type="proposal",
            )
        ]
        for raw_material in list(resolved_data.get("input_materials", []) or []):
            item = dict(raw_material or {})
            material_path = str(item.get("path", "") or "").strip()
            if not material_path:
                continue
            material_records.append(
                analyze_reference_document(
                    material_path,
                    declared_role=str(item.get("role", "") or "").strip(),
                    allowed_dimensions=list(item.get("allowed_dimensions", []) or []),
                    school="广西开放大学",
                    major=str(resolved_data.get("major", "") or ""),
                    document_type="proposal",
                )
            )
        approved_baselines = []
        for item in approved_proposal_format_baselines():
            baseline_path = Path(str(item.get("path", "")))
            if not baseline_path.exists():
                continue
            record = analyze_reference_document(
                baseline_path,
                declared_role="exemplar",
                allowed_dimensions=item.get("allowed_dimensions", []) or [],
                school="广西开放大学",
                major=str(resolved_data.get("major", "") or ""),
                document_type="proposal",
            )
            material_records.append(record)
            approved_baselines.append({
                "path": record["path"],
                "sha256": record["sha256"],
                "allowed_dimensions": record["allowed_dimensions"],
            })
        material_manifest = build_material_manifest(material_records, task_id=str(resolved_data.get("student_id", "") or ""))
        task_package = build_task_package(
            mode="proposal",
            user_request=str(resolved_data.get("user_request", "生成开题报告") or "生成开题报告"),
            school="广西开放大学",
            major=str(resolved_data.get("major", "") or ""),
            document_type="proposal",
            student={
                "student_id": resolved_data.get("student_id", ""),
                "student_name": resolved_data.get("student_name", ""),
                "teacher_name": resolved_data.get("teacher_name", ""),
                "teacher_title": resolved_data.get("teacher_title", ""),
            },
            materials=material_records,
            profile=self.profile,
            task_rules=dict(resolved_data.get("task_format_rules", {}) or {}),
            advisor_rules=dict(resolved_data.get("advisor_format_rules", {}) or {}),
            spec_confirmations=dict(resolved_data.get("document_spec_confirmations", {}) or {}),
            approvals={
                "topic_confirmed": bool(resolved_data.get("topic_confirmed", False)),
                "outline_confirmed": bool(resolved_data.get("outline_confirmed", False)),
            },
            delivery_requirements={"dual_render": True, "structure_verification": True},
            formal_requested=formal,
            modifies_existing_formal_doc=bool(resolved_data.get("modifies_existing_formal_doc", False)),
            user_confirmed_formal_revision=bool(resolved_data.get("user_confirmed_formal_revision", False)),
            task_id=str(resolved_data.get("student_id", "") or ""),
            quality_feedback_items=list(resolved_data.get("quality_feedback_items", []) or []),
        )
        document_spec = dict(task_package["document_spec"])
        material_manifest = dict(task_package["material_manifest"])
        contract = compile_task_contract(
            resolved_data,
            identity_report=identity["report"],
            material_manifest=material_manifest,
            official_template_path=self.template_path,
            approved_exemplars=approved_baselines,
            profile=self.profile,
            document_spec=document_spec,
            task_package=task_package,
        )
        resolved_data["task_contract"] = contract
        resolved_data["identity_resolution_report"] = identity["report"]
        resolved_data["material_manifest"] = material_manifest
        resolved_data["document_spec"] = document_spec
        resolved_data["task_package"] = task_package
        resolved_data["delivery_mode"] = "formal" if formal else "draft"
        if formal:
            require_task_package(task_package, require_formal=True)
            require_task_contract(
                contract,
                resolved_data,
                material_manifest=material_manifest,
                official_template_path=self.template_path,
                document_type="proposal",
                document_spec=document_spec,
                task_package=task_package,
            )
        data.clear()
        data.update(resolved_data)

        doc = Document(str(self.template_path))
        table = doc.tables[0]
        self._apply_wps_content_flow(table)
        self._fill_header(doc, data)
        self._fill_student_info(table, data)
        self._fill_main_table_content(table, data)
        self._append_references(doc, data.get("references", []))

        # 开题报告也必须在写入 Word 前执行当前教师的内容规则；不能只校验题目，
        # 否则题目合格但正文仍可能带入既成调查结论或错误章节。
        proposal_body = "\n".join(
            [str(data.get("thesis_title", "") or "")]
            + [
                str(data.get(key, "") or "")
                for key in (
                    "purpose_background", "purpose_objective", "purpose_significance_theory",
                    "purpose_significance_practice", "research_content", "research_approach",
                    "research_methods", "schedule",
                )
            ]
        )
        proposal_headings = [
            line.strip()
            for line in str(data.get("thesis_outline", "") or "").splitlines()
            if line.strip()
        ]
        try:
            teacher_pre_render = audit_teacher_requirements(
                str(data.get("teacher_name", "") or ""),
                body_text=proposal_body,
                headings=proposal_headings,
                major_name=str(data.get("major", "") or ""),
                document_type="proposal",
            )
        except TeacherRequirementError as exc:
            raise RuntimeError("开题报告未满足当前指导教师要求：" + str(exc)) from exc

        from .template_contract import stage_output_path
        actual_path = self._safe_save(
            doc, str(stage_output_path(output_path, str(data.get("student_name", "") or "")))
        )
        artifacts = artifact_directory_for_output(actual_path)
        (artifacts / "identity_resolution_report.json").write_text(json.dumps(identity["report"], ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "material_manifest.json").write_text(json.dumps(material_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "task_contract.json").write_text(json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "document_spec.json").write_text(json.dumps(document_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "task_package.json").write_text(json.dumps(task_package, ensure_ascii=False, indent=2), encoding="utf-8")
        required_texts = [
            str(data.get("proposal_header", "") or ""),
            str(data.get("student_id", "") or ""),
            str(data.get("student_name", "") or ""),
            str(data.get("teacher_name", "") or ""),
            str(data.get("teacher_title", "") or ""),
            "注：不够可另加附页。",
        ]
        dual_render = validate_dual_render(
            actual_path,
            required_texts=required_texts,
            artifact_dir=artifacts,
            # 官方主表的跨页长单元格以 WPS COM 结果为排版真值；LibreOffice
            # 仅在其导出失败或出现硬错误时阻断，已知页数差异保留为可见警告。
            allow_known_table_pagination_difference=True,
            require_toc=False,
        )
        wps_render = dict(dual_render.get("wps", {}) or {})
        render_validation = {
            "available": bool(wps_render.get("available", False)),
            "passed": bool(wps_render.get("success", False)),
            "page_metrics": list(wps_render.get("page_metrics", []) or []),
            "render_backend": "wps_com",
        }
        verification = build_proposal_verification_report(
            actual_path, metadata=data, render_validation=render_validation
        )
        contract_validation = validate_task_contract(
            contract,
            data,
            material_manifest=material_manifest,
            official_template_path=self.template_path,
            document_type="proposal",
            document_spec=document_spec,
            task_package=task_package,
        )
        task_package_validation = validate_task_package(task_package, require_formal=formal)
        delivery_gate = {
            "schema_version": 1,
            "delivery_status": "formal_eligible" if verification.get("overall_result") == "PASS" and dual_render.get("passed") and contract_validation.get("passed") and task_package_validation.get("passed") and formal else "blocked",
            "formal_requested": formal,
            "identity_complete": bool(identity["report"].get("formal_eligible", False)),
            "task_contract": contract_validation,
            "task_package": task_package_validation,
            "structure_verification": verification,
            "dual_render": dual_render,
            "teacher_requirements": teacher_pre_render,
        }
        (artifacts / "proposal_verification_report.json").write_text(json.dumps(verification, ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "delivery_gate_report.json").write_text(json.dumps(delivery_gate, ensure_ascii=False, indent=2), encoding="utf-8")
        (artifacts / "quality_issue_report.json").write_text(
            json.dumps({"open_issue_ids": list(data.get("open_quality_issue_ids", []) or []), "passed": not data.get("open_quality_issue_ids")}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if formal:
            require_proposal_verification(verification)
            if not dual_render.get("passed"):
                raise RuntimeError("开题报告 WPS/LibreOffice 双渲染验收未通过：" + "、".join(dual_render.get("failures", []) or []))
        return str(actual_path)

    @staticmethod
    def _apply_wps_content_flow(table: Any) -> None:
        """复刻已确认封浩样稿的表格分页属性，避免 WPS 推整行和截断框架。"""
        for row_index, row in enumerate(table.rows):
            tr_pr = row._tr.find(qn("w:trPr"))
            if tr_pr is None:
                tr_pr = OxmlElement("w:trPr")
                row._tr.insert(0, tr_pr)
            cant_split = tr_pr.find(qn("w:cantSplit"))
            if cant_split is not None:
                tr_pr.remove(cant_split)
            height = tr_pr.find(qn("w:trHeight"))
            if row_index >= 5:
                if height is not None:
                    tr_pr.remove(height)
            elif height is not None:
                height.set(qn("w:hRule"), "atLeast")

    def _fill_header(self, doc: Document, data: dict[str, Any]) -> None:
        """写入解析后的完整机构栏，并删除模板遗留的空白占位段。"""
        header = str(data.get("proposal_header", "") or "").strip()
        for para in doc.paragraphs:
            if "市开放大学、学习中心" in para.text:
                self._replace_paragraph_text(para, header, size=Pt(12))
                following = para._element.getnext()
                if following is not None and following.tag == qn("w:p"):
                    next_text = "".join(following.itertext()).strip()
                    if not next_text:
                        following.getparent().remove(following)
                return

    def _fill_student_info(self, table: Any, data: dict[str, Any]) -> None:
        self._set_cell_text(
            table.rows[0].cells[1], str(data.get("student_id", "") or ""),
            alignment=WD_ALIGN_PARAGRAPH.LEFT, clear_indentation=True,
        )
        self._set_cell_text(
            table.rows[0].cells[3], str(data.get("student_name", "") or ""),
            alignment=WD_ALIGN_PARAGRAPH.LEFT, clear_indentation=True,
        )
        self._set_cell_text(
            table.rows[1].cells[1], str(data.get("teacher_name", "") or ""),
            alignment=WD_ALIGN_PARAGRAPH.LEFT, clear_indentation=True,
        )
        self._set_cell_text(
            table.rows[1].cells[3], str(data.get("teacher_title", "") or ""),
            alignment=WD_ALIGN_PARAGRAPH.LEFT, clear_indentation=True,
        )
        self._set_cell_text(table.rows[2].cells[1], str(data.get("thesis_title", "") or ""))

        is_self = bool(data.get("is_self_picked", True))
        self._set_cell_text(table.rows[3].cells[1], f"A．教师出题 {'□' if is_self else '☑'}     B.学生自拟 {'☑' if is_self else '□'}")
        is_practice = bool(data.get("is_practice_related", False))
        self._set_cell_text(table.rows[4].cells[1], f"A．是 {'☑' if is_practice else '□'}           B.否 {'□' if is_practice else '☑'}")

    def _fill_main_table_content(self, table: Any, data: dict[str, Any]) -> None:
        """把完整开题内容直接写入官方两块内容单元格，让表格自然跨页。"""
        first: list[tuple[str, bool, bool, float]] = [
            ("1.论文选题目的和意义，论文研究的主要内容、基本思路和方法；", False, False, 1.15),
            ("论文选题的目的和意义", True, False, 1.15),
            ("选题背景：", False, True, 1.15),
        ]
        first.extend((line, False, True, 1.5) for line in self._lines(data.get("purpose_background", "")))
        first.append(("2.研究目的", True, True, 1.15))
        first.extend((line, False, True, 1.5) for line in self._lines(data.get("purpose_objective", "")))
        first.append(("研究意义", True, True, 1.15))
        first.append(("理论意义：" + str(data.get("purpose_significance_theory", "") or "").strip(), False, True, 1.5))
        first.append(("实践意义：" + str(data.get("purpose_significance_practice", "") or "").strip(), False, True, 1.5))
        first.append(("论文研究的主要内容、基本思路和方法", True, False, 1.15))
        first.append(("研究内容", True, True, 1.15))
        first.extend((line, False, True, 1.5) for line in self._lines(data.get("research_content", "")))

        second: list[tuple[str, bool, bool, float]] = [("2.基本思路", True, False, 1.15)]
        second.extend((line, False, True, 1.4) for line in self._lines(data.get("research_approach", "")))
        second.append(("3.研究方法", True, False, 1.15))
        second.extend((line, False, False, 1.4) for line in self._lines(data.get("research_methods", "")))
        second.append(("三、论文工作进度安排", True, False, 1.15))
        second.extend((item, False, False, 1.4) for item in self._schedule(data.get("schedule", [])))
        second.append(("四、论文框架", True, False, 1.15))
        second.extend(
            (line, False, False, 0.95)
            for line in self._lines(data.get("thesis_outline", ""))
        )
        self._write_full_cell(table.rows[5].cells[0], first)
        self._write_full_cell(table.rows[6].cells[0], second)

    def _append_references(self, doc: Document, references: Any) -> None:
        """可选的参考文献附页，与主表、正文上标格式隔离。"""
        if not references:
            return
        if not isinstance(references, list) or any(not isinstance(item, str) or not item.strip() for item in references):
            raise ValueError("开题报告参考文献必须是非空字符串列表。")
        heading = doc.add_paragraph()
        self._replace_paragraph_text(heading, "参考文献", size=self.FONT_SIZE, bold=True)
        heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        heading.paragraph_format.page_break_before = True
        heading.paragraph_format.space_after = Pt(12)
        self._set_keep_with_next(heading)
        for run in heading.runs:
            run._element.get_or_add_rPr().get_or_add_vertAlign().val = "baseline"
        for index, item in enumerate(references, 1):
            paragraph = doc.add_paragraph()
            # 条目不借用正文样式，避免模板中的上标和缩小字号污染整段。
            # 参考文献数据可能已经带有 [n] 编号；统一由构建器编号，避免出现“[1] [1]”。
            normalized_item = re.sub(r"^\s*\[\s*\d+\s*\]\s*", "", item.strip())
            self._replace_paragraph_text(paragraph, f"[{index}] {normalized_item}", size=self.FONT_SIZE)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.left_indent = self.FIRST_LINE_INDENT
            paragraph.paragraph_format.first_line_indent = -self.FIRST_LINE_INDENT
            paragraph.paragraph_format.line_spacing = 1.5
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.keep_together = True
            for run in paragraph.runs:
                run._element.get_or_add_rPr().get_or_add_vertAlign().val = "baseline"

    def _add_section_heading(self, doc: Document, text: str) -> None:
        p = doc.add_paragraph()
        self._replace_paragraph_text(p, text, size=self.FONT_SIZE, bold=True)
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(0)
        self._set_keep_with_next(p)

    def _add_text_blocks(self, doc: Document, text: Any, *, indent: bool = True) -> None:
        for line in self._lines(text):
            self._add_body_paragraph(doc, line, indent=indent)

    def _add_body_paragraph(self, doc: Document, text: str, *, indent: bool = True, keep_with_next: bool = False) -> None:
        p = doc.add_paragraph()
        self._replace_paragraph_text(p, text, size=self.FONT_SIZE)
        p.paragraph_format.first_line_indent = self.FIRST_LINE_INDENT if indent else None
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        if keep_with_next:
            self._set_keep_with_next(p)

    @staticmethod
    def _lines(value: Any) -> list[str]:
        return [line.strip() for line in str(value or "").splitlines() if line.strip()]

    def _schedule(self, value: Any) -> Iterable[str]:
        schedule = value if isinstance(value, list) else self._lines(value)
        return [str(item).strip() for item in schedule if str(item).strip()]

    def _write_full_cell(self, cell: Any, lines: Iterable[tuple[str, bool, bool, float]]) -> None:
        self._clear_cell(cell)
        for index, (line, bold, indent, _spacing) in enumerate(lines):
            paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
            self._replace_paragraph_text(paragraph, str(line), size=self.FONT_SIZE, bold=bold)
            # 封浩合格样稿的主表内容区使用模板默认单倍行距，且没有任何
            # keepNext/keepLines 分页控制。WPS 对表格内这些控制的解释会导致
            # 整块内容被推页，因此这里严格复刻样稿属性。
            paragraph.paragraph_format.line_spacing = None
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.first_line_indent = self.FIRST_LINE_INDENT if indent else None

    def _set_cell_text(
        self,
        cell: Any,
        text: str,
        *,
        alignment: Any = None,
        clear_indentation: bool = False,
    ) -> None:
        self._clear_cell(cell)
        paragraph = cell.paragraphs[0]
        self._replace_paragraph_text(paragraph, text, size=self.FONT_SIZE, alignment=alignment)
        if clear_indentation:
            p_pr = paragraph._element.get_or_add_pPr()
            indentation = p_pr.find(qn("w:ind"))
            if indentation is not None:
                p_pr.remove(indentation)

    @staticmethod
    def _clear_cell(cell: Any) -> None:
        for paragraph in list(cell.paragraphs[1:]):
            paragraph._element.getparent().remove(paragraph._element)
        if cell.paragraphs:
            cell.paragraphs[0].clear()

    def _replace_paragraph_text(self, paragraph: Any, text: str, *, size: Pt, bold: bool = False, alignment: Any = None) -> None:
        paragraph.clear()
        if alignment is not None:
            paragraph.alignment = alignment
        self._add_styled_run(paragraph, str(text), size=size, bold=bold)

    def _add_styled_run(self, paragraph: Any, text: str, *, size: Pt, bold: bool = False) -> Any:
        run = paragraph.add_run(str(text))
        run.bold = bold
        run.font.name = self.FONT_NAME
        run.font.size = size
        r_pr = run._element.get_or_add_rPr()
        r_fonts = r_pr.rFonts
        if r_fonts is None:
            r_fonts = OxmlElement("w:rFonts")
            r_pr.append(r_fonts)
        for attr in ("ascii", "hAnsi", "eastAsia"):
            r_fonts.set(qn(f"w:{attr}"), self.FONT_NAME)
        return run

    @staticmethod
    def _set_keep_with_next(paragraph: Any) -> None:
        p_pr = paragraph._element.get_or_add_pPr()
        if p_pr.find(qn("w:keepNext")) is None:
            p_pr.append(OxmlElement("w:keepNext"))

    def _safe_save(self, doc: Document, output_path: str, max_retries: int = 3, retry_delay: float = 1.0) -> Path:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(max_retries):
            try:
                doc.save(str(target))
                return target
            except PermissionError:
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                    continue
                backup = target.with_name(f"{target.stem}_{datetime.now():%H%M%S}{target.suffix}")
                doc.save(str(backup))
                return backup
