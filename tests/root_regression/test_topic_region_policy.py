# -*- coding: utf-8 -*-
"""题目地区偏置修正回归测试。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
from pathlib import Path
from typing import Optional

from src.core.legacy_text_generator import ThesisGenerator
from src.core.legacy_remote_generator import GeminiThesisGenerator
from src.core.topic_region_policy import (
    NURSING_LOW_COMPLEXITY_FALLBACK_TOPICS,
    build_region_balanced_fallback_topics,
    choose_focus_cities,
    extract_topic_city,
    require_topic_candidates_for_display,
    validate_topic_candidate,
    validate_topic_region_diversity,
)


class _StubTopicClient:
    """可控的题目生成桩客户端。"""

    def __init__(self, response: Optional[str] = None, raise_error: bool = False) -> None:
        self.response = response or ""
        self.raise_error = raise_error

    def generate(self, prompt: str, **kwargs) -> str:
        if self.raise_error:
            raise RuntimeError("mock topic generation failure")
        return self.response


def test_choose_focus_cities_avoids_recent_guiping_when_unspecified() -> None:
    history = [
        "数字政府建设背景下县域政务服务效能提升研究——以贵港市桂平市政务服务中心为例",
        "基层治理现代化背景下社区协同治理机制优化研究——以贵港市桂平市社区网格化治理为例",
        "公共服务均等化背景下基层公共服务供给优化研究——以贵港市桂平市便民服务平台为例",
    ]

    cities = choose_focus_cities(count=3, exclude_topics=history)
    assert "贵港市" not in cities
    assert len(set(cities)) == len(cities)


def test_extract_topic_city_supports_district_only_case() -> None:
    topic = "新型城镇化推进中公共文化服务绩效考核改革研究——以宜州区铜鼓传承保护中心为例"
    assert extract_topic_city(topic) == "河池市"


def test_nursing_candidate_allows_named_hospital_with_direct_and_local_government_sources() -> None:
    """护理题必须具体到真实医院，且来源不能只拿一条泛政策凑数。"""
    candidates = [
        {
            "topic": "慢病门诊健康教育护理研究——以南宁市第一人民医院为例",
            "source_cards": [
                {
                    "url": "https://www.nn1yy.com/ksjs/mxbglmz.html",
                    "title": "慢性病管理门诊-南宁市第一人民医院",
                    "publisher": "南宁市第一人民医院",
                    "excerpt": "南宁市第一人民医院慢性病管理门诊提供初诊、复诊和居家康复锻炼指导。",
                    "accessed_at": "2026-08-16",
                },
                {
                    "url": "https://wjw.nanning.gov.cn/",
                    "title": "南宁市卫生健康委员会网站",
                    "publisher": "南宁市卫生健康委员会",
                    "excerpt": "南宁市卫生健康委员会发布本市医疗卫生服务和健康政策信息。",
                    "accessed_at": "2026-08-16",
                },
            ],
        }
    ]

    report = require_topic_candidates_for_display(candidates, major="护理学")

    assert report["passed"] is True
    assert report["items"][0]["verified_source_count"] == 2


def test_nursing_candidate_rejects_generic_city_hospital() -> None:
    report = validate_topic_candidate("慢病门诊健康教育护理研究——以南宁市医院为例", major="护理学")

    assert report["is_valid"] is False
    assert any("全称" in str(reason) for reason in report["reasons"])


def test_nursing_anonymized_case_requires_explicit_advisor_authorization() -> None:
    topic = "门诊糖尿病患者健康教育现状调查与对策——以某医院为例"

    default_report = validate_topic_candidate(topic, major="护理学")
    advisor_report = validate_topic_candidate(
        topic,
        major="护理学",
        advisor_anonymization_required=True,
    )

    assert default_report["is_valid"] is False
    assert advisor_report["is_valid"] is True
    assert advisor_report["nursing_advisor_anonymized"] is True


def test_nursing_anonymized_candidate_uses_hidden_real_entity_for_source_check() -> None:
    candidates = [
        {
            "topic": "门诊糖尿病患者健康教育现状调查与对策——以某医院为例",
            "advisor_anonymization_required": True,
            "evidence_case_entity": "南宁市第一人民医院",
            "evidence_case_city": "南宁市",
            "source_cards": [
                {
                    "url": "https://www.nn1yy.com/ksjs/mxbglmz.html",
                    "title": "慢性病管理门诊-南宁市第一人民医院",
                    "publisher": "南宁市第一人民医院",
                    "excerpt": "南宁市第一人民医院慢性病管理门诊提供初诊、复诊和健康生活方式指导。",
                    "accessed_at": "2026-08-16",
                },
                {
                    "url": "https://wjw.nanning.gov.cn/",
                    "title": "南宁市卫生健康委员会网站介绍南宁市第一人民医院服务信息",
                    "publisher": "南宁市卫生健康委员会",
                    "excerpt": "南宁市卫生健康委员会公开本市医疗机构与健康教育服务信息。",
                    "accessed_at": "2026-08-16",
                },
            ],
        }
    ]

    report = require_topic_candidates_for_display(candidates, major="护理学")

    assert report["passed"] is True
    assert report["items"][0]["verified_source_count"] == 2


def test_nursing_candidate_requires_low_complexity_public_evidence_focus() -> None:
    report = validate_topic_candidate(
        "糖尿病护理干预效果研究——以南宁市第一人民医院为例",
        major="护理学",
    )

    assert report["is_valid"] is False
    assert any("原始数据" in str(reason) for reason in report["reasons"])
    assert any("具体环节" in str(reason) for reason in report["reasons"])


def test_nursing_candidate_rejects_satisfaction_study_without_original_data() -> None:
    report = validate_topic_candidate(
        "住院患者护理满意度影响因素研究——以南宁市第一人民医院为例",
        major="护理学",
    )

    assert report["is_valid"] is False
    assert any("满意度" in str(reason) for reason in report["reasons"])
    assert any("影响因素" in str(reason) for reason in report["reasons"])


def test_nursing_seed_candidates_are_small_and_display_eligible() -> None:
    path = Path("config/rule_packs/guokai_guangxi/nursing_undergrad/candidate_seed_sources.json")
    payload = json.loads(path.read_text(encoding="utf-8"))

    report = require_topic_candidates_for_display(payload["candidates"], major="护理学")

    assert report["passed"] is True
    assert report["candidate_count"] == 3
    assert all("以" in item["topic"] and "为例" in item["topic"] for item in report["items"])


def test_nursing_fallback_never_rebuilds_broad_or_clinical_data_topic() -> None:
    topics = build_region_balanced_fallback_topics(major="护理学", count=5)

    assert topics == list(NURSING_LOW_COMPLEXITY_FALLBACK_TOPICS)
    assert all(validate_topic_candidate(topic, major="护理学")["is_valid"] for topic in topics)
    assert all("疗效" not in topic and "满意度" not in topic for topic in topics)


def test_claude_nursing_generator_replaces_high_data_dependency_topics() -> None:
    generator = ThesisGenerator(_StubTopicClient(
        "\n".join([
            "糖尿病护理干预效果研究——以南宁市第一人民医院为例",
            "住院患者满意度影响因素研究——以南宁市第一人民医院为例",
            "围手术期并发症风险预测研究——以南宁市第一人民医院为例",
        ])
    ))

    topics = generator.generate_topics("护理学", count=3)

    assert topics == list(NURSING_LOW_COMPLEXITY_FALLBACK_TOPICS)


def test_claude_generator_rebalances_same_city_batch_when_unspecified() -> None:
    repeated_topics = "\n".join([
        "数字政府建设背景下县域政务服务效能提升研究——以贵港市桂平市政务服务中心为例",
        "基层治理现代化背景下社区协同治理机制优化研究——以贵港市桂平市社区网格化治理为例",
        "公共服务均等化背景下基层公共服务供给优化研究——以贵港市桂平市便民服务平台为例",
        "营商环境优化背景下企业服务效能提升研究——以贵港市桂平市企业服务专区为例",
        "放管服改革背景下行政审批效能优化研究——以贵港市桂平市行政审批服务窗口为例",
    ])
    generator = ThesisGenerator(_StubTopicClient(repeated_topics))

    topics = generator.generate_topics("行政管理", count=5)
    report = validate_topic_region_diversity(topics)

    assert len(topics) == 5
    assert report["is_valid"] is True
    assert report["dominant_city"] != "贵港市"


def test_claude_generator_preserves_explicit_guiping_request() -> None:
    generator = ThesisGenerator(_StubTopicClient(raise_error=True))

    topics = generator.generate_topics(
        "行政管理",
        direction="请生成以贵港市桂平市为例的行政管理专业论文题目",
        count=4,
    )

    assert len(topics) == 4
    assert all(extract_topic_city(topic) == "贵港市" for topic in topics)


def test_gemini_generator_rebalances_same_city_batch_when_unspecified() -> None:
    repeated_topics = "\n".join([
        "家校社协同视角下小学生心理健康教育优化研究——以贵港市桂平市西山镇中心小学为例",
        "核心素养导向下小学课堂教学改进研究——以贵港市桂平市西山镇中心小学为例",
        "课后服务提质背景下小学综合育人机制研究——以贵港市桂平市西山镇中心小学为例",
        "乡村振兴背景下农村小学劳动教育实施路径研究——以贵港市桂平市西山镇中心小学为例",
        "传统文化融入小学德育课程的实践研究——以贵港市桂平市西山镇中心小学为例",
    ])
    generator = GeminiThesisGenerator.__new__(GeminiThesisGenerator)
    generator.client = _StubTopicClient(repeated_topics)

    topics = generator.generate_topics("小学教育", count=5)
    report = validate_topic_region_diversity(topics)

    assert len(topics) == 5
    assert report["is_valid"] is True
    assert report["dominant_city"] != "贵港市"


