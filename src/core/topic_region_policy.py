# -*- coding: utf-8 -*-
"""论文选题的广西地区策略工具。

目标：
1. 将学校/学习中心信息与论文案例地区彻底解耦。
2. 为选题生成提供统一的广西地区池、显式地区识别和近期去重能力。
3. 在未指定地区时，尽量让同一批题目分散到不同地市，避免高频落到桂平。
"""

from __future__ import annotations

import random
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlparse


GUANGXI_CASE_REGION_POOL: Dict[str, List[str]] = {
    "南宁市": ["青秀区", "兴宁区", "江南区", "良庆区", "邕宁区", "西乡塘区", "武鸣区", "横州市", "宾阳县", "上林县"],
    "柳州市": ["城中区", "鱼峰区", "柳南区", "柳北区", "柳江区", "柳城县", "鹿寨县", "融安县", "融水苗族自治县", "三江侗族自治县"],
    "桂林市": ["秀峰区", "叠彩区", "象山区", "七星区", "雁山区", "临桂区", "阳朔县", "灵川县", "全州县", "兴安县"],
    "梧州市": ["万秀区", "长洲区", "龙圩区", "苍梧县", "藤县", "蒙山县", "岑溪市"],
    "北海市": ["海城区", "银海区", "铁山港区", "合浦县"],
    "防城港市": ["港口区", "防城区", "上思县", "东兴市"],
    "钦州市": ["钦南区", "钦北区", "灵山县", "浦北县"],
    "贵港市": ["港北区", "港南区", "覃塘区", "平南县", "桂平市"],
    "玉林市": ["玉州区", "福绵区", "容县", "陆川县", "博白县", "兴业县", "北流市"],
    "百色市": ["右江区", "田阳区", "田东县", "德保县", "那坡县", "凌云县", "乐业县", "田林县", "靖西市", "平果市"],
    "贺州市": ["八步区", "平桂区", "昭平县", "钟山县", "富川瑶族自治县"],
    "河池市": ["金城江区", "宜州区", "南丹县", "天峨县", "凤山县", "东兰县", "罗城仫佬族自治县", "环江毛南族自治县", "巴马瑶族自治县"],
    "来宾市": ["兴宾区", "忻城县", "象州县", "武宣县", "金秀瑶族自治县", "合山市"],
    "崇左市": ["江州区", "扶绥县", "宁明县", "龙州县", "大新县", "天等县", "凭祥市"],
}

DISTRICT_TO_CITY = {
    district: city
    for city, districts in GUANGXI_CASE_REGION_POOL.items()
    for district in districts
}

MAJOR_TOPIC_BLUEPRINTS: Dict[str, List[Tuple[str, str]]] = {
    "行政管理": [
        ("传统村落保护利用中的基层协同治理机制研究", "具体真实传统村落"),
        ("农文旅融合背景下公共文化服务供给优化研究", "具体真实景区"),
        ("乡村振兴背景下特色农产品质量安全监管协同机制研究", "具体真实产业"),
        ("边境口岸经济发展背景下基层公共服务供给优化研究", "具体真实口岸城镇"),
        ("红色文化资源保护利用中的基层治理协同机制研究", "具体真实纪念馆"),
    ],
    "工商管理": [
        ("县域特色产业品牌建设路径研究", "特色产业"),
        ("文旅融合背景下景区经营管理创新研究", "景区运营"),
        ("数字经济背景下农产品电商运营优化研究", "电商平台"),
        ("乡村振兴背景下县域企业营销策略研究", "特色企业"),
        ("服务质量提升视角下文旅企业客户体验优化研究", "服务场景"),
    ],
    "小学教育": [
        ("家校社协同视角下小学生心理健康教育优化研究", "中心小学"),
        ("核心素养导向下小学课堂教学改进研究", "小学课堂"),
        ("课后服务提质背景下小学综合育人机制研究", "小学课后服务"),
        ("乡村振兴背景下农村小学劳动教育实施路径研究", "乡镇中心小学"),
        ("传统文化融入小学德育课程的实践研究", "小学德育课程"),
    ],
    "护理学": [
        ("慢病门诊健康教育护理研究", "具体真实医院的慢性病管理门诊"),
        ("母乳喂养宣教护理研究", "具体真实妇幼保健院"),
        ("中医护理技术培训研究", "具体真实中医护理培训基地或医院"),
    ],
}

# 不同专业不能共用“所有题目都必须套某县案例”的机械规则。行政管理、
# 护理、土木和工程管理以真实地方/机构/工程为研究对象；法学和汉语言文学
# 可以采用不带地域的规范争点或作品研究题。其他旧专业暂维持原有案例策略，
# 避免在没有该专业样稿和规则包证据时贸然改变既有行为。
CASE_TOPIC_REQUIRED_MAJORS = {
    "行政管理", "护理学", "护理", "护理专业", "土木工程", "工程管理", "水利水电工程",
}
NON_REGIONAL_TOPIC_MAJORS = {"法学", "汉语言文学", "汉语言文学(师范方向)", "汉语言文学（师范方向）"}
PROJECT_EVIDENCE_TOPIC_MAJORS = {"计算机科学与技术"}

NON_REGIONAL_FALLBACK_TOPICS: Dict[str, Tuple[str, ...]] = {
    "法学": (
        "离婚诉讼中夫妻共有财产分割规则适用研究",
        "家庭暴力情境下正当防卫认定标准研究",
        "灵活就业人员工伤保险责任认定研究",
        "网络消费格式条款效力认定研究",
        "未成年人网络打赏返还规则适用研究",
    ),
    "汉语言文学": (
        "陶渊明田园诗的隐逸思想与审美追求",
        "《边城》中的人性书写与叙事意蕴研究",
        "鲁迅《祝福》的悲剧叙事与人物塑造研究",
        "《骆驼祥子》中祥子形象的悲剧成因研究",
        "李清照词中的愁情表达与意象运用研究",
    ),
}

NON_REGIONAL_CASE_MARKERS = (
    "案", "指导性案例", "典型案例", "司法解释", "判决", "裁定",
    "作品", "小说", "诗", "词", "散文", "《", "》",
)

ADMINISTRATION_CASE_TOPICS = (
    "传统村落保护利用中的基层协同治理机制研究——以桂林市龙胜各族自治县龙脊镇平安壮寨为例",
    "农文旅融合背景下公共文化服务供给优化研究——以柳州市三江侗族自治县程阳八寨景区为例",
    "乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例",
    "边境口岸经济发展背景下基层公共服务供给优化研究——以防城港市东兴市东兴镇为例",
    "红色文化资源保护利用中的基层治理协同机制研究——以河池市东兰县韦拔群纪念馆为例",
)

ADMINISTRATION_CASE_TOPICS_BY_DISTRICT: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("贵港市", "桂平市"): (
        "乡村振兴背景下特色农产品质量安全监管协同机制研究——以贵港市桂平市西山茶产业为例",
        "红色文化资源保护利用中的基层治理协同机制研究——以贵港市桂平市金田起义博物馆为例",
        "农文旅融合背景下公共文化服务供给优化研究——以贵港市桂平市西山风景名胜区为例",
        "乡村振兴背景下特色农产品品牌治理协同机制研究——以贵港市桂平市麻垌荔枝产业为例",
    ),
}

# 此类题目看似包含地区，实际仍是“地区 + 泛化问题”的模板拼接，不能进入候选列表。
GENERIC_ADMIN_TOPIC_PATTERNS = (
    "高效办成一件事政策下",
    "政务服务效能提升研究",
    "基层治理效能提升研究",
    "建设成效与优化研究",
    "社区养老服务供给协同研究",
    "生活垃圾分类常态化治理",
)

GENERIC_CASE_ENTITY_PATTERNS = (
    "三网合一", "身边政务大厅", "网格化治理", "基层治理实践", "基层治理场景",
    "政务服务中心", "便民服务平台", "公共服务平台", "企业服务专区",
    "行政审批服务窗口", "数字化服务场景", "综合执法实践", "治理实践",
)

CONCRETE_CASE_MARKERS = (
    "镇", "街道", "村", "社区", "景区", "纪念馆", "保护中心", "文化馆", "产业",
    "园区", "项目", "平台", "水库", "工程", "市场", "口岸", "服务中心", "博物馆", "名胜区",
    "小学", "幼儿园", "学校", "企业", "公司", "合作社", "医院", "保健院", "护理门诊", "基地",
)

# 护理学案例常常以三级医院、妇幼保健院、专科医院或护理门诊为最小可核验单元。
# 它们是具体实体，不能被误判为“只写地级市”；但仍需由至少一条资料直接点名该机构。
NURSING_MAJOR_NAMES = {"护理学", "护理", "护理专业"}
NURSING_CASE_MARKERS = ("医院", "保健院", "护理门诊", "护理部", "护理基地", "卫生院")
NURSING_GENERIC_ENTITIES = {"医院", "某医院", "妇幼保健院", "社区卫生服务中心", "护理门诊"}
NURSING_ADVISOR_ANONYMIZED_ENTITIES = {"某医院", "某妇幼保健院", "某专科医院"}

# 未提供合法原始资料时，护理学本科论文默认只能采用公开资料可完成的
# 小切口。该约束防止模型把临床试验、患者结局或问卷调查包装成普通案例。
NURSING_LOW_COMPLEXITY_FOCUS_TERMS = (
    "健康教育", "宣教", "培训", "操作规范", "服务流程", "随访提醒",
    "出院指导", "护理交接", "健康指导", "预约提醒",
)
NURSING_HIGH_DATA_DEPENDENCY_PATTERNS = (
    "疗效", "干预效果", "随机对照", "满意度", "生活质量", "影响因素",
    "风险预测", "临床路径", "并发症", "效果评价", "护理效果", "患者结局",
    "护理干预", "对照研究", "病例对照", "样本量", "问卷调查", "实证研究",
)

# 兜底仅使用已经建立公开来源线索的真实医疗机构和具体护理环节，不能再用
# “某地 + 某医院 + 护理研究”的字符串拼接代替真实选题。
NURSING_LOW_COMPLEXITY_FALLBACK_TOPICS = (
    "慢病门诊健康教育护理研究——以南宁市第一人民医院为例",
    "母乳喂养宣教护理研究——以南宁市妇幼保健院为例",
    "中医护理技术培训研究——以玉林市中西医结合骨科医院为例",
)


class TopicCandidateError(RuntimeError):
    """候选题范围、案例对象或公开来源未通过展示门禁。"""


def major_requires_case_topic(major: str) -> bool:
    """返回该专业是否必须使用真实地域/机构/工程案例题。"""
    normalized = str(major or "").strip()
    if normalized in NON_REGIONAL_TOPIC_MAJORS:
        return False
    if normalized in PROJECT_EVIDENCE_TOPIC_MAJORS:
        return False
    # 已有专业在补齐各自规则包之前继续沿用案例策略；已明确的四类专业
    # 则由常量显式记录，供任务合同和回归测试查询。
    return normalized in CASE_TOPIC_REQUIRED_MAJORS or normalized not in NON_REGIONAL_TOPIC_MAJORS


def _non_regional_major_key(major: str) -> str:
    normalized = str(major or "").strip()
    if normalized.startswith("汉语言文学"):
        return "汉语言文学"
    return normalized


def _topic_evidence_anchors(topic: str) -> List[str]:
    """提取非地域题与来源卡之间可复核的主题锚点。"""
    cleaned = re.sub(r"[《》“”‘’（）()———\-：:，,。.!！?？]", " ", str(topic or ""))
    stop = ("研究", "问题", "路径", "机制", "分析", "认定", "适用", "法律", "审美", "思想")
    candidates = re.findall(r"[\u4e00-\u9fff]{2,10}", cleaned)
    anchors: List[str] = []
    for item in candidates:
        fragments = [item]
        for token in stop:
            fragments = [part for fragment in fragments for part in fragment.split(token)]
        for fragment in fragments:
            if len(fragment) >= 2 and fragment not in anchors:
                anchors.append(fragment)
    return sorted(anchors, key=len, reverse=True)[:8]


def _extract_case_parts(topic: str) -> Dict[str, str]:
    text = str(topic or "").strip().rstrip("。.")
    matched = re.search(r"——以(.+?)为例$", text)
    case_text = matched.group(1).strip() if matched else ""
    if not case_text:
        return {"case_text": "", "city": "", "district": "", "entity": ""}

    city = next((name for name in GUANGXI_CASE_REGION_POOL if case_text.startswith(name)), "")
    tail = case_text[len(city):] if city else case_text
    district = ""
    known_districts = sorted(DISTRICT_TO_CITY, key=len, reverse=True)
    for name in known_districts:
        if tail.startswith(name):
            district = name
            city = city or DISTRICT_TO_CITY[name]
            break
    if not district:
        match = re.match(r"^([\u4e00-\u9fff]{2,18}?(?:自治县|县|区|市))", tail)
        if match:
            district = match.group(1)
    entity = tail[len(district):].strip(" ，、—-：:") if district else tail.strip(" ，、—-：:")
    return {"case_text": case_text, "city": city, "district": district, "entity": entity}


def validate_topic_candidate(
    topic: str,
    *,
    major: str = "",
    advisor_anonymization_required: bool = False,
) -> Dict[str, object]:
    """拦截没有具体案例对象的候选题，避免把拼接式泛题交给用户确认。"""
    text = str(topic or "").strip()
    reasons: List[str] = []
    case_required = major_requires_case_topic(major)
    non_regional_major = _non_regional_major_key(major)
    minimum_length = 10 if not case_required else 18
    if len(text) < minimum_length:
        reasons.append("题目过短，无法说明研究场景与案例对象")
    parts = _extract_case_parts(text)
    case_text = parts["case_text"]
    if not case_text and case_required:
        reasons.append("题目必须使用“明确研究问题——以具体真实对象为例”的完整结构")
    if not case_required and not case_text:
        if non_regional_major == "法学" and not any(
            marker in text for marker in ("诉讼", "责任", "权利", "犯罪", "防卫", "保险", "合同", "侵权", "规则", "效力")
        ):
            reasons.append("法学题目必须落到具体法律争点，不能只写宏观法治建设")
        if non_regional_major == "汉语言文学" and not any(
            marker in text for marker in ("《", "诗", "词", "小说", "散文", "人物", "叙事", "意象", "审美", "语言", "作品")
        ):
            reasons.append("汉语言文学题目必须落到具体作家、作品或文学现象")
        if non_regional_major in PROJECT_EVIDENCE_TOPIC_MAJORS and not (
            "基于" in text and any(marker in text for marker in ("系统", "平台", "网站", "网页"))
            and any(marker in text for marker in ("设计与实现", "设计和实现"))
        ):
            reasons.append("计算机科学与技术系统题应明确技术基础、真实系统对象及“设计与实现”任务边界")
    is_nursing = str(major or "").strip() in NURSING_MAJOR_NAMES
    # “南宁市妇幼保健院”这类全称的城市前缀是机构名称的一部分，不能在
    # 识别到城市后把它截成“妇幼保健院”，否则会误判为泛称。
    nursing_entity = (
        case_text
        if is_nursing and not parts["district"] and any(marker in case_text for marker in NURSING_CASE_MARKERS)
        else parts["entity"]
    )
    nursing_generic_entity = (
        nursing_entity in NURSING_GENERIC_ENTITIES
        or nursing_entity == f"{parts['city']}医院"
    )
    nursing_advisor_anonymized = bool(
        is_nursing
        and advisor_anonymization_required
        and nursing_entity in NURSING_ADVISOR_ANONYMIZED_ENTITIES
    )
    nursing_named_entity = bool(
        is_nursing
        and parts["city"]
        and nursing_entity
        and any(marker in nursing_entity for marker in NURSING_CASE_MARKERS)
        and not nursing_generic_entity
    )
    if case_required and not parts["district"] and not nursing_named_entity and not nursing_advisor_anonymized:
        reasons.append("案例范围必须至少落实到真实县、区或县级市，不能只写地级市")
    if not case_required and case_text:
        placeholders = re.findall(r"某(?:案|作品|小说|诗歌|法院|地区|单位)|[甲乙丙丁]案", case_text)
        if placeholders:
            reasons.append("非地域案例题也必须写出可核验的具体案件、作品或规范对象")
        elif not any(marker in case_text for marker in NON_REGIONAL_CASE_MARKERS):
            reasons.append("“以……为例”时必须明确可核验的案件、作品或规范对象")
    if is_nursing and advisor_anonymization_required and not nursing_advisor_anonymized:
        reasons.append("导师要求匿名时，护理案例必须规范写为“某医院”“某妇幼保健院”或“某专科医院”")
    if is_nursing and nursing_generic_entity and not nursing_advisor_anonymized:
        reasons.append("护理案例必须写出可核验的医院、妇幼保健院或护理服务单元全称，不能只写“医院”等泛称")
    if is_nursing:
        high_dependency = [
            pattern for pattern in NURSING_HIGH_DATA_DEPENDENCY_PATTERNS
            if pattern in text
        ]
        if high_dependency:
            reasons.append(
                "护理默认选题不得依赖病例、问卷或临床原始数据："
                + "、".join(high_dependency[:3])
            )
        if not any(term in text for term in NURSING_LOW_COMPLEXITY_FOCUS_TERMS):
            reasons.append(
                "护理默认选题必须落到健康教育、宣教、培训、操作规范、服务流程、随访提醒或出院指导等可由公开资料完成的具体环节"
            )
    case_entity_for_validation = nursing_entity if is_nursing else parts["entity"]
    if case_required and case_entity_for_validation and not any(marker in case_entity_for_validation for marker in CONCRETE_CASE_MARKERS):
        reasons.append("县区后的案例名称必须是可识别的产业、村镇、社区、场馆、项目或设施")
    if case_required and case_entity_for_validation and any(pattern in case_entity_for_validation for pattern in GENERIC_CASE_ENTITY_PATTERNS):
        reasons.append("案例对象仍是抽象治理机制或泛化服务机构，必须换成具体产业、村镇、社区、场馆、项目或设施")
    if major == "行政管理" and any(pattern in text for pattern in GENERIC_ADMIN_TOPIC_PATTERNS):
        reasons.append("行政管理题目属于已禁止的泛化治理模板")
    return {
        "is_valid": not reasons,
        "reasons": reasons,
        "topic": text,
        "case_text": case_text,
        "case_city": parts["city"],
        "case_district": parts["district"],
        "case_entity": case_entity_for_validation,
        "nursing_named_entity": nursing_named_entity,
        "nursing_advisor_anonymized": nursing_advisor_anonymized,
        "advisor_anonymization_required": bool(advisor_anonymization_required),
        "case_required": case_required,
    }


def validate_topic_candidates_for_display(
    candidates: Sequence[Mapping[str, Any]],
    *,
    major: str,
) -> Dict[str, Any]:
    """候选题发给用户前的硬门禁：具体案例 + 两张本地公开来源卡。"""
    items: List[Dict[str, Any]] = []
    for index, raw in enumerate(candidates or [], 1):
        candidate = dict(raw or {}) if isinstance(raw, Mapping) else {}
        topic = str(candidate.get("topic", "") or "").strip()
        advisor_anonymization_required = bool(candidate.get("advisor_anonymization_required", False))
        topic_report = validate_topic_candidate(
            topic,
            major=major,
            advisor_anonymization_required=advisor_anonymization_required,
        )
        failures = list(topic_report["reasons"])
        valid_cards: List[Dict[str, str]] = []
        direct_case_card_count = 0
        is_nursing = str(major or "").strip() in NURSING_MAJOR_NAMES
        seen_urls = set()
        topic_anchors = _topic_evidence_anchors(topic)
        for card in candidate.get("source_cards", []) or []:
            if not isinstance(card, Mapping):
                continue
            url = str(card.get("url", "") or "").strip()
            parsed = urlparse(url)
            title = str(card.get("title", "") or "").strip()
            excerpt = str(card.get("excerpt", "") or "").strip()
            publisher = str(card.get("publisher", "") or "").strip()
            accessed_at = str(card.get("accessed_at", "") or "").strip()
            evidence_text = title + " " + excerpt
            evidence_anchor = str(
                candidate.get("evidence_case_entity", "")
                if advisor_anonymization_required
                else topic_report.get("case_entity", "")
                or ""
            )
            district_anchor = str(
                candidate.get("evidence_case_district", "")
                if advisor_anonymization_required
                else topic_report.get("case_district", "")
                or ""
            )
            city_anchor = str(
                candidate.get("evidence_case_city", "")
                if advisor_anonymization_required
                else topic_report.get("case_city", "")
                or ""
            )
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or url in seen_urls:
                continue
            if len(title) < 4 or len(excerpt) < 8 or not publisher:
                continue
            if not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", accessed_at):
                continue
            direct_case_match = bool(
                (evidence_anchor and evidence_anchor in evidence_text)
                or (district_anchor and district_anchor in evidence_text)
            )
            nursing_local_policy_match = bool(
                is_nursing
                and city_anchor
                and city_anchor in evidence_text
                and (parsed.netloc.casefold().endswith(".gov.cn") or parsed.netloc.casefold() == "gov.cn")
            )
            subject_match = bool(
                not bool(topic_report.get("case_required", True))
                and any(anchor in evidence_text for anchor in topic_anchors)
            )
            if not direct_case_match and not nursing_local_policy_match and not subject_match:
                continue
            seen_urls.add(url)
            if direct_case_match:
                direct_case_card_count += 1
            valid_cards.append({
                "url": url,
                "title": title,
                "publisher": publisher,
                "accessed_at": accessed_at,
                "host": parsed.netloc.casefold(),
            })
        project_evidence_topic = str(major or "").strip() in PROJECT_EVIDENCE_TOPIC_MAJORS
        if len(valid_cards) < 2 and not project_evidence_topic:
            failures.append("展示候选题前必须核验至少两条明确提及案例对象或所在县区的本地公开来源")
        if is_nursing and direct_case_card_count < 1:
            failures.append("护理论文候选题至少应有一条公开资料直接点名具体医院、妇幼保健院或护理服务单元")
        government_source_required = bool(topic_report.get("case_required", True)) or _non_regional_major_key(major) == "法学"
        if government_source_required and valid_cards and not any(card["host"].endswith(".gov.cn") or card["host"] == "gov.cn" for card in valid_cards):
            failures.append("至少一条候选题来源必须来自政府公开网站")
        items.append({
            "index": index,
            "topic": topic,
            "passed": not failures,
            "failures": failures,
            "case_city": topic_report.get("case_city", ""),
            "case_district": topic_report.get("case_district", ""),
            "case_entity": topic_report.get("case_entity", ""),
            "verified_source_count": len(valid_cards),
            "verified_sources": valid_cards,
        })
    return {
        "schema_version": 1,
        "major": major,
        "passed": bool(items) and all(item["passed"] for item in items),
        "candidate_count": len(items),
        "items": items,
    }


def require_topic_candidates_for_display(
    candidates: Sequence[Mapping[str, Any]],
    *,
    major: str,
) -> Dict[str, Any]:
    report = validate_topic_candidates_for_display(candidates, major=major)
    if not report["passed"]:
        summaries = []
        for item in report["items"]:
            if not item["passed"]:
                summaries.append(f"第{item['index']}题：{'；'.join(item['failures'])}")
        raise TopicCandidateError("候选题禁止展示：" + "；".join(summaries))
    return report


def validate_teacher_topic_requirements(topic: str, *, teacher_name: str, major: str) -> dict[str, object]:
    """选题展示前应用该教师已闭环的题目要求，避免把别的老师规则套来套去。"""
    from .teacher_requirements import list_teacher_requirements
    failures: list[str] = []
    if str(major or '').strip() in NURSING_MAJOR_NAMES:
        for item in list_teacher_requirements(teacher_name):
            scope = dict(item.get('scope', {}) or {})
            if scope.get('major') and scope.get('major') != major:
                continue
            if scope.get('document_type') and scope.get('document_type') != 'proposal':
                continue
            prevention = dict(item.get('prevention', {}) or {})
            values = prevention.get('values', [])
            if isinstance(values, str):
                values = [values]
            kind = prevention.get('type')
            if kind == 'required_body_terms':
                failures.extend(str(v) for v in values if str(v).strip() not in str(topic))
            if kind == 'forbidden_body_terms':
                failures.extend('禁止使用：' + str(v) for v in values if str(v).strip() in str(topic))
    return {'passed': not failures, 'failures': failures, 'teacher_name': teacher_name}


def require_teacher_topic_requirements(topic: str, *, teacher_name: str, major: str) -> dict[str, object]:
    report = validate_teacher_topic_requirements(topic, teacher_name=teacher_name, major=major)
    if not report['passed']:
        raise TopicCandidateError('未满足指导教师的选题要求：' + '；'.join(report['failures']))
    return report

DEFAULT_TOPIC_BLUEPRINTS: List[Tuple[str, str]] = [
    ("高质量发展背景下基层治理效能提升研究", "基层治理实践"),
    ("公共服务优化视角下协同治理机制研究", "公共服务平台"),
    ("数字化转型背景下服务能力提升研究", "数字化服务场景"),
    ("城乡融合发展背景下机制优化研究", "基层治理场景"),
    ("区域治理现代化背景下路径创新研究", "治理实践"),
]


def extract_explicit_case_region(
    hint_text: str,
    regions: Optional[Dict[str, Sequence[str]]] = None,
) -> Optional[Tuple[str, Optional[str]]]:
    """从提示文本中识别用户显式指定的地区。"""

    text = str(hint_text or "").strip()
    if not text:
        return None

    active_regions = regions or GUANGXI_CASE_REGION_POOL

    for city, districts in active_regions.items():
        if city in text:
            for district in districts:
                if district in text:
                    return city, district
            return city, None

    for district, city in DISTRICT_TO_CITY.items():
        if district in text and city in active_regions:
            return city, district

    return None


def extract_topic_city(
    topic: str,
    regions: Optional[Dict[str, Sequence[str]]] = None,
) -> Optional[str]:
    """从题目文本中提取所属地市。"""

    text = str(topic or "").strip()
    if not text:
        return None

    active_regions = regions or GUANGXI_CASE_REGION_POOL

    for city in active_regions:
        if city in text:
            return city

    for district, city in DISTRICT_TO_CITY.items():
        if district in text and city in active_regions:
            return city

    return None


def extract_recent_cities(
    topics: Optional[Sequence[str]],
    *,
    recent_window: int = 15,
    regions: Optional[Dict[str, Sequence[str]]] = None,
) -> List[str]:
    """从历史题目中提取近期已使用的地市。"""

    if not topics:
        return []

    active_regions = regions or GUANGXI_CASE_REGION_POOL
    recent_topics = [str(item) for item in topics[-recent_window:] if str(item).strip()]
    recent_cities: List[str] = []
    for item in recent_topics:
        city = extract_topic_city(item, active_regions)
        if city and city not in recent_cities:
            recent_cities.append(city)
    return recent_cities


def choose_focus_cities(
    *,
    count: int = 3,
    hint_text: str = "",
    exclude_topics: Optional[Sequence[str]] = None,
    regions: Optional[Dict[str, Sequence[str]]] = None,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """为同一批题目选择重点关注城市。

    - 用户显式指定地区时：严格返回指定城市，不做跨地市轮换。
    - 未指定地区时：优先避开近期历史中已重复使用的城市。
    """

    active_regions = regions or GUANGXI_CASE_REGION_POOL
    requested = extract_explicit_case_region(hint_text, active_regions)
    if requested:
        return [requested[0]]

    randomizer = rng or random.Random()
    city_names = list(active_regions.keys())
    recent_cities = extract_recent_cities(exclude_topics, regions=active_regions)
    available = [city for city in city_names if city not in recent_cities]
    if len(available) < max(1, count):
        available = city_names[:]
    randomizer.shuffle(available)
    return available[: max(1, min(count, len(available)))]


def choose_case_locations(
    *,
    count: int,
    hint_text: str = "",
    exclude_topics: Optional[Sequence[str]] = None,
    regions: Optional[Dict[str, Sequence[str]]] = None,
    rng: Optional[random.Random] = None,
) -> List[Tuple[str, str]]:
    """选择题目使用的地区锚点。"""

    active_regions = regions or GUANGXI_CASE_REGION_POOL
    requested = extract_explicit_case_region(hint_text, active_regions)
    randomizer = rng or random.Random()

    if requested:
        city, district = requested
        if district:
            return [(city, district) for _ in range(max(1, count))]

        districts = list(active_regions.get(city, [])) or [city]
        randomizer.shuffle(districts)
        return [(city, districts[idx % len(districts)]) for idx in range(max(1, count))]

    focus_cities = choose_focus_cities(
        count=min(max(1, count), len(active_regions)),
        hint_text=hint_text,
        exclude_topics=exclude_topics,
        regions=active_regions,
        rng=randomizer,
    )

    locations: List[Tuple[str, str]] = []
    for city in focus_cities:
        districts = list(active_regions.get(city, []))
        if not districts:
            continue
        randomizer.shuffle(districts)
        locations.append((city, districts[0]))

    if not locations:
        return [("南宁市", "青秀区")]

    while len(locations) < max(1, count):
        city = focus_cities[len(locations) % len(focus_cities)]
        districts = list(active_regions.get(city, []))
        district = districts[len(locations) % len(districts)] if districts else city
        locations.append((city, district))

    return locations[: max(1, count)]


def validate_topic_region_diversity(
    topics: Sequence[str],
    *,
    hint_text: str = "",
    regions: Optional[Dict[str, Sequence[str]]] = None,
) -> Dict[str, object]:
    """检查一批题目的地区分布是否合理。"""

    active_regions = regions or GUANGXI_CASE_REGION_POOL
    explicit = extract_explicit_case_region(hint_text, active_regions)
    clean_topics = [str(item).strip() for item in topics if str(item).strip()]
    city_hits = [extract_topic_city(item, active_regions) for item in clean_topics]
    missing_city_topics = [topic for topic, city in zip(clean_topics, city_hits) if not city]
    valid_cities = [city for city in city_hits if city]
    counts = Counter(valid_cities)
    dominant_city, dominant_count = ("", 0)
    if counts:
        dominant_city, dominant_count = counts.most_common(1)[0]

    if explicit:
        expected_city = explicit[0]
        is_valid = (
            bool(clean_topics)
            and not missing_city_topics
            and all(city == expected_city for city in valid_cities)
        )
    else:
        is_valid = (
            bool(clean_topics)
            and not missing_city_topics
            and len(set(valid_cities)) >= min(2, len(valid_cities))
            and dominant_count <= max(1, len(valid_cities) // 2)
        )

    return {
        "is_valid": is_valid,
        "explicit_city": explicit[0] if explicit else None,
        "unique_city_count": len(set(valid_cities)),
        "dominant_city": dominant_city or None,
        "dominant_count": dominant_count,
        "missing_city_topics": missing_city_topics,
    }


def build_region_balanced_fallback_topics(
    *,
    major: str,
    count: int,
    hint_text: str = "",
    exclude_topics: Optional[Sequence[str]] = None,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """构造一组地区分布均衡的兜底题目。"""

    randomizer = rng or random.Random()
    used_topics = {str(item).strip() for item in (exclude_topics or []) if str(item).strip()}
    non_regional_key = _non_regional_major_key(major)
    if non_regional_key in NON_REGIONAL_FALLBACK_TOPICS:
        candidates = [
            topic for topic in NON_REGIONAL_FALLBACK_TOPICS[non_regional_key]
            if topic not in used_topics and bool(validate_topic_candidate(topic, major=major)["is_valid"])
        ]
        randomizer.shuffle(candidates)
        return candidates[: max(1, count)]

    if major == "行政管理":
        requested = extract_explicit_case_region(hint_text)
        if requested and requested[1]:
            local_candidates = [
                topic for topic in ADMINISTRATION_CASE_TOPICS_BY_DISTRICT.get(requested, ())
                if topic not in used_topics and bool(validate_topic_candidate(topic, major=major)["is_valid"])
            ]
            randomizer.shuffle(local_candidates)
            return local_candidates[: max(1, count)]
        candidates = [topic for topic in ADMINISTRATION_CASE_TOPICS if topic not in used_topics]
        randomizer.shuffle(candidates)
        return candidates[: max(1, count)]

    if major in NURSING_MAJOR_NAMES:
        # 护理学候选题不能用地区池拼接出未经核验的医院名称。数量不足时宁可
        # 少给候选，也不能以泛化或高数据依赖题目凑数。
        candidates = [
            topic for topic in NURSING_LOW_COMPLEXITY_FALLBACK_TOPICS
            if topic not in used_topics
        ]
        return candidates[: max(1, count)]

    blueprints = list(MAJOR_TOPIC_BLUEPRINTS.get(major, DEFAULT_TOPIC_BLUEPRINTS))
    randomizer.shuffle(blueprints)
    locations = choose_case_locations(
        count=max(1, count),
        hint_text=hint_text,
        exclude_topics=exclude_topics,
        rng=randomizer,
    )

    topics: List[str] = []
    for index in range(max(1, count) * 2):
        title, obj = blueprints[index % len(blueprints)]
        city, district = locations[index % len(locations)]
        # 行政管理题目使用明确案例对象；其他专业维持既有地区兜底策略。
        topic = f"{title}——以{city}{district}{obj}为例"
        if not bool(validate_topic_candidate(topic, major=major)["is_valid"]):
            continue
        if topic in used_topics or topic in topics:
            continue
        topics.append(topic)
        if len(topics) >= max(1, count):
            break

    return topics[: max(1, count)]


def repair_or_rebuild_topics(
    *,
    topics: Sequence[str],
    major: str,
    count: int,
    hint_text: str = "",
    exclude_topics: Optional[Sequence[str]] = None,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """对模型返回的题目做去重和地区分布校验，必要时回退到均衡兜底。"""

    deduplicated: List[str] = []
    seen = set()
    for raw in topics or []:
        text = str(raw).strip()
        if not text or text in seen:
            continue
        if not bool(validate_topic_candidate(text, major=major)["is_valid"]):
            continue
        seen.add(text)
        deduplicated.append(text)
        if len(deduplicated) >= max(1, count):
            break

    if not major_requires_case_topic(major):
        if len(deduplicated) >= max(1, count):
            return deduplicated[: max(1, count)]
        return build_region_balanced_fallback_topics(
            major=major,
            count=count,
            hint_text=hint_text,
            exclude_topics=exclude_topics,
            rng=rng,
        )

    report = validate_topic_region_diversity(deduplicated, hint_text=hint_text)
    if len(deduplicated) >= max(1, count) and bool(report["is_valid"]):
        return deduplicated[: max(1, count)]

    # 模型刚返回但未通过地区均衡验收的题目也属于本轮失败历史。
    # 若不加入排除集，随机兜底仍可能再次抽到同一地市，造成批量选题
    # 在相同输入下偶发通过、偶发失败。
    rebuild_exclusions = [
        *[str(item).strip() for item in (exclude_topics or []) if str(item).strip()],
        *deduplicated,
    ]
    return build_region_balanced_fallback_topics(
        major=major,
        count=count,
        hint_text=hint_text,
        exclude_topics=rebuild_exclusions,
        rng=rng,
    )
