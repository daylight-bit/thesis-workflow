# -*- coding: utf-8 -*-
"""
arXiv 文献获取器
集成 sotawhat 功能,提供 arXiv 论文搜索和 SOTA 数据提取
"""

import sys
import os
from typing import List
from dataclasses import dataclass

# 添加 sotawhat 模块路径
sys.path.insert(0, r"E:\Claude\thesis-workflow-1-main\thesis-workflow-1-main\sotawhat-1.0.0\sotawhat-1.0.0")

from src.core.reference_fetcher import ReferenceInfo, ReferenceType


@dataclass
class ArxivPaper:
    """arXiv 论文数据类"""
    title: str
    authors: str
    date: str
    link: str
    sota_data: str = ""


class ArxivFetcher:
    """arXiv 文献获取器 - 最小化实现"""

    def __init__(self):
        self.cache = {}

    def fetch_papers(self, keyword: str, limit: int = 3) -> List[ReferenceInfo]:
        """
        搜索 arXiv 论文并转换为 ReferenceInfo 格式

        Args:
            keyword: 搜索关键词
            limit: 返回数量(默认3篇)

        Returns:
            ReferenceInfo 列表
        """
        cache_key = f"{keyword}_{limit}"
        if cache_key in self.cache:
            return self.cache[cache_key]

        try:
            # 动态导入 sotawhat(避免启动时加载)
            from sotawhat import sotawhat

            # 捕获 sotawhat 的打印输出
            import io
            from contextlib import redirect_stdout

            output = io.StringIO()
            with redirect_stdout(output):
                sotawhat.get_papers(keyword, limit)

            # 解析输出
            papers = self._parse_output(output.getvalue())

            # 转换为 ReferenceInfo
            references = [self._to_reference(p, idx + 1) for idx, p in enumerate(papers)]

            self.cache[cache_key] = references
            return references

        except Exception as e:
            print(f"arXiv 搜索失败: {e}")
            return []

    def _parse_output(self, text: str) -> List[ArxivPaper]:
        """解析 sotawhat 输出"""
        papers = []
        sections = text.split("=" * 52)

        for section in sections:
            if not section.strip():
                continue

            lines = [l for l in section.strip().split('\n') if l.strip()]
            if len(lines) < 3:
                continue

            # 解析标题和作者
            header = lines[0]
            if '(' not in header:
                continue

            title, author_date = header.rsplit('(', 1)
            title = title.strip()

            parts = author_date.rstrip(')').split(' - ')
            if len(parts) != 2:
                continue

            author, date = parts

            # 解析 SOTA 数据和链接
            sota_data = '\n'.join(lines[1:-1]).strip()
            link = lines[-1].replace('Link: ', '').strip()

            papers.append(ArxivPaper(
                title=title,
                authors=author.strip(),
                date=date.strip(),
                link=link,
                sota_data=sota_data
            ))

        return papers

    def _to_reference(self, paper: ArxivPaper, index: int) -> ReferenceInfo:
        """转换为 ReferenceInfo 格式"""
        # 提取年份
        year = paper.date.split()[-1] if paper.date else ""

        # 格式化作者(简化处理)
        authors = paper.authors

        # arXiv 论文作为会议论文类型
        return ReferenceInfo(
            title=paper.title,
            authors=authors,
            journal="arXiv preprint",
            year=year,
            ref_type=ReferenceType.CONFERENCE,
            is_chinese=False,
            quality_score=0.8  # arXiv 论文质量较高
        )
