from src.core.topic_region_policy import (
    repair_or_rebuild_topics,
    validate_topic_candidate,
    validate_topic_candidates_for_display,
)


def test_rejects_generic_administration_topic() -> None:
    result = validate_topic_candidate(
        "高效办成一件事政策下南宁市兴宁区政务服务效能提升研究",
        major="行政管理",
    )
    assert result["is_valid"] is False


def test_accepts_specific_administration_case_topic() -> None:
    result = validate_topic_candidate(
        "传统村落保护利用中的基层协同治理机制研究——以桂林市龙胜各族自治县龙脊镇平安壮寨为例",
        major="行政管理",
    )
    assert result["is_valid"] is True


def test_accepts_specific_county_case_when_governance_object_is_narrow() -> None:
    result = validate_topic_candidate(
        "乡村振兴背景下高标准农田建后管护协同机制研究——以南宁市隆安县为例",
        major="行政管理",
    )
    assert result["is_valid"] is True


def test_rejects_broad_topics_reported_from_portable_package() -> None:
    broad_topics = [
        "党建引领网格化治理视角下桂平市“三网合一”基层治理效能提升研究",
        "政务服务便利化视角下贵港市“身边政务大厅”建设成效与优化研究",
        "数字政府建设背景下县域政务服务效能提升研究——以贵港市桂平市政务服务中心为例",
    ]
    for topic in broad_topics:
        result = validate_topic_candidate(topic, major="行政管理")
        assert result["is_valid"] is False, topic


def test_display_gate_requires_two_verified_local_source_cards() -> None:
    topic = "乡村振兴背景下特色农产品质量安全监管协同机制研究——以玉林市北流市荔枝产业为例"
    missing = validate_topic_candidates_for_display([{"topic": topic}], major="行政管理")
    assert missing["passed"] is False

    report = validate_topic_candidates_for_display(
        [{
            "topic": topic,
            "source_cards": [
                {
                    "title": "北流市荔枝产业公开资料",
                    "publisher": "北流市人民政府",
                    "url": "https://www.beiliu.gov.cn/example/lychee-1",
                    "excerpt": "公开资料介绍北流市荔枝产业的生产与监管场景。",
                    "accessed_at": "2026-08-08",
                },
                {
                    "title": "北流荔枝质量安全工作资料",
                    "publisher": "玉林市人民政府",
                    "url": "https://www.yulin.gov.cn/example/lychee-2",
                    "excerpt": "该资料说明北流市荔枝产业相关质量安全工作。",
                    "accessed_at": "2026-08-08",
                },
            ],
        }],
        major="行政管理",
    )
    assert report["passed"] is True
    assert report["items"][0]["verified_source_count"] == 2


def test_rebuild_filters_generic_model_topics() -> None:
    topics = repair_or_rebuild_topics(
        topics=["高效办成一件事政策下南宁市兴宁区政务服务效能提升研究"],
        major="行政管理",
        count=1,
    )
    assert len(topics) == 1
    assert validate_topic_candidate(topics[0], major="行政管理")["is_valid"] is True
