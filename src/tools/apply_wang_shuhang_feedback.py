"""LEGACY ONLY：历史硬编码脚本，不得作为正式交付入口。

正式修订必须使用 src/tools/run_safe_revision.py，并通过 UTF-8 metadata/spec
文件输入中文信息，避免封面乱码、引用报告缺失和 artifacts 假通过。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from src.core.document_pipeline_models import RevisionRequest
from src.core.word_modifier import WordModifier


SOURCE_DOCX = Path(
    r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\王书航"
    r"\2445001250550_王书航_小学教育_家校社协同视角下小学生心理危机干预的实践逻辑研究_基于桂林市七星区的个案考察.docx"
)

THESIS_TITLE = "家校社协同视角下小学生心理危机干预的实践逻辑研究——基于桂林市七星区的个案考察"

METADATA = {
    "school_name": "广西开放大学",
    "branch_school": "贵港开放大学",
    "college": "贵港开放大学",
    "learning_center": "桂平市学习中心",
    "student_name": "王书航",
    "student_id": "2445001250550",
    "major": "小学教育",
    "thesis_title": THESIS_TITLE,
    "advisor": "王伟",
}


@dataclass(frozen=True)
class CitationEdit:
    paragraph_index: int
    citations: str
    anchor_text: Optional[str] = None


CITATION_EDITS: List[CitationEdit] = [
    CitationEdit(
        paragraph_index=11,
        citations="[1][2]",
        anchor_text="明确提出要构建学校、家庭、社会“三位一体”的学生心理健康支持体系。",
    ),
    CitationEdit(
        paragraph_index=16,
        citations="[2][4][5][6][7][10]",
        anchor_text="指出了信息壁垒、责任边界不清与专业资源错配是当前协同育人的主要障碍。",
    ),
    CitationEdit(
        paragraph_index=22,
        citations="[8][11]",
        anchor_text="其心理危机往往不以内在的深度抑郁或哲理性反思为主要特征，而是更多地外化为躯体症状、行为异常及学业成绩的骤降。",
    ),
    CitationEdit(
        paragraph_index=23,
        citations="[4][9]",
        anchor_text="这种协同强调突破各自为战的孤岛效应，实现对儿童心理风险的早期筛查、联合研判、精准干预与长效陪伴。",
    ),
    CitationEdit(
        paragraph_index=25,
        citations="[3][8]",
        anchor_text="因此，危机干预不能仅对儿童个体进行矫治，必须修复和优化其所在的生态系统。",
    ),
    CitationEdit(
        paragraph_index=26,
        citations="[2][5]",
        anchor_text="三者需要围绕危机预警、信息通报、转介治疗与康复支持，形成具有明确规则和互信基础的治理共同体。",
    ),
    CitationEdit(
        paragraph_index=32,
        citations="[4][5][7][9]",
        anchor_text="总体来看，家校社多方参与的初步框架已经搭建，干预意识较以往有显著提升。",
    ),
    CitationEdit(
        paragraph_index=34,
        citations="[4][6][9]",
        anchor_text="常态化的沟通渠道不畅通，缺乏一个具备权威统筹能力的联合协调机构来调度家校社之间的资源，导致联动机制流于形式。",
    ),
    CitationEdit(
        paragraph_index=36,
        citations="[7][10][11]",
        anchor_text="家庭层面，家长普遍缺乏识别孩子求救信号的敏锐度，往往将躯体化症状误认为装病，错失了最佳干预时机。",
    ),
    CitationEdit(
        paragraph_index=38,
        citations="[7][10][12]",
        anchor_text="跨部门协作的专项经费投入不足，社区心理服务购买力度有限，医疗系统内的精神卫生资源向学校和社区下沉的通道尚未完全打通，导致许多处于危机边缘的小学生难以获得持续、免费或低成本的专业心理援助。",
    ),
    CitationEdit(
        paragraph_index=41,
        citations="[4][5][9]",
        anchor_text="同时，搭建安全保密的信息共享平台，在保护学生隐私的前提下，实现学校心理辅导室、驻区社工站与家庭之间的关键信息互通，确保危机信号不脱节、干预行动有回音。",
    ),
    CitationEdit(
        paragraph_index=43,
        citations="[6][10][11]",
        anchor_text="针对家庭层面，学校与社区应联合办好“家长学校”，摒弃单一的说教模式，通过工作坊、心理沙龙等体验式活动，向家长普及儿童心理发展规律及危机求助路径，提升家庭作为避风港的功能。",
    ),
    CitationEdit(
        paragraph_index=45,
        citations="[7][10][12]",
        anchor_text="同时，畅通“医教结合”的绿色通道，推动桂林市相关精神卫生专科医院与七星区中小学结对共建，确保高危危机个案能够获得优先接诊、快速诊断与权威干预方案。",
    ),
    CitationEdit(
        paragraph_index=47,
        citations="[2][7][9]",
        anchor_text="通过顶层制度设计、评价体系倒逼与基层自治活力的激发，使家校社协同从基于私人信任的偶尔合作，走向基于制度规范的常态化、标准化、专业化运作，从而为小学生的心理健康成长提供坚实而持久的制度屏障。",
    ),
    CitationEdit(
        paragraph_index=50,
        citations="[4][10]",
        anchor_text="只有从明确责权划分、加强各方专业能力赋能、贯通干预闭环与强化制度及资源支撑入手，构建起以儿童利益最大化为核心的生态防护网络，才能切实提升小学生心理危机的预警准确率与干预有效性，避免危机升级，护航未成年人健康成长。",
    ),
]


def inject_citations() -> None:
    if not SOURCE_DOCX.exists():
        raise FileNotFoundError(f"未找到源 Word 文件：{SOURCE_DOCX}")

    modifier = WordModifier(str(SOURCE_DOCX), school_profile="guokai_default")
    modifier.apply_instruction("全文格式统一调整，正文首行缩进。")

    paragraphs = modifier.doc.paragraphs
    applied_summary = []

    for edit in CITATION_EDITS:
        if edit.paragraph_index >= len(paragraphs):
            raise IndexError(f"段落索引超出范围：{edit.paragraph_index}")
        paragraph = paragraphs[edit.paragraph_index]
        original_text = str(paragraph.text or "")
        updated_text = _apply_citation_text(original_text, edit)
        if updated_text != original_text:
            paragraph.text = updated_text
        applied_summary.append(
            {
                "paragraph_index": edit.paragraph_index,
                "citations": edit.citations,
                "changed": updated_text != original_text,
                "text_preview": updated_text[:80],
            }
        )

    request = RevisionRequest(
        source_docx=str(SOURCE_DOCX),
        school_profile="guokai_default",
        instruction_text="1. 注意论文的格式，首行要缩进。\n2. 论文正文引用了参考文献的内容，要在具体引用的地方标注出来。",
        metadata=METADATA,
    )
    result = modifier.save_revision_result(request, verify=True)
    output_path = Path(result.output_path)

    summary = {
        "output_path": str(output_path),
        "verification_path": result.verification_path,
        "overall_result": result.overall_result,
        "artifact_paths": result.artifact_paths,
        "citation_updates": applied_summary,
        "indent_check": _collect_indent_check(output_path),
        "citation_check": _collect_citation_check(output_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _apply_citation_text(text: str, edit: CitationEdit) -> str:
    value = str(text or "")
    if not value or edit.citations in value:
        return value
    if edit.anchor_text:
        if edit.anchor_text not in value:
            raise ValueError(
                f"未在段落 {edit.paragraph_index} 中找到预期锚点文本：{edit.anchor_text}"
            )
        anchored = _inject_before_terminal_punctuation(edit.anchor_text, edit.citations)
        return value.replace(edit.anchor_text, anchored, 1)
    return _inject_before_terminal_punctuation(value, edit.citations)


def _inject_before_terminal_punctuation(text: str, citations: str) -> str:
    if citations in text:
        return text
    stripped = text.rstrip()
    if not stripped:
        return citations
    last_char = stripped[-1]
    if last_char in "。；！？":
        return stripped[:-1] + citations + last_char
    return stripped + citations


def _collect_indent_check(docx_path: Path) -> List[dict]:
    from docx import Document
    from docx.shared import Cm

    doc = Document(str(docx_path))
    sample_indexes = [11, 13, 16, 22, 32, 41, 50]
    checks: List[dict] = []
    for index in sample_indexes:
        paragraph = doc.paragraphs[index]
        indent = paragraph.paragraph_format.first_line_indent
        indent_cm = round(indent.cm, 3) if indent is not None else None
        checks.append(
            {
                "paragraph_index": index,
                "indent_cm": indent_cm,
                "expected_cm": round(Cm(0.74).cm, 3),
                "text_preview": str(paragraph.text or "")[:60],
            }
        )
    return checks


def _collect_citation_check(docx_path: Path) -> List[dict]:
    from docx import Document

    doc = Document(str(docx_path))
    paragraph_texts = [str(paragraph.text or "") for paragraph in doc.paragraphs]
    checks: List[dict] = []
    for edit in CITATION_EDITS:
        text = paragraph_texts[edit.paragraph_index] if edit.paragraph_index < len(paragraph_texts) else ""
        checks.append(
            {
                "paragraph_index": edit.paragraph_index,
                "contains_citations": edit.citations in text,
                "citations": edit.citations,
                "text_preview": text[:80],
            }
        )
    return checks


if __name__ == "__main__":
    inject_citations()
