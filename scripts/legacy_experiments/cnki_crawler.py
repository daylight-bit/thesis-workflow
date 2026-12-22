# -*- coding: utf-8 -*-
"""
CNKI 论文爬虫 - 基于 CNKI-selenium-crawler 项目改写
改动：
1. Firefox -> Chrome
2. 基金号搜索 -> 关键词搜索
3. 旧版 Selenium API -> 新版 API
4. 添加参考文献格式化功能
"""

import time
import random
import json
import os
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from bs4 import BeautifulSoup


@dataclass
class Paper:
    """论文数据类"""
    title: str = ""
    authors: List[str] = field(default_factory=list)
    journal: str = ""
    date: str = ""
    abstract: str = ""
    keywords: List[str] = field(default_factory=list)

    def to_reference(self, index: int = 1) -> str:
        """转换为 GB/T 7714 格式"""
        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 提取年份
        year = ""
        if self.date:
            import re
            match = re.search(r'(\d{4})', self.date)
            if match:
                year = match.group(1)

        if self.journal:
            return f"[{index}] {authors_str}. {self.title}[J]. {self.journal}, {year}."
        return f"[{index}] {authors_str}. {self.title}[J]. {year}."


class CNKICrawler:
    """CNKI 爬虫"""

    def __init__(self, headless: bool = False):
        self.headless = headless
        self.driver = None

    def _init_driver(self):
        """初始化 Chrome"""
        options = Options()
        if self.headless:
            options.add_argument("--headless")

        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--window-size=1920,1080")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        self.driver = webdriver.Chrome(options=options)
        self.driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
        )

    def _close_driver(self):
        """关闭浏览器"""
        if self.driver:
            self.driver.quit()
            self.driver = None

    def _clear_text(self, elements) -> List[str]:
        """清洗文本"""
        result = []
        for elem in elements:
            text = elem.text.strip().replace('\n', ' ')
            if text:
                result.append(text)
        return result

    def _parse_detail_page(self, html: str) -> List[Paper]:
        """解析详情模式页面"""
        soup = BeautifulSoup(html, 'html.parser')
        papers = []

        # 详情模式下，每个 .middle 是一篇论文
        items = soup.select('.middle')

        for item in items:
            paper = Paper()

            # 标题
            title_elem = item.select_one('h6 a.fz14') or item.select_one('h6 a')
            if title_elem:
                paper.title = title_elem.get_text(strip=True)

            # 作者 - 在 .authorinfo 中
            # 结构：.authorinfo p a (第一个 a 是作者，后面可能是机构)
            authorinfo = item.select_one('.authorinfo')
            if authorinfo:
                # 获取所有直接在 p 下的第一个 a（作者名）
                author_ps = authorinfo.select('p')
                for p in author_ps:
                    first_a = p.select_one('a')
                    if first_a:
                        author_name = first_a.get_text(strip=True)
                        # 排除机构名（通常包含"大学"、"学院"、"研究"等）
                        if author_name and not any(kw in author_name for kw in ['大学', '学院', '研究', '中心', '公司', '集团']):
                            paper.authors.append(author_name)

            # 期刊/来源 - 在 p.baseinfo 中
            baseinfo = item.select_one('p.baseinfo')
            if baseinfo:
                # 来源通常是第二个 span 中的 a，或者带 navi 的链接
                source_link = baseinfo.select_one('a[href*="navi"]')
                if source_link:
                    paper.journal = source_link.get_text(strip=True)

                # 日期
                date_elem = baseinfo.select_one('span.date')
                if date_elem:
                    paper.date = date_elem.get_text(strip=True)

            # 摘要
            abstract_elem = item.select_one('.abstract')
            if abstract_elem:
                paper.abstract = abstract_elem.get_text(strip=True).replace('摘要：', '').replace('摘要:', '')

            # 关键词
            keyword_elems = item.select('.keywords a')
            paper.keywords = [k.get_text(strip=True) for k in keyword_elems if k.get_text(strip=True)]

            if paper.title:
                papers.append(paper)

        return papers

    def search(self, keyword: str, max_results: int = 15) -> List[Paper]:
        """
        搜索论文

        Args:
            keyword: 搜索关键词
            max_results: 最大结果数

        Returns:
            论文列表
        """
        papers = []

        try:
            self._init_driver()
            print(f"[CNKI] 正在搜索: {keyword}")

            # 1. 访问知网首页
            self.driver.get("https://www.cnki.net/")
            time.sleep(3)

            # 2. 输入关键词
            search_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.ID, "txt_SearchText"))
            )
            search_input.clear()
            search_input.send_keys(keyword)
            time.sleep(1)

            # 3. 点击搜索
            search_btn = self.driver.find_element(By.CSS_SELECTOR, ".search-btn")
            search_btn.click()
            time.sleep(5)

            # 4. 切换到详情模式（关键！这样才能获取摘要）
            print("[CNKI] 切换到详情模式...")
            try:
                detail_btn = WebDriverWait(self.driver, 10).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "#DivDisplayMode li:first-child"))
                )
                detail_btn.click()
                time.sleep(5)
                print("[CNKI] 已切换到详情模式")
            except Exception as e:
                print(f"[CNKI] 切换详情模式失败: {e}")

            # 5. 解析搜索结果
            html = self.driver.page_source
            papers = self._parse_detail_page(html)

            print(f"[CNKI] 获取到 {len(papers)} 篇论文")

            # 限制数量
            papers = papers[:max_results]

        except Exception as e:
            print(f"[CNKI] 搜索出错: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self._close_driver()

        return papers

    def get_references(self, keyword: str, count: int = 15) -> List[str]:
        """获取格式化的参考文献"""
        papers = self.search(keyword, max_results=count)
        return [p.to_reference(i+1) for i, p in enumerate(papers)]


def main():
    """测试"""
    print("=" * 60)
    print("CNKI 论文爬虫测试")
    print("=" * 60)

    keyword = "乡村振兴 农村产业"
    print(f"\n搜索关键词: {keyword}")
    print("-" * 60)

    crawler = CNKICrawler(headless=False)
    papers = crawler.search(keyword, max_results=10)

    if papers:
        print(f"\n✅ 成功获取 {len(papers)} 篇论文!")
        print("-" * 60)

        for i, paper in enumerate(papers, 1):
            print(f"\n[{i}] {paper.title}")
            print(f"    期刊: {paper.journal}")
            print(f"    时间: {paper.date}")
            if paper.abstract:
                print(f"    摘要: {paper.abstract[:80]}...")

        print("\n" + "=" * 60)
        print("参考文献格式:")
        print("-" * 60)
        for i, paper in enumerate(papers, 1):
            print(paper.to_reference(i))
    else:
        print("\n❌ 未获取到论文")

    print("\n" + "=" * 60)
    input("按回车键退出...")


if __name__ == "__main__":
    main()
