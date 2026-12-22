# -*- coding: utf-8 -*-
"""
统一的文献检索查询规划层。

职责：
1. 将论文题目解析为结构化检索意图
2. 生成分层的查询组，避免直接使用完整题目原文检索
3. 支持规则优先、AI 增强、规则兜底
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

try:
    from config.major_profiles import get_major_profile
except ImportError:
    get_major_profile = None

from .keyword_expander import KeywordExpander


GENERIC_NOISE_WORDS = {
    "研究", "分析", "探讨", "探究", "对策", "路径", "策略", "问题",
    "建议", "视角", "背景下", "视域下", "关于", "基于", "以", "为例",
    "实践", "现状", "发展", "启示", "影响", "机制",
}
GENERIC_QUERY_TERMS = GENERIC_NOISE_WORDS | {
    "学术术语", "文献", "文献研究", "案例分析", "比较分析", "调查研究",
    "案例", "比较", "调查", "实证", "访谈", "问卷", "观察", "行动",
}
GENERIC_METHOD_TERMS = {
    "文献研究", "案例分析", "比较分析", "调查研究", "实证研究",
}
GENERIC_METHOD_BASE_TERMS = {
    "文献", "案例", "比较", "调查", "实证", "访谈", "问卷", "观察",
    "行动", "分析", "研究", "测试", "实验", "设计",
}
SPECIAL_OBJECT_HINTS = [
    "小学生", "中学生", "大学生", "青少年", "儿童", "学生",
]
SPECIAL_DOMAIN_HINTS = [
    "心理危机干预", "心理健康教育", "心理健康", "危机干预",
    "家校社协同", "协同育人",
]
SPECIAL_CONSTRAINT_HINTS = [
    "家校社协同", "协同育人", "多元协同",
]
FEATURE_REGION_HINTS = {
    "柳州螺蛳粉": "柳州",
    "六堡茶": "梧州",
    "德天瀑布": "崇左",
    "北海银滩": "北海",
    "桂林山水": "桂林",
}
FEATURE_OBJECT_HINTS = list(FEATURE_REGION_HINTS.keys())

MAJOR_DIRECTION_HINTS = {
    "行政管理": ["公共服务", "基层治理", "政策执行", "数字政府", "治理能力"],
    "法学": ["法律规制", "权利保障", "司法救济", "行政执法", "制度完善"],
    "会计学": ["内部控制", "财务风险", "成本管理", "审计质量", "财务绩效"],
    "工商管理": ["战略管理", "品牌建设", "市场营销", "运营模式", "服务质量"],
    "汉语言文学": ["叙事策略", "审美意蕴", "文化认同", "文本分析", "文学价值"],
    "学前教育": ["游戏化教学", "家园共育", "早期发展", "课程建设", "教师专业发展"],
    "小学教育": ["小学教育", "家校社协同", "心理健康教育", "危机干预", "学生心理"],
    "计算机科学与技术": ["系统架构", "算法优化", "数据处理", "性能测试", "智能系统"],
    "土木工程": ["结构设计", "施工技术", "质量控制", "工程管理", "安全监测"],
    "护理学": ["护理干预", "健康教育", "生活质量", "临床护理", "循证护理"],
    "金融学": ["金融风险", "普惠金融", "资产配置", "融资约束", "风险防控"],
}

MAJOR_DOMAIN_HINTS = {
    "行政管理": "公共管理",
    "法学": "法律",
    "会计学": "会计",
    "工商管理": "管理",
    "汉语言文学": "文学",
    "学前教育": "学前教育",
    "小学教育": "小学教育",
    "计算机科学与技术": "计算机",
    "土木工程": "土木工程",
    "护理学": "护理",
    "金融学": "金融",
}


@dataclass
class QueryGroup:
    """按优先级组织的查询集合。"""

    stage: str
    label: str
    queries: List[str]
    reason: str = ""


@dataclass
class QueryPlan:
    """结构化的检索计划。"""

    original_topic: str
    clean_topic: str
    entities: Dict[str, str] = field(default_factory=dict)
    core_keywords: List[str] = field(default_factory=list)
    expanded_keywords: List[str] = field(default_factory=list)
    query_groups: List[QueryGroup] = field(default_factory=list)
    negative_keywords: List[str] = field(default_factory=list)
    search_mode: str = "precision"
    planner_source: str = "rule"
    debug_notes: List[str] = field(default_factory=list)

    @property
    def anchor_terms(self) -> List[str]:
        """用于相关性判定的高权重词。"""
        ordered: List[str] = []
        for key in ("object", "domain", "region", "constraint"):
            value = (self.entities or {}).get(key, "").strip()
            if value and value not in ordered:
                ordered.append(value)
        for keyword in self.core_keywords:
            if keyword and keyword not in ordered:
                ordered.append(keyword)
        return ordered

    def flat_queries(self) -> List[str]:
        """将分组查询拍平成按优先级排序的列表。"""
        queries: List[str] = []
        seen = set()
        for group in self.query_groups:
            for query in group.queries:
                normalized = query.strip()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    queries.append(normalized)
        return queries

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["query_groups"] = [asdict(group) for group in self.query_groups]
        return data


class QueryPlanner:
    """统一的查询规划器。"""

    def __init__(
        self,
        keyword_expander: Optional[KeywordExpander] = None,
        ai_generator: Optional[Any] = None,
    ) -> None:
        self.keyword_expander = keyword_expander or KeywordExpander()
        self.ai_generator = ai_generator

    def plan(
        self,
        topic: str,
        major: str = "",
        mode: str = "precision",
        enable_ai: bool = True,
        ai_generator: Optional[Any] = None,
    ) -> QueryPlan:
        """生成统一的检索计划。"""
        rule_plan = self._build_rule_plan(topic=topic, major=major, mode=mode)

        planner = ai_generator or self.ai_generator
        if enable_ai and planner is not None:
            ai_plan = self._build_ai_plan(
                topic=topic,
                major=major,
                mode=mode,
                planner=planner,
            )
            if ai_plan:
                return self._merge_plans(rule_plan, ai_plan)

        return rule_plan

    def ensure_plan(
        self,
        topic: str,
        query_plan: Optional[Any] = None,
        major: str = "",
        mode: str = "precision",
    ) -> QueryPlan:
        """兼容字典/对象输入，统一返回 QueryPlan。"""
        if isinstance(query_plan, QueryPlan):
            return query_plan

        if isinstance(query_plan, dict):
            groups = [
                QueryGroup(**group) if isinstance(group, dict) else group
                for group in query_plan.get("query_groups", [])
            ]
            return QueryPlan(
                original_topic=query_plan.get("original_topic", topic),
                clean_topic=query_plan.get("clean_topic", self._clean_topic(topic)),
                entities=query_plan.get("entities", {}),
                core_keywords=query_plan.get("core_keywords", []),
                expanded_keywords=query_plan.get("expanded_keywords", []),
                query_groups=groups,
                negative_keywords=query_plan.get("negative_keywords", []),
                search_mode=query_plan.get("search_mode", mode),
                planner_source=query_plan.get("planner_source", "rule"),
                debug_notes=query_plan.get("debug_notes", []),
            )

        return self.plan(topic=topic, major=major, mode=mode, enable_ai=False)

    def _build_rule_plan(
        self,
        topic: str,
        major: str,
        mode: str,
    ) -> QueryPlan:
        clean_topic = self._clean_topic(topic)
        extracted = self.keyword_expander.extract_keywords(topic)
        major_terms = self._extract_major_terms(major)
        expanded = self.keyword_expander.generate_search_strategies(topic)
        merged_expanded = self._merge_terms(expanded, major_terms)
        entities = self._extract_entities(topic, extracted, major_terms=major_terms)
        if not entities.get("domain"):
            entities["domain"] = self._infer_major_domain(major, major_terms)
        core_keywords = self._compose_core_keywords(
            clean_topic, extracted + major_terms, entities
        )
        query_groups = self._build_query_groups(
            clean_topic=clean_topic,
            entities=entities,
            core_keywords=core_keywords,
            expanded_keywords=merged_expanded,
            mode=mode,
        )
        if not any(group.queries for group in query_groups):
            fallback_query = clean_topic or self._clean_topic(topic) or topic[:24].strip()
            query_groups = [
                QueryGroup(
                    stage="fallback",
                    label="保底检索",
                    queries=[fallback_query],
                    reason="实体提取不足时至少保留一组可直接检索的短查询",
                )
            ]
            if fallback_query and fallback_query not in core_keywords:
                core_keywords = self._merge_terms(core_keywords, [fallback_query])

        notes = [
            f"major={major}" if major else "major=<empty>",
            f"major_terms={','.join(major_terms[:6])}" if major_terms else "major_terms=<empty>",
            "planner=rule",
        ]

        return QueryPlan(
            original_topic=topic,
            clean_topic=clean_topic,
            entities=entities,
            core_keywords=core_keywords,
            expanded_keywords=merged_expanded,
            query_groups=query_groups,
            negative_keywords=sorted(GENERIC_NOISE_WORDS),
            search_mode=mode,
            planner_source="rule",
            debug_notes=notes,
        )

    def _build_ai_plan(
        self,
        topic: str,
        major: str,
        mode: str,
        planner: Any,
    ) -> Optional[QueryPlan]:
        major_terms = self._extract_major_terms(major)
        prompt = f"""请将以下论文题目拆解为用于中文学术文献检索的查询计划，并严格输出 JSON。

论文题目：{topic}
专业：{major or "未提供"}
检索模式：{mode}
专业固定提词方向：{", ".join(major_terms[:8]) if major_terms else "无"}

输出 JSON 结构：
{{
  "clean_topic": "清洗后的短题目",
  "entities": {{
    "region": "地域词，没有则空字符串",
    "object": "研究对象",
    "domain": "学科/领域词",
    "method": "研究方法或视角，没有则空字符串",
    "constraint": "案例、年份或场景限制，没有则空字符串"
  }},
  "core_keywords": ["核心词1", "核心词2", "核心词3"],
  "expanded_keywords": ["扩展词1", "扩展词2", "扩展词3"],
  "query_groups": [
    {{
      "stage": "precision",
      "label": "精准检索",
      "queries": ["查询1", "查询2"],
      "reason": "为什么这样搜"
    }},
    {{
      "stage": "balanced",
      "label": "扩展检索",
      "queries": ["查询3", "查询4"],
      "reason": "为什么这样搜"
    }},
    {{
      "stage": "fallback",
      "label": "兜底检索",
      "queries": ["查询5", "查询6"],
      "reason": "为什么这样搜"
    }}
  ],
  "negative_keywords": ["研究", "分析"]
}}

要求：
1. 不要把完整长题目原封不动作为唯一查询词。
2. 查询词要更像知网/万方可用的短语，不要太长。
3. 优先保留研究对象、地域、领域词，弱化“研究/分析/路径/对策”等噪声词。
4. 只输出 JSON，不要附加说明。"""

        raw = self._call_ai(planner, prompt)
        if not raw:
            return None

        parsed = self._parse_json(raw)
        if not parsed:
            return None

        groups: List[QueryGroup] = []
        for group in parsed.get("query_groups", []):
            if not isinstance(group, dict):
                continue
            queries = self._normalize_terms(group.get("queries", []))
            if not queries:
                continue
            groups.append(
                QueryGroup(
                    stage=str(group.get("stage", "balanced")).strip() or "balanced",
                    label=str(group.get("label", "AI 规划")).strip() or "AI 规划",
                    queries=queries,
                    reason=str(group.get("reason", "")).strip(),
                )
            )

        if not groups:
            return None

        return QueryPlan(
            original_topic=topic,
            clean_topic=str(parsed.get("clean_topic", "")).strip() or self._clean_topic(topic),
            entities=parsed.get("entities", {}) if isinstance(parsed.get("entities", {}), dict) else {},
            core_keywords=self._normalize_terms(parsed.get("core_keywords", [])),
            expanded_keywords=self._normalize_terms(parsed.get("expanded_keywords", [])),
            query_groups=groups,
            negative_keywords=self._normalize_terms(parsed.get("negative_keywords", [])),
            search_mode=mode,
            planner_source="ai",
            debug_notes=["planner=ai"],
        )

    def _merge_plans(self, rule_plan: QueryPlan, ai_plan: QueryPlan) -> QueryPlan:
        """以 AI 结果为主，保留规则计划兜底。"""
        entities = dict(rule_plan.entities)
        entities.update({k: v for k, v in ai_plan.entities.items() if v})

        merged_groups = list(ai_plan.query_groups)
        fallback_queries = ai_plan.flat_queries()
        for rule_group in rule_plan.query_groups:
            queries = [query for query in rule_group.queries if query not in fallback_queries]
            if queries:
                merged_groups.append(
                    QueryGroup(
                        stage=rule_group.stage,
                        label=f"{rule_group.label}-规则兜底",
                        queries=queries,
                        reason=rule_group.reason,
                    )
                )

        return QueryPlan(
            original_topic=rule_plan.original_topic,
            clean_topic=ai_plan.clean_topic or rule_plan.clean_topic,
            entities=entities,
            core_keywords=self._merge_terms(ai_plan.core_keywords, rule_plan.core_keywords),
            expanded_keywords=self._merge_terms(ai_plan.expanded_keywords, rule_plan.expanded_keywords),
            query_groups=merged_groups,
            negative_keywords=self._merge_terms(ai_plan.negative_keywords, rule_plan.negative_keywords),
            search_mode=ai_plan.search_mode or rule_plan.search_mode,
            planner_source="ai+rule",
            debug_notes=rule_plan.debug_notes + ai_plan.debug_notes,
        )

    def _build_query_groups(
        self,
        clean_topic: str,
        entities: Dict[str, str],
        core_keywords: List[str],
        expanded_keywords: List[str],
        mode: str,
    ) -> List[QueryGroup]:
        region = entities.get("region", "").strip()
        obj = entities.get("object", "").strip()
        domain = entities.get("domain", "").strip()
        constraint = entities.get("constraint", "").strip()

        precision_queries: List[str] = []
        balanced_queries: List[str] = []
        fallback_queries: List[str] = []

        precision_queries.extend(
            self._build_combo_queries(region, obj, domain, constraint, max_queries=4)
        )

        if obj and domain:
            balanced_queries.append(f"{obj} {domain}")
        if region and obj:
            balanced_queries.append(f"{region} {obj}")
        if region and domain:
            balanced_queries.append(f"{region} {domain}")
        for query in core_keywords[:5]:
            if query not in balanced_queries:
                balanced_queries.append(query)
        for query in expanded_keywords[:5]:
            if query not in balanced_queries:
                balanced_queries.append(query)

        fallback_queries.extend(expanded_keywords[5:9])
        fallback_queries.extend(core_keywords[5:8])
        for token in (obj, domain, clean_topic):
            if token and token not in fallback_queries:
                fallback_queries.append(token)
        if not fallback_queries:
            fallback_queries.append(clean_topic)

        groups = [
            QueryGroup(
                stage="precision",
                label="精准检索",
                queries=self._normalize_terms(precision_queries),
                reason="优先保留地域、研究对象和领域词，提高前排结果相关性。",
            ),
            QueryGroup(
                stage="balanced",
                label="扩展检索",
                queries=self._normalize_terms(balanced_queries),
                reason="在保证研究对象稳定的前提下放宽部分约束，提高召回率。",
            ),
            QueryGroup(
                stage="fallback",
                label="兜底检索",
                queries=self._normalize_terms(fallback_queries),
                reason="当精确查询结果不足时，用短语和上位词兜底。",
            ),
        ]

        if mode == "recall":
            groups[1], groups[2] = groups[2], groups[1]

        return [group for group in groups if group.queries]

    def _build_combo_queries(
        self,
        region: str,
        obj: str,
        domain: str,
        constraint: str,
        max_queries: int = 4,
    ) -> List[str]:
        combos = [
            self._merge_query_parts(region, obj, domain),
            self._merge_query_parts(region, obj, constraint),
            self._merge_query_parts(obj, domain, constraint),
            self._merge_query_parts(region, domain),
            self._merge_query_parts(obj, domain),
        ]
        return [combo for combo in combos if combo][:max_queries]

    def _extract_entities(
        self,
        topic: str,
        extracted: List[str],
        major_terms: Optional[List[str]] = None,
    ) -> Dict[str, str]:
        feature_region = self._resolve_feature_region(topic)
        region = feature_region or self._first_match(
            topic,
            getattr(self.keyword_expander, "REGIONS", []),
        )
        domain = (
            self._match_priority_phrase(topic, SPECIAL_DOMAIN_HINTS)
            or self._first_match(topic, getattr(self.keyword_expander, "DOMAIN_WORDS", []))
        )
        methods = [
            "实证", "案例", "比较", "调查", "评价", "路径", "对策", "视角",
            "机制", "模型", "满意度", "影响因素",
        ]
        method = self._first_match(topic, methods)
        special_object = (
            self._match_priority_phrase(topic, FEATURE_OBJECT_HINTS)
            or self._match_priority_phrase(topic, SPECIAL_OBJECT_HINTS)
        )
        special_constraint = self._match_priority_phrase(topic, SPECIAL_CONSTRAINT_HINTS)

        object_candidates = []
        for keyword in extracted:
            candidate = self._shrink_object_candidate(
                keyword,
                region=region,
                domain=domain,
                method=method,
                major_terms=major_terms or [],
            )
            if not candidate:
                continue
            if candidate in {region, domain, method}:
                continue
            if self._is_region_like(candidate):
                continue
            if candidate in GENERIC_NOISE_WORDS:
                continue
            if candidate not in object_candidates:
                object_candidates.append(candidate)

        obj = special_object or (object_candidates[0] if object_candidates else self._guess_object(
            topic,
            major_terms=major_terms or [],
        ))
        if self._is_region_like(obj):
            obj = special_object or ""
        constraint = special_constraint or self._extract_constraint(topic)

        return {
            "region": region,
            "object": obj,
            "domain": domain,
            "method": method,
            "constraint": constraint,
        }

    def _compose_core_keywords(
        self,
        clean_topic: str,
        extracted: List[str],
        entities: Dict[str, str],
    ) -> List[str]:
        candidates = [
            entities.get("object", ""),
            entities.get("domain", ""),
            entities.get("region", ""),
            entities.get("constraint", ""),
            clean_topic,
            *extracted,
        ]
        return self._normalize_terms(candidates)[:8]

    def _extract_major_terms(self, major: str) -> List[str]:
        if not major:
            return []
        profile_terms: List[str] = []
        if get_major_profile is not None:
            try:
                profile = get_major_profile(major) or {}
                profile_terms.extend(
                    self._extract_terms_from_keywords_style(
                        str(profile.get("keywords_style", ""))
                    )
                )
                profile_terms.extend(
                    self._normalize_method_terms(
                        profile.get("research_methods", [])
                    )
                )
            except Exception:
                profile_terms = []

        major_terms = self._merge_terms(
            MAJOR_DIRECTION_HINTS.get(major, []),
            profile_terms,
        )
        return major_terms[:8]

    def _infer_major_domain(self, major: str, major_terms: List[str]) -> str:
        if major in MAJOR_DOMAIN_HINTS:
            return MAJOR_DOMAIN_HINTS[major]
        for term in major_terms:
            if len(term) >= 2:
                return term
        return ""

    def _extract_terms_from_keywords_style(self, keywords_style: str) -> List[str]:
        if not keywords_style:
            return []

        match = re.search(r"如[:：](.+)", keywords_style)
        text = match.group(1) if match else keywords_style
        parts = re.split(r"[、，,；;]\s*", text)
        return self._normalize_terms(parts)

    def _normalize_method_terms(self, methods: List[Any]) -> List[str]:
        normalized: List[str] = []
        for method in methods or []:
            text = str(method).strip()
            if not text:
                continue
            text = re.sub(r"(研究法|分析法|调查法|设计法|测试法|实验法)$", "", text)
            text = text.strip()
            if (
                len(text) >= 2
                and text not in GENERIC_METHOD_TERMS
                and text not in GENERIC_METHOD_BASE_TERMS
            ):
                normalized.append(text)
        return self._normalize_terms(normalized)

    def _clean_topic(self, topic: str) -> str:
        if hasattr(self.keyword_expander, "clean_keyword"):
            cleaned = self.keyword_expander.clean_keyword(topic)
            if cleaned:
                return cleaned
        text = topic
        for word in GENERIC_NOISE_WORDS:
            text = text.replace(word, " ")
        text = re.sub(r"[，。、“”‘’：:（）()\-—_,;；\s]+", " ", text)
        text = " ".join(part for part in text.split() if part)
        return text[:24].strip() or topic[:24].strip()

    def _extract_constraint(self, topic: str) -> str:
        case_match = re.search(r"基于(.+?)的个案", topic)
        if case_match:
            return case_match.group(1).strip()
        case_match = re.search(r"以(.+?)为例", topic)
        if case_match:
            return case_match.group(1).strip()
        year_match = re.search(r"(20\d{2})", topic)
        if year_match:
            return year_match.group(1)
        return ""

    def _shrink_object_candidate(
        self,
        candidate: str,
        region: str,
        domain: str,
        method: str,
        major_terms: List[str],
    ) -> str:
        text = str(candidate).strip()
        if not text:
            return ""

        if region and text.startswith(region) and len(text) > len(region) + 2:
            text = text[len(region):]

        text = re.sub(r"^(基于|关于|面向|针对|对)", "", text)
        text = re.sub(r"(背景下|视角下|视域下|情境下)", " ", text)
        text = re.sub(r"(研究|分析|探讨|探究|路径|对策|建议|机制)$", "", text)
        text = re.sub(r"\s+", " ", text).strip()

        if len(text) > 12:
            phrase_pool = list(major_terms) + list(
                getattr(self.keyword_expander, "CORE_PHRASES_4", [])
            )
            for phrase in phrase_pool:
                if phrase and phrase in text and phrase not in {domain, method}:
                    return phrase

            segments = re.split(r"[的与及和在对]", text)
            segments = [
                segment.strip()
                for segment in segments
                if 2 <= len(segment.strip()) <= 12
            ]
            if segments:
                return max(segments, key=len)

            text = text[:12]

        return text

    def _merge_query_parts(self, *parts: str) -> str:
        merged: List[str] = []
        for part in parts:
            token = str(part or "").strip()
            if not token:
                continue
            if any(token in existing or existing in token for existing in merged):
                if token not in merged and not any(existing in token for existing in merged):
                    merged.append(token)
                continue
            merged.append(token)
        return " ".join(merged)

    def _resolve_feature_region(self, topic: str) -> str:
        for feature, region in FEATURE_REGION_HINTS.items():
            if feature and feature in topic:
                return region
        return ""

    def _is_region_like(self, text: str) -> bool:
        token = str(text or "").strip()
        if not token:
            return False
        regions = getattr(self.keyword_expander, "REGIONS", [])
        if token in regions:
            return True
        if re.fullmatch(r"[\u4e00-\u9fff]{2,}(省|市|区|县|州|镇|乡|村)", token):
            return True
        return False

    def _guess_object(self, topic: str, major_terms: Optional[List[str]] = None) -> str:
        special_object = (
            self._match_priority_phrase(topic, FEATURE_OBJECT_HINTS)
            or self._match_priority_phrase(topic, SPECIAL_OBJECT_HINTS)
        )
        if special_object:
            return special_object
        for term in major_terms or []:
            if term and term in topic:
                return term
        phrases = getattr(self.keyword_expander, "CORE_PHRASES_4", [])
        for phrase in phrases:
            if phrase in topic:
                return phrase
        text = re.sub(r"[^\u4e00-\u9fff]", "", topic)
        return text[:6]

    def _first_match(self, topic: str, keywords: List[str]) -> str:
        for keyword in keywords:
            if keyword and keyword in topic:
                return keyword
        return ""

    def _match_priority_phrase(self, topic: str, phrases: List[str]) -> str:
        for phrase in phrases:
            if phrase and phrase in topic:
                return phrase
        return ""

    def _normalize_terms(self, values: List[Any]) -> List[str]:
        normalized: List[str] = []
        seen = set()

        for value in values:
            if not value:
                continue
            if isinstance(value, list):
                for item in self._normalize_terms(value):
                    if item not in seen:
                        seen.add(item)
                        normalized.append(item)
                continue

            term = str(value).strip()
            if not term:
                continue

            term = re.sub(r"\s+", " ", term)
            if term in GENERIC_QUERY_TERMS:
                continue
            if not self._is_valid_search_term(term):
                continue
            if term not in seen:
                seen.add(term)
                normalized.append(term)

        return normalized

    def _is_valid_search_term(self, term: str) -> bool:
        """过滤乱码、纯方法词和明显不可检索的短词。"""
        text = str(term).strip()
        if not text:
            return False

        if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9\s]+", text):
            return False

        compact = text.replace(" ", "")
        if compact in GENERIC_QUERY_TERMS or compact in GENERIC_METHOD_BASE_TERMS:
            return False

        if len(compact) < 2:
            return False

        if re.fullmatch(r"[A-Za-z0-9]+", compact):
            return len(compact) >= 3

        return True

    def _merge_terms(self, primary: List[str], secondary: List[str]) -> List[str]:
        return self._normalize_terms(list(primary) + list(secondary))

    def _parse_json(self, raw: str) -> Optional[Dict[str, Any]]:
        content = raw.strip()
        if "```" in content:
            fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.S)
            if fence_match:
                content = fence_match.group(1).strip()

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"(\{.*\})", content, re.S)
            if not match:
                return None
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                return None

    def _call_ai(self, planner: Any, prompt: str) -> str:
        if hasattr(planner, "client") and hasattr(planner.client, "generate"):
            return planner.client.generate(prompt)
        if hasattr(planner, "generate") and callable(planner.generate):
            return planner.generate(prompt)
        return ""
