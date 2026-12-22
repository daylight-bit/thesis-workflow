# -*- coding: utf-8 -*-
"""
真实数据搜索执行器 - 使用 WebSearch 获取真实数据

这个模块提供搜索查询生成功能，实际搜索由 Claude Code 执行。
工作流程：
1. 生成搜索查询
2. Claude Code 执行 WebSearch
3. 解析搜索结果
4. 提取真实数据

Author: Thesis Workflow Team
Date: 2026-02-01
"""

from typing import List, Dict, Any
from datetime import datetime


class SearchQueryGenerator:
    """搜索查询生成器"""

    def __init__(self, region: str = "广西", year_range: int = 3):
        self.region = region
        self.current_year = datetime.now().year
        self.year_start = self.current_year - year_range + 1

    def generate_statistics_queries(
        self,
        topic: str,
        major: str,
        chapter_title: str
    ) -> List[str]:
        """生成统计数据搜索查询"""
        queries = []

        # 基础统计查询
        queries.append(
            f"{self.region} {topic} 统计数据 {self.current_year}年"
        )

        # 章节相关统计
        if chapter_title and chapter_title not in ["绑论", "结论"]:
            queries.append(
                f"{self.region} {chapter_title} 数据 统计 {self.year_start}-{self.current_year}"
            )

        # 政府统计公报
        queries.append(
            f"{self.region} 统计公报 {self.current_year} {topic}"
        )

        return queries

    def generate_policy_queries(
        self,
        topic: str,
        major: str,
        chapter_title: str
    ) -> List[str]:
        """生成政策文件搜索查询"""
        queries = []

        # 政策文件查询
        queries.append(
            f"{self.region} {topic} 政策 文件 {self.current_year}"
        )

        # 发展规划
        queries.append(
            f"{self.region} {topic} 发展规划 十四五"
        )

        # 实施意见
        queries.append(
            f"{self.region} {topic} 实施意见 方案"
        )

        return queries

    def generate_case_queries(
        self,
        topic: str,
        major: str,
        chapter_title: str
    ) -> List[str]:
        """生成案例搜索查询"""
        queries = []

        # 典型案例
        queries.append(
            f"{self.region} {topic} 典型案例 经验 {self.current_year}"
        )

        # 成功做法
        queries.append(
            f"{self.region} {topic} 成功经验 做法 模式"
        )

        # 具体地区案例
        queries.append(
            f"{self.region} {chapter_title} 案例 实践"
        )

        return queries

    def generate_all_queries(
        self,
        topic: str,
        major: str,
        chapter_title: str
    ) -> Dict[str, List[str]]:
        """生成所有类型的搜索查询"""
        return {
            "statistics": self.generate_statistics_queries(topic, major, chapter_title),
            "policies": self.generate_policy_queries(topic, major, chapter_title),
            "cases": self.generate_case_queries(topic, major, chapter_title)
        }


def generate_search_queries_for_chapter(
    topic: str,
    major: str,
    chapter_title: str,
    region: str = "广西"
) -> Dict[str, List[str]]:
    """
    为章节生成搜索查询

    Returns:
        {
            "statistics": ["查询1", "查询2", ...],
            "policies": ["查询1", "查询2", ...],
            "cases": ["查询1", "查询2", ...]
        }
    """
    generator = SearchQueryGenerator(region=region)
    return generator.generate_all_queries(topic, major, chapter_title)


def format_search_results_as_context(
    search_results: Dict[str, List[Dict[str, str]]]
) -> str:
    """
    将搜索结果格式化为 AI 可用的上下文

    Args:
        search_results: {
            "statistics": [{"content": "...", "source": "..."}],
            "policies": [...],
            "cases": [...]
        }

    Returns:
        格式化的上下文字符串
    """
    sections = []
    sections.append("=" * 60)
    sections.append("【真实数据素材库】")
    sections.append("⚠️ 重要提示：以下数据均来自网络搜索，请基于这些真实数据写作！")
    sections.append("⚠️ 禁止编造数据！所有数字、案例必须来自以下素材！")
    sections.append("=" * 60)

    # 统计数据
    stats = search_results.get("statistics", [])
    if stats:
        sections.append("\n## 📊 统计数据")
        for i, item in enumerate(stats, 1):
            content = item.get("content", "")
            source = item.get("source", "网络")
            if content:
                sections.append(f"\n【数据{i}】{content}")
                sections.append(f"    来源：{source}")

    # 政策文件
    policies = search_results.get("policies", [])
    if policies:
        sections.append("\n## 📜 政策文件")
        for i, item in enumerate(policies, 1):
            content = item.get("content", "")
            source = item.get("source", "网络")
            if content:
                sections.append(f"\n【政策{i}】{content}")
                sections.append(f"    来源：{source}")

    # 案例
    cases = search_results.get("cases", [])
    if cases:
        sections.append("\n## 📰 真实案例")
        for i, item in enumerate(cases, 1):
            content = item.get("content", "")
            source = item.get("source", "网络")
            if content:
                sections.append(f"\n【案例{i}】{content}")
                sections.append(f"    来源：{source}")

    sections.append("\n" + "=" * 60)
    sections.append("【写作要求】")
    sections.append("1. 使用上述真实数据支撑论点")
    sections.append("2. 引用数据时标注来源")
    sections.append("3. 不得编造素材中没有的数据")
    sections.append("4. 可以对数据进行分析和解读")
    sections.append("=" * 60)

    return "\n".join(sections)


# 预定义的搜索提示模板
SEARCH_PROMPT_TEMPLATE = """
请使用 WebSearch 工具搜索以下内容，获取真实数据：

【搜索任务】为论文章节「{chapter_title}」获取真实数据
【论文主题】{topic}
【专业】{major}
【地区】{region}

需要搜索的内容：

1. 统计数据（搜索查询）：
{stat_queries}

2. 政策文件（搜索查询）：
{policy_queries}

3. 真实案例（搜索查询）：
{case_queries}

请依次执行搜索，提取关键数据，整理成结构化格式返回。
"""


def generate_search_prompt(
    topic: str,
    major: str,
    chapter_title: str,
    region: str = "广西"
) -> str:
    """生成搜索提示"""
    queries = generate_search_queries_for_chapter(topic, major, chapter_title, region)

    stat_queries = "\n".join(f"   - {q}" for q in queries["statistics"])
    policy_queries = "\n".join(f"   - {q}" for q in queries["policies"])
    case_queries = "\n".join(f"   - {q}" for q in queries["cases"])

    return SEARCH_PROMPT_TEMPLATE.format(
        chapter_title=chapter_title,
        topic=topic,
        major=major,
        region=region,
        stat_queries=stat_queries,
        policy_queries=policy_queries,
        case_queries=case_queries
    )
