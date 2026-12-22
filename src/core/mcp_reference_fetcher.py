# -*- coding: utf-8 -*-
"""
MCP Playwright 参考文献获取模块

使用 MCP Playwright 工具从百度学术获取真实中文文献
此模块设计为被 Claude Code 环境中的 MCP 工具调用
"""

import re
from typing import List, Optional, Dict, Tuple
from dataclasses import dataclass, field
from enum import Enum


class ReferenceType(Enum):
    """文献类型"""
    JOURNAL = "J"
    THESIS = "D"
    BOOK = "M"
    NEWSPAPER = "N"
    CONFERENCE = "C"


@dataclass
class ParsedReference:
    """解析后的文献信息"""
    title: str = ""
    authors: str = ""
    journal: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    ref_type: ReferenceType = ReferenceType.JOURNAL
    publisher: str = ""
    university: str = ""
    city: str = ""
    quality_score: float = 0.0


class MCPReferenceParser:
    """MCP 搜索结果解析器"""

    # 中文字符正则
    CHINESE_PATTERN = re.compile(r'[\u4e00-\u9fff]')

    # 英文作者名模式
    ENGLISH_AUTHOR_PATTERN = re.compile(
        r'^[A-Z][a-z]+(\s+[A-Z]\.?)+$|'
        r'^[A-Z][a-z]+,\s*[A-Z]\.?$|'
        r'^[A-Z]\.\s*[A-Z][a-z]+$'
    )

    # 知名中文期刊
    KNOWN_JOURNALS = {
        "管理世界", "中国行政管理", "公共管理学报", "农业经济问题",
        "中国农村经济", "经济研究", "社会学研究", "中国社会科学",
        "求是", "人民论坛", "改革", "经济管理", "中国软科学",
        "广西社会科学", "广西民族研究", "广西大学学报"
    }

    @classmethod
    def is_chinese_text(cls, text: str, min_ratio: float = 0.3) -> bool:
        """检查文本是否包含足够的中文"""
        if not text:
            return False
        chinese_chars = len(cls.CHINESE_PATTERN.findall(text))
        total = len(text.replace(" ", ""))
        return total > 0 and (chinese_chars / total) >= min_ratio

    @classmethod
    def is_chinese_author(cls, author: str) -> bool:
        """检查是否为中文作者"""
        if not author:
            return False
        if cls.ENGLISH_AUTHOR_PATTERN.match(author.strip()):
            return False
        return cls.is_chinese_text(author, 0.5)

    @classmethod
    def parse_snapshot_result(cls, snapshot_text: str) -> List[ParsedReference]:
        """
        解析 MCP browser_snapshot 返回的文本

        Args:
            snapshot_text: browser_snapshot 返回的页面快照文本

        Returns:
            解析出的文献列表
        """
        references = []

        # 百度学术结果通常包含标题、作者、来源等信息
        # 尝试按结果块分割
        lines = snapshot_text.split('\n')

        current_ref = None
        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 检测标题行（通常是链接文本）
            if cls._looks_like_title(line):
                if current_ref and current_ref.title:
                    references.append(current_ref)
                current_ref = ParsedReference(title=cls._clean_title(line))

            # 检测作者行
            elif current_ref and cls._looks_like_author_line(line):
                parsed = cls._parse_author_source(line)
                current_ref.authors = parsed.get('authors', '')
                current_ref.journal = parsed.get('journal', '')
                current_ref.year = parsed.get('year', '')

        # 添加最后一个
        if current_ref and current_ref.title:
            references.append(current_ref)

        return references

    @classmethod
    def _looks_like_title(cls, line: str) -> bool:
        """判断是否像标题行"""
        if len(line) < 10 or len(line) > 200:
            return False
        if not cls.is_chinese_text(line, 0.3):
            return False
        # 排除明显的非标题行
        exclude_patterns = ["被引", "下载", "收藏", "分享", "更多"]
        return not any(p in line for p in exclude_patterns)

    @classmethod
    def _looks_like_author_line(cls, line: str) -> bool:
        """判断是否像作者/来源行"""
        return " - " in line or "," in line

    @classmethod
    def _clean_title(cls, title: str) -> str:
        """清理标题"""
        title = re.sub(r'<[^>]+>', '', title)
        title = re.sub(r'\[.*?\]', '', title)
        return title.strip()

    @classmethod
    def _parse_author_source(cls, line: str) -> Dict[str, str]:
        """解析作者和来源信息"""
        result = {'authors': '', 'journal': '', 'year': ''}

        if " - " in line:
            parts = line.split(" - ")
            if parts:
                result['authors'] = parts[0].strip()
                result['authors'] = re.sub(r'\s+', ',', result['authors'])

            if len(parts) > 1:
                source = parts[-1]
                year_match = re.search(r'(\d{4})', source)
                if year_match:
                    result['year'] = year_match.group(1)
                    result['journal'] = source.split(result['year'])[0].strip().rstrip(',')
                else:
                    result['journal'] = source.strip()

        return result


def build_search_url(topic: str, major: str) -> str:
    """构建百度学术搜索URL"""
    keywords = f"{topic} {major}"
    return f"https://xueshu.baidu.com/s?wd={keywords}&ie=utf-8"


def format_reference(ref: ParsedReference, index: int) -> str:
    """格式化为 GB/T 7714 标准"""
    if ref.ref_type == ReferenceType.THESIS:
        result = f"[{index}] {ref.authors}.{ref.title}[D]"
        if ref.university:
            result += f".{ref.university}"
        if ref.year:
            result += f",{ref.year}"
    elif ref.ref_type == ReferenceType.BOOK:
        result = f"[{index}] {ref.authors}.{ref.title}[M]"
        if ref.publisher:
            result += f".{ref.publisher}"
        if ref.year:
            result += f",{ref.year}"
    else:
        result = f"[{index}] {ref.authors}.{ref.title}[J]"
        if ref.journal:
            result += f".{ref.journal}"
        if ref.year:
            result += f",{ref.year}"

    return result + "."


def validate_and_filter(
    references: List[ParsedReference],
    strict_chinese: bool = True,
    min_quality: float = 0.3
) -> List[ParsedReference]:
    """验证和过滤文献"""
    validated = []
    seen = set()

    for ref in references:
        # 去重
        key = ref.title[:20] if ref.title else ""
        if key in seen:
            continue
        seen.add(key)

        # 中文验证
        if strict_chinese:
            if not MCPReferenceParser.is_chinese_text(ref.title, 0.5):
                continue
            if not MCPReferenceParser.is_chinese_author(ref.authors):
                continue

        # 计算质量分
        score = 0.0
        if ref.title and len(ref.title) >= 10:
            score += 0.3
        if ref.authors:
            score += 0.2
        if ref.journal:
            score += 0.2
            if ref.journal in MCPReferenceParser.KNOWN_JOURNALS:
                score += 0.1
        if ref.year:
            score += 0.2

        ref.quality_score = score
        if score >= min_quality:
            validated.append(ref)

    validated.sort(key=lambda x: x.quality_score, reverse=True)
    return validated
