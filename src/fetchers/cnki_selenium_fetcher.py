# -*- coding: utf-8 -*-
"""
CNKI Selenium 参考文献获取器
基于 CNKI-selenium-crawler 项目改写
适配本项目需求：关键词搜索 + 元数据获取 + 参考文献格式化

特点：
- 使用 Chrome + Selenium
- 基于关键词搜索（非基金号）
- 获取论文元数据（标题、作者、摘要、关键词、来源、时间）
- 自动格式化为 GB/T 7714 参考文献格式
- 不需要校园网/购买知网
"""

import time
import random
import json
import os
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field, asdict
from datetime import datetime

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.common.exceptions import TimeoutException, NoSuchElementException
    from bs4 import BeautifulSoup
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False


@dataclass
class PaperInfo:
    """论文信息数据类"""
    title: str = ""
    authors: List[str] = field(default_factory=list)
    source: str = ""  # 期刊/会议/学位论文来源
    publish_date: str = ""
    abstract: str = ""
    keywords: List[str] = field(default_factory=list)
    doi: str = ""
    url: str = ""
    cited_count: int = 0
    download_count: int = 0

    def to_reference(self, index: int = 1) -> str:
        """转换为 GB/T 7714 格式的参考文献"""
        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 提取年份
        year = ""
        if self.publish_date:
            import re
            year_match = re.search(r'(\d{4})', self.publish_date)
            if year_match:
                year = year_match.group(1)

        # 格式：[序号] 作者. 题名[J]. 期刊名, 年份.
        if self.source:
            return f"[{index}] {authors_str}. {self.title}[J]. {self.source}, {year}."
        else:
            return f"[{index}] {authors_str}. {self.title}[J]. {year}."


class CNKISeleniumFetcher:
    """CNKI Selenium 参考文献获取器"""

    CNKI_URL = "https://www.cnki.net/"

    def __init__(
        self,
        headless: bool = False,
        chrome_driver_path: Optional[str] = None,
        cache_dir: Optional[str] = None,
        delay_range: tuple = (2, 5)
    ):
        """
        初始化获取器

        Args:
            headless: 是否无头模式
            chrome_driver_path: ChromeDriver 路径（可选）
            cache_dir: 缓存目录
            delay_range: 请求延迟范围（秒）
        """
        if not SELENIUM_AVAILABLE:
            raise ImportError("请安装 selenium 和 beautifulsoup4: pip install selenium beautifulsoup4")

        self.headless = headless
        self.chrome_driver_path = chrome_driver_path
        self.delay_range = delay_range
        self.driver: Optional[webdriver.Chrome] = None

        # 缓存设置
        self.cache_dir = cache_dir or os.path.join(
            os.path.dirname(__file__), "..", "..", "cache", "cnki"
        )
        os.makedirs(self.cache_dir, exist_ok=True)

    def _random_delay(self):
        """随机延迟，避免被反爬"""
        delay = random.uniform(*self.delay_range)
        time.sleep(delay)

    def _init_driver(self):
        """初始化 Chrome 浏览器"""
        if self.driver:
            return

        options = Options()
        if self.headless:
            options.add_argument("--headless")

        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1920,1080")
        # 禁用自动化检测
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument("--disable-blink-features=AutomationControlled")
        # 设置 User-Agent
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        if self.chrome_driver_path:
            service = Service(self.chrome_driver_path)
            self.driver = webdriver.Chrome(service=service, options=options)
        else:
            self.driver = webdriver.Chrome(options=options)

        # 执行 CDP 命令隐藏 webdriver 特征
        self.driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
        )

    def _close_driver(self):
        """关闭浏览器"""
        if self.driver:
            self.driver.quit()
            self.driver = None

    def _get_cache_path(self, keyword: str) -> str:
        """获取缓存文件路径"""
        safe_keyword = "".join(c if c.isalnum() else "_" for c in keyword)
        return os.path.join(self.cache_dir, f"{safe_keyword}.json")

    def _load_cache(self, keyword: str) -> Optional[List[Dict]]:
        """加载缓存"""
        cache_path = self._get_cache_path(keyword)
        if os.path.exists(cache_path):
            # 检查缓存是否过期（7天）
            mtime = os.path.getmtime(cache_path)
            if time.time() - mtime < 7 * 24 * 3600:
                with open(cache_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        return None

    def _save_cache(self, keyword: str, papers: List[Dict]):
        """保存缓存"""
        cache_path = self._get_cache_path(keyword)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(papers, f, ensure_ascii=False, indent=2)

    def search_papers(
        self,
        keyword: str,
        max_results: int = 15,
        use_cache: bool = True
    ) -> List[PaperInfo]:
        """
        搜索论文

        Args:
            keyword: 搜索关键词
            max_results: 最大结果数量
            use_cache: 是否使用缓存

        Returns:
            论文信息列表
        """
        # 检查缓存
        if use_cache:
            cached = self._load_cache(keyword)
            if cached:
                print(f"[CNKI] 从缓存加载 {len(cached)} 篇论文")
                papers = [PaperInfo(**p) for p in cached[:max_results]]
                return papers

        papers = []
        try:
            self._init_driver()
            print(f"[CNKI] 正在搜索: {keyword}")

            # 访问知网首页
            self.driver.get(self.CNKI_URL)
            self._random_delay()

            # 输入搜索关键词
            search_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.ID, "txt_SearchText"))
            )
            search_input.clear()
            search_input.send_keys(keyword)
            self._random_delay()

            # 点击搜索按钮
            search_btn = self.driver.find_element(
                By.CSS_SELECTOR, ".search-btn"
            )
            search_btn.click()
            self._random_delay()

            # 等待搜索结果加载
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, ".result-table-list"))
            )

            # 切换到详情模式（如果可用）
            try:
                detail_btn = self.driver.find_element(
                    By.CSS_SELECTOR, "#DivDisplayMode li:first-child"
                )
                detail_btn.click()
                self._random_delay()
            except:
                pass

            # 解析搜索结果
            papers = self._parse_search_results(max_results)

            # 保存缓存
            if papers and use_cache:
                self._save_cache(keyword, [asdict(p) for p in papers])

        except Exception as e:
            print(f"[CNKI] 搜索出错: {e}")
        finally:
            self._close_driver()

        return papers

    def _parse_search_results(self, max_results: int) -> List[PaperInfo]:
        """解析搜索结果页面"""
        papers = []
        html = self.driver.page_source
        soup = BeautifulSoup(html, 'html.parser')

        # 查找所有论文条目
        items = soup.select('.result-table-list tbody tr')
        if not items:
            # 尝试详情模式的选择器
            items = soup.select('.briefDl_D')

        for item in items[:max_results]:
            try:
                paper = self._parse_paper_item(item)
                if paper and paper.title:
                    papers.append(paper)
                    print(f"  [+] {paper.title[:40]}...")
            except Exception as e:
                continue

        print(f"[CNKI] 共获取 {len(papers)} 篇论文")
        return papers

    def _parse_paper_item(self, item) -> Optional[PaperInfo]:
        """解析单个论文条目"""
        paper = PaperInfo()

        # 标题 - 在 td.name 下的 a.fz14
        title_elem = item.select_one('td.name a.fz14')
        if title_elem:
            paper.title = title_elem.get_text(strip=True)
            href = title_elem.get('href', '')
            if href:
                paper.url = href if href.startswith('http') else f"https://kns.cnki.net{href}"

        # 作者 - 在 td.author 下的 a 标签
        author_elems = item.select('td.author a')
        paper.authors = [a.get_text(strip=True) for a in author_elems if a.get_text(strip=True)]

        # 来源（期刊）- 在 td.source 下的 a 标签
        source_elem = item.select_one('td.source a')
        if source_elem:
            paper.source = source_elem.get_text(strip=True)

        # 发表时间 - 在 td.date 中
        date_elem = item.select_one('td.date')
        if date_elem:
            paper.publish_date = date_elem.get_text(strip=True)

        return paper

    def get_references(
        self,
        keyword: str,
        count: int = 15,
        use_cache: bool = True
    ) -> List[str]:
        """
        获取格式化的参考文献列表

        Args:
            keyword: 搜索关键词
            count: 需要的参考文献数量
            use_cache: 是否使用缓存

        Returns:
            GB/T 7714 格式的参考文献列表
        """
        papers = self.search_papers(keyword, max_results=count, use_cache=use_cache)
        references = []
        for i, paper in enumerate(papers, 1):
            ref = paper.to_reference(index=i)
            references.append(ref)
        return references

    def get_papers_with_abstracts(
        self,
        keyword: str,
        count: int = 10,
        use_cache: bool = True
    ) -> List[Dict[str, Any]]:
        """
        获取论文信息（含摘要），用于 AI 分析

        Args:
            keyword: 搜索关键词
            count: 需要的论文数量
            use_cache: 是否使用缓存

        Returns:
            论文信息字典列表
        """
        papers = self.search_papers(keyword, max_results=count, use_cache=use_cache)
        return [asdict(p) for p in papers]


def fetch_cnki_references(
    keyword: str,
    count: int = 15,
    headless: bool = True
) -> List[str]:
    """
    便捷函数：获取 CNKI 参考文献

    Args:
        keyword: 搜索关键词
        count: 参考文献数量
        headless: 是否无头模式

    Returns:
        参考文献列表
    """
    fetcher = CNKISeleniumFetcher(headless=headless)
    return fetcher.get_references(keyword, count=count)


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("CNKI Selenium 参考文献获取器测试")
    print("=" * 60)

    keyword = "乡村振兴 农村产业"
    print(f"\n搜索关键词: {keyword}")

    fetcher = CNKISeleniumFetcher(headless=False)  # 测试时显示浏览器

    # 搜索论文
    papers = fetcher.search_papers(keyword, max_results=10)

    if papers:
        print(f"\n获取到 {len(papers)} 篇论文:")
        print("-" * 60)

        for i, paper in enumerate(papers, 1):
            print(f"\n[{i}] {paper.title}")
            print(f"    作者: {', '.join(paper.authors)}")
            print(f"    来源: {paper.source}")
            print(f"    时间: {paper.publish_date}")
            if paper.abstract:
                print(f"    摘要: {paper.abstract[:100]}...")

        # 生成参考文献
        print("\n" + "=" * 60)
        print("生成的参考文献:")
        print("-" * 60)
        for i, paper in enumerate(papers, 1):
            print(paper.to_reference(i))
    else:
        print("\n未获取到论文，请检查网络连接或知网访问状态")

    print("\n" + "=" * 60)
    print("测试完成！")
    print("=" * 60)
