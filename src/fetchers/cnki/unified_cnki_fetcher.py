# -*- coding: utf-8 -*-
"""
统一 CNKI 文献获取器 v1.0

整合两种获取方式：
1. CNKICrawler (Selenium) - 公开搜索，完整信息（摘要/DOI/关键词）
2. GDPUInstitutionalLogin (Playwright) - 机构登录，快速获取

优先级策略：
- 优先使用 CNKICrawler（信息最完整）
- 被反爬时自动降级到机构登录
- 支持手动指定获取策略

Author: Thesis Workflow Team
Date: 2026-01-28
"""

import sys
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Union
from enum import Enum

# 添加项目根目录到路径
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


class FetchStrategy(Enum):
    """获取策略"""
    AUTO = "auto"                    # 智能选择（推荐）
    ENHANCED = "enhanced"            # 仅使用增强版 Selenium
    INSTITUTIONAL = "institutional"  # 仅使用机构登录


@dataclass
class UnifiedReference:
    """
    统一的文献数据结构

    整合 CNKIReference 和 CNKISearchResult 的字段
    """
    title: str = ""
    authors: List[str] = field(default_factory=list)
    year: str = ""
    journal: str = ""
    institution: str = ""
    abstract: str = ""
    keywords: List[str] = field(default_factory=list)
    doi: str = ""
    url: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    citation_gb7714: str = ""
    source: str = ""  # 数据来源标识: "enhanced" | "institutional"
    quality_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "journal": self.journal,
            "institution": self.institution,
            "abstract": self.abstract,
            "keywords": self.keywords,
            "doi": self.doi,
            "url": self.url,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "citation_gb7714": self.citation_gb7714,
            "source": self.source,
            "quality_score": self.quality_score
        }

    def format_citation(self, index: int = 1) -> str:
        """生成 GB/T 7714-2015 引用格式"""
        if self.citation_gb7714:
            if not self.citation_gb7714.startswith("["):
                return f"[{index}] {self.citation_gb7714}"
            return self.citation_gb7714

        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 学位论文格式 [D]
        if self.institution and not self.journal:
            citation = f"{authors_str}. {self.title}[D]. {self.institution}"
            if self.year:
                citation += f", {self.year}"
            citation += "."
        # 期刊论文格式 [J]
        else:
            citation = f"{authors_str}. {self.title}[J]"
            if self.journal:
                citation += f". {self.journal}"
            if self.year:
                citation += f", {self.year}"
            if self.volume:
                citation += f", {self.volume}"
            if self.issue:
                citation += f"({self.issue})"
            if self.pages:
                citation += f": {self.pages}"
            citation += "."

        if self.doi:
            citation += f" DOI:{self.doi}."

        self.citation_gb7714 = citation
        return f"[{index}] {citation}"

    @classmethod
    def from_cnki_enhanced(cls, cnki_ref) -> "UnifiedReference":
        """从 CNKIReference (增强版) 转换"""
        return cls(
            title=cnki_ref.title,
            authors=cnki_ref.authors if isinstance(cnki_ref.authors, list) else [cnki_ref.authors],
            year=cnki_ref.year,
            journal=cnki_ref.journal,
            institution=cnki_ref.institution,
            abstract=cnki_ref.abstract,
            keywords=cnki_ref.keywords if isinstance(cnki_ref.keywords, list) else [],
            doi=cnki_ref.doi,
            url=cnki_ref.url,
            volume=cnki_ref.volume,
            issue=cnki_ref.issue,
            pages=cnki_ref.pages,
            citation_gb7714=cnki_ref.citation_gb7714,
            source="enhanced"
        )

    @classmethod
    def from_institutional(cls, search_result) -> "UnifiedReference":
        """从 CNKISearchResult (机构登录) 转换"""
        return cls(
            title=search_result.title,
            authors=search_result.authors if isinstance(search_result.authors, list) else [search_result.authors],
            year=search_result.year,
            journal=search_result.journal,
            institution=search_result.institution,
            abstract=search_result.abstract,
            keywords=search_result.keywords if isinstance(search_result.keywords, list) else [],
            doi=search_result.doi,
            url=search_result.url,
            volume=search_result.volume,
            issue=search_result.issue,
            pages=search_result.pages,
            citation_gb7714=search_result.citation_gb7714,
            source="institutional"
        )


class UnifiedCNKIFetcher:
    """
    统一 CNKI 文献获取器

    整合两种获取方式，提供智能降级策略：
    1. CNKICrawler (Selenium) - 公开搜索，信息最完整
    2. GDPUInstitutionalLogin (Playwright) - 机构登录，稳定可靠
    """

    def __init__(
        self,
        strategy: FetchStrategy = FetchStrategy.AUTO,
        headless: bool = True,
        save_results: bool = True
    ):
        """
        初始化统一获取器

        Args:
            strategy: 获取策略
            headless: 是否无头模式
            save_results: 是否保存结果到文件
        """
        self.strategy = strategy
        self.headless = headless
        self.save_results = save_results

        # 模块可用性
        self.enhanced_available = False
        self.institutional_available = False

        # 获取器实例
        self.enhanced_crawler = None
        self.institutional_fetcher = None

        self._init_fetchers()

    def _init_fetchers(self):
        """初始化获取器模块"""
        print("\n" + "=" * 60)
        print("  🔧 UnifiedCNKIFetcher 初始化")
        print("=" * 60)

        # 1. 尝试加载 CNKI 增强版 (Selenium)
        try:
            from src.fetchers.cnki.cnki_crawler_enhanced import CNKICrawler
            self.enhanced_crawler_class = CNKICrawler
            self.enhanced_available = True
            print("  ✅ CNKI 增强版 (Selenium)")
        except ImportError as e:
            print(f"  ⚠️  CNKI 增强版不可用: {e}")

        # 2. 尝试加载机构登录 (Playwright)
        try:
            from src.fetchers.institutional.gdpu_login import GDPUInstitutionalLogin
            self.institutional_fetcher_class = GDPUInstitutionalLogin
            self.institutional_available = True
            print("  ✅ CNKI 机构登录 (Playwright)")
        except ImportError as e:
            print(f"  ⚠️  CNKI 机构登录不可用: {e}")

        print("=" * 60 + "\n")

    def fetch(
        self,
        keyword: str,
        limit: int = 10,
        with_details: bool = True
    ) -> List[UnifiedReference]:
        """
        统一获取入口

        Args:
            keyword: 搜索关键词
            limit: 返回数量
            with_details: 是否获取详情（摘要/关键词/DOI）

        Returns:
            UnifiedReference 列表

        策略说明：
        - AUTO: 先尝试增强版，失败则降级到机构登录
        - ENHANCED: 仅使用增强版
        - INSTITUTIONAL: 仅使用机构登录
        """
        print(f"\n{'='*60}")
        print(f"  📚 统一 CNKI 文献获取")
        print(f"  关键词: {keyword}")
        print(f"  数量: {limit}")
        print(f"  策略: {self.strategy.value}")
        print(f"{'='*60}")

        results = []

        if self.strategy == FetchStrategy.AUTO:
            results = self._fetch_auto(keyword, limit, with_details)
        elif self.strategy == FetchStrategy.ENHANCED:
            results = self._fetch_enhanced(keyword, limit)
        elif self.strategy == FetchStrategy.INSTITUTIONAL:
            results = self._fetch_institutional(keyword, limit, with_details)

        # 生成引用格式
        for idx, ref in enumerate(results, 1):
            ref.format_citation(idx)

        print(f"\n{'='*60}")
        print(f"  ✅ 获取完成: {len(results)} 篇文献")
        print(f"{'='*60}")

        return results

    def _fetch_auto(
        self,
        keyword: str,
        limit: int,
        with_details: bool
    ) -> List[UnifiedReference]:
        """
        自动策略：优先增强版，失败则降级

        优先级:
        1. CNKICrawler (增强版) - 信息最完整
        2. GDPUInstitutionalLogin (机构登录) - 稳定可靠
        """
        results = []

        # 优先级 1: 增强版 Selenium
        if self.enhanced_available:
            print("\n🔄 尝试优先级 1: CNKI 增强版 (Selenium)...")
            try:
                results = self._fetch_enhanced(keyword, limit)
                if results:
                    print(f"✅ 增强版获取成功: {len(results)} 篇")
                    return results
            except Exception as e:
                print(f"⚠️ 增强版获取失败: {e}")

        # 优先级 2: 机构登录
        if self.institutional_available:
            print("\n🔄 降级到优先级 2: CNKI 机构登录 (Playwright)...")
            try:
                results = self._fetch_institutional(keyword, limit, with_details)
                if results:
                    print(f"✅ 机构登录获取成功: {len(results)} 篇")
                    return results
            except Exception as e:
                print(f"⚠️ 机构登录获取失败: {e}")

        print("❌ 所有获取方式均失败")
        return []

    def _fetch_enhanced(self, keyword: str, limit: int) -> List[UnifiedReference]:
        """使用增强版 Selenium 获取"""
        if not self.enhanced_available:
            raise RuntimeError("CNKI 增强版不可用")

        results = []
        crawler = self.enhanced_crawler_class(headless=self.headless)

        try:
            refs = crawler.fetch_references(keyword, limit, save=self.save_results)
            for ref in refs:
                unified = UnifiedReference.from_cnki_enhanced(ref)
                results.append(unified)
        finally:
            crawler.close()

        return results

    def _fetch_institutional(
        self,
        keyword: str,
        limit: int,
        with_details: bool
    ) -> List[UnifiedReference]:
        """使用机构登录 Playwright 获取"""
        if not self.institutional_available:
            raise RuntimeError("CNKI 机构登录不可用")

        results = []
        fetcher = self.institutional_fetcher_class(headless=self.headless)

        try:
            refs = fetcher.fetch_references(keyword, limit, with_details=with_details)
            for ref in refs:
                unified = UnifiedReference.from_institutional(ref)
                results.append(unified)
        finally:
            fetcher.close()

        return results

    def get_formatted_citations(self, keyword: str, limit: int = 10) -> List[str]:
        """
        获取格式化的引用列表（便捷方法）

        Args:
            keyword: 搜索关键词
            limit: 返回数量

        Returns:
            GB/T 7714 格式的引用字符串列表
        """
        results = self.fetch(keyword, limit, with_details=False)
        return [ref.format_citation(idx + 1) for idx, ref in enumerate(results)]

    def get_status(self) -> Dict[str, bool]:
        """获取模块可用状态"""
        return {
            "enhanced": self.enhanced_available,
            "institutional": self.institutional_available
        }

    def print_status(self):
        """打印模块状态"""
        print("\n📊 UnifiedCNKIFetcher 模块状态:")
        status = self.get_status()
        for name, available in status.items():
            icon = "✅" if available else "❌"
            print(f"  {icon} {name}: {'可用' if available else '不可用'}")


# ============================================================
# 便捷函数
# ============================================================

def fetch_cnki_unified(
    keyword: str,
    limit: int = 10,
    strategy: str = "auto",
    with_details: bool = True,
    headless: bool = True
) -> List[Dict]:
    """
    便捷函数：统一获取 CNKI 文献

    Args:
        keyword: 搜索关键词
        limit: 返回数量
        strategy: 获取策略 ("auto" | "enhanced" | "institutional")
        with_details: 是否获取详情
        headless: 是否无头模式

    Returns:
        文献字典列表
    """
    strategy_enum = FetchStrategy(strategy)
    fetcher = UnifiedCNKIFetcher(strategy=strategy_enum, headless=headless)
    results = fetcher.fetch(keyword, limit, with_details)
    return [ref.to_dict() for ref in results]


def get_cnki_citations(
    keyword: str,
    limit: int = 10,
    strategy: str = "auto"
) -> List[str]:
    """
    便捷函数：获取 GB/T 7714 格式引用

    Args:
        keyword: 搜索关键词
        limit: 返回数量
        strategy: 获取策略

    Returns:
        引用字符串列表
    """
    strategy_enum = FetchStrategy(strategy)
    fetcher = UnifiedCNKIFetcher(strategy=strategy_enum, headless=True)
    return fetcher.get_formatted_citations(keyword, limit)


# ============================================================
# 测试代码
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  统一 CNKI 文献获取器测试")
    print("=" * 60)

    # 创建获取器
    fetcher = UnifiedCNKIFetcher(strategy=FetchStrategy.AUTO, headless=False)
    fetcher.print_status()

    # 测试获取
    keyword = "乡村振兴"
    print(f"\n测试关键词: {keyword}")

    results = fetcher.fetch(keyword, limit=3, with_details=True)

    print(f"\n📝 获取结果:")
    for idx, ref in enumerate(results, 1):
        print(f"\n[{idx}] {ref.title}")
        print(f"    作者: {', '.join(ref.authors[:3])}")
        print(f"    来源: {ref.journal or ref.institution}")
        print(f"    年份: {ref.year}")
        print(f"    数据源: {ref.source}")
        if ref.abstract:
            print(f"    摘要: {ref.abstract[:80]}...")
        if ref.keywords:
            print(f"    关键词: {', '.join(ref.keywords[:5])}")
        if ref.doi:
            print(f"    DOI: {ref.doi}")
        print(f"    引用: {ref.citation_gb7714}")

    print("\n" + "=" * 60)
    print("  测试完成")
    print("=" * 60)
