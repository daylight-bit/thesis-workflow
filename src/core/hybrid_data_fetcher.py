# -*- coding: utf-8 -*-
"""
混合数据获取器 - 稳定版

策略：预构建数据为基础 + 动态搜索为补充
确保始终有数据可用，同时尽可能获取最新数据。

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import os
import json
import random
import time
import re
import requests
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote
from bs4 import BeautifulSoup


@dataclass
class DataItem:
    """数据项"""
    name: str
    value: str
    unit: str = ""
    year: str = ""
    source: str = ""
    is_dynamic: bool = False  # 是否来自动态搜索


class HybridDataFetcher:
    """混合数据获取器"""

    # 搜索引擎配置
    SEARCH_ENGINES = [
        {
            "name": "360",
            "url": "https://www.so.com/s?q={query}",
            "result_selector": ".res-list",
            "title_selector": "h3.res-title a",
            "abstract_selector": ".res-list-summary",
        },
        {
            "name": "Sogou",
            "url": "https://www.sogou.com/web?query={query}",
            "result_selector": ".vrwrap, .rb",
            "title_selector": "h3 a, .vr-title a",
            "abstract_selector": ".str_info, .str-text-info, p",
        },
    ]

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    # 数据提取正则
    DATA_PATTERNS = [
        (r"(?:GDP|生产总值)[^\d]*?(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "GDP", "亿元"),
        (r"(\d+(?:\.\d+)?)\s*(万亿|亿)\s*元?\s*(?:的)?(?:GDP|生产总值)", "GDP", "亿元"),
        (r"(?:人均可支配收入|人均收入)[^\d]*?(\d+(?:\.\d+)?)\s*元?", "人均可支配收入", "元"),
        (r"农村居民[^\d]*?收入[^\d]*?(\d+(?:\.\d+)?)\s*元?", "农村居民收入", "元"),
        (r"(?:增长|增速)[^\d]*?(\d+(?:\.\d+)?)\s*%", "增长率", "%"),
        (r"常住人口[^\d]*?(\d+(?:\.\d+)?)\s*(万|亿)?人?", "常住人口", "万人"),
        (r"(?:游客|旅游人数)[^\d]*?(\d+(?:\.\d+)?)\s*(万|亿)?人?次?", "游客人数", "万人次"),
        (r"旅游收入[^\d]*?(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "旅游收入", "亿元"),
    ]

    def __init__(self, data_dir: Optional[str] = None):
        """初始化"""
        if data_dir is None:
            current_dir = Path(__file__).parent.parent.parent
            data_dir = current_dir / "data"
        self.data_dir = Path(data_dir)
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self._load_prebuilt_data()

    def _load_prebuilt_data(self):
        """加载预构建数据"""
        self.prebuilt_data = {}
        files = ["guangxi_real_data.json", "guangxi_industry_data.json"]
        for filename in files:
            filepath = self.data_dir / filename
            if filepath.exists():
                with open(filepath, 'r', encoding='utf-8') as f:
                    self.prebuilt_data[filename] = json.load(f)

    def _search_engine(self, query: str, engine: dict) -> List[Dict]:
        """使用指定搜索引擎搜索"""
        results = []
        try:
            url = engine["url"].format(query=quote(query))
            response = self.session.get(url, timeout=(5, 30))

            # 检查是否触发验证码
            if len(response.text) < 10000:
                return []

            soup = BeautifulSoup(response.text, "html.parser")
            items = soup.select(engine["result_selector"])[:5]

            for item in items:
                title_elem = item.select_one(engine["title_selector"])
                abstract_elem = item.select_one(engine["abstract_selector"])
                if title_elem and abstract_elem:
                    results.append({
                        "title": title_elem.get_text(strip=True),
                        "abstract": abstract_elem.get_text(strip=True),
                        "source": engine["name"]
                    })
        except Exception:
            pass
        return results

    def _extract_data(self, text: str, source: str = "") -> List[DataItem]:
        """从文本提取数据"""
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

                # 数据验证
                try:
                    num = float(value)
                    if num < 1 or (name == "GDP" and num < 100):
                        continue
                    if name == "增长率" and num > 50:
                        continue
                    if "202" in value:  # 年份误识别
                        continue
                except ValueError:
                    continue

                key = f"{name}:{value}"
                if key not in seen:
                    seen.add(key)
                    data.append(DataItem(
                        name=name, value=value, unit=unit,
                        source=source, is_dynamic=True
                    ))
        return data

    def search_dynamic(self, topic: str, region: str = "广西") -> List[DataItem]:
        """动态搜索数据"""
        all_data = []
        query = f"{region} {topic} 统计数据 2024"

        # 轮换搜索引擎
        for engine in self.SEARCH_ENGINES:
            time.sleep(random.uniform(1.0, 2.0))
            results = self._search_engine(query, engine)

            if results:
                for r in results:
                    extracted = self._extract_data(r["abstract"], r["title"][:30])
                    all_data.extend(extracted)
                if all_data:
                    break  # 有数据就停止

        return all_data

    def get_prebuilt_for_major(self, major: str) -> List[DataItem]:
        """获取专业相关的预构建数据"""
        data = []
        real_data = self.prebuilt_data.get("guangxi_real_data.json", {})

        # 基础经济数据
        economic = real_data.get("economic_data", {})
        gdp = economic.get("gdp", {})
        for year, info in gdp.items():
            if isinstance(info, dict) and "value" in info:
                data.append(DataItem(
                    name=f"广西GDP({year}年)",
                    value=str(info["value"]),
                    unit=info.get("unit", "亿元"),
                    year=year,
                    source=info.get("source", "广西统计年鉴"),
                    is_dynamic=False
                ))

        # 根据专业获取特定数据
        major_mapping = {
            "农村区域发展": ["rural_data"],
            "护理学": ["healthcare_data"],
            "学前教育": ["education_data"],
            "旅游管理": ["tourism_data"],
        }
        categories = major_mapping.get(major, [])

        for cat in categories:
            cat_data = real_data.get(cat, {})
            self._extract_prebuilt(cat_data, data)

        return data

    def _extract_prebuilt(self, data: dict, result: List[DataItem], prefix: str = ""):
        """递归提取预构建数据"""
        for key, value in data.items():
            if isinstance(value, dict):
                if "value" in value:
                    result.append(DataItem(
                        name=f"{prefix}{key}" if prefix else key,
                        value=str(value["value"]),
                        unit=value.get("unit", ""),
                        year=value.get("year", ""),
                        source=value.get("source", "广西统计年鉴"),
                        is_dynamic=False
                    ))
                else:
                    self._extract_prebuilt(value, result, f"{key}-")

    def fetch_data(
        self,
        topic: str,
        major: str,
        chapter_title: str = "",
        try_dynamic: bool = True
    ) -> str:
        """
        获取数据（混合模式）

        策略：
        1. 先尝试动态搜索获取最新数据
        2. 如果动态搜索失败或数据不足，补充预构建数据
        3. 确保始终返回有用的数据
        """
        all_data: List[DataItem] = []

        # 1. 尝试动态搜索
        if try_dynamic:
            keywords = [topic]
            if chapter_title:
                # 提取章节关键词
                kws = re.findall(r'[\u4e00-\u9fa5]{2,4}', chapter_title)
                keywords.extend([k for k in kws if k not in ["研究", "分析", "现状"]][:2])

            for kw in keywords[:2]:
                dynamic_data = self.search_dynamic(kw)
                all_data.extend(dynamic_data)
                if len(all_data) >= 5:
                    break

        # 2. 补充预构建数据
        prebuilt = self.get_prebuilt_for_major(major)
        existing_names = {d.name for d in all_data}
        for item in prebuilt:
            if item.name not in existing_names:
                all_data.append(item)

        # 3. 格式化输出
        return self._format_output(all_data)

    def _format_output(self, data: List[DataItem]) -> str:
        """格式化输出"""
        if not data:
            return "[注意] 未能获取到相关数据，请使用定性描述或手动补充"

        lines = [
            "=" * 55,
            "【广西真实数据素材库】",
            "⚠️ 以下数据来自官方统计和网络搜索，写作时请标注来源",
            "=" * 55,
        ]

        # 分类：动态数据 vs 预构建数据
        dynamic = [d for d in data if d.is_dynamic]
        prebuilt = [d for d in data if not d.is_dynamic]

        if dynamic:
            lines.append("\n## 📡 实时搜索数据（最新）")
            for item in dynamic[:8]:
                line = f"• {item.name}: {item.value} {item.unit}"
                if item.source:
                    line += f" [{item.source}]"
                lines.append(line)

        if prebuilt:
            lines.append("\n## 📊 统计年鉴数据（权威）")
            for item in prebuilt[:10]:
                line = f"• {item.name}: {item.value} {item.unit}"
                if item.source:
                    line += f" [{item.source}]"
                lines.append(line)

        lines.extend([
            "",
            "=" * 55,
            "【写作规范】",
            "1. 引用数据时必须标注来源",
            "2. 不得编造上述素材中没有的数据",
            "3. 可以对数据进行分析、对比和解读",
            "=" * 55,
        ])

        return "\n".join(lines)


def get_hybrid_data(
    topic: str,
    major: str,
    chapter_title: str = "",
    try_dynamic: bool = True
) -> str:
    """便捷函数：获取混合数据"""
    fetcher = HybridDataFetcher()
    return fetcher.fetch_data(topic, major, chapter_title, try_dynamic)


# 测试
if __name__ == "__main__":
    print("测试混合数据获取器...\n")

    result = get_hybrid_data(
        topic="农村电商",
        major="农村区域发展",
        chapter_title="广西农村电商发展现状",
        try_dynamic=True
    )
    print(result)
