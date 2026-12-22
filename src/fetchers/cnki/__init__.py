# -*- coding: utf-8 -*-
"""
CNKI 爬虫模块

包含多种 CNKI 文献获取方式：
- cnki_keyword_crawler: 关键词爬虫（详情模式，最快）[推荐]
- cnki_crawler_enhanced: 增强版爬虫（完整信息）
- unified_cnki_fetcher: 统一获取器
- cnki_adapter: 适配器
"""

from .cnki_keyword_crawler import (
    CNKIKeywordCrawler,
    Paper,
    fetch_cnki_by_keyword,
    fetch_cnki_references_by_keyword
)

__all__ = [
    'CNKIKeywordCrawler',
    'Paper',
    'fetch_cnki_by_keyword',
    'fetch_cnki_references_by_keyword'
]
