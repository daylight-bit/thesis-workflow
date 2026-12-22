# -*- coding: utf-8 -*-
"""
CNKI 关键词爬虫 - 基于详情模式的快速爬取
改进自 CNKI-selenium-crawler 项目

特点：
1. 使用 Chrome + Selenium
2. 基于关键词搜索（非基金号）
3. 使用详情模式一次性获取摘要（无需进入详情页）
4. 自动格式化为 GB/T 7714 参考文献格式

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import time
import random
import re
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field, asdict

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from bs4 import BeautifulSoup
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

# 关键词扩展引擎
try:
    from src.core.keyword_expander import KeywordExpander
    HAS_EXPANDER = True
except ImportError:
    HAS_EXPANDER = False


@dataclass
class Paper:
    """论文数据类"""
    title: str = ""
    authors: List[str] = field(default_factory=list)
    journal: str = ""
    date: str = ""
    abstract: str = ""
    keywords: List[str] = field(default_factory=list)
    url: str = ""

    def to_reference(self, index: int = 1) -> str:
        """转换为 GB/T 7714 格式"""
        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 提取年份
        year = ""
        if self.date:
            match = re.search(r'(\d{4})', self.date)
            if match:
                year = match.group(1)

        if self.journal:
            return f"[{index}] {authors_str}. {self.title}[J]. {self.journal}, {year}."
        return f"[{index}] {authors_str}. {self.title}[J]. {year}."

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)


class CNKIKeywordCrawler:
    """CNKI 关键词爬虫 - 详情模式"""

    CNKI_URL = "https://www.cnki.net/"

    def __init__(self, headless: bool = False, delay_range: tuple = (2, 4)):
        """
        初始化爬虫

        Args:
            headless: 是否无头模式
            delay_range: 随机延迟范围（秒）
        """
        if not SELENIUM_AVAILABLE:
            raise ImportError("请安装 selenium 和 beautifulsoup4")

        self.headless = headless
        self.delay_range = delay_range
        self.driver = None

    def _random_delay(self):
        """随机延迟"""
        delay = random.uniform(*self.delay_range)
        time.sleep(delay)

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
                href = title_elem.get('href', '')
                if href:
                    paper.url = href if href.startswith('http') else f"https://kns.cnki.net{href}"

            # 作者 - 在 .authorinfo 中
            authorinfo = item.select_one('.authorinfo')
            if authorinfo:
                author_ps = authorinfo.select('p')
                for p in author_ps:
                    first_a = p.select_one('a')
                    if first_a:
                        author_name = first_a.get_text(strip=True)
                        # 排除机构名
                        if author_name and not any(kw in author_name for kw in
                            ['大学', '学院', '研究', '中心', '公司', '集团', '医院', '学校']):
                            paper.authors.append(author_name)

            # 期刊/来源 - 在 p.baseinfo 中
            baseinfo = item.select_one('p.baseinfo')
            if baseinfo:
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
            self.driver.get(self.CNKI_URL)
            self._random_delay()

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
            self._random_delay()

            # 4. 等待结果加载
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, ".result-table-list, #DivDisplayMode"))
            )
            time.sleep(2)

            # 5. 切换到详情模式（关键！这样才能获取摘要）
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

            # 6. 解析搜索结果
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

    def get_papers_as_dicts(self, keyword: str, count: int = 15) -> List[Dict[str, Any]]:
        """获取论文信息（字典格式）"""
        papers = self.search(keyword, max_results=count)
        return [p.to_dict() for p in papers]

    def _search_single_round(self, keyword: str, max_results: int = 15) -> List[Paper]:
        """
        在已打开的浏览器上执行一次搜索（不关闭浏览器）

        Args:
            keyword: 搜索关键词
            max_results: 最大结果数

        Returns:
            论文列表
        """
        papers = []
        try:
            # 访问知网搜索页
            search_url = "https://kns.cnki.net/kns8s/defaultresult/index"
            self.driver.get(search_url)
            self._random_delay()

            # 输入关键词
            search_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, "#txt_1_value1, #txt_SearchText")
                )
            )
            search_input.clear()
            search_input.send_keys(keyword)
            time.sleep(1)

            # 点击搜索
            search_btn = self.driver.find_element(
                By.CSS_SELECTOR, ".search-btn, .btn-search"
            )
            search_btn.click()
            self._random_delay()

            # 等待结果
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR,
                     ".result-table-list, #DivDisplayMode, #countPageDiv")
                )
            )
            time.sleep(2)

            # 切换详情模式
            try:
                detail_btn = WebDriverWait(self.driver, 5).until(
                    EC.element_to_be_clickable(
                        (By.CSS_SELECTOR, "#DivDisplayMode li:first-child")
                    )
                )
                detail_btn.click()
                time.sleep(4)
            except Exception:
                pass

            # 解析结果
            html = self.driver.page_source
            papers = self._parse_detail_page(html)[:max_results]

        except Exception as e:
            print(f"  [WARN] 搜索 '{keyword}' 失败: {e}")

        return papers

    def search_with_expansion(
        self,
        topic: str,
        target_count: int = 12,
        per_round: int = 10
    ) -> List[Paper]:
        """
        同心圆扩搜：多轮关键词搜索，确保获取足够文献

        Args:
            topic: 论文题目
            target_count: 目标文献数量（默认12篇）
            per_round: 每轮搜索数量

        Returns:
            去重后的论文列表（>= target_count）
        """
        if not HAS_EXPANDER:
            print("[WARN] KeywordExpander 不可用，回退到单次搜索")
            return self.search(topic, max_results=target_count)

        expander = KeywordExpander()
        strategies = expander.generate_search_strategies(topic)

        print(f"\n{'=' * 60}")
        print(f"[同心圆扩搜] 目标: {target_count} 篇")
        print(f"[同心圆扩搜] 生成 {len(strategies)} 轮搜索策略:")
        for i, s in enumerate(strategies, 1):
            print(f"  第{i}轮: {s}")
        print(f"{'=' * 60}")

        all_papers = []
        seen_titles: set = set()

        try:
            self._init_driver()

            for round_num, kw in enumerate(strategies, 1):
                if len(all_papers) >= target_count:
                    print(f"\n[OK] 已达目标 {target_count} 篇，停止")
                    break

                remaining = target_count - len(all_papers)
                print(f"\n[第{round_num}轮] '{kw}' (还需 {remaining} 篇)")

                papers = self._search_single_round(kw, per_round)
                new_count = 0
                for p in papers:
                    norm = p.title.lower().replace(' ', '')
                    if norm and norm not in seen_titles:
                        seen_titles.add(norm)
                        all_papers.append(p)
                        new_count += 1

                print(f"  → 获取 {len(papers)} 篇，新增 {new_count} 篇"
                      f"（累计 {len(all_papers)} 篇）")

        except Exception as e:
            print(f"[ERROR] 扩搜失败: {e}")
        finally:
            self._close_driver()

        print(f"\n[结果] 共获取 {len(all_papers)} 篇去重文献")
        return all_papers[:target_count]


# 便捷函数
def fetch_cnki_by_keyword(
    keyword: str,
    count: int = 15,
    headless: bool = True
) -> List[Dict[str, Any]]:
    """
    便捷函数：通过关键词获取 CNKI 论文

    Args:
        keyword: 搜索关键词
        count: 论文数量
        headless: 是否无头模式

    Returns:
        论文字典列表
    """
    crawler = CNKIKeywordCrawler(headless=headless)
    return crawler.get_papers_as_dicts(keyword, count)


def fetch_cnki_references_by_keyword(
    keyword: str,
    count: int = 15,
    headless: bool = True
) -> List[str]:
    """
    便捷函数：获取 GB/T 7714 格式参考文献

    Args:
        keyword: 搜索关键词
        count: 参考文献数量
        headless: 是否无头模式

    Returns:
        参考文献列表
    """
    crawler = CNKIKeywordCrawler(headless=headless)
    return crawler.get_references(keyword, count)


def fetch_cnki_with_expansion(
    topic: str,
    target_count: int = 12,
    headless: bool = True
) -> List[Dict[str, Any]]:
    """
    便捷函数：同心圆扩搜获取 CNKI 论文（确保足够数量）

    Args:
        topic: 论文题目
        target_count: 目标数量（默认12篇）
        headless: 是否无头模式

    Returns:
        论文字典列表（去重后 >= target_count）
    """
    crawler = CNKIKeywordCrawler(headless=headless)
    papers = crawler.search_with_expansion(topic, target_count)
    return [p.to_dict() for p in papers]


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("CNKI 关键词爬虫测试")
    print("=" * 60)

    keyword = "乡村振兴 农村产业"
    print(f"\n搜索关键词: {keyword}")
    print("-" * 60)

    crawler = CNKIKeywordCrawler(headless=False)
    papers = crawler.search(keyword, max_results=10)

    if papers:
        print(f"\n✅ 成功获取 {len(papers)} 篇论文!")
        print("-" * 60)

        for i, paper in enumerate(papers, 1):
            print(f"\n[{i}] {paper.title}")
            print(f"    作者: {', '.join(paper.authors) if paper.authors else '无'}")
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
