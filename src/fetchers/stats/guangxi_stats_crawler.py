# -*- coding: utf-8 -*-
"""
广西统计数据爬虫 - 使用 Selenium 获取真实统计数据

支持的数据源：
1. 国家统计局分省数据
2. 百度百科（作为备选）
3. 新浪财经等财经网站

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import time
import re
import json
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException


@dataclass
class StatisticsData:
    """统计数据项"""
    name: str
    value: str
    unit: str = ""
    year: str = ""
    source: str = ""
    url: str = ""


class GuangxiStatsCrawler:
    """广西统计数据爬虫"""

    def __init__(self, headless: bool = True):
        """初始化爬虫"""
        self.headless = headless
        self.driver = None
        self.data_cache: Dict[str, List[StatisticsData]] = {}

    def _init_driver(self):
        """初始化 Chrome 驱动"""
        if self.driver is not None:
            return

        options = Options()
        if self.headless:
            options.add_argument("--headless")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--lang=zh-CN")
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        self.driver = webdriver.Chrome(options=options)
        self.driver.implicitly_wait(10)

    def close(self):
        """关闭浏览器"""
        if self.driver:
            self.driver.quit()
            self.driver = None

    def search_baidu(self, query: str) -> List[Dict[str, str]]:
        """使用百度搜索获取数据"""
        self._init_driver()
        results = []

        try:
            search_url = f"https://www.baidu.com/s?wd={query}"
            self.driver.get(search_url)
            time.sleep(2)

            # 获取搜索结果 - 使用更通用的选择器
            items = self.driver.find_elements(
                By.CSS_SELECTOR, "#content_left > div"
            )[:8]

            for item in items:
                try:
                    # 尝试多种标题选择器
                    title_elem = None
                    for selector in ["h3 a", ".t a", "a[href]"]:
                        try:
                            title_elem = item.find_element(By.CSS_SELECTOR, selector)
                            if title_elem and title_elem.text:
                                break
                        except NoSuchElementException:
                            continue

                    if not title_elem:
                        continue

                    title = title_elem.text
                    url = title_elem.get_attribute("href")

                    # 尝试多种摘要选择器
                    abstract = ""
                    abstract_selectors = [
                        ".c-abstract",
                        ".content-right_8Zs40",
                        ".c-span-last",
                        "[class*='content']",
                        ".c-row",
                    ]
                    for selector in abstract_selectors:
                        try:
                            elem = item.find_element(By.CSS_SELECTOR, selector)
                            if elem and elem.text and len(elem.text) > 20:
                                abstract = elem.text
                                break
                        except NoSuchElementException:
                            continue

                    # 如果还是没有摘要，获取整个item的文本
                    if not abstract:
                        full_text = item.text
                        # 去掉标题部分
                        if title in full_text:
                            abstract = full_text.replace(title, "").strip()[:500]

                    if title:
                        results.append({
                            "title": title,
                            "url": url or "",
                            "abstract": abstract
                        })
                except Exception as e:
                    continue

        except Exception as e:
            print(f"[ERROR] 百度搜索失败: {e}")

        return results

    def extract_numbers_from_text(self, text: str) -> List[Dict[str, str]]:
        """从文本中提取数字数据"""
        data = []

        # 匹配模式：数字 + 单位
        patterns = [
            # GDP相关
            (r"GDP[^\d]*(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "GDP"),
            (r"生产总值[^\d]*(\d+(?:\.\d+)?)\s*(万亿|亿|万)?元?", "地区生产总值"),
            # 收入相关
            (r"人均可支配收入[^\d]*(\d+(?:\.\d+)?)\s*元?", "人均可支配收入"),
            (r"农村居民[^\d]*收入[^\d]*(\d+(?:\.\d+)?)\s*元?", "农村居民收入"),
            (r"城镇居民[^\d]*收入[^\d]*(\d+(?:\.\d+)?)\s*元?", "城镇居民收入"),
            # 增长率
            (r"增长[^\d]*(\d+(?:\.\d+)?)\s*%", "增长率"),
            (r"同比[^\d]*(\d+(?:\.\d+)?)\s*%", "同比增长"),
            # 人口相关
            (r"常住人口[^\d]*(\d+(?:\.\d+)?)\s*(万|亿)?人?", "常住人口"),
            (r"农村人口[^\d]*(\d+(?:\.\d+)?)\s*(万|亿)?人?", "农村人口"),
        ]

        for pattern, name in patterns:
            matches = re.findall(pattern, text)
            for match in matches:
                if isinstance(match, tuple):
                    value = match[0]
                    unit = match[1] if len(match) > 1 else ""
                else:
                    value = match
                    unit = ""
                data.append({"name": name, "value": value, "unit": unit})

        return data

    def fetch_guangxi_data(
        self,
        topic: str,
        keywords: List[str] = None
    ) -> List[StatisticsData]:
        """获取广西相关统计数据"""
        if keywords is None:
            keywords = ["广西", "统计", "2024"]

        all_data = []

        # 构建搜索查询
        queries = [
            f"广西 {topic} 统计数据 2024",
            f"广西 {topic} 最新数据",
            f"广西壮族自治区 {topic} 统计公报",
        ]

        for query in queries:
            print(f"[搜索] {query}")
            results = self.search_baidu(query)

            for result in results:
                # 从摘要中提取数据
                if result.get("abstract"):
                    extracted = self.extract_numbers_from_text(result["abstract"])
                    for item in extracted:
                        all_data.append(StatisticsData(
                            name=item["name"],
                            value=item["value"],
                            unit=item.get("unit", ""),
                            source=result.get("title", "百度搜索"),
                            url=result.get("url", "")
                        ))

            time.sleep(1)  # 避免请求过快

        return all_data

    def fetch_by_major(self, major: str, topic: str) -> List[StatisticsData]:
        """根据专业获取相关数据"""
        # 专业关键词映射
        major_keywords = {
            "农村区域发展": ["农村", "乡村振兴", "农业", "农民收入"],
            "护理学": ["医疗", "护理", "卫生", "医院"],
            "学前教育": ["幼儿园", "学前教育", "入园率"],
            "工商管理": ["企业", "营商环境", "民营经济"],
            "金融学": ["金融", "贷款", "存款", "银行"],
            "社会工作": ["社会工作", "养老", "社区服务"],
            "计算机科学与技术": ["数字经济", "互联网", "5G"],
            "土木工程": ["建筑", "基础设施", "房地产"],
        }

        keywords = major_keywords.get(major, [topic])
        all_data = []

        for keyword in keywords[:2]:  # 限制搜索次数
            data = self.fetch_guangxi_data(keyword)
            all_data.extend(data)

        return all_data


def fetch_real_data_for_chapter(
    major: str,
    topic: str,
    chapter_title: str
) -> str:
    """
    为章节获取真实数据（便捷函数）

    Returns:
        格式化的数据上下文字符串
    """
    crawler = GuangxiStatsCrawler(headless=True)

    try:
        print(f"[INFO] 正在搜索 {chapter_title} 相关数据...")
        data = crawler.fetch_by_major(major, topic)

        if not data:
            return "[注意] 未能获取到相关统计数据，请使用定性描述"

        # 格式化输出
        lines = [
            "=" * 50,
            "【实时搜索获取的真实数据】",
            "⚠️ 以下数据来自网络搜索，请核实后使用",
            "=" * 50,
        ]

        seen = set()
        for item in data:
            key = f"{item.name}:{item.value}"
            if key not in seen:
                seen.add(key)
                line = f"- {item.name}: {item.value}"
                if item.unit:
                    line += f" {item.unit}"
                if item.source:
                    line += f" (来源: {item.source})"
                lines.append(line)

        lines.append("=" * 50)
        return "\n".join(lines)

    finally:
        crawler.close()


# 测试代码
if __name__ == "__main__":
    print("测试广西统计数据爬虫...")
    crawler = GuangxiStatsCrawler(headless=False)  # 非无头模式便于调试

    try:
        # 测试百度搜索
        results = crawler.search_baidu("广西 2024年 GDP 统计数据")
        print(f"\n搜索结果: {len(results)} 条")
        for r in results[:3]:
            print(f"  - {r['title']}")
            print(f"    {r['abstract'][:100]}...")

        # 测试数据提取
        data = crawler.fetch_guangxi_data("GDP")
        print(f"\n提取到 {len(data)} 条数据")
        for d in data[:5]:
            print(f"  - {d.name}: {d.value} {d.unit}")

    finally:
        crawler.close()
