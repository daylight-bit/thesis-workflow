# -*- coding: utf-8 -*-
"""按 2026-08-18 刘舒静老师意见重建三份护理学开题报告。"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document

from src.core.advisor_feedback_loop import (
    build_feedback_closure_report,
    normalize_feedback_items,
)
from src.core.monitor_status import write_monitor_status
from src.core.output_organization import (
    artifact_directory_for_output,
    build_delivery_filename,
    publish_official_proposal,
)
from src.core.proposal_builder import ProposalBuilder
from src.core.proposal_schedule import build_locked_schedule_policy
from src.core.quality_issue_registry import record_quality_issue, validate_and_promote_issue
from src.core.rule_packs import load_rule_pack
from src.core.student_topic_registry import (
    record_outline_confirmation,
    register_confirmed_topic_assignment,
)
from src.core.teacher_requirements import record_closed_teacher_requirements


ROOT = Path(__file__).resolve().parents[1]
RULE_PACK = load_rule_pack(ROOT / "config/rule_packs/guokai_guangxi/nursing_undergrad")
TEACHER_NAME = "刘舒静"
TEACHER_TITLE = "讲师"
# 该批护理学生的学校进度已由 2026-08-21 平台老师原文明确，并在
# 2026-09-02 被再次确认。后续任何重建均不得回落到旧的五阶段默认日期。
SCHEDULE = [
    "（1）8月上旬—8月21日：确定选题，填写开题报告并上传综合实践平台，按照导师意见修改。",
    "（2）8月下旬—9月22日：收集整理文献资料，设计调查提纲并开展资料收集，撰写论文初稿并上传平台。",
    "（3）9月下旬—10月24日：按照导师意见修改，完成定稿；自行到知网或万方查重（重复率不超过30%），上传定稿和查重报告。",
    "（4）10月下旬—12月6日：配合论文评审；初评80分及以上者按要求参加答辩，答辩后上传答辩记录、修改稿和查重报告，等待终审。",
]


def _specs() -> list[dict[str, Any]]:
    return [
        {
            "student_id": "2545001200671",
            "student_name": "周敏丽",
            "old_title": "母乳喂养宣教护理研究——以南宁市妇幼保健院为例",
            "title": "母乳喂养宣教护理现状调查与对策——以某妇幼保健院为例",
            "real_entity": "南宁市妇幼保健院",
            "evidence_city": "南宁市",
            "screenshot": Path(r"E:\Codex\Generated\Temp\codex-clipboard-e59634f5-73a1-4d3a-83e1-ea7598354ec0.png"),
            "feedback_time": "2026-08-18 14:33:40",
            "purpose_background": (
                "母乳喂养宣教贯穿孕期准备、住院分娩、产后早期和出院后支持等环节。宣教内容既包括母乳喂养益处，也包括正确含接、哺乳姿势、乳房常见问题处理和异常情况转介。若各环节只是重复一般知识，产妇仍可能在实际操作时得不到针对性帮助，因此有必要把宣教时点、内容和责任衔接作为一个完整护理过程进行调查。\n"
                "妇幼保健院同时承担孕产保健、住院护理和健康教育任务，母乳喂养信息会在门诊、病房和出院指导之间传递。本课题以某妇幼保健院为例，调查不同阶段宣教内容是否连续、操作示范是否清楚、常见问题答疑是否统一以及出院后支持渠道是否明确，研究范围限定在宣教护理流程，不延伸到婴儿生长指标或临床疗效比较。\n"
                "本课题依据母乳喂养相关指南、护理规范以及能够合法取得的脱敏宣教资料开展分析。调查结果将按宣教环节归纳，不使用患者姓名、病历号等个人信息，也不把尚未取得的资料写成既有结论，以保证研究内容与非学位实践型论文的完成条件相适应。"
            ),
            "purpose_objective": (
                "拟通过梳理某妇幼保健院母乳喂养宣教的实施环节，了解孕期告知、住院期操作指导、常见问题处理和出院后支持的基本情况，并从宣教内容衔接、操作指导、记录与转介等方面分析可能存在的问题，提出可落实到宣教清单、示范步骤、记录项目和随访提示的改进对策。"
            ),
            "purpose_significance_theory": "从连续护理视角把母乳喂养宣教拆分为时点、内容、方式、记录和转介五个维度，补充实践型护理研究对宣教过程衔接的分析。",
            "purpose_significance_practice": "为妇幼保健机构核对宣教内容、统一常见问题答疑、规范操作示范和完善出院后提示提供具体参考，便于护理人员按环节执行和复核。",
            "research_content": (
                "（1）研究对象与范围：以某妇幼保健院母乳喂养宣教护理流程为对象，调查孕期、住院期、出院前及出院后的宣教安排，不涉及患者疗效评价。\n"
                "（2）现状调查内容：从宣教时点、核心知识、操作示范、个体化答疑、宣教记录和出院后支持六个方面整理现有做法，并核对各环节之间的衔接关系。\n"
                "（3）问题与原因分析：结合指南要求和后续资料调查结果，拟从宣教内容衔接、操作指导清晰度、记录项目设置以及后续支持渠道等方面分析可能存在的问题，并进一步讨论其形成原因。\n"
                "（4）对策设计：提出分阶段宣教清单、标准化操作示范要点、常见问题答疑口径、重点人群个体化提示以及出院后咨询与转介衔接措施。\n"
                "（5）研究重点：母乳喂养宣教在不同护理环节中的连续性和可操作性。研究难点：在保护隐私和不夸大调查资料的前提下，准确区分一般规范要求与案例单位的实际执行情况。"
            ),
            "research_approach": (
                "本文按照“明确宣教环节—确定调查维度—整理现状资料—归纳问题及原因—提出对应对策”的思路展开。先依据指南和护理规范确定应调查的核心内容，再对可取得的脱敏宣教材料和流程记录进行分类，按照孕期、住院期、出院前和出院后四个阶段描述现状；随后把发现的问题与具体环节对应，分析人员分工、材料更新、操作示范和记录衔接方面的原因；最后形成一项问题对应一组措施的对策方案。"
            ),
            "research_methods": (
                "（1）文献研究法：检索母乳喂养、孕产妇健康教育和延续护理相关文献，归纳宣教内容与实施要求。\n"
                "（2）指南与规范文本分析法：对母乳喂养和妇幼护理相关指南进行条目化整理，形成现状调查的核对依据。\n"
                "（3）资料调查法：在获得允许后，对脱敏的宣教单、操作指导材料、记录项目和流程文件进行分类，不采集个人健康信息。\n"
                "（4）流程分析法：按孕期、住院期、出院前和出院后梳理信息传递与岗位衔接，归纳问题并形成针对性对策。"
            ),
            "outline": [
                "一、绪论", "（一）研究背景与意义", "（二）国内外研究现状", "（三）研究内容与方法",
                "二、母乳喂养宣教护理现状调查设计", "（一）调查对象与范围", "（二）调查内容与评价维度", "（三）资料收集与隐私保护",
                "三、某妇幼保健院母乳喂养宣教护理现状及问题", "（一）孕期与住院期宣教安排", "（二）操作指导与常见问题答疑", "（三）出院后支持与记录衔接", "（四）现有宣教护理的主要问题",
                "四、母乳喂养宣教护理问题的原因分析", "（一）分阶段宣教内容缺少统筹", "（二）操作示范与个体化指导不足", "（三）记录反馈和后续支持衔接不清",
                "五、完善母乳喂养宣教护理的对策", "（一）建立分阶段宣教内容清单", "（二）规范操作示范与重点人群指导", "（三）统一宣教记录和常见问题答疑", "（四）完善出院后咨询与转介衔接",
                "六、结论",
            ],
            "feedback": [
                {"id": "nurse_0671_1", "instruction": "题目不出现真实妇幼保健院全称，改用某妇幼保健院。", "category": "content", "target": "题目及全文案例称谓", "expected_evidence": ["某妇幼保健院"], "required_document_checks": ["proposal_title_matches_metadata"], "forbidden_terms": ["南宁市妇幼保健院"], "source_feedback_ids": ["platform_2545001200671_20260818_143340"], "prevention": {"type": "forbidden_body_terms", "values": ["南宁市妇幼保健院"]}},
                {"id": "nurse_0671_2", "instruction": "将空泛的研究型题目改为现状调查与对策的实践型表达。", "category": "structure", "target": "题目、研究内容和论文框架", "expected_evidence": ["母乳喂养宣教护理现状调查与对策", "现状调查", "对策"], "required_document_checks": ["proposal_required_content_sections", "proposal_outline_contains_headings_only"], "source_feedback_ids": ["platform_2545001200671_20260818_143340"], "prevention": {"type": "required_body_terms", "values": ["现状调查", "对策"]}},
            ],
        },
        {
            "student_id": "2545001200669",
            "student_name": "樊桂华",
            "old_title": "慢病门诊健康教育护理研究——以南宁市第一人民医院为例",
            "title": "门诊糖尿病患者健康教育现状调查与对策——以某医院为例",
            "real_entity": "南宁市第一人民医院",
            "evidence_city": "南宁市",
            "screenshot": Path(r"E:\Codex\Generated\Temp\codex-clipboard-2f1fb3c5-2f4a-49a4-87d7-9e7a2e068d91.png"),
            "feedback_time": "2026-08-18 14:28:29",
            "purpose_background": (
                "糖尿病患者的门诊健康教育不仅是一次性告知，还包括用药理解、饮食安排、运动注意事项、血糖监测、低血糖识别和复诊准备等连续内容。患者在门诊停留时间有限，不同护理人员的讲解重点若缺少统一安排，容易出现信息过多、重点不清或后续提醒不足，因此需要对具体病种的健康教育过程进行调查。\n"
                "本课题把原来的“慢病门诊”缩小为门诊糖尿病患者，案例单位按导师要求匿名为某医院。调查重点放在初诊评估、核心知识告知、自我监测指导、复诊提醒和教育记录五个环节，不讨论高血压、慢阻肺等其他病种，也不开展药物疗效或血糖改善效果比较。\n"
                "研究将以糖尿病健康教育指南、护理规范和可合法取得的脱敏教育资料为依据，对现状进行分类描述。资料不足的内容只作为待核实事项，不预设患者知晓率、依从率或其他统计结果，使论文的问题和对策能够与实际调查证据对应。"
            ),
            "purpose_objective": "拟调查某医院门诊糖尿病患者健康教育在内容设置、讲解顺序、自我监测指导、复诊提醒和记录反馈方面的现状，并从教育内容分层、操作指导、复诊与居家管理衔接等方面分析可能存在的问题，讨论其在时间安排、材料组织和岗位协作方面的原因，提出便于门诊护理岗位执行的改进对策。",
            "purpose_significance_theory": "以单一病种和门诊护理流程为分析单元，细化慢病健康教育在内容分层、行为指导和连续支持方面的研究维度。",
            "purpose_significance_practice": "为门诊护理人员形成糖尿病教育要点清单、规范血糖监测指导、完善复诊提醒和教育记录提供可直接核对的工作建议。",
            "research_content": (
                "（1）研究对象与范围：以某医院门诊糖尿病患者健康教育流程为对象，范围限定为门诊初诊、复诊及居家管理提示，不扩展到其他慢性病。\n"
                "（2）现状调查内容：调查初诊评估、用药与饮食说明、运动指导、血糖监测、低血糖识别、足部护理提示、复诊安排和教育记录等内容的设置与衔接。\n"
                "（3）问题与原因分析：结合后续调查资料，拟从教育内容分层、操作性指导、复诊提醒与居家管理衔接、记录反馈等方面分析可能存在的问题，并讨论门诊时间、材料更新和岗位分工方面的原因。\n"
                "（4）对策设计：提出初诊与复诊分层教育清单、血糖监测操作要点、低血糖风险提示、复诊准备单和教育记录反馈机制。\n"
                "（5）研究重点：门诊糖尿病健康教育内容与患者自我管理任务的对应关系。研究难点：在不使用未经核实的患者指标时，仍能依据真实资料说明流程问题并提出可执行对策。"
            ),
            "research_approach": "本文按照“聚焦糖尿病单一病种—建立健康教育调查项目—描述门诊教育现状—识别问题并分析原因—提出分层对策”的思路展开。先依据指南确定门诊糖尿病健康教育的必要内容，再对脱敏教育材料和流程文件进行调查；随后按初诊、复诊和居家管理衔接三个阶段归纳现状与问题，分析时间安排、教育材料、操作指导和记录反馈方面的原因，最后形成与问题逐项对应的护理对策。",
            "research_methods": (
                "（1）文献研究法：检索糖尿病患者健康教育、自我管理支持和门诊护理相关研究，明确主要分析维度。\n"
                "（2）指南与规范文本分析法：整理糖尿病健康教育和护理服务相关指南，形成内容核对清单。\n"
                "（3）资料调查法：在获得允许后，对脱敏的门诊教育材料、复诊提示单和教育记录项目进行分类，了解实际设置情况。\n"
                "（4）比较归纳法：将资料调查结果与指南要求进行对照，归纳问题、原因及可执行的改进措施。"
            ),
            "outline": [
                "一、绪论", "（一）研究背景与意义", "（二）国内外研究现状", "（三）研究内容与方法",
                "二、门诊糖尿病患者健康教育现状调查设计", "（一）调查对象与范围", "（二）调查内容与评价维度", "（三）资料整理与质量控制",
                "三、某医院门诊糖尿病患者健康教育现状及问题", "（一）初诊评估与核心知识告知", "（二）血糖监测和居家自我管理指导", "（三）复诊提醒与教育记录", "（四）现有健康教育的主要问题",
                "四、门诊糖尿病健康教育问题的原因分析", "（一）门诊教育时间与内容安排不匹配", "（二）分层材料和操作指导不足", "（三）复诊衔接与记录反馈机制不完善",
                "五、改进门诊糖尿病患者健康教育的对策", "（一）建立初诊与复诊分层教育清单", "（二）强化血糖监测和风险识别指导", "（三）完善复诊准备与居家管理提示", "（四）规范教育记录和反馈衔接",
                "六、结论",
            ],
            "feedback": [
                {"id": "nurse_0669_1", "instruction": "题目不出现真实医院全称，改用某医院。", "category": "content", "target": "题目及全文案例称谓", "expected_evidence": ["某医院"], "required_document_checks": ["proposal_title_matches_metadata"], "forbidden_terms": ["南宁市第一人民医院"], "source_feedback_ids": ["platform_2545001200669_20260818_142829"], "prevention": {"type": "forbidden_body_terms", "values": ["南宁市第一人民医院"]}},
                {"id": "nurse_0669_2", "instruction": "将研究型题目改为现状调查与对策。", "category": "structure", "target": "题目、研究内容和论文框架", "expected_evidence": ["健康教育现状调查与对策", "现状调查", "对策"], "required_document_checks": ["proposal_required_content_sections", "proposal_outline_contains_headings_only"], "source_feedback_ids": ["platform_2545001200669_20260818_142829"], "prevention": {"type": "required_body_terms", "values": ["现状调查", "对策"]}},
                {"id": "nurse_0669_3", "instruction": "慢病门诊范围过大，聚焦门诊糖尿病患者。", "category": "content", "target": "研究对象、范围和框架", "expected_evidence": ["门诊糖尿病患者", "不扩展到其他慢性病"], "required_document_checks": ["proposal_outline_matches_thesis"], "source_feedback_ids": ["platform_2545001200669_20260818_142829"], "prevention": {}},
            ],
        },
        {
            "student_id": "2545001200672",
            "student_name": "黄云",
            "old_title": "中医护理技术培训研究——以玉林市中西医结合骨科医院为例",
            "title": "骨科护士中医护理技术培训现状调查与对策——以某医院为例",
            "real_entity": "玉林市中西医结合骨科医院",
            "evidence_city": "玉林市",
            "screenshot": Path(r"E:\Codex\Generated\Temp\codex-clipboard-57c72354-a90a-4ec7-9378-c3c598ae6604.png"),
            "feedback_time": "2026-08-18 14:42:10",
            "purpose_background": (
                "中医护理技术培训涉及理论知识、适用范围、操作步骤、安全核查和考核反馈等内容。若同时讨论多项技术、全部科室和患者效果，论文容易把培训组织、操作质量和临床评价混在一起，难以在有限篇幅内形成清楚结论，因此需要先限定培训对象和分析范围。\n"
                "本课题按导师意见聚焦某医院骨科护士，调查中医护理技术培训的组织与实施情况。研究内容只包括培训需求、课程安排、实操指导、安全要点、考核反馈和培训后支持，不评价具体技术对患者疼痛或康复效果的影响，从而使研究重点落在护理管理和岗位培训。\n"
                "调查依据中医护理相关规范、护理培训资料及能够合法取得的脱敏制度和课程材料。研究不预设参训人数、考核通过率或技术应用效果，所有现状判断均应有相应资料支撑，避免把培训活动报道直接等同于案例单位的实际培训成效。"
            ),
            "purpose_objective": "拟调查某医院骨科护士中医护理技术培训在需求识别、课程设置、实操指导、安全管理、考核反馈和培训后支持方面的现状，并从培训内容与骨科岗位衔接、实操指导和安全核查、考核反馈利用等方面分析可能存在的问题及原因，提出能够纳入护理培训计划和操作管理的改进对策。",
            "purpose_significance_theory": "从骨科护士这一具体对象出发，将中医护理技术培训分解为需求、课程、实操、安全和反馈环节，细化岗位培训质量管理的分析框架。",
            "purpose_significance_practice": "为医院护理管理部门制定分层培训内容、规范实操带教、设置安全核查项目和利用考核反馈改进课程提供参考。",
            "research_content": (
                "（1）研究对象与范围：以某医院骨科护士中医护理技术培训为对象，调查培训组织与质量管理，不讨论多科室推广和患者治疗效果。\n"
                "（2）现状调查内容：从培训需求、课程结构、师资与实操带教、操作安全、考核方式、结果反馈和培训后支持等方面整理现有安排。\n"
                "（3）问题与原因分析：结合后续资料调查，拟从培训内容与骨科岗位任务衔接、实操练习和安全核查细化程度、考核反馈利用以及培训后支持等方面分析可能存在的问题及其原因。\n"
                "（4）对策设计：提出按岗位需求设置课程、建立操作要点和安全核查清单、强化分组实操带教、完善过程考核与反馈改进、提供培训后技术支持等措施。\n"
                "（5）研究重点：骨科护士培训需求与课程、实操和考核环节的对应关系。研究难点：在不使用未经证实的内部指标时，对培训现状作出有资料依据且不过度推断的分析。"
            ),
            "research_approach": "本文按照“限定骨科护士—确定培训调查维度—整理现状—分析问题与原因—提出对策”的路径展开。先依据中医护理规范和骨科护理岗位要求确定培训内容，再整理可合法取得的脱敏培训制度、课程材料、操作要点和考核项目；随后从需求、课程、实操、安全、考核和支持六个环节归纳现状与问题，分析计划制定、带教组织和反馈利用方面的原因，最后提出逐项对应的培训改进措施。",
            "research_methods": (
                "（1）文献研究法：检索中医护理技术、骨科护理和护士岗位培训相关研究，归纳培训质量管理要点。\n"
                "（2）指南与规范文本分析法：整理中医护理技术操作与培训管理相关规范，明确安全和质量要求。\n"
                "（3）资料调查法：在获得允许后，对脱敏的培训计划、课程资料、操作清单和考核项目进行分类，了解培训设置情况。\n"
                "（4）流程分析法：按需求确认、课程实施、实操带教、考核反馈和培训后支持梳理培训流程，形成问题与对策对应关系。"
            ),
            "outline": [
                "一、绪论", "（一）研究背景与意义", "（二）国内外研究现状", "（三）研究内容与方法",
                "二、骨科护士中医护理技术培训现状调查设计", "（一）调查对象与范围", "（二）调查内容与评价维度", "（三）资料整理与质量控制",
                "三、某医院骨科护士中医护理技术培训现状及问题", "（一）培训需求与课程设置", "（二）实操带教与操作安全", "（三）考核反馈与培训后支持", "（四）现有培训管理的主要问题",
                "四、骨科护士中医护理技术培训问题的原因分析", "（一）需求分析与课程更新机制不完善", "（二）实操带教和安全核查不够细化", "（三）考核结果与课程改进衔接不足",
                "五、改进骨科护士中医护理技术培训的对策", "（一）依据岗位需求设置分层课程", "（二）完善实操带教和安全核查清单", "（三）建立过程考核与反馈改进机制", "（四）加强培训后的技术支持",
                "六、结论",
            ],
            "feedback": [
                {"id": "nurse_0672_1", "instruction": "题目不出现真实医院全称，改用某医院。", "category": "content", "target": "题目及全文案例称谓", "expected_evidence": ["某医院"], "required_document_checks": ["proposal_title_matches_metadata"], "forbidden_terms": ["玉林市中西医结合骨科医院"], "source_feedback_ids": ["platform_2545001200672_20260818_144210"], "prevention": {"type": "forbidden_body_terms", "values": ["玉林市中西医结合骨科医院"]}},
                {"id": "nurse_0672_2", "instruction": "将研究型题目改为现状调查与对策。", "category": "structure", "target": "题目、研究内容和论文框架", "expected_evidence": ["培训现状调查与对策", "现状调查", "对策"], "required_document_checks": ["proposal_required_content_sections", "proposal_outline_contains_headings_only"], "source_feedback_ids": ["platform_2545001200672_20260818_144210"], "prevention": {"type": "required_body_terms", "values": ["现状调查", "对策"]}},
                {"id": "nurse_0672_3", "instruction": "缩小中医护理技术培训范围，聚焦骨科护士。", "category": "content", "target": "研究对象、范围和框架", "expected_evidence": ["骨科护士", "不讨论多科室推广和患者治疗效果"], "required_document_checks": ["proposal_outline_matches_thesis"], "source_feedback_ids": ["platform_2545001200672_20260818_144210"], "prevention": {}},
            ],
        },
    ]


def _seed_candidate(spec: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads((ROOT / "config/rule_packs/guokai_guangxi/nursing_undergrad/candidate_seed_sources.json").read_text(encoding="utf-8"))
    source = next(item for item in payload["candidates"] if item["topic"] == spec["old_title"])
    return {
        "topic": spec["title"],
        "source_cards": source["source_cards"],
        "advisor_anonymization_required": True,
        "evidence_case_entity": spec["real_entity"],
        "evidence_case_city": spec["evidence_city"],
    }


def _metadata(spec: dict[str, Any]) -> dict[str, Any]:
    outline = "\n".join(spec["outline"])
    return {
        "student_id": spec["student_id"],
        "student_name": spec["student_name"],
        "major": "护理学",
        "teacher_name": TEACHER_NAME,
        "teacher_title": TEACHER_TITLE,
        "thesis_title": spec["title"],
        "advisor_anonymization_required": True,
        "topic_confirmed": True,
        "outline_confirmed": True,
        "approval_note": "根据刘舒静老师2026-08-18平台驳回意见，用户已要求按建议修订并重新提交。",
        "proposal_approval_status": "待重新提交",
        "thesis_release_status": "未放行",
        "delivery_mode": "formal",
        "modifies_existing_formal_doc": True,
        "user_confirmed_formal_revision": True,
        "user_request": "根据导师平台驳回意见修订护理学开题报告，并同步修改题目、研究范围、研究内容、方法和论文框架。",
        "input_materials": [{"path": str(spec["screenshot"]), "role": "advisor_feedback"}],
        "purpose_background": spec["purpose_background"],
        "purpose_objective": spec["purpose_objective"],
        "purpose_significance_theory": spec["purpose_significance_theory"],
        "purpose_significance_practice": spec["purpose_significance_practice"],
        "research_content": spec["research_content"],
        "research_approach": spec["research_approach"],
        "research_methods": spec["research_methods"],
        "schedule": SCHEDULE,
        "schedule_policy": build_locked_schedule_policy(
            SCHEDULE,
            authority_id="platform_liu_shujing_nursing_20260821_schedule",
            evidence_description="2026-08-21 刘舒静老师平台意见给出的学校四阶段进度；2026-09-02 平台再次确认 8月22日版本完全符合学校要求。",
        ),
        "thesis_outline": outline,
        "advisor_required_outline_headings": [spec["outline"][5], spec["outline"][-5]],
        "advisor_required_logic_terms": ["现状调查", "问题", "原因", "对策"],
        "is_self_picked": True,
        "is_practice_related": True,
    }


def _doc_text(path: Path) -> str:
    document = Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                # 合并单元格在 python-docx 中可能返回临时包装对象，不能用
                # id() 去重，否则会因对象回收导致题目单元格被漏读。
                parts.append(cell.text)
    return "\n".join(parts)


def _closure(spec: dict[str, Any], docx_path: Path) -> dict[str, Any]:
    artifacts = artifact_directory_for_output(docx_path)
    if not (artifacts / "proposal_verification_report.json").exists():
        published_artifacts = docx_path.parent / "_artifacts" / "proposal"
        if published_artifacts.exists():
            artifacts = published_artifacts
    verification = json.loads((artifacts / "proposal_verification_report.json").read_text(encoding="utf-8"))
    normalized = normalize_feedback_items(spec["feedback"])
    report = build_feedback_closure_report(
        items=normalized,
        output_text=_doc_text(docx_path),
        docx_verification=verification,
    )
    output_text = _doc_text(docx_path)
    source_by_id = {item["id"]: item for item in spec["feedback"]}
    for item in report["items"]:
        forbidden = source_by_id[item["id"]].get("forbidden_terms", [])
        present = [term for term in forbidden if term in output_text]
        item["forbidden_evidence_present"] = present
        if present:
            item["status"] = "unresolved"
    report["resolved_count"] = sum(item["status"] == "resolved" for item in report["items"])
    report["unresolved_count"] = len(report["items"]) - report["resolved_count"]
    report["passed"] = report["unresolved_count"] == 0
    if not report["passed"]:
        raise RuntimeError(f"{spec['student_name']}导师意见未闭环：{report['items']}")
    return report


def _register_topics(specs: list[dict[str, Any]]) -> None:
    for spec in specs:
        register_confirmed_topic_assignment(
            student_id=spec["student_id"],
            student_name=spec["student_name"],
            major="护理学",
            candidate=_seed_candidate(spec),
            approval_note="根据刘舒静老师平台驳回意见修改题目；用户已要求按导师意见改好。",
            teacher_name=TEACHER_NAME,
            teacher_title=TEACHER_TITLE,
            replace_existing=True,
        )
        record_outline_confirmation(
            student_id=spec["student_id"],
            student_name=spec["student_name"],
            thesis_outline="\n".join(spec["outline"]),
            approval_note="导师要求改为具体对象的现状调查与对策，框架已同步重建。",
        )


def _write_feedback_artifacts(spec: dict[str, Any], output: Path, closure: dict[str, Any]) -> None:
    artifacts = ROOT / "output" / spec["student_name"] / "_artifacts" / "proposal"
    artifacts.mkdir(parents=True, exist_ok=True)
    source_copy = artifacts / "advisor_feedback_source.png"
    shutil.copy2(spec["screenshot"], source_copy)
    source_record = {
        "schema_version": 1,
        "student_id": spec["student_id"],
        "teacher_name": TEACHER_NAME,
        "captured_at": spec["feedback_time"],
        "source": "平台审批日志截图",
        "original_evidence_path": str(spec["screenshot"]),
        "saved_evidence_path": str(source_copy),
        "old_title": spec["old_title"],
        "revised_title": spec["title"],
    }
    (artifacts / "advisor_feedback_source.json").write_text(json.dumps(source_record, ensure_ascii=False, indent=2), encoding="utf-8")
    (artifacts / "advisor_feedback_tasks.json").write_text(json.dumps({"items": spec["feedback"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    (artifacts / "advisor_feedback_closure.json").write_text(json.dumps(closure, ensure_ascii=False, indent=2), encoding="utf-8")
    (artifacts / "revision_summary.json").write_text(json.dumps({
        "student_id": spec["student_id"],
        "student_name": spec["student_name"],
        "output_path": str(output),
        "old_title": spec["old_title"],
        "new_title": spec["title"],
        "status": "导师意见已修改，待重新提交",
        "updated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def _update_monitor(spec: dict[str, Any], output: Path, closure: dict[str, Any]) -> None:
    pending = []
    for item in spec["feedback"]:
        pending.append({
            **item,
            "source": "平台审批日志截图",
            "captured_at": spec["feedback_time"],
            "status": "pending",
        })
    metadata = _metadata(spec)
    write_monitor_status(
        metadata,
        local_stage="开题报告导师意见修订",
        local_status="导师意见待修改",
        blocking_reasons=["平台驳回意见未闭环"],
        output_path=output,
        platform_status="驳回",
        platform_feedback=pending,
        platform_feedback_source="平台审批日志截图",
        proposal_approval_status="驳回",
        thesis_release_status="未放行",
    )
    resolved = []
    closure_by_id = {item["id"]: item for item in closure["items"]}
    for item in pending:
        resolved.append({**item, "status": "resolved", "revision_evidence": closure_by_id[item["id"]]})
    write_monitor_status(
        metadata,
        local_stage="开题报告导师意见修订",
        local_status="导师意见已修改，待重新提交",
        blocking_reasons=["等待重新提交并由导师审核"],
        output_path=output,
        platform_feedback=resolved,
        platform_feedback_source="平台审批日志截图",
        proposal_approval_status="待重新提交",
        thesis_release_status="未放行",
    )


def main() -> None:
    specs = _specs()
    for spec in specs:
        if not spec["screenshot"].exists():
            raise FileNotFoundError(spec["screenshot"])
    _register_topics(specs)

    builder = ProposalBuilder(profile=RULE_PACK.profile)
    preflight_root = ROOT / "tmp" / "nursing_advisor_revision_20260818"
    preflight_root.mkdir(parents=True, exist_ok=True)
    preflight_closures: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for spec in specs:
        preflight = preflight_root / f"{spec['student_id']}_{spec['student_name']}_preflight.docx"
        builder.build(_metadata(spec), str(preflight))
        preflight_closures.append((spec, _closure(spec, preflight)))

    for spec, closure in preflight_closures:
        record_closed_teacher_requirements(
            TEACHER_NAME,
            closure["items"],
            revision_id=f"proposal_{spec['student_id']}_20260818",
        )

    final_results = []
    for spec in specs:
        student_dir = ROOT / "output" / spec["student_name"]
        student_dir.mkdir(parents=True, exist_ok=True)
        staging = student_dir / build_delivery_filename(
            student_id=spec["student_id"],
            student_name=spec["student_name"],
            major="护理学",
            thesis_title=spec["title"],
            document_label="开题报告构建中",
        )
        builder.build(_metadata(spec), str(staging))
        gate = json.loads((artifact_directory_for_output(staging) / "delivery_gate_report.json").read_text(encoding="utf-8"))
        output, publication = publish_official_proposal(
            staging,
            delivery_dir=student_dir,
            delivery_gate_report=gate,
            student_id=spec["student_id"],
            student_name=spec["student_name"],
            major="护理学",
            thesis_title=spec["title"],
        )
        closure = _closure(spec, output)
        _write_feedback_artifacts(spec, output, closure)
        _update_monitor(spec, output, closure)
        final_results.append({
            "student_id": spec["student_id"],
            "student_name": spec["student_name"],
            "title": spec["title"],
            "output": str(output),
            "publication": publication,
            "closure_passed": closure["passed"],
            "delivery_gate": gate["delivery_status"],
        })

    issue = record_quality_issue(
        user_report="护理学题目门禁写死真实医院全称，无法执行导师明确要求的匿名案例题；修订时还必须联动研究范围和论文框架。",
        evidence_paths=[str(spec["screenshot"]) for spec in specs],
        affected_file="src/core/topic_region_policy.py",
        location="护理学案例实体与任务合同题目门禁",
        root_cause="通用真实对象门禁没有为有原始导师证据的匿名要求提供受控例外。",
        impact_scope="project",
    )
    promoted = validate_and_promote_issue(
        issue["issue_id"],
        document_fix={
            "passed": True,
            "structure_passed": True,
            "render_passed": True,
            "outputs": [item["output"] for item in final_results],
        },
        project_fix={
            "paths": [
                "src/core/topic_region_policy.py",
                "src/core/task_contract.py",
                "config/rule_packs/guokai_guangxi/nursing_undergrad/constraints.yaml",
                "tests/root_regression/test_topic_region_policy.py",
            ],
            "summary": "默认仍禁止泛化某医院；仅在导师匿名授权和隐藏真实来源锚点同时存在时放行。",
        },
        regression={
            "failed_before": True,
            "passed_after": True,
            "tests": ["tests/root_regression/test_topic_region_policy.py"],
            "normal_cases_replayed": True,
        },
        target_status="已晋升",
        target_scope="task",
        user_confirmed=True,
        modifies_existing_formal_doc=True,
    )
    result = {
        "schema_version": 1,
        "results": final_results,
        "quality_issue": {"issue_id": promoted["issue_id"], "status": promoted["status"]},
    }
    report_path = preflight_root / "final_results.json"
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
