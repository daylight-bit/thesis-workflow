# -*- coding: utf-8 -*-
"""
广西统计数据搜索器 - 轻量级版本（使用 requests）

使用百度搜索获取广西相关统计数据，无需 Selenium。

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import re
import time
import random
import requests
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from urllib.parse import quote
from bs4 import BeautifulSoup


@dataclass
class SearchResult:
    """搜索结果"""
    title: str
    abstract: str
    url: str
    source: str = ""


@dataclass
class ExtractedData:
    """提取的数据"""
    name: str
    value: str
    unit: str = ""
    year: str = ""
    source: str = ""


class LightweightDataSearcher:
    """轻量级数据搜索器"""

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    # 数据提取正则模式
    DATA_PATTERNS = [
        # GDP相关
        (r"(?:GDP|生产总值)[^\d]*?(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "GDP", "亿元"),
        (r"(\d+(?:\.\d+)?)\s*(万亿|亿)\s*元?\s*(?:的)?(?:GDP|生产总值)", "GDP", "亿元"),
        # 收入相关
        (r"(?:人均可支配收入|人均收入)[^\d]*?(\d+(?:\.\d+)?)\s*元?", "人均可支配收入", "元"),
        (r"农村居民[^\d]*?收入[^\d]*?(\d+(?:\.\d+)?)\s*元?", "农村居民收入", "元"),
        (r"城镇居民[^\d]*?收入[^\d]*?(\d+(?:\.\d+)?)\s*元?", "城镇居民收入", "元"),
        # 增长率
        (r"(?:增长|增速)[^\d]*?(\d+(?:\.\d+)?)\s*%", "增长率", "%"),
        (r"同比[^\d]*?(\d+(?:\.\d+)?)\s*%", "同比增长", "%"),
        # 人口相关
        (r"常住人口[^\d]*?(\d+(?:\.\d+)?)\s*(万|亿)?人?", "常住人口", "万人"),
        (r"农村人口[^\d]*?(\d+(?:\.\d+)?)\s*(万|亿)?人?", "农村人口", "万人"),
        # 旅游相关
        (r"(?:游客|旅游人数)[^\d]*?(\d+(?:\.\d+)?)\s*(万|亿)?人?次?", "游客人数", "万人次"),
        (r"旅游收入[^\d]*?(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "旅游收入", "亿元"),
        # 教育相关
        (r"(?:入园率|入学率)[^\d]*?(\d+(?:\.\d+)?)\s*%", "入园率", "%"),
        (r"幼儿园[^\d]*?(\d+(?:\.\d+)?)\s*(万|千)?所?", "幼儿园数量", "所"),
        # 医疗相关
        (r"(?:医疗机构|医院)[^\d]*?(\d+(?:\.\d+)?)\s*(万|千)?(?:个|家)?", "医疗机构", "个"),
        (r"(?:护士|护理人员)[^\d]*?(\d+(?:\.\d+)?)\s*(万)?人?", "护士数量", "万人"),
        (r"(?:床位|病床)[^\d]*?(\d+(?:\.\d+)?)\s*(万)?张?", "床位数", "万张"),
    ]

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)

    def search_360(self, query: str, num_results: int = 8) -> List[SearchResult]:
        """使用360搜索（国内最稳定）"""
        results = []
        try:
            url = f"https://www.so.com/s?q={quote(query)}"
            response = self.session.get(url, timeout=(5, 30))
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # 360搜索结果选择器
            items = soup.select(".res-list")[:num_results]

            for item in items:
                title_elem = item.select_one("h3.res-title a")
                abstract_elem = item.select_one(".res-list-summary")

                if title_elem:
                    title = title_elem.get_text(strip=True)
                    abstract = abstract_elem.get_text(strip=True) if abstract_elem else ""

                    results.append(SearchResult(
                        title=title,
                        abstract=abstract,
                        url=title_elem.get("href", ""),
                        source="360搜索"
                    ))

        except Exception as e:
            print(f"[WARN] 360搜索失败: {e}")

        return results

    def search_bing(self, query: str, num_results: int = 5) -> List[SearchResult]:
        """使用必应搜索（国内可访问）"""
        results = []
        try:
            url = f"https://cn.bing.com/search?q={quote(query)}"
            response = self.session.get(url, timeout=(5, 30))
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # 必应搜索结果选择器
            items = soup.select(".b_algo")[:num_results]

            for item in items:
                title_elem = item.select_one("h2 a")
                abstract_elem = item.select_one(".b_caption p")

                if title_elem:
                    results.append(SearchResult(
                        title=title_elem.get_text(strip=True),
                        abstract=abstract_elem.get_text(strip=True) if abstract_elem else "",
                        url=title_elem.get("href", ""),
                        source="必应搜索"
                    ))

        except Exception as e:
            print(f"[WARN] 必应搜索失败: {e}")

        return results

    def search_sogou(self, query: str, num_results: int = 5) -> List[SearchResult]:
        """使用搜狗搜索"""
        results = []
        try:
            url = f"https://www.sogou.com/web?query={quote(query)}"
            response = self.session.get(url, timeout=(5, 30))
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # 搜狗搜索结果选择器
            items = soup.select(".vrwrap, .rb")[:num_results]

            for item in items:
                title_elem = item.select_one("h3 a, .vr-title a")
                abstract_elem = item.select_one(".str_info, .str-text-info, p")

                if title_elem:
                    results.append(SearchResult(
                        title=title_elem.get_text(strip=True),
                        abstract=abstract_elem.get_text(strip=True) if abstract_elem else "",
                        url=title_elem.get("href", ""),
                        source="搜狗搜索"
                    ))

        except Exception as e:
            print(f"[WARN] 搜狗搜索失败: {e}")

        return results

    def extract_data_from_text(self, text: str, source: str = "") -> List[ExtractedData]:
        """从文本中提取数据"""
        data = []
        seen = set()

        for pattern, name, default_unit in self.DATA_PATTERNS:
            matches = re.findall(pattern, text)
            for match in matches:
                if isinstance(match, tuple):
                    value = match[0]
                    unit = match[1] if len(match) > 1 and match[1] else default_unit
                else:
                    value = match
                    unit = default_unit

                # 数据有效性检查
                try:
                    num_value = float(value)
                    # 过滤不合理的数据
                    if num_value < 1:  # 太小的数字可能是误提取
                        continue
                    if num_value > 100000 and "GDP" not in name:  # 非GDP数据不应该太大
                        continue
                    if name == "GDP" and num_value < 100:  # GDP至少应该是百亿级别
                        continue
                    if name == "增长率" and num_value > 50:  # 增长率不应该超过50%
                        continue
                    if "2024" in value or "2025" in value:  # 年份被误识别为数据
                        continue
                except ValueError:
                    continue

                # 去重
                key = f"{name}:{value}"
                if key not in seen:
                    seen.add(key)
                    data.append(ExtractedData(
                        name=name,
                        value=value,
                        unit=unit,
                        source=source
                    ))

        return data

    def search_and_extract(
        self,
        topic: str,
        region: str = "广西",
        year: str = "2024"
    ) -> List[ExtractedData]:
        """搜索并提取数据"""
        all_data = []

        # 构建搜索查询
        queries = [
            f"{region} {topic} 统计数据 {year}",
            f"{region} {topic} {year}年",
        ]

        for query in queries:
            print(f"[搜索] {query}")

            # 随机延迟，避免触发反爬
            time.sleep(random.uniform(0.5, 1.5))

            # 轮换使用不同搜索引擎
            results = []

            # 尝试360搜索
            results = self.search_360(query)

            # 如果360没结果，尝试必应
            if not results:
                time.sleep(random.uniform(0.3, 0.8))
                results = self.search_bing(query)

            # 如果还没结果，尝试搜狗
            if not results:
                time.sleep(random.uniform(0.3, 0.8))
                results = self.search_sogou(query)

            # 从搜索结果中提取数据
            for result in results:
                if result.abstract:
                    extracted = self.extract_data_from_text(
                        result.abstract,
                        source=result.title[:30]
                    )
                    all_data.extend(extracted)

        return all_data


def search_real_data(
    topic: str,
    major: str = "",
    chapter_title: str = "",
    region: str = "广西"
) -> str:
    """
    搜索真实数据（便捷函数）

    Args:
        topic: 论文主题
        major: 专业
        chapter_title: 章节标题
        region: 地区

    Returns:
        格式化的数据上下文字符串
    """
    searcher = LightweightDataSearcher()

    # 根据专业确定搜索关键词
    major_keywords = {
        "农村区域发展": ["农村经济", "乡村振兴", "农民收入", "农业"],
        "护理学": ["医疗卫生", "护理", "医院", "床位"],
        "学前教育": ["学前教育", "幼儿园", "入园率"],
        "工商管理": ["企业", "营商环境", "GDP"],
        "金融学": ["金融", "贷款", "存款"],
        "社会工作": ["社会工作", "养老", "社区"],
        "计算机科学与技术": ["数字经济", "互联网", "5G"],
        "土木工程": ["建筑", "基础设施", "房地产"],
        "旅游管理": ["旅游", "游客", "景区"],
    }

    keywords = major_keywords.get(major, [topic])
    all_data = []

    # 搜索每个关键词
    for keyword in keywords[:2]:
        data = searcher.search_and_extract(keyword, region)
        all_data.extend(data)

    # 如果有章节标题，也搜索
    if chapter_title:
        # 提取章节关键词
        chapter_keywords = re.findall(r'[\u4e00-\u9fa5]{2,4}', chapter_title)
        for kw in chapter_keywords[:2]:
            if kw not in ["研究", "分析", "探讨", "现状", "问题", "对策"]:
                data = searcher.search_and_extract(kw, region)
                all_data.extend(data)

    # 格式化输出
    if not all_data:
        return "[注意] 未能搜索到相关统计数据，请使用定性描述或手动补充数据"

    lines = [
        "=" * 50,
        "【网络搜索获取的真实数据】",
        "⚠️ 以下数据来自网络搜索，写作时请标注来源",
        "=" * 50,
    ]

    # 去重并格式化
    seen = set()
    for item in all_data:
        key = f"{item.name}:{item.value}"
        if key not in seen:
            seen.add(key)
            line = f"• {item.name}: {item.value} {item.unit}"
            if item.source:
                line += f" (来源: {item.source})"
            lines.append(line)

    lines.append("=" * 50)
    lines.append("【使用说明】")
    lines.append("1. 引用数据时标注来源")
    lines.append("2. 如数据不足，可使用定性描述")
    lines.append("3. 重要数据建议核实后使用")
    lines.append("=" * 50)

    return "\n".join(lines)


# 测试代码
if __name__ == "__main__":
    print("测试轻量级数据搜索器...")

    # 测试搜索
    result = search_real_data(
        topic="农村电商",
        major="农村区域发展",
        chapter_title="广西农村电商发展现状"
    )
    print(result)
