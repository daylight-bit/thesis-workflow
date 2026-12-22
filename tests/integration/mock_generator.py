# -*- coding: utf-8 -*-
"""端到端集成测试使用的本地 Mock 生成器。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


DEFAULT_OUTLINE = (
    "一、绪论\n"
    "（一）研究背景与意义\n"
    "（二）研究现状综述\n"
    "（三）研究内容与方法\n"
    "（四）论文结构安排\n"
    "二、理论基础与文献综述\n"
    "（一）相关理论基础\n"
    "（二）核心概念界定\n"
    "（三）文献综述与评价\n"
    "（四）理论框架构建\n"
    "三、现状与问题分析\n"
    "（一）现状描述与数据\n"
    "（二）主要问题识别\n"
    "（三）问题成因分析\n"
    "（四）小结\n"
    "四、对策建议\n"
    "（一）总体思路与原则\n"
    "（二）具体对策建议\n"
    "（三）实施路径与保障\n"
    "（四）小结\n"
    "五、结论\n"
    "（一）研究结论\n"
    "（二）研究创新点\n"
    "（三）研究局限与展望"
)


def _repeat_sentence(seed: str, index: int) -> str:
    return (
        f"{seed}第{index}点强调，研究需要结合广西区域治理实践、工程建设条件与水土保持要求"
        f"展开连续论证，并从问题识别、成因分析、对策设计和实施保障四个层面形成完整链条。"
    )


def _build_long_paragraph(seed: str, sentence_count: int = 12) -> str:
    return "".join(_repeat_sentence(seed, idx) for idx in range(1, sentence_count + 1))


@dataclass
class MockClient:
    generator: "MockGenerator"

    def generate(self, prompt: str, **kwargs) -> str:
        return self.generator.generate(prompt, **kwargs)


@dataclass
class MockGenerator:
    qualified_reference_count: int = 15
    fail_abstract: bool = False
    fallback_chapters: Sequence[str] = field(default_factory=tuple)
    interrupt_once: Optional[Tuple[str, str]] = None
    subsection_calls: List[Tuple[str, str]] = field(default_factory=list)
    interrupted: bool = False
    reference_reliability_score: int = 82
    reference_reliability_scores: Sequence[int] = field(default_factory=tuple)
    fallback_chapter_index: Optional[int] = None
    outline_chapter_titles: List[str] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self.client = MockClient(self)

    @classmethod
    def generate_insufficient_references(cls, reliability_score: int = 82) -> "MockGenerator":
        return cls(
            qualified_reference_count=8,
            reference_reliability_score=reliability_score,
        )

    @classmethod
    def generate_with_fallback_chapter(cls, reliability_score: int = 82) -> "MockGenerator":
        return cls(
            qualified_reference_count=15,
            reference_reliability_score=reliability_score,
            fallback_chapter_index=2,
        )

    def generate_topics(
        self,
        major: str,
        direction: str = "",
        count: int = 5,
        exclude_topics: Optional[Sequence[str]] = None,
    ) -> List[str]:
        topics = [
            "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究",
            "西江流域中小河流治理工程运行机制优化研究",
            "喀斯特地区农村饮水安全工程管护模式研究",
            "右江流域小型水库防洪调度优化研究",
            "城市内涝治理背景下排水工程协同管理研究",
        ]
        excluded = set(exclude_topics or [])
        return [topic for topic in topics if topic not in excluded][:count]

    def generate(self, prompt: str, **kwargs) -> str:
        if "撰写选题背景" in prompt:
            return _build_long_paragraph("选题背景", 6)
        if "撰写研究目的" in prompt:
            return "研究旨在系统分析平陆运河沿线水土保持的现实问题、影响因素与优化路径，为区域工程建设管理提供可执行的治理依据。"
        if "撰写理论意义和实践意义" in prompt:
            return (
                "理论意义：本研究有助于完善水土保持与工程管理协同研究的分析框架。"
                "实践意义：本研究可为广西平陆运河沿线工程建设中的生态保护与施工治理提供参考。"
            )
        if "撰写文献综述" in prompt:
            return _build_long_paragraph("文献综述", 8)
        if "撰写研究内容" in prompt:
            return (
                "研究内容包括工程建设背景梳理、水土保持现状评估、问题识别、成因分析及对策设计，"
                "同时结合区域案例提出可执行的实施路径。"
            )
        if "撰写研究思路" in prompt:
            return "研究遵循“背景分析-现状评估-问题识别-路径优化-结论归纳”的逻辑展开，确保论证链条完整。"
        if "列出研究方法" in prompt:
            return (
                "1.文献分析法：系统梳理水土保持与工程治理研究成果。\n"
                "2.案例研究法：结合广西平陆运河沿线典型工程开展分析。\n"
                "3.比较分析法：比较不同治理措施的适用性。\n"
                "4.归纳总结法：提炼优化路径与保障机制。"
            )
        if "撰写论文大纲" in prompt:
            return self.generate_outline("", "", "")

        chapter_match = re.search(r"章节《(.+?)》下的小节《(.+?)》", prompt)
        if chapter_match:
            chapter_title = chapter_match.group(1).strip()
            subsection_title = chapter_match.group(2).strip()
            self.subsection_calls.append((chapter_title, subsection_title))

            if self.interrupt_once and not self.interrupted:
                if (chapter_title, subsection_title) == self.interrupt_once:
                    self.interrupted = True
                    raise KeyboardInterrupt(f"Simulated interruption at {chapter_title}/{subsection_title}")

            if self._should_trigger_fallback(chapter_title):
                raise RuntimeError(f"Simulated subsection failure for {chapter_title}")

            return self._build_subsection_text(chapter_title, subsection_title)

        return _build_long_paragraph("通用学术内容", 6)

    def _should_trigger_fallback(self, chapter_title: str) -> bool:
        if chapter_title in set(self.fallback_chapters):
            return True
        if self.fallback_chapter_index and self.outline_chapter_titles:
            target_index = self.fallback_chapter_index - 1
            if 0 <= target_index < len(self.outline_chapter_titles):
                return chapter_title == self.outline_chapter_titles[target_index]
        return False

    def _build_subsection_text(self, chapter_title: str, subsection_title: str) -> str:
        sentences = []
        for index in range(1, 81):
            sentences.append(
                f"{chapter_title}中的{subsection_title}第{index}点指出，平陆运河沿线水土保持工作必须统筹工程建设、生态修复与区域治理，"
                f"通过制度衔接、责任落实、动态监测和公众参与提升治理实效，并结合文献观点形成论证支撑[1][2][3]，"
                f"同时从施工组织、生态补偿、风险预警、监督考核和协同治理等方面展开进一步阐释。"
            )
        return "".join(sentences)

    def generate_outline(self, topic: str, major: str, requirements: str) -> str:
        self.outline_chapter_titles = re.findall(r"^[一二三四五六七八九十]+、(.+)$", DEFAULT_OUTLINE, flags=re.MULTILINE)
        return DEFAULT_OUTLINE

    def generate_abstract(self, topic: str, major: str, content: str) -> str:
        if self.fail_abstract:
            raise RuntimeError("Simulated abstract failure")
        return (
            f"摘要：本文围绕{topic}展开研究，结合文献分析、案例研究与比较分析方法，"
            "从背景、现状、问题、成因及对策多个维度展开系统论证，形成了具有工程实践参考价值的结论。"
        )

    def generate_references(self, topic: str, major: str, count: int) -> List[str]:
        return [
            f"作者{i}. 广西水利工程水土保持研究[J]. 水利技术监督, 202{i % 10}."
            for i in range(1, count + 1)
        ]

    def generate_ai_references(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: Optional[Sequence[str]] = None,
    ) -> List[str]:
        return self.generate_references(topic, major, count)

    def search_references(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: Optional[Sequence[str]] = None,
        query_plan: Optional[Dict[str, object]] = None,
    ) -> List[Dict[str, object]]:
        results: List[Dict[str, object]] = []
        explicit_scores = list(self.reference_reliability_scores or [])
        for index in range(1, self.qualified_reference_count + 1):
            reliability_score = (
                explicit_scores[index - 1]
                if index - 1 < len(explicit_scores)
                else self.reference_reliability_score
            )
            results.append({
                "title": f"广西平陆运河沿线水土保持研究进展 {index}",
                "authors": f"作者{index}",
                "year": f"202{index % 10}",
                "journal": "水利技术监督",
                "abstract_snippet": (
                    "文章围绕广西平陆运河沿线工程建设中的水土保持治理现状、主要问题与优化路径展开分析。"
                ),
                "abstract": (
                    "文章围绕广西平陆运河沿线工程建设中的水土保持治理现状、主要问题与优化路径展开分析，"
                    "并提出制度优化、监测预警与协同治理等建议。"
                ),
                "source": "知网",
                "url": f"https://example.com/reference/{index}",
                "verification_status": "verified",
                "reliability_score": reliability_score,
                "formatted": (
                    f"[{index}] 作者{index}. 广西平陆运河沿线水土保持研究进展 {index}[J]. "
                    f"水利技术监督, 202{index % 10}."
                ),
            })
        return results[:count]
