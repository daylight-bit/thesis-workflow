"""
CNKI 增强版爬虫 - 完整信息提取与存储
支持获取: 标题、URL、摘要、关键词、作者、DOI、GB/T 7714 引用
支持存储: JSON、Markdown、纯引用格式
"""

import os
import json
import time
import random
import re
from datetime import datetime
from typing import List, Dict, Optional

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException


# ============================================================
# 数据类定义
# ============================================================

class CNKIReference:
    """CNKI 文献信息数据类"""

    def __init__(self):
        self.title: str = ""
        self.authors: List[str] = []
        self.url: str = ""
        self.abstract: str = ""
        self.keywords: List[str] = []
        self.doi: str = ""
        self.year: str = ""
        self.journal: str = ""
        self.volume: str = ""
        self.issue: str = ""
        self.pages: str = ""
        self.institution: str = ""
        self.citation_gb7714: str = ""
        self.ref_type: str = "journal"  # journal, thesis, book

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "title": self.title,
            "authors": self.authors,
            "url": self.url,
            "abstract": self.abstract,
            "keywords": self.keywords,
            "doi": self.doi,
            "year": self.year,
            "journal": self.journal,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "institution": self.institution,
            "citation_gb7714": self.citation_gb7714,
            "ref_type": self.ref_type
        }

    def format_citation(self) -> str:
        """生成 GB/T 7714-2015 引用格式"""
        if self.citation_gb7714:
            return self.citation_gb7714

        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 学位论文格式 [D]
        if self.institution and not self.journal:
            self.ref_type = "thesis"
            citation = f"{authors_str}. {self.title}[D]. {self.institution}"
            if self.year:
                citation += f", {self.year}"
            citation += "."
            if self.doi:
                citation += f" DOI:{self.doi}."
            self.citation_gb7714 = citation

        # 期刊论文格式 [J]
        elif self.journal:
            self.ref_type = "journal"
            citation = f"{authors_str}. {self.title}[J]. {self.journal}"
            if self.year:
                citation += f", {self.year}"
            if self.volume and self.issue:
                citation += f", {self.volume}({self.issue})"
            elif self.volume:
                citation += f", {self.volume}"
            if self.pages:
                citation += f": {self.pages}"
            citation += "."
            if self.doi:
                citation += f" DOI:{self.doi}."
            self.citation_gb7714 = citation

        # 默认格式
        else:
            citation = f"{authors_str}. {self.title}[J]"
            if self.year:
                citation += f". {self.year}"
            citation += "."
            if self.doi:
                citation += f" DOI:{self.doi}."
            self.citation_gb7714 = citation

        return self.citation_gb7714


# ============================================================
# 存储管理器
# ============================================================

class ReferenceStorage:
    """参考文献存储管理器"""

    def __init__(self, base_dir: str = None):
        """初始化存储管理器"""
        if base_dir is None:
            # 默认存储在项目根目录的 cnki_references 文件夹
            base_dir = os.path.join(
                os.path.dirname(os.path.dirname(__file__)),
                'cnki_references'
            )

        self.base_dir = base_dir
        self.json_dir = os.path.join(base_dir, 'json')
        self.markdown_dir = os.path.join(base_dir, 'markdown')
        self.citations_dir = os.path.join(base_dir, 'citations')
        self.index_file = os.path.join(base_dir, 'index.json')

        # 创建目录结构
        self._ensure_dirs()

    def _ensure_dirs(self):
        """确保目录结构存在"""
        for dir_path in [self.base_dir, self.json_dir, self.markdown_dir, self.citations_dir]:
            if not os.path.exists(dir_path):
                os.makedirs(dir_path)
                print(f"[信息] 创建目录: {dir_path}")

    def _generate_filename(self, topic: str) -> str:
        """生成文件名 (不含扩展名)"""
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        # 清理主题中的非法字符
        safe_topic = re.sub(r'[\\/:*?"<>|]', '_', topic)[:30]
        return f"{timestamp}_{safe_topic}"

    def _load_index(self) -> Dict:
        """加载索引文件"""
        if os.path.exists(self.index_file):
            try:
                with open(self.index_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass

        return {
            "total_crawls": 0,
            "total_references": 0,
            "crawl_history": []
        }

    def _save_index(self, index: Dict):
        """保存索引文件"""
        with open(self.index_file, 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=2)

    def save_references(self, topic: str, references: List[CNKIReference]) -> Dict[str, str]:
        """
        保存参考文献到文件

        Args:
            topic: 搜索主题
            references: 文献列表

        Returns:
            保存的文件路径字典
        """
        if not references:
            print("[警告] 没有文献需要保存")
            return {}

        filename = self._generate_filename(topic)
        crawl_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 转换为字典列表
        refs_data = []
        for idx, ref in enumerate(references, 1):
            ref_dict = ref.to_dict()
            ref_dict['index'] = idx
            refs_data.append(ref_dict)

        # 保存 JSON 文件
        json_path = os.path.join(self.json_dir, f"{filename}.json")
        json_content = {
            "meta": {
                "topic": topic,
                "crawl_time": crawl_time,
                "count": len(references),
                "source": "CNKI"
            },
            "references": refs_data
        }
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(json_content, f, ensure_ascii=False, indent=2)
        print(f"[保存] JSON 文件: {json_path}")

        # 保存 Markdown 文件
        md_path = os.path.join(self.markdown_dir, f"{filename}.md")
        md_content = self._generate_markdown(topic, crawl_time, references)
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        print(f"[保存] Markdown 文件: {md_path}")

        # 保存纯引用文件
        citations_path = os.path.join(self.citations_dir, f"{filename}.txt")
        citations_content = self._generate_citations(references)
        with open(citations_path, 'w', encoding='utf-8') as f:
            f.write(citations_content)
        print(f"[保存] 引用文件: {citations_path}")

        # 更新索引
        index = self._load_index()
        index['total_crawls'] += 1
        index['total_references'] += len(references)
        index['crawl_history'].append({
            "id": filename,
            "topic": topic,
            "count": len(references),
            "time": crawl_time,
            "files": {
                "json": f"json/{filename}.json",
                "markdown": f"markdown/{filename}.md",
                "citations": f"citations/{filename}.txt"
            }
        })
        self._save_index(index)
        print(f"[保存] 索引更新完成")

        return {
            "json": json_path,
            "markdown": md_path,
            "citations": citations_path
        }

    def _generate_markdown(self, topic: str, crawl_time: str, references: List[CNKIReference]) -> str:
        """生成 Markdown 格式内容"""
        lines = [
            f"# CNKI 参考文献 - {topic}",
            "",
            f"> 爬取时间: {crawl_time}",
            f"> 文献数量: {len(references)} 篇",
            f"> 数据来源: 中国知网 (CNKI)",
            "",
            "---",
            "",
            "## 📚 文献列表",
            ""
        ]

        for idx, ref in enumerate(references, 1):
            lines.append(f"### {idx}. {ref.title}")
            lines.append("")

            # 基本信息
            if ref.authors:
                lines.append(f"- **作者:** {', '.join(ref.authors)}")
            if ref.institution:
                lines.append(f"- **机构:** {ref.institution}")
            if ref.journal:
                lines.append(f"- **期刊:** {ref.journal}")
            if ref.year:
                lines.append(f"- **年份:** {ref.year}")
            if ref.volume or ref.issue:
                vol_issue = ""
                if ref.volume:
                    vol_issue += f"第 {ref.volume} 卷"
                if ref.issue:
                    vol_issue += f" 第 {ref.issue} 期"
                lines.append(f"- **卷期:** {vol_issue.strip()}")
            if ref.pages:
                lines.append(f"- **页码:** {ref.pages}")
            if ref.doi:
                lines.append(f"- **DOI:** `{ref.doi}`")
            if ref.url:
                lines.append(f"- **URL:** [点击访问]({ref.url})")

            lines.append("")

            # 摘要
            if ref.abstract:
                lines.append("#### 📝 摘要")
                lines.append("")
                lines.append(ref.abstract)
                lines.append("")

            # 关键词
            if ref.keywords:
                lines.append("#### 🔑 关键词")
                lines.append("")
                lines.append(", ".join(ref.keywords))
                lines.append("")

            # GB/T 7714 引用
            lines.append("#### 📖 GB/T 7714 引用")
            lines.append("")
            lines.append(f"```")
            lines.append(f"[{idx}] {ref.citation_gb7714}")
            lines.append(f"```")
            lines.append("")
            lines.append("---")
            lines.append("")

        # 添加引用汇总
        lines.append("## 📋 引用汇总 (可直接复制)")
        lines.append("")
        lines.append("```")
        for idx, ref in enumerate(references, 1):
            lines.append(f"[{idx}] {ref.citation_gb7714}")
        lines.append("```")
        lines.append("")

        return "\n".join(lines)

    def _generate_citations(self, references: List[CNKIReference]) -> str:
        """生成纯引用格式内容"""
        lines = [
            "# GB/T 7714-2015 参考文献格式",
            f"# 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"# 文献数量: {len(references)}",
            "",
            "# ============================================================",
            "# 引用列表 (可直接复制到论文中)",
            "# ============================================================",
            ""
        ]

        for idx, ref in enumerate(references, 1):
            lines.append(f"[{idx}] {ref.citation_gb7714}")

        return "\n".join(lines)

    def get_history(self) -> List[Dict]:
        """获取爬取历史"""
        index = self._load_index()
        return index.get('crawl_history', [])

    def get_statistics(self) -> Dict:
        """获取统计信息"""
        index = self._load_index()
        return {
            "total_crawls": index.get('total_crawls', 0),
            "total_references": index.get('total_references', 0)
        }


# ============================================================
# CNKI 爬虫类
# ============================================================

class CNKICrawler:
    """CNKI 爬虫类"""

    def __init__(self, headless: bool = True, storage_dir: str = None):
        """
        初始化爬虫

        Args:
            headless: 是否无头模式
            storage_dir: 存储目录
        """
        self.driver = None
        self.headless = headless
        self.wait_time = 10
        self.storage = ReferenceStorage(storage_dir)

    def _init_driver(self):
        """初始化 Selenium WebDriver"""
        options = Options()

        if self.headless:
            options.add_argument('--headless')

        # 反爬虫设置
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

        # 禁用图片加载(提速)
        prefs = {
            'profile.managed_default_content_settings.images': 2,
            'profile.default_content_setting_values': {'notifications': 2}
        }
        options.add_experimental_option('prefs', prefs)
        options.add_experimental_option('excludeSwitches', ['enable-automation'])
        options.add_experimental_option('useAutomationExtension', False)

        try:
            self.driver = webdriver.Chrome(options=options)
            self.driver.set_page_load_timeout(30)

            # 执行反检测脚本
            self.driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
                'source': '''
                    Object.defineProperty(navigator, 'webdriver', {
                        get: () => undefined
                    })
                '''
            })

            print("[信息] Selenium WebDriver 初始化成功")
        except Exception as e:
            print(f"[错误] WebDriver 初始化失败: {e}")
            raise

    def _random_delay(self, min_sec: float = 1, max_sec: float = 3):
        """随机延迟,模拟人类行为"""
        delay = random.uniform(min_sec, max_sec)
        time.sleep(delay)

    def search_cnki(self, keyword: str, max_results: int = 10) -> List[Dict]:
        """
        搜索 CNKI 并返回结果列表

        Args:
            keyword: 搜索关键词
            max_results: 最大结果数

        Returns:
            搜索结果列表
        """
        if not self.driver:
            self._init_driver()

        results = []

        try:
            print(f"\n[搜索] 正在搜索 CNKI: {keyword}")

            # 访问 CNKI 搜索页
            self.driver.get("https://kns.cnki.net/kns8/defaultresult/index")
            self._random_delay(2, 4)

            # 输入搜索关键词
            wait = WebDriverWait(self.driver, self.wait_time)
            search_box = wait.until(
                EC.presence_of_element_located((By.ID, "txt_SearchText"))
            )
            search_box.clear()
            search_box.send_keys(keyword)
            self._random_delay(1, 2)

            # 点击搜索按钮
            search_btn = self.driver.find_element(By.XPATH, "//input[@class='search-btn']")
            search_btn.click()
            self._random_delay(3, 5)

            # 等待结果加载
            try:
                wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "table.result-table-list"))
                )
            except TimeoutException:
                print("[警告] 搜索结果加载超时,尝试其他方式...")
                return results

            # 获取结果列表
            result_items = self.driver.find_elements(By.CSS_SELECTOR, "table.result-table-list tbody tr")
            print(f"[信息] 找到 {len(result_items)} 条搜索结果")

            for idx, item in enumerate(result_items[:max_results]):
                try:
                    # 提取标题和链接
                    title_elem = item.find_element(By.CSS_SELECTOR, "td.name a.fz14")
                    title = title_elem.text.strip()
                    detail_url = title_elem.get_attribute("href")

                    # 提取作者
                    try:
                        author_elem = item.find_element(By.CSS_SELECTOR, "td.author")
                        authors = [a.text.strip() for a in author_elem.find_elements(By.TAG_NAME, "a") if a.text.strip()]
                    except:
                        authors = []

                    # 提取来源(期刊/机构)
                    try:
                        source_elem = item.find_element(By.CSS_SELECTOR, "td.source a")
                        source = source_elem.text.strip()
                    except:
                        source = ""

                    # 提取年份
                    try:
                        date_elem = item.find_element(By.CSS_SELECTOR, "td.date")
                        year = date_elem.text.strip()
                    except:
                        year = ""

                    results.append({
                        "title": title,
                        "url": detail_url,
                        "authors": authors,
                        "source": source,
                        "year": year
                    })

                    print(f"  [{idx+1}] {title[:40]}...")

                except Exception as e:
                    print(f"  [警告] 提取第 {idx+1} 条结果失败: {e}")
                    continue

        except Exception as e:
            print(f"[错误] CNKI 搜索失败: {e}")

        return results

    def fetch_detail(self, url: str, basic_info: Dict = None) -> CNKIReference:
        """
        获取文献详情页信息

        Args:
            url: 详情页 URL
            basic_info: 基本信息(来自搜索结果)

        Returns:
            CNKIReference 对象
        """
        if not self.driver:
            self._init_driver()

        ref = CNKIReference()
        ref.url = url

        # 使用基本信息初始化
        if basic_info:
            ref.title = basic_info.get('title', '')
            ref.authors = basic_info.get('authors', [])
            ref.year = basic_info.get('year', '')
            source = basic_info.get('source', '')
            # 判断是期刊还是机构
            if '大学' in source or '学院' in source or '研究' in source:
                ref.institution = source
            else:
                ref.journal = source

        try:
            print(f"\n[详情] 正在获取: {ref.title[:30] if ref.title else url[:50]}...")

            # 打开新标签页访问详情页
            self.driver.execute_script("window.open('');")
            self.driver.switch_to.window(self.driver.window_handles[-1])
            self.driver.get(url)
            self._random_delay(2, 4)

            wait = WebDriverWait(self.driver, self.wait_time)

            # 提取标题 (如果之前没有)
            if not ref.title:
                try:
                    title_elem = wait.until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, "h1.title"))
                    )
                    ref.title = title_elem.text.strip()
                except:
                    pass

            # 提取作者 (如果之前没有)
            if not ref.authors:
                try:
                    author_elems = self.driver.find_elements(By.CSS_SELECTOR, "h3.author a")
                    ref.authors = [a.text.strip() for a in author_elems if a.text.strip()]
                except:
                    pass

            # 提取摘要
            try:
                abstract_elem = self.driver.find_element(By.CSS_SELECTOR, "span.abstract-text")
                ref.abstract = abstract_elem.text.strip()
                if ref.abstract:
                    print(f"  ✓ 摘要: {ref.abstract[:50]}...")
            except:
                print("  ✗ 未找到摘要")

            # 提取关键词
            try:
                keyword_elems = self.driver.find_elements(By.CSS_SELECTOR, "p.keywords a")
                ref.keywords = [kw.text.strip().rstrip(';；') for kw in keyword_elems if kw.text.strip()]
                if ref.keywords:
                    print(f"  ✓ 关键词: {', '.join(ref.keywords[:3])}")
            except:
                print("  ✗ 未找到关键词")

            # 提取 DOI
            try:
                # 尝试多种方式获取 DOI
                doi_selectors = [
                    "//li[contains(text(),'DOI')]/span",
                    "//span[contains(text(),'DOI')]",
                    "//a[contains(@href,'doi.org')]"
                ]
                for selector in doi_selectors:
                    try:
                        doi_elem = self.driver.find_element(By.XPATH, selector)
                        doi_text = doi_elem.text or doi_elem.get_attribute('href')
                        doi_match = re.search(r'10\.\d{4,}/[^\s]+', doi_text)
                        if doi_match:
                            ref.doi = doi_match.group(0).strip()
                            print(f"  ✓ DOI: {ref.doi}")
                            break
                    except:
                        continue
            except:
                pass

            # 提取期刊/机构信息
            try:
                # 期刊信息
                journal_elem = self.driver.find_element(By.CSS_SELECTOR, "a.top-tip-name")
                source = journal_elem.text.strip()
                if '大学' in source or '学院' in source:
                    ref.institution = source
                else:
                    ref.journal = source
                print(f"  ✓ 来源: {source}")
            except:
                pass

            # 提取年份/卷期
            try:
                info_elem = self.driver.find_element(By.CSS_SELECTOR, "div.top-tip span:last-child")
                info_text = info_elem.text

                # 提取年份
                if not ref.year:
                    year_match = re.search(r'(\d{4})', info_text)
                    if year_match:
                        ref.year = year_match.group(1)

                # 提取卷
                volume_match = re.search(r'第\s*(\d+)\s*卷', info_text)
                if volume_match:
                    ref.volume = volume_match.group(1)

                # 提取期
                issue_match = re.search(r'第\s*(\d+)\s*期', info_text)
                if issue_match:
                    ref.issue = issue_match.group(1)

                # 提取页码
                pages_match = re.search(r'(\d+-\d+)', info_text)
                if pages_match:
                    ref.pages = pages_match.group(1)
            except:
                pass

            # 生成引用格式
            ref.format_citation()
            print(f"  ✓ 引用: {ref.citation_gb7714[:60]}...")

            # 关闭详情页标签
            self.driver.close()
            self.driver.switch_to.window(self.driver.window_handles[0])

        except Exception as e:
            print(f"  [错误] 获取详情失败: {e}")
            # 确保切回主窗口
            try:
                if len(self.driver.window_handles) > 1:
                    self.driver.close()
                    self.driver.switch_to.window(self.driver.window_handles[0])
            except:
                pass

        return ref

    def fetch_references(self, topic: str, count: int = 10, save: bool = True) -> List[CNKIReference]:
        """
        获取完整的参考文献列表

        Args:
            topic: 搜索主题
            count: 获取数量
            save: 是否保存到文件

        Returns:
            CNKIReference 对象列表
        """
        print(f"\n{'='*60}")
        print(f"  CNKI 增强版爬虫 - 开始获取文献")
        print(f"  主题: {topic}")
        print(f"  数量: {count}")
        print(f"{'='*60}")

        # 搜索 CNKI
        search_results = self.search_cnki(topic, max_results=count)

        if not search_results:
            print("\n[警告] 未找到搜索结果")
            return []

        # 获取每篇文献的详细信息
        references = []
        for idx, result in enumerate(search_results[:count]):
            print(f"\n--- 处理第 {idx+1}/{min(len(search_results), count)} 篇 ---")

            try:
                ref = self.fetch_detail(result['url'], result)
                references.append(ref)
                self._random_delay(2, 4)

            except Exception as e:
                print(f"[错误] 处理失败: {e}")
                continue

        print(f"\n{'='*60}")
        print(f"  [完成] 共获取 {len(references)} 条文献")
        print(f"{'='*60}")

        # 保存到文件
        if save and references:
            print(f"\n[保存] 正在保存文献数据...")
            saved_files = self.storage.save_references(topic, references)
            print(f"\n[成功] 文献已保存到以下文件:")
            for fmt, path in saved_files.items():
                print(f"  - {fmt.upper()}: {path}")

        return references

    def close(self):
        """关闭浏览器"""
        if self.driver:
            try:
                self.driver.quit()
                print("\n[信息] 浏览器已关闭")
            except:
                pass


# ============================================================
# 便捷函数
# ============================================================

def fetch_cnki_references_enhanced(
    topic: str,
    count: int = 10,
    save: bool = True,
    headless: bool = True
) -> List[Dict]:
    """
    增强版 CNKI 文献获取函数

    Args:
        topic: 搜索主题
        count: 获取数量
        save: 是否保存到文件
        headless: 是否无头模式

    Returns:
        包含完整信息的文献字典列表
    """
    crawler = CNKICrawler(headless=headless)

    try:
        references = crawler.fetch_references(topic, count, save)

        # 转换为字典列表
        result = []
        for idx, ref in enumerate(references, 1):
            ref_dict = ref.to_dict()
            ref_dict['index'] = idx
            ref_dict['formatted'] = f"[{idx}] {ref.citation_gb7714}"
            result.append(ref_dict)

        return result

    finally:
        crawler.close()


def get_formatted_citations(topic: str, count: int = 10) -> List[str]:
    """
    获取格式化的引用列表 (用于集成到现有系统)

    Args:
        topic: 搜索主题
        count: 获取数量

    Returns:
        GB/T 7714 格式的引用字符串列表
    """
    references = fetch_cnki_references_enhanced(topic, count)
    return [ref['formatted'] for ref in references]


# ============================================================
# 测试函数
# ============================================================

def test_cnki_crawler():
    """测试 CNKI 爬虫"""
    print("\n" + "="*60)
    print("  CNKI 增强版爬虫 - 测试模式")
    print("="*60)

    # 测试主题
    topic = "汉语国际教育"
    count = 3

    print(f"\n测试参数:")
    print(f"  - 主题: {topic}")
    print(f"  - 数量: {count}")
    print(f"  - 模式: headless=False (可视化)")

    # 获取文献 (设置 headless=False 以便观察)
    references = fetch_cnki_references_enhanced(topic, count, save=True, headless=False)

    # 打印结果摘要
    print("\n" + "="*60)
    print("  测试结果摘要")
    print("="*60)

    for ref in references:
        print(f"\n[{ref['index']}] {ref['title']}")
        print(f"    作者: {', '.join(ref['authors'][:3])}")
        print(f"    URL: {ref['url'][:60]}...")
        print(f"    摘要: {ref['abstract'][:80]}..." if ref['abstract'] else "    摘要: (无)")
        print(f"    关键词: {', '.join(ref['keywords'][:5])}" if ref['keywords'] else "    关键词: (无)")
        print(f"    DOI: {ref['doi']}" if ref['doi'] else "    DOI: (无)")
        print(f"    引用: {ref['citation_gb7714'][:60]}...")


if __name__ == "__main__":
    test_cnki_crawler()
