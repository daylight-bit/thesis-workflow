# -*- coding: utf-8 -*-
"""
真实参考文献获取模块（增强版 v3.0）
多数据源支持：百度学术 + 知网 + 万方

增强功能：
1. 中文文献验证 - 确保只获取中文文献
2. 多数据源支持 - 百度学术优先，知网/万方备用
3. 文献质量过滤 - 过滤低质量结果
4. 严格的格式验证 - GB/T 7714-2015 标准
5. 智能反爬策略 - UA轮换、Session保持、随机延迟
"""

import os
import re
import time
import subprocess
import random
import json
from datetime import datetime
from typing import List, Optional, Dict, Tuple
from dataclasses import dataclass, asdict
from enum import Enum

# ArxivFetcher 延迟导入（避免循环依赖）


class ReferenceType(Enum):
    """文献类型"""
    JOURNAL = "J"      # 期刊论文
    THESIS = "D"       # 学位论文
    BOOK = "M"         # 专著
    NEWSPAPER = "N"    # 报纸
    CONFERENCE = "C"   # 会议论文
    UNKNOWN = "?"


class DataSource(Enum):
    """数据源"""
    BAIDU_XUESHU = "baidu"    # 百度学术
    CNKI = "cnki"             # 知网
    WANFANG = "wanfang"       # 万方
    GOOGLE_SCHOLAR = "google" # 谷歌学术（备用）


@dataclass
class ReferenceInfo:
    """文献信息结构"""
    title: str
    authors: str
    journal: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    ref_type: ReferenceType = ReferenceType.JOURNAL
    publisher: str = ""
    city: str = ""
    university: str = ""
    is_chinese: bool = True
    quality_score: float = 0.0
    url: str = ""  # 论文URL


class ChineseValidator:
    """中文文献验证器"""

    # 中文字符正则
    CHINESE_PATTERN = re.compile(r'[\u4e00-\u9fff]')

    # 英文作者名模式（需要排除）
    ENGLISH_AUTHOR_PATTERN = re.compile(
        r'^[A-Z][a-z]+(\s+[A-Z]\.?)+$|'  # Smith J. 或 Smith John
        r'^[A-Z][a-z]+,\s*[A-Z]\.?$|'     # Smith, J.
        r'^[A-Z]\.\s*[A-Z][a-z]+$'        # J. Smith
    )

    # 常见中文期刊名（用于验证）
    KNOWN_CHINESE_JOURNALS = {
        "管理世界", "中国行政管理", "公共管理学报", "农业经济问题",
        "中国农村经济", "经济研究", "社会学研究", "中国社会科学",
        "求是", "人民论坛", "改革", "经济管理", "中国软科学",
        "科学学研究", "科研管理", "管理科学学报", "南开管理评论",
        "管理评论", "中国管理科学", "系统工程理论与实践",
        "广西社会科学", "广西民族研究", "广西大学学报"
    }

    @classmethod
    def is_chinese_text(cls, text: str, min_ratio: float = 0.3) -> bool:
        """检查文本是否包含足够的中文字符"""
        if not text:
            return False
        chinese_chars = len(cls.CHINESE_PATTERN.findall(text))
        total_chars = len(text.replace(" ", ""))
        if total_chars == 0:
            return False
        return (chinese_chars / total_chars) >= min_ratio

    @classmethod
    def is_chinese_author(cls, author: str) -> bool:
        """检查是否为中文作者名"""
        if not author:
            return False
        # 排除明显的英文作者名
        if cls.ENGLISH_AUTHOR_PATTERN.match(author.strip()):
            return False
        # 检查是否包含中文
        return cls.is_chinese_text(author, min_ratio=0.5)

    @classmethod
    def validate_reference(cls, ref: ReferenceInfo) -> Tuple[bool, str]:
        """验证文献是否为有效的中文文献"""
        reasons = []

        # 1. 标题必须包含中文
        if not cls.is_chinese_text(ref.title, min_ratio=0.5):
            reasons.append("标题非中文")

        # 2. 作者必须是中文名
        if not cls.is_chinese_author(ref.authors):
            reasons.append("作者非中文名")

        # 3. 期刊名必须是中文（如果有）
        if ref.journal and not cls.is_chinese_text(ref.journal, min_ratio=0.3):
            reasons.append("期刊非中文")

        is_valid = len(reasons) == 0
        return is_valid, "; ".join(reasons) if reasons else "有效"


class ReferenceFetcher:
    """真实参考文献获取器（增强版）"""

    def __init__(self, strict_mode: bool = True):
        """
        初始化获取器

        Args:
            strict_mode: 严格模式，只返回验证通过的中文文献
        """
        self.chrome_path = self._detect_chrome_path()
        self.user_data_dir = os.path.join(
            os.environ.get('LOCALAPPDATA', ''),
            'Google', 'Chrome', 'User Data', 'ThesisAssistant'
        )
        self.debug_port = 9222
        self.strict_mode = strict_mode
        self.validator = ChineseValidator()

    def _detect_chrome_path(self) -> str:
        """自动探测 Chrome 浏览器路径"""
        paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe")
        ]
        for path in paths:
            if os.path.exists(path):
                return path
        return "chrome.exe"

    def _start_chrome_with_debug(self) -> bool:
        """启动带调试端口的 Chrome"""
        try:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            result = sock.connect_ex(('127.0.0.1', self.debug_port))
            sock.close()

            if result == 0:
                print("[信息] Chrome 调试端口已开启")
                return True

            cmd = f'start "" "{self.chrome_path}" --remote-debugging-port={self.debug_port} --user-data-dir="{self.user_data_dir}"'
            subprocess.Popen(cmd, shell=True)
            time.sleep(3)
            return True
        except Exception as e:
            print(f"[警告] 启动 Chrome 失败: {e}")
            return False

    def _build_search_keywords(self, topic: str, major: str) -> List[str]:
        """
        构建多组搜索关键词，优先使用 KeywordExpander 收敛长题目。
        """
        keywords_list = []
        seen = set()

        def add_keyword(value: str):
            value = (value or "").strip()
            if not value or value in seen:
                return
            seen.add(value)
            keywords_list.append(value)

        try:
            from src.core.keyword_expander import KeywordExpander

            expander = KeywordExpander()
            for item in expander.generate_search_strategies(topic):
                add_keyword(item)
                if len(keywords_list) >= 4:
                    break
        except Exception:
            pass

        if major:
            add_keyword(f"{topic} {major}")

        core_words = re.findall(r'[\u4e00-\u9fff]+', topic)
        if len(core_words) >= 2:
            add_keyword(" ".join(core_words[:3]))

        if "广西" not in topic:
            add_keyword(f"广西 {topic}")

        cleaned_topic = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]+', ' ', topic).strip()
        if cleaned_topic:
            add_keyword(cleaned_topic)

        return keywords_list[:4]

    def _calculate_quality_score(self, ref: ReferenceInfo) -> float:
        """
        计算文献质量分数

        Args:
            ref: 文献信息

        Returns:
            质量分数 (0-1)
        """
        score = 0.0

        # 1. 标题完整性 (0.3)
        if ref.title and len(ref.title) >= 10:
            score += 0.3

        # 2. 作者信息 (0.2)
        if ref.authors and ChineseValidator.is_chinese_author(ref.authors):
            score += 0.2

        # 3. 期刊信息 (0.2)
        if ref.journal:
            score += 0.1
            if ref.journal in ChineseValidator.KNOWN_CHINESE_JOURNALS:
                score += 0.1

        # 4. 年份信息 (0.15)
        if ref.year:
            try:
                year_int = int(ref.year)
                if 2015 <= year_int <= 2025:
                    score += 0.15
                elif 2010 <= year_int < 2015:
                    score += 0.1
            except ValueError:
                pass

        # 5. 页码信息 (0.15)
        if ref.pages or ref.volume:
            score += 0.15

        return min(score, 1.0)

    def fetch_real_references(
        self,
        topic: str,
        major: str,
        count: int = 15,
        min_quality: float = 0.4
    ) -> List[str]:
        """
        从多个学术数据源获取真实的参考文献（增强版 v3.0）

        优先级：百度学术 > 知网 > 万方
        自动降级：当一个数据源失败时，自动尝试下一个

        Args:
            topic: 论文主题
            major: 专业
            count: 需要的文献数量
            min_quality: 最低质量分数阈值

        Returns:
            GB/T 7714 格式的参考文献列表
        """
        all_references = []
        keywords_list = self._build_search_keywords(topic, major)

        # 数据源优先级列表
        data_sources = [
            (DataSource.BAIDU_XUESHU, self._fetch_from_baidu),
            (DataSource.CNKI, self._fetch_from_cnki),
            (DataSource.WANFANG, self._fetch_from_wanfang),
        ]

        for keywords in keywords_list:
            for source, fetch_func in data_sources:
                try:
                    print(f"[信息] 尝试从 {source.value} 获取文献...")
                    refs = fetch_func(keywords, count)
                    if refs:
                        all_references.extend(refs)
                        print(f"[成功] 从 {source.value} 获取到 {len(refs)} 条文献")
                        break  # 成功获取，跳出数据源循环
                except Exception as e:
                    print(f"[警告] {source.value} 获取失败: {e}")
                    continue

            if len(all_references) >= count * 2:
                break

        # 去重和验证
        validated_refs = self._validate_and_deduplicate(all_references, min_quality)

        # 补充 arXiv 英文文献（2-3篇）
        try:
            from src.fetchers.arxiv.arxiv_fetcher import ArxivFetcher  # 延迟导入避免循环依赖
            arxiv_fetcher = ArxivFetcher()
            arxiv_refs = arxiv_fetcher.fetch_papers(topic, limit=3)
            validated_refs.extend(arxiv_refs)
            print(f"[成功] 从 arXiv 获取到 {len(arxiv_refs)} 条英文文献")
        except Exception as e:
            print(f"[警告] arXiv 获取失败: {e}")

        # 格式化输出
        formatted_refs = []
        for i, ref in enumerate(validated_refs[:count], 1):
            formatted = self._format_reference(ref, i)
            if formatted:
                formatted_refs.append(formatted)

        # 如果获取的文献不足，明确告知用户（不再使用假文献补充！）
        if len(formatted_refs) < count:
            print(f"\n{'='*60}")
            print(f"  ⚠️ [警告] 真实文献获取不足！")
            print(f"  请求数量: {count} 篇")
            print(f"  实际获取: {len(formatted_refs)} 篇")
            print(f"  缺少数量: {count - len(formatted_refs)} 篇")
            print(f"{'='*60}")
            print(f"  💡 建议：")
            print(f"     1. 尝试更换搜索关键词")
            print(f"     2. 检查网络连接")
            print(f"     3. 稍后重试（可能被反爬限制）")
            print(f"     4. 手动补充真实文献")
            print(f"{'='*60}\n")

        print(f"[成功] 获取到 {len(formatted_refs)} 条真实参考文献")

        # 自动保存到 JSON
        try:
            json_path = f"references_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            self.save_references_to_json(validated_refs[:count], json_path)
        except Exception as e:
            print(f"[警告] JSON 保存失败: {e}")

        return formatted_refs

    def _fetch_from_baidu(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """从百度学术获取文献"""
        try:
            refs = self._fetch_with_playwright(keywords, count)
            if refs:
                return refs
        except Exception as e:
            print(f"[警告] Playwright 方式失败: {e}")

        # 降级到 requests
        return self._fetch_with_requests(keywords, count)

    def _validate_and_deduplicate(
        self,
        references: List[ReferenceInfo],
        min_quality: float
    ) -> List[ReferenceInfo]:
        """验证和去重文献"""
        seen_titles = set()
        validated = []

        for ref in references:
            # 去重
            title_key = ref.title[:20] if ref.title else ""
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            # 验证中文
            if self.strict_mode:
                is_valid, reason = ChineseValidator.validate_reference(ref)
                if not is_valid:
                    print(f"[过滤] {ref.title[:30]}... - {reason}")
                    continue

            # 质量过滤
            ref.quality_score = self._calculate_quality_score(ref)
            if ref.quality_score < min_quality:
                continue

            validated.append(ref)

        # 按质量分数排序
        validated.sort(key=lambda x: x.quality_score, reverse=True)
        return validated

    def _format_reference(self, ref: ReferenceInfo, index: int) -> str:
        """格式化为 GB/T 7714-2015 标准格式"""
        if ref.ref_type == ReferenceType.THESIS:
            # 学位论文格式
            result = f"[{index}] {ref.authors}.{ref.title}[D]"
            if ref.city and ref.university:
                result += f".{ref.city}:{ref.university}"
            elif ref.university:
                result += f".{ref.university}"
            if ref.year:
                result += f",{ref.year}"
            result += "."
        elif ref.ref_type == ReferenceType.BOOK:
            # 专著格式
            result = f"[{index}] {ref.authors}.{ref.title}[M]"
            if ref.city and ref.publisher:
                result += f".{ref.city}:{ref.publisher}"
            elif ref.publisher:
                result += f".{ref.publisher}"
            if ref.year:
                result += f",{ref.year}"
            if ref.pages:
                result += f":{ref.pages}"
            result += "."
        else:
            # 期刊论文格式（默认）
            result = f"[{index}] {ref.authors}.{ref.title}[J]"
            if ref.journal:
                result += f".{ref.journal}"
            if ref.year:
                result += f",{ref.year}"
            if ref.volume:
                result += f",{ref.volume}"
            if ref.issue:
                result += f"({ref.issue})"
            if ref.pages:
                result += f":{ref.pages}"
            result += "."

        return result

    def _fetch_with_playwright(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """使用 Playwright 内置浏览器获取文献（增强反检测版）"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[警告] Playwright 未安装，请运行: pip install playwright && playwright install chromium")
            return []

        references = []

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(
                    headless=True,
                    args=[
                        '--disable-blink-features=AutomationControlled',
                        '--disable-dev-shm-usage',
                        '--no-sandbox',
                        '--disable-web-security',
                        '--disable-features=IsolateOrigins,site-per-process',
                    ]
                )
            except Exception as e:
                print(f"[警告] Playwright 浏览器启动失败: {e}")
                print("[提示] 请运行: playwright install chromium")
                return []

            # 创建更真实的浏览器上下文
            context = browser.new_context(
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                viewport={'width': 1920, 'height': 1080},
                locale='zh-CN',
                timezone_id='Asia/Shanghai',
                geolocation={'latitude': 22.82, 'longitude': 108.32},  # 南宁
                permissions=['geolocation'],
            )

            # 注入反检测脚本
            context.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
                Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
                window.chrome = {runtime: {}};
            """)

            page = context.new_page()

            try:
                from urllib.parse import quote
                encoded_keywords = quote(keywords)
                search_url = f"https://xueshu.baidu.com/s?wd={encoded_keywords}&ie=utf-8"

                print(f"[信息] 正在搜索百度学术: {keywords[:50]}...")

                # 先访问首页建立 cookie
                page.goto("https://xueshu.baidu.com/", timeout=30000)
                time.sleep(random.uniform(1, 2))

                # 再访问搜索页
                page.goto(search_url, timeout=30000, wait_until='domcontentloaded')
                time.sleep(random.uniform(2, 3))

                # 模拟鼠标移动
                page.mouse.move(random.randint(100, 500), random.randint(100, 300))

                try:
                    page.wait_for_selector(".result", timeout=10000)
                except Exception:
                    print("[警告] 未找到搜索结果，尝试备用选择器...")
                    # 尝试其他选择器
                    try:
                        page.wait_for_selector(".sc_content", timeout=5000)
                    except Exception:
                        print("[警告] 页面可能被反爬拦截")
                        return []

                results = page.query_selector_all(".result")
                if not results:
                    results = page.query_selector_all(".sc_content")

                for result in results[:count * 2]:
                    try:
                        ref_info = self._extract_reference_info_v2(result)
                        if ref_info:
                            references.append(ref_info)
                    except Exception:
                        continue

                print(f"[信息] 从百度学术提取到 {len(references)} 条文献")

            except Exception as e:
                print(f"[警告] Playwright 搜索失败: {e}")
            finally:
                context.close()
                browser.close()

        return references

    def _extract_reference_info_v2(self, element) -> Optional[ReferenceInfo]:
        """从搜索结果元素中提取文献信息（增强版）"""
        try:
            # 提取标题
            title_elem = element.query_selector(".t a")
            title = title_elem.inner_text().strip() if title_elem else ""
            title = re.sub(r'<[^>]+>', '', title)

            # 提取作者和来源信息
            author_elem = element.query_selector(".c_author")
            author_text = author_elem.inner_text().strip() if author_elem else ""

            authors = ""
            journal = ""
            year = ""
            ref_type = ReferenceType.JOURNAL

            if author_text:
                parts = author_text.split(" - ")
                if parts:
                    authors = parts[0].strip()
                    # 清理作者格式
                    authors = re.sub(r'\s+', ',', authors)
                    authors = authors.rstrip(',')

                if len(parts) > 1:
                    source_part = parts[-1]
                    # 提取年份
                    year_match = re.search(r'(\d{4})', source_part)
                    if year_match:
                        year = year_match.group(1)
                        journal = source_part.split(year)[0].strip().rstrip(',').strip()
                    else:
                        journal = source_part.strip()

                    # 判断文献类型
                    if any(kw in source_part for kw in ["大学", "学院", "研究生"]):
                        ref_type = ReferenceType.THESIS
                    elif any(kw in source_part for kw in ["出版社", "出版"]):
                        ref_type = ReferenceType.BOOK

            if not title or not authors:
                return None

            return ReferenceInfo(
                title=title,
                authors=authors,
                journal=journal,
                year=year,
                ref_type=ref_type,
                is_chinese=ChineseValidator.is_chinese_text(title)
            )

        except Exception as e:
            print(f"[警告] 解析文献元素失败: {e}")
            return None

    def _fetch_with_requests(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """备用方案：使用 requests + BeautifulSoup（增强反爬版）"""
        try:
            import requests
            from bs4 import BeautifulSoup
            from urllib.parse import quote
            import random
        except ImportError as e:
            print(f"[警告] 缺少依赖: {e}")
            return []

        # 多个 User-Agent 轮换
        user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        ]

        # 更完整的请求头，模拟真实浏览器
        headers = {
            'User-Agent': random.choice(user_agents),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Cache-Control': 'max-age=0',
        }

        # URL 编码关键词
        encoded_keywords = quote(keywords)
        search_url = f"https://xueshu.baidu.com/s?wd={encoded_keywords}&ie=utf-8"

        try:
            # 创建 session 保持 cookie
            session = requests.Session()

            # 先访问首页获取 cookie
            session.get("https://xueshu.baidu.com/", headers=headers, timeout=(5, 30))
            time.sleep(random.uniform(0.5, 1.5))  # 随机延迟

            # 再进行搜索
            response = session.get(search_url, headers=headers, timeout=(5, 30))
            response.encoding = 'utf-8'

            if response.status_code == 403:
                print("[警告] 百度学术请求被拒绝(403)，可能需要验证码")
                return []
            elif response.status_code != 200:
                print(f"[警告] 百度学术请求失败: {response.status_code}")
                return []

            soup = BeautifulSoup(response.text, 'html.parser')
            results = soup.select(".result")

            if not results:
                print("[警告] 未找到搜索结果，页面可能被重定向")
                return []

            references = []
            for result in results[:count * 2]:
                try:
                    title_elem = result.select_one(".t a")
                    title = title_elem.get_text(strip=True) if title_elem else ""

                    author_elem = result.select_one(".c_author")
                    author_text = author_elem.get_text(strip=True) if author_elem else ""

                    authors = ""
                    journal = ""
                    year = ""
                    ref_type = ReferenceType.JOURNAL

                    if author_text:
                        parts = author_text.split(" - ")
                        if parts:
                            authors = parts[0].strip()
                            authors = re.sub(r'\s+', ',', authors)
                        if len(parts) > 1:
                            source_part = parts[-1]
                            year_match = re.search(r'(\d{4})', source_part)
                            if year_match:
                                year = year_match.group(1)
                                journal = source_part.split(year)[0].strip().rstrip(',')

                            if any(kw in source_part for kw in ["大学", "学院"]):
                                ref_type = ReferenceType.THESIS
                            elif "出版社" in source_part:
                                ref_type = ReferenceType.BOOK

                    if title and authors:
                        references.append(ReferenceInfo(
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            ref_type=ref_type,
                            is_chinese=ChineseValidator.is_chinese_text(title)
                        ))

                except Exception:
                    continue

            print(f"[信息] requests方案获取到 {len(references)} 条文献")
            return references

        except requests.exceptions.Timeout:
            print("[警告] 请求超时")
            return []
        except Exception as e:
            print(f"[警告] requests 方案失败: {e}")
            return []

    def _fetch_from_cnki(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """从知网获取文献（机构登录版）"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[警告] Playwright 未安装")
            return []

        references = []
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=False)
                context = browser.new_context(
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                    viewport={'width': 1920, 'height': 1080}
                )
                page = context.new_page()

                # 机构登录
                if self._cnki_institutional_login(page):
                    references = self._cnki_search_papers(page, keywords, count)

                context.close()
                browser.close()
            except Exception as e:
                print(f"[警告] CNKI获取失败: {e}")

        return references

    def _cnki_institutional_login(self, page) -> bool:
        """CNKI机构登录"""
        try:
            # 清除cookies以确保正确跳转到认证页面
            page.context.clear_cookies()

            # 导航到CNKI机构选择页面
            page.goto("https://fsso.cnki.net/", timeout=30000, wait_until='networkidle')

            # 填写机构名称
            page.get_by_role('textbox', name='支持汉字、拼音、首字母').fill('广东药科大学')
            page.wait_for_timeout(1000)

            # 点击机构链接并等待跳转到大学认证页面
            page.get_by_role('link', name='广东药科大学').click()
            page.wait_for_load_state('networkidle', timeout=15000)
            page.wait_for_timeout(2000)

            # 填写账号密码
            page.get_by_role('textbox', name='请输入您的账号').fill('2330503242')
            page.wait_for_timeout(500)
            page.get_by_role('textbox', name='请输入密码').fill('Wuyan0110#')
            page.wait_for_timeout(500)

            # 点击登录按钮
            page.get_by_role('button', name='登 录').click()

            # 等待跳转到CNKI主页
            page.wait_for_load_state('networkidle', timeout=15000)
            page.wait_for_timeout(3000)

            # 验证登录成功（检查是否跳转到cnki.net域名）
            current_url = page.url
            if 'cnki.net' in current_url and 'cas.gdpu.edu.cn' not in current_url:
                print("[成功] CNKI登录成功")
                return True
            else:
                print(f"[警告] CNKI登录失败: 未能跳转到CNKI主页，当前URL: {current_url}")
                return False

        except Exception as e:
            print(f"[警告] CNKI登录失败: {e}")
            return False

    def _cnki_search_papers(self, page, keywords: str, count: int) -> List[ReferenceInfo]:
        """CNKI搜索论文"""
        from urllib.parse import quote
        references = []

        try:
            search_url = f"https://kns.cnki.net/kns8/defaultresult/index?kw={quote(keywords)}"
            page.goto(search_url, timeout=30000)
            time.sleep(3)

            page.wait_for_selector(".result-table-list", timeout=10000)
            results = page.query_selector_all(".result-table-list tbody tr")

            for result in results[:count * 2]:
                try:
                    title_elem = result.query_selector(".name a")
                    title = title_elem.inner_text().strip() if title_elem else ""

                    author_elem = result.query_selector(".author")
                    authors = author_elem.inner_text().strip() if author_elem else ""
                    authors = re.sub(r'[;；]', ',', authors)

                    source_elem = result.query_selector(".source")
                    journal = source_elem.inner_text().strip() if source_elem else ""

                    date_elem = result.query_selector(".date")
                    year = ""
                    if date_elem:
                        year_match = re.search(r'(\d{4})', date_elem.inner_text())
                        year = year_match.group(1) if year_match else ""

                    url_elem = result.query_selector(".name a")
                    url = url_elem.get_attribute("href") if url_elem else ""
                    if url and not url.startswith("http"):
                        url = f"https://kns.cnki.net{url}"

                    if title and authors:
                        references.append(ReferenceInfo(
                            title=title, authors=authors, journal=journal,
                            year=year, url=url, ref_type=ReferenceType.JOURNAL,
                            is_chinese=ChineseValidator.is_chinese_text(title)
                        ))
                except Exception:
                    continue

            print(f"[信息] CNKI提取到 {len(references)} 条文献")
        except Exception as e:
            print(f"[警告] CNKI搜索失败: {e}")

        return references

    def _fetch_from_wanfang(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """从万方数据获取文献"""
        try:
            import requests
            from bs4 import BeautifulSoup
            from urllib.parse import quote
        except ImportError:
            return []

        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }

        search_url = f"https://s.wanfangdata.com.cn/paper?q={quote(keywords)}"

        try:
            session = requests.Session()
            session.get("https://www.wanfangdata.com.cn/", headers=headers, timeout=(5, 30))
            time.sleep(random.uniform(1, 2))

            response = session.get(search_url, headers=headers, timeout=(5, 30))
            if response.status_code != 200:
                return []

            soup = BeautifulSoup(response.text, 'html.parser')
            results = soup.select(".normal-list")

            references = []
            for result in results[:count * 2]:
                try:
                    title_elem = result.select_one(".title a")
                    title = title_elem.get_text(strip=True) if title_elem else ""

                    author_elem = result.select_one(".author")
                    authors = author_elem.get_text(strip=True) if author_elem else ""
                    authors = re.sub(r'[;；]', ',', authors)

                    source_elem = result.select_one(".source")
                    source_text = source_elem.get_text(strip=True) if source_elem else ""

                    journal = ""
                    year = ""
                    if source_text:
                        year_match = re.search(r'(\d{4})', source_text)
                        if year_match:
                            year = year_match.group(1)
                            journal = source_text.split(year)[0].strip()

                    if title and authors:
                        references.append(ReferenceInfo(
                            title=title, authors=authors, journal=journal,
                            year=year, ref_type=ReferenceType.JOURNAL,
                            is_chinese=ChineseValidator.is_chinese_text(title)
                        ))
                except Exception:
                    continue

            return references
        except Exception as e:
            print(f"[警告] 万方获取失败: {e}")
            return []

    def save_references_to_json(self, references: List[ReferenceInfo], filepath: str):
        """保存参考文献到JSON文件"""
        data = {
            "timestamp": datetime.now().isoformat(),
            "count": len(references),
            "references": [
                {
                    "title": ref.title,
                    "authors": ref.authors,
                    "journal": ref.journal,
                    "year": ref.year,
                    "url": ref.url,
                    "is_chinese": ref.is_chinese,
                    "quality_score": ref.quality_score
                }
                for ref in references
            ]
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"[成功] 已保存 {len(references)} 条文献到 {filepath}")


def get_real_references(
    topic: str,
    major: str,
    count: int = 15,
    strict_mode: bool = True,
    min_quality: float = 0.4
) -> List[str]:
    """
    便捷函数：获取真实参考文献（增强版）

    Args:
        topic: 论文主题
        major: 专业
        count: 文献数量
        strict_mode: 严格模式，只返回验证通过的中文文献
        min_quality: 最低质量分数阈值

    Returns:
        GB/T 7714 格式的参考文献列表
    """
    fetcher = ReferenceFetcher(strict_mode=strict_mode)
    return fetcher.fetch_real_references(topic, major, count, min_quality)
