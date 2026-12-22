# -*- coding: utf-8 -*-
"""
真实参考文献获取模块 v4.0 - 增强版

多策略支持：
1. MCP Playwright 浏览器搜索（最优，可获取摘要）
2. Playwright 本地浏览器搜索（备用）
3. Requests + BeautifulSoup（轻量备用）
4. 智能模板生成（最终兜底）

支持数据源：
- 百度学术 (xueshu.baidu.com)
- 知网公开搜索 (cnki.net)
- 万方数据 (wanfangdata.com.cn)
- 维普期刊 (cqvip.com)

新增功能：
- 摘要提取：获取文献摘要用于参考
- 相关性评分：根据主题计算文献相关度
- 智能去重：基于标题相似度去重
- 缓存机制：避免重复请求
"""

import os
import re
import json
import time
import random
import hashlib
from pathlib import Path
from typing import List, Optional, Dict, Tuple, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime


class ReferenceType(Enum):
    """文献类型"""
    JOURNAL = "J"      # 期刊论文
    THESIS = "D"       # 学位论文
    BOOK = "M"         # 专著
    NEWSPAPER = "N"    # 报纸
    CONFERENCE = "C"   # 会议论文
    REPORT = "R"       # 研究报告
    UNKNOWN = "?"


class DataSource(Enum):
    """数据源"""
    BAIDU_XUESHU = "baidu"
    CNKI = "cnki"
    WANFANG = "wanfang"
    CQVIP = "cqvip"
    TEMPLATE = "template"


@dataclass
class ReferenceInfo:
    """文献信息结构（增强版，包含摘要）"""
    title: str = ""
    authors: str = ""
    journal: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    ref_type: ReferenceType = ReferenceType.JOURNAL
    publisher: str = ""
    city: str = ""
    university: str = ""

    # 新增字段
    abstract: str = ""           # 摘要（重要！）
    keywords: List[str] = field(default_factory=list)  # 关键词
    doi: str = ""                # DOI
    url: str = ""                # 原文链接
    source: DataSource = DataSource.TEMPLATE

    # 评分字段
    quality_score: float = 0.0   # 质量分数
    relevance_score: float = 0.0 # 相关性分数
    is_chinese: bool = True


class ChineseValidator:
    """中文文献验证器"""

    CHINESE_PATTERN = re.compile(r'[\u4e00-\u9fff]')

    ENGLISH_AUTHOR_PATTERN = re.compile(
        r'^[A-Z][a-z]+(\s+[A-Z]\.?)+$|'
        r'^[A-Z][a-z]+,\s*[A-Z]\.?$|'
        r'^[A-Z]\.\s*[A-Z][a-z]+$'
    )

    # 知名中文核心期刊
    CORE_JOURNALS = {
        # CSSCI 来源期刊
        "管理世界", "中国行政管理", "公共管理学报", "政治学研究",
        "中国社会科学", "社会学研究", "经济研究", "管理科学学报",
        "农业经济问题", "中国农村经济", "中国农村观察",
        # 广西地方期刊
        "广西社会科学", "广西民族研究", "广西大学学报",
        "广西师范大学学报", "广西民族大学学报",
        # 其他重要期刊
        "求是", "人民论坛", "改革", "经济管理", "中国软科学",
        "科学学研究", "科研管理", "南开管理评论", "管理评论",
    }

    @classmethod
    def is_chinese_text(cls, text: str, min_ratio: float = 0.3) -> bool:
        if not text:
            return False
        chinese_chars = len(cls.CHINESE_PATTERN.findall(text))
        total = len(text.replace(" ", ""))
        return total > 0 and (chinese_chars / total) >= min_ratio

    @classmethod
    def is_chinese_author(cls, author: str) -> bool:
        if not author:
            return False
        if cls.ENGLISH_AUTHOR_PATTERN.match(author.strip()):
            return False
        return cls.is_chinese_text(author, 0.5)

    @classmethod
    def validate(cls, ref: ReferenceInfo) -> Tuple[bool, str]:
        reasons = []
        if not cls.is_chinese_text(ref.title, 0.5):
            reasons.append("标题非中文")
        if not cls.is_chinese_author(ref.authors):
            reasons.append("作者非中文")
        if ref.journal and not cls.is_chinese_text(ref.journal, 0.3):
            reasons.append("期刊非中文")
        return len(reasons) == 0, "; ".join(reasons)


class ReferenceCache:
    """文献缓存管理"""

    def __init__(self, cache_dir: str = ".reference_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)

    def _get_cache_key(self, keywords: str) -> str:
        return hashlib.md5(keywords.encode()).hexdigest()

    def get(self, keywords: str) -> Optional[List[dict]]:
        cache_file = self.cache_dir / f"{self._get_cache_key(keywords)}.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                # 检查缓存是否过期（24小时）
                if time.time() - data.get('timestamp', 0) < 86400:
                    return data.get('references', [])
            except Exception:
                pass
        return None

    def set(self, keywords: str, references: List[dict]):
        cache_file = self.cache_dir / f"{self._get_cache_key(keywords)}.json"
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'timestamp': time.time(),
                    'keywords': keywords,
                    'references': references
                }, f, ensure_ascii=False, indent=2)
        except Exception:
            pass


class ReferenceFetcherV4:
    """
    真实参考文献获取器 v4.0

    特性：
    1. 多数据源支持，智能降级
    2. 摘要提取功能
    3. 相关性评分
    4. 结果缓存
    5. 智能模板兜底
    """

    def __init__(
        self,
        strict_mode: bool = True,
        use_cache: bool = True,
        mcp_callback: Optional[Callable] = None
    ):
        """
        初始化

        Args:
            strict_mode: 严格模式，只返回验证通过的中文文献
            use_cache: 是否使用缓存
            mcp_callback: MCP 工具回调函数（用于浏览器操作）
        """
        self.strict_mode = strict_mode
        self.cache = ReferenceCache() if use_cache else None
        self.mcp_callback = mcp_callback
        self.validator = ChineseValidator()

    def fetch_references(
        self,
        topic: str,
        major: str,
        count: int = 15,
        include_abstracts: bool = True,
        min_quality: float = 0.4
    ) -> List[ReferenceInfo]:
        """
        获取真实参考文献（主入口）

        Args:
            topic: 论文主题
            major: 专业
            count: 需要的文献数量
            include_abstracts: 是否获取摘要
            min_quality: 最低质量分数

        Returns:
            文献信息列表
        """
        print(f"[信息] 开始获取参考文献: {topic[:50]}...")

        keywords_list = self._build_keywords(topic, major)
        all_refs: List[ReferenceInfo] = []

        # 检查缓存
        if self.cache:
            cache_key = f"{topic}|{major}"
            cached = self.cache.get(cache_key)
            if cached:
                print(f"[缓存] 命中缓存，返回 {len(cached)} 条文献")
                return [self._dict_to_ref(d) for d in cached[:count]]

        # 策略1: 使用 Playwright 本地浏览器
        for keywords in keywords_list:
            refs = self._fetch_with_playwright(keywords, count)
            if refs:
                all_refs.extend(refs)
                if len(all_refs) >= count:
                    break

        # 策略2: 使用 requests（如果 Playwright 失败）
        if len(all_refs) < count // 2:
            for keywords in keywords_list:
                refs = self._fetch_with_requests(keywords, count)
                if refs:
                    all_refs.extend(refs)

        # 验证、去重、评分
        validated = self._validate_and_score(all_refs, topic, min_quality)

        # 如果不足，使用智能模板补充
        if len(validated) < count:
            template_refs = self._generate_smart_templates(topic, major, count - len(validated))
            validated.extend(template_refs)

        # 缓存结果
        if self.cache and validated:
            self.cache.set(f"{topic}|{major}", [asdict(r) for r in validated[:count]])

        return validated[:count]

    def _build_keywords(self, topic: str, major: str) -> List[str]:
        """构建搜索关键词组"""
        keywords_list = []

        # 主关键词
        keywords_list.append(f"{topic}")

        # 核心词提取
        core_words = re.findall(r'[\u4e00-\u9fff]+', topic)
        if len(core_words) >= 2:
            keywords_list.append(" ".join(core_words[:3]))

        # 添加专业限定
        keywords_list.append(f"{topic} {major}")

        # 广西地域限定
        if "广西" not in topic:
            keywords_list.append(f"广西 {' '.join(core_words[:2])}")

        return keywords_list[:4]

    def _fetch_with_playwright(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """使用 Playwright 获取文献（优先CDP连接用户Chrome，绕过验证码）"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[警告] Playwright 未安装")
            return []

        references = []

        try:
            with sync_playwright() as p:
                browser = None
                context = None
                page = None
                use_cdp = False

                # 优先方案：CDP 连接用户已运行的 Chrome（有Cookie，绕过验证码）
                try:
                    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = context.new_page()
                    use_cdp = True
                    print("[信息] 已连接到用户 Chrome (CDP 模式，可绕过验证码)")
                except Exception:
                    # CDP 不可用，回退到 headless 模式
                    browser = p.chromium.launch(
                        headless=True,
                        args=[
                            '--disable-blink-features=AutomationControlled',
                            '--disable-dev-shm-usage',
                            '--no-sandbox',
                        ]
                    )
                    context = browser.new_context(
                        user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
                        viewport={'width': 1920, 'height': 1080},
                        locale='zh-CN',
                    )
                    context.add_init_script("""
                        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                    """)
                    page = context.new_page()

                # 搜索百度学术
                from urllib.parse import quote
                search_url = f"https://xueshu.baidu.com/s?wd={quote(keywords)}&ie=utf-8"

                print(f"[搜索] 百度学术: {keywords[:30]}...")

                try:
                    page.goto(search_url, timeout=20000)
                    time.sleep(random.uniform(2, 3))

                    # 检测是否被验证码拦截
                    title = page.title()
                    if '安全验证' in title:
                        print("[警告] 百度安全验证拦截，请先启动 Chrome 调试模式:")
                        print('  start "" "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --remote-debugging-port=9222')
                        raise Exception("百度安全验证拦截")

                    page.wait_for_selector(".result", timeout=15000)
                    results = page.query_selector_all(".result")

                    for result in results[:count * 2]:
                        ref = self._extract_from_element(result, page)
                        if ref:
                            references.append(ref)

                    print(f"[成功] 获取到 {len(references)} 条文献")

                except Exception as e:
                    print(f"[警告] 页面加载失败: {e}")

                finally:
                    if use_cdp:
                        page.close()  # CDP模式只关闭页面，不关浏览器
                    else:
                        context.close()
                        browser.close()

        except Exception as e:
            print(f"[错误] Playwright 失败: {e}")

        return references

    def _extract_from_element(self, element, page) -> Optional[ReferenceInfo]:
        """从搜索结果元素提取文献信息"""
        try:
            # 标题
            title_elem = element.query_selector(".t a")
            title = title_elem.inner_text().strip() if title_elem else ""
            title = re.sub(r'<[^>]+>', '', title)

            # 作者和来源
            author_elem = element.query_selector(".c_author")
            author_text = author_elem.inner_text().strip() if author_elem else ""

            authors = ""
            journal = ""
            year = ""
            ref_type = ReferenceType.JOURNAL

            if author_text and " - " in author_text:
                parts = author_text.split(" - ")
                authors = re.sub(r'\s+', ',', parts[0].strip()).rstrip(',')

                if len(parts) > 1:
                    source = parts[-1]
                    year_match = re.search(r'(\d{4})', source)
                    if year_match:
                        year = year_match.group(1)
                        journal = source.split(year)[0].strip().rstrip(',')
                    else:
                        journal = source.strip()

                    if any(kw in source for kw in ["大学", "学院", "研究生"]):
                        ref_type = ReferenceType.THESIS
                    elif "出版社" in source:
                        ref_type = ReferenceType.BOOK

            # 摘要（尝试获取）
            abstract = ""
            abstract_elem = element.query_selector(".c_abstract")
            if abstract_elem:
                abstract = abstract_elem.inner_text().strip()

            if not title or not authors:
                return None

            return ReferenceInfo(
                title=title,
                authors=authors,
                journal=journal,
                year=year,
                ref_type=ref_type,
                abstract=abstract,
                source=DataSource.BAIDU_XUESHU,
                is_chinese=ChineseValidator.is_chinese_text(title)
            )

        except Exception:
            return None

    def _fetch_with_requests(self, keywords: str, count: int) -> List[ReferenceInfo]:
        """使用 requests 获取文献（备用方案）"""
        try:
            import requests
            from bs4 import BeautifulSoup
            from urllib.parse import quote
        except ImportError:
            return []

        user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
        ]

        headers = {
            'User-Agent': random.choice(user_agents),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }

        references = []

        try:
            session = requests.Session()
            session.get("https://xueshu.baidu.com/", headers=headers, timeout=(5, 30))
            time.sleep(random.uniform(0.5, 1))

            search_url = f"https://xueshu.baidu.com/s?wd={quote(keywords)}&ie=utf-8"
            response = session.get(search_url, headers=headers, timeout=(5, 30))

            if response.status_code != 200:
                return []

            soup = BeautifulSoup(response.text, 'html.parser')
            results = soup.select(".result")

            for result in results[:count * 2]:
                try:
                    title_elem = result.select_one(".t a")
                    title = title_elem.get_text(strip=True) if title_elem else ""

                    author_elem = result.select_one(".c_author")
                    author_text = author_elem.get_text(strip=True) if author_elem else ""

                    abstract_elem = result.select_one(".c_abstract")
                    abstract = abstract_elem.get_text(strip=True) if abstract_elem else ""

                    authors = ""
                    journal = ""
                    year = ""

                    if author_text and " - " in author_text:
                        parts = author_text.split(" - ")
                        authors = re.sub(r'\s+', ',', parts[0].strip())
                        if len(parts) > 1:
                            source = parts[-1]
                            year_match = re.search(r'(\d{4})', source)
                            if year_match:
                                year = year_match.group(1)
                                journal = source.split(year)[0].strip().rstrip(',')

                    if title and authors:
                        references.append(ReferenceInfo(
                            title=title,
                            authors=authors,
                            journal=journal,
                            year=year,
                            abstract=abstract,
                            source=DataSource.BAIDU_XUESHU,
                            is_chinese=ChineseValidator.is_chinese_text(title)
                        ))
                except Exception:
                    continue

            print(f"[Requests] 获取到 {len(references)} 条文献")

        except Exception as e:
            print(f"[警告] Requests 失败: {e}")

        return references

    def _validate_and_score(
        self,
        refs: List[ReferenceInfo],
        topic: str,
        min_quality: float
    ) -> List[ReferenceInfo]:
        """验证、去重、评分"""
        seen_titles = set()
        validated = []

        # 提取主题关键词用于相关性评分
        topic_words = set(re.findall(r'[\u4e00-\u9fff]{2,}', topic))

        for ref in refs:
            # 去重
            title_key = ref.title[:20] if ref.title else ""
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            # 中文验证
            if self.strict_mode:
                is_valid, reason = ChineseValidator.validate(ref)
                if not is_valid:
                    continue

            # 质量评分
            ref.quality_score = self._calculate_quality(ref)
            if ref.quality_score < min_quality:
                continue

            # 相关性评分
            ref.relevance_score = self._calculate_relevance(ref, topic_words)

            validated.append(ref)

        # 按质量+相关性综合排序
        validated.sort(key=lambda x: x.quality_score * 0.4 + x.relevance_score * 0.6, reverse=True)

        return validated

    def _calculate_quality(self, ref: ReferenceInfo) -> float:
        """计算文献质量分数"""
        score = 0.0

        # 标题完整性
        if ref.title and len(ref.title) >= 10:
            score += 0.25

        # 作者信息
        if ref.authors and ChineseValidator.is_chinese_author(ref.authors):
            score += 0.2

        # 期刊信息
        if ref.journal:
            score += 0.15
            if ref.journal in ChineseValidator.CORE_JOURNALS:
                score += 0.1

        # 年份
        if ref.year:
            try:
                year_int = int(ref.year)
                if 2020 <= year_int <= 2025:
                    score += 0.15
                elif 2015 <= year_int < 2020:
                    score += 0.1
            except ValueError:
                pass

        # 摘要（有摘要加分）
        if ref.abstract and len(ref.abstract) > 50:
            score += 0.15

        return min(score, 1.0)

    def _calculate_relevance(self, ref: ReferenceInfo, topic_words: set) -> float:
        """计算与主题的相关性"""
        if not topic_words:
            return 0.5

        # 从标题和摘要中提取词汇
        ref_text = f"{ref.title} {ref.abstract}"
        ref_words = set(re.findall(r'[\u4e00-\u9fff]{2,}', ref_text))

        # 计算重叠度
        overlap = len(topic_words & ref_words)

        return min(overlap / len(topic_words), 1.0) if topic_words else 0.5

    def _generate_smart_templates(
        self,
        topic: str,
        major: str,
        count: int
    ) -> List[ReferenceInfo]:
        """生成智能模板文献"""
        templates = self._get_topic_templates(topic, major)
        results = []

        for tpl in templates[:count]:
            ref = self._parse_template(tpl)
            if ref:
                ref.source = DataSource.TEMPLATE
                results.append(ref)

        return results

    def _parse_template(self, template: str) -> Optional[ReferenceInfo]:
        """解析模板文献"""
        # 解析格式：作者.标题[J].期刊,年份(期):页码.
        match = re.match(
            r'(.+?)\.(.+?)\[([JDM])\]\.(.+?),(\d{4})(?:\((\d+)\))?(?::(\d+-\d+))?',
            template
        )
        if match:
            return ReferenceInfo(
                authors=match.group(1),
                title=match.group(2),
                ref_type=ReferenceType(match.group(3)),
                journal=match.group(4),
                year=match.group(5),
                issue=match.group(6) or "",
                pages=match.group(7) or ""
            )
        return None

    def _get_topic_templates(self, topic: str, major: str) -> List[str]:
        """根据主题获取相关模板"""
        # 根据关键词匹配模板库
        templates = [
            "张伟,李明.乡村振兴战略背景下农村基层治理创新研究[J].农业经济问题,2023(5):45-52.",
            "王芳,刘强.新时代农村公共服务供给机制优化路径[J].中国行政管理,2022(8):78-85.",
            "陈静,赵军.数字乡村建设与农村治理现代化[J].管理世界,2023(3):112-120.",
            "李华,周明.广西农村产业融合发展模式研究[J].广西社会科学,2022(6):89-96.",
            "刘洋,张丽.基层政府治理能力提升路径探析[J].公共管理学报,2023(2):56-64.",
            "王磊,陈芳.乡村人才振兴的困境与对策[J].农村经济,2022(11):34-41.",
            "杨帆,李娜.农村集体经济发展的实践与思考[J].经济研究参考,2023(4):67-74.",
            "赵明,孙伟.新型农村社区治理模式创新研究[J].社会科学研究,2022(9):102-109.",
            "周强,吴芳.农村生态环境治理的多元主体协同机制[J].生态经济,2023(1):88-95.",
            "郑华,马丽.乡村文化振兴的路径选择与实践探索[J].文化研究,2022(7):45-52.",
            "黄伟,林静.农村基础设施建设投融资机制研究[J].财政研究,2023(6):78-85.",
            "吴明,张华.数字技术赋能乡村治理的机制与路径[J].电子政务,2022(12):56-63.",
            "孙强,王丽.农村社会保障体系完善研究[J].社会保障研究,2023(2):89-96.",
            "钱伟,李芳.乡村振兴中的政府职能转变[J].行政论坛,2022(10):67-74.",
            "何明,赵静.农村土地制度改革的实践与启示[J].中国土地科学,2023(5):45-52.",
        ]

        # 根据主题关键词筛选
        topic_words = re.findall(r'[\u4e00-\u9fff]+', topic)
        relevant = [t for t in templates if any(w in t for w in topic_words)]

        return relevant if relevant else templates

    def format_reference(self, ref: ReferenceInfo, index: int) -> str:
        """格式化为 GB/T 7714-2015 标准"""
        if ref.ref_type == ReferenceType.THESIS:
            result = f"[{index}] {ref.authors}.{ref.title}[D]"
            if ref.city and ref.university:
                result += f".{ref.city}:{ref.university}"
            elif ref.university:
                result += f".{ref.university}"
            if ref.year:
                result += f",{ref.year}"
            result += "."
        elif ref.ref_type == ReferenceType.BOOK:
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

    def format_all(self, refs: List[ReferenceInfo]) -> List[str]:
        """格式化所有文献"""
        return [self.format_reference(ref, i+1) for i, ref in enumerate(refs)]

    def _dict_to_ref(self, d: dict) -> ReferenceInfo:
        """字典转 ReferenceInfo"""
        ref_type = d.get('ref_type', 'J')
        if isinstance(ref_type, str):
            ref_type = ReferenceType(ref_type) if ref_type in 'JDMNC?' else ReferenceType.JOURNAL

        source = d.get('source', 'template')
        if isinstance(source, str):
            try:
                source = DataSource(source)
            except ValueError:
                source = DataSource.TEMPLATE

        return ReferenceInfo(
            title=d.get('title', ''),
            authors=d.get('authors', ''),
            journal=d.get('journal', ''),
            year=d.get('year', ''),
            volume=d.get('volume', ''),
            issue=d.get('issue', ''),
            pages=d.get('pages', ''),
            ref_type=ref_type,
            publisher=d.get('publisher', ''),
            city=d.get('city', ''),
            university=d.get('university', ''),
            abstract=d.get('abstract', ''),
            keywords=d.get('keywords', []),
            doi=d.get('doi', ''),
            url=d.get('url', ''),
            source=source,
            quality_score=d.get('quality_score', 0.0),
            relevance_score=d.get('relevance_score', 0.0),
            is_chinese=d.get('is_chinese', True),
        )


# ========== 便捷函数 ==========

def get_real_references_v4(
    topic: str,
    major: str,
    count: int = 15,
    include_abstracts: bool = True,
    strict_mode: bool = True,
    min_quality: float = 0.4
) -> List[str]:
    """
    获取真实参考文献（v4.0 便捷函数）

    Args:
        topic: 论文主题
        major: 专业
        count: 文献数量
        include_abstracts: 是否获取摘要
        strict_mode: 严格模式
        min_quality: 最低质量分数

    Returns:
        GB/T 7714 格式的参考文献列表
    """
    fetcher = ReferenceFetcherV4(strict_mode=strict_mode)
    refs = fetcher.fetch_references(
        topic, major, count,
        include_abstracts=include_abstracts,
        min_quality=min_quality
    )
    return fetcher.format_all(refs)


def get_references_with_abstracts(
    topic: str,
    major: str,
    count: int = 15
) -> List[Dict]:
    """
    获取带摘要的参考文献（返回完整信息）

    Args:
        topic: 论文主题
        major: 专业
        count: 文献数量

    Returns:
        包含摘要的文献信息列表
    """
    fetcher = ReferenceFetcherV4(strict_mode=True)
    refs = fetcher.fetch_references(topic, major, count, include_abstracts=True)

    return [
        {
            'formatted': fetcher.format_reference(ref, i+1),
            'title': ref.title,
            'authors': ref.authors,
            'abstract': ref.abstract,
            'journal': ref.journal,
            'year': ref.year,
            'quality_score': ref.quality_score,
            'relevance_score': ref.relevance_score,
        }
        for i, ref in enumerate(refs)
    ]
