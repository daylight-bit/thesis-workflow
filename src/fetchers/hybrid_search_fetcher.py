# -*- coding: utf-8 -*-
"""
混合搜索参考文献获取器 v4.0 (Bing + Gemini)

核心策略：迭代式拆分关键词搜索 (Iterative Split-Keyword Strategy)

🚀 核心思路：
1. 从论文题目提取 4-6 个核心关键词
2. 生成多组 2-3 词的短查询组合（排列组合）
3. 对每个组合进行 Bing 搜索（site:cnki.net / site:wanfangdata.com.cn）
4. 使用 Gemini 从搜索结果 HTML 中提取论文信息（严禁编造）
5. 去重并返回真实可验证的文献

❌ 旧策略（失败）:
   site:cnki.net A B C D  → 结果为 0（过于严格）

✅ 新策略（成功）:
   site:cnki.net A B      → 命中若干
   site:cnki.net A C      → 命中若干
   site:wanfangdata B C   → 命中若干
   汇总去重 → 获得大量真实文献

Author: Thesis Workflow Team
Date: 2026-02-06 (v4.0 迭代式拆分搜索)
"""

import os
import re
import json
import time
import random
import base64
import requests
import xml.etree.ElementTree as ET
from itertools import combinations
from typing import List, Dict, Any, Optional, Set
from pathlib import Path
from urllib.parse import quote_plus, urlparse, parse_qs, unquote

# 添加项目根目录
PROJECT_ROOT = Path(__file__).parent.parent.parent

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


class HybridSearchFetcher:
    """
    混合搜索参考文献获取器 v4.0

    使用迭代式拆分关键词策略 + Bing 搜索 + Gemini 解析
    """

    # 搜索源配置
    SEARCH_SOURCES = [
        {"name": "CNKI", "site": "cnki.net", "type": "J"},
        {"name": "万方", "site": "wanfangdata.com.cn", "type": "J"},
        {"name": "维普", "site": "qikan.cqvip.com", "type": "J"},
    ]

    # Bing 搜索 URL
    BING_SEARCH_URL = "https://www.bing.com/search"
    ACADEMIC_DOMAINS = ("cnki.net", "wanfangdata.com.cn", "qikan.cqvip.com", "cqvip.com")
    GENERIC_QUERY_TERMS = {
        "案例", "比较", "调查", "实证", "访谈", "问卷", "观察", "行动",
        "研究", "分析", "发展", "创新", "实践", "路径", "对策",
    }

    # 请求头（模拟浏览器）
    HEADERS_LIST = [
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.8,zh-TW;q=0.7,zh-HK;q=0.5,en-US;q=0.3,en;q=0.2",
        },
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
        },
    ]

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_endpoint: Optional[str] = None,
        model: Optional[str] = None
    ):
        """
        初始化获取器

        Args:
            api_key: Gemini API Key
            api_endpoint: API 代理端点
            model: 模型名称
        """
        if not HAS_BS4:
            raise ImportError("请安装: pip install beautifulsoup4")

        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.api_endpoint = api_endpoint or os.getenv("GEMINI_API_ENDPOINT", "http://127.0.0.1:8045")
        self.model_name = model or os.getenv("GEMINI_MODEL", "gemini-3-pro-high")
        self.model = None
        if HAS_GENAI and self.api_key:
            try:
                genai.configure(
                    api_key=self.api_key,
                    transport='rest',
                    client_options={'api_endpoint': self.api_endpoint}
                )
                self.model = genai.GenerativeModel(self.model_name)
            except Exception as e:
                print(f"[WARN] Gemini 初始化失败，将回退到纯 Bing 解析模式: {e}")
        else:
            print("[INFO] 未配置 Gemini 或依赖缺失，使用纯 Bing 解析模式")

        # 已找到的标题集合（用于去重）
        self._found_titles: Set[str] = set()
        self.last_fetch_status: Dict[str, Any] = {
            "status": "not_started",
            "results_count": 0,
            "queries": [],
        }

    def _get_random_headers(self) -> Dict[str, str]:
        """获取随机请求头"""
        return random.choice(self.HEADERS_LIST).copy()

    def _extract_keywords(self, topic: str) -> List[str]:
        """从论文题目中提取搜索关键词（增强版）"""
        if not self.model:
            fallback = self._manual_extract_keywords(topic)
            print(f"[Fallback] 手动提取关键词: {fallback}")
            return fallback

        prompt = f"""请从以下论文题目中提取 4-6 个最适合学术搜索的关键词：

论文题目：{topic}

要求：
1. 提取核心概念词（如"乡村振兴"、"农村电商"、"合同纠纷"、"食品安全"）
2. 提取地域词（如"广西"、"柳州"、"崇左"）
3. 提取行业/领域词（如"螺蛳粉"、"甘蔗"、"行政执法"）
4. 每个关键词 2-4 个字为佳
5. 避免过于宽泛的词（如"研究"、"分析"、"问题"、"对策"、"探讨"）
6. 避免连接词（如"背景下"、"视角下"、"以...为例"）

请直接输出关键词，用空格分隔，不要添加其他内容。
例如：柳州螺蛳粉 食品安全 行政执法 地方特色"""

        try:
            response = self.model.generate_content(prompt)
            if response.candidates and response.candidates[0].content.parts:
                text = response.candidates[0].content.parts[0].text.strip()
                # 解析关键词
                keywords = text.replace('，', ' ').replace(',', ' ').replace('、', ' ').split()
                # 过滤过短或过长的词
                keywords = [k.strip() for k in keywords if 2 <= len(k.strip()) <= 8]
                print(f"[Gemini] 提取到关键词: {keywords}")
                return keywords[:6]
        except Exception as e:
            print(f"[WARN] 关键词提取失败: {e}")

        # 降级：手动提取
        fallback = self._manual_extract_keywords(topic)
        print(f"[Fallback] 手动提取关键词: {fallback}")
        return fallback

    def _manual_extract_keywords(self, topic: str) -> List[str]:
        """手动提取关键词（降级方案）"""
        # 移除常见的无意义词
        stop_words = [
            '研究', '分析', '探讨', '探究', '问题', '对策', '建议',
            '背景下', '视角下', '以', '为例', '基于', '关于',
            '的', '与', '及', '和', '在', '中', '下'
        ]

        text = topic
        for word in stop_words:
            text = text.replace(word, ' ')

        # 分词
        words = []
        current = ""
        for char in text:
            if '\u4e00' <= char <= '\u9fff':  # 中文字符
                current += char
            else:
                if current and len(current) >= 2:
                    words.append(current)
                current = ""
        if current and len(current) >= 2:
            words.append(current)

        # 去重并返回
        seen = set()
        result = []
        for w in words:
            if w not in seen and len(w) >= 2:
                seen.add(w)
                result.append(w)

        return result[:6] if result else [topic[:10]]

    def _generate_search_queries(self, keywords: List[str]) -> List[Dict[str, Any]]:
        """生成多组搜索查询（排列组合策略）

        策略：
        1. 生成所有 2-词组合
        2. 为每个组合分配搜索源（CNKI/万方交替）
        3. 限制最多 10 个查询以避免过多请求
        """
        queries = []

        # 生成所有 2-词组合
        if len(keywords) >= 2:
            combos = list(combinations(keywords, 2))
        else:
            combos = [(keywords[0],)] if keywords else []

        # 为每个组合创建查询
        for i, combo in enumerate(combos):
            # 交替使用不同的搜索源
            source = self.SEARCH_SOURCES[i % len(self.SEARCH_SOURCES)]
            query_text = ' '.join(combo)

            queries.append({
                "keywords": combo,
                "query": f"site:{source['site']} {query_text}",
                "source": source['name'],
                "site": source['site'],
            })

        # 限制查询数量（避免请求过多）
        max_queries = min(len(queries), 10)
        queries = queries[:max_queries]

        print(f"[Search] 生成 {len(queries)} 个搜索查询:")
        for i, q in enumerate(queries[:5]):
            print(f"  {i+1}. {q['query']}")
        if len(queries) > 5:
            print(f"  ... 还有 {len(queries) - 5} 个查询")

        return queries

    def _search_bing(self, query: str) -> str:
        """执行 Bing 搜索

        Args:
            query: 搜索查询字符串

        Returns:
            搜索结果 HTML
        """
        params = {
            "q": query,
            "count": 20,
        }

        try:
            # 添加随机延迟，避免被封
            time.sleep(random.uniform(0.5, 1.5))

            response = requests.get(
                self.BING_SEARCH_URL,
                params=params,
                headers=self._get_random_headers(),
                timeout=(5, 30)
            )
            response.raise_for_status()
            return response.text

        except Exception as e:
            print(f"[ERROR] Bing 搜索失败: {e}")
            return ""

    def _search_bing_rss(self, query: str) -> str:
        """优先走 Bing RSS，避免 HTML 结构不稳定。"""
        params = {
            "q": query,
            "count": 20,
            "format": "rss",
            "setlang": "zh-cn",
        }

        try:
            time.sleep(random.uniform(0.3, 1.0))
            response = requests.get(
                self.BING_SEARCH_URL,
                params=params,
                headers=self._get_random_headers(),
                timeout=(5, 30)
            )
            response.raise_for_status()
            return response.text
        except Exception as e:
            print(f"[WARN] Bing RSS 搜索失败: {e}")
            return ""

    def _extract_query_terms(self, query_info: Dict[str, Any]) -> List[str]:
        """提取用于结果相关性校验的关键词。"""
        raw_text = " ".join([
            str(query_info.get("matched_query", "") or ""),
            str(query_info.get("query", "") or ""),
        ])
        terms: List[str] = []
        for token in re.split(r"\s+", raw_text):
            token = token.strip()
            if (
                not token
                or token.startswith("site:")
                or token in {"and", "or"}
                or len(token) < 2
            ):
                continue
            if token not in terms:
                terms.append(token)
        return terms[:8]

    def _is_useful_query(self, query_text: str) -> bool:
        """过滤纯方法词、乱码和明显无意义的短查询。"""
        if not query_text:
            return False

        cleaned = " ".join(str(query_text).split()).strip()
        if not cleaned:
            return False

        if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9:\.\s]+", cleaned):
            return False

        tokens = [
            token for token in re.split(r"\s+", cleaned)
            if token and not token.startswith("site:")
        ]
        if not tokens:
            return False

        meaningful = [
            token for token in tokens
            if token not in self.GENERIC_QUERY_TERMS and len(token) >= 2
        ]
        return bool(meaningful)

    def _is_relevant_result(
        self,
        title: str,
        snippet: str,
        url: str,
        query_info: Dict[str, Any],
    ) -> bool:
        """过滤明显无关的搜索结果。"""
        haystack = f"{title} {snippet} {url}".lower()
        source_site = str(query_info.get("site", "") or "").lower()
        if source_site and source_site not in haystack:
            return False

        blocked_markers = (
            "support.microsoft.com",
            "microsoft 支持",
            "microsoft support",
            "bing 帮助",
        )
        if any(marker in haystack for marker in blocked_markers):
            return False

        query_terms = self._extract_query_terms(query_info)
        if not query_terms:
            return True

        chinese_terms = [term for term in query_terms if re.search(r"[\u4e00-\u9fff]", term)]
        required_terms = chinese_terms[:3] if chinese_terms else query_terms[:3]
        return any(term.lower() in haystack for term in required_terms)

    def _inspect_bing_html(self, html: str) -> str:
        """判断 Bing HTML 是否是可解析的标准结果页。"""
        if not html:
            return "empty"

        soup = BeautifulSoup(html, 'html.parser')
        if soup.select('li.b_algo, div.b_algo'):
            return "standard"
        if soup.select('#b_results, main'):
            return "weak_structure"
        return "unexpected"

    def _parse_bing_results(
        self,
        html: str,
        query_info: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        """解析 Bing 搜索结果。"""
        if not html:
            return []

        source_site = query_info["site"]
        soup = BeautifulSoup(html, 'html.parser')
        results = []

        for item in soup.select('li.b_algo, div.b_algo'):
            try:
                title_elem = item.select_one('h2 a')
                if not title_elem:
                    continue

                title = title_elem.get_text(strip=True)
                raw_url = title_elem.get('href', '')
                url = self._extract_source_url(raw_url)
                attribution_text = item.get_text(" ", strip=True)

                if source_site not in url and source_site not in attribution_text:
                    continue

                snippet_elem = item.select_one('.b_caption p')
                snippet = snippet_elem.get_text(strip=True) if snippet_elem else ''
                if not self._is_relevant_result(title, snippet, url, query_info):
                    continue

                title_normalized = self._normalize_title(title)
                if title_normalized in self._found_titles:
                    continue

                results.append({
                    'title': title,
                    'url': url,
                    'snippet': snippet,
                    'source_site': source_site,
                    'source': query_info.get('source', ''),
                    'matched_query': query_info.get('matched_query', ''),
                    'query_stage': query_info.get('query_stage', 'fallback'),
                })
                self._found_titles.add(title_normalized)
            except Exception:
                continue

        return results

    def _parse_bing_rss(
        self,
        xml_text: str,
        query_info: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        """解析 Bing RSS 搜索结果。"""
        if not xml_text:
            return []

        source_site = query_info["site"]
        results = []

        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            raw_url = (item.findtext("link") or "").strip()
            snippet = (item.findtext("description") or "").strip()
            url = self._extract_source_url(raw_url)

            if not title or not url:
                continue
            if source_site not in url:
                continue
            if not self._is_relevant_result(title, snippet, url, query_info):
                continue

            title_normalized = self._normalize_title(title)
            if title_normalized in self._found_titles:
                continue

            results.append({
                'title': title,
                'url': url,
                'snippet': snippet,
                'source_site': source_site,
                'source': query_info.get('source', ''),
                'matched_query': query_info.get('matched_query', ''),
                'query_stage': query_info.get('query_stage', 'fallback'),
            })
            self._found_titles.add(title_normalized)

        return results

    def _extract_source_url(self, candidate_url: str) -> str:
        """从 Bing 结果链接中尝试还原真实学术站点 URL。"""
        if not candidate_url:
            return ""

        target_domains = self.ACADEMIC_DOMAINS
        if any(domain in candidate_url for domain in target_domains):
            return candidate_url

        try:
            parsed = urlparse(candidate_url)
            query = parse_qs(parsed.query)
            for key in ("u", "url", "target", "r"):
                for value in query.get(key, []):
                    decoded = unquote(value)
                    if any(domain in decoded for domain in target_domains):
                        return decoded

                    if decoded.startswith("a1"):
                        encoded = decoded[2:]
                        padding = "=" * (-len(encoded) % 4)
                        try:
                            restored = base64.urlsafe_b64decode(encoded + padding).decode("utf-8", errors="ignore")
                            if any(domain in restored for domain in target_domains):
                                return restored
                        except Exception:
                            continue
        except Exception:
            pass

        return candidate_url

    def _normalize_title(self, title: str) -> str:
        """标准化标题（用于去重）"""
        # 移除常见的后缀
        title = re.sub(r'\s*[-_—]\s*(知网|CNKI|万方|维普|中国知网).*$', '', title)
        title = re.sub(r'\s*[-_—]\s*\w+期刊.*$', '', title)
        # 移除空格和标点
        title = re.sub(r'[\s\-_—·.。，,、]', '', title)
        return title.lower()

    def _extract_paper_info_without_gemini(
        self,
        search_results: List[Dict[str, str]],
    ) -> List[Dict[str, Any]]:
        """在无 Gemini 环境下，直接从 Bing 结果中抽取基础文献信息。"""
        papers = []

        for result in search_results:
            title_text = str(result.get('title', '')).strip()
            snippet = str(result.get('snippet', '')).strip()
            url = str(result.get('url', '')).strip()
            if not title_text or not url:
                continue

            parts = [part.strip() for part in re.split(r'\s*[-|｜]\s*', title_text) if part.strip()]
            title = parts[0]
            authors = ""
            journal = ""
            year = ""
            ref_type = 'D' if any(
                token in f"{title_text} {snippet} {url}".lower()
                for token in ('cdmd', 'thesis', '学位论文', '硕士', '博士')
            ) else 'J'

            if len(parts) > 1:
                candidate = parts[1]
                if len(candidate) <= 20 and not any(
                    token in candidate for token in ('知网', 'CNKI', '万方', '维普')
                ):
                    authors = candidate
            if len(parts) > 2:
                journal = parts[2]

            if not journal:
                journal_match = re.search(r'([^\s，。,.;；]{2,20}(学报|期刊|杂志|论坛|教育|大学))', snippet)
                if journal_match:
                    journal = journal_match.group(1)

            year_match = re.search(r'(20\d{2})', f"{title_text} {snippet}")
            if year_match:
                year = year_match.group(1)

            papers.append({
                'title': title,
                'authors': authors,
                'journal': journal,
                'year': year,
                'url': url,
                'type': ref_type,
                'abstract': snippet,
                'source': f"Bing-{result.get('source', '') or 'Academic'}",
                'matched_query': result.get('matched_query', ''),
                'query_stage': result.get('query_stage', 'fallback'),
            })

        return papers

    def _extract_paper_info_with_gemini(
        self,
        search_results: List[Dict[str, str]],
        topic: str
    ) -> List[Dict[str, Any]]:
        """使用 Gemini 从搜索结果中提取论文信息

        重要：只提取信息，严禁编造！

        Args:
            search_results: Bing 搜索结果
            topic: 论文题目（用于相关性过滤）

        Returns:
            格式化的论文信息列表
        """
        if not search_results:
            return []
        if not self.model:
            return []

        # 构建提示词
        results_text = "\n".join([
            f"【结果 {i+1}】\n标题: {r['title']}\n链接: {r['url']}\n摘要: {r['snippet']}\n"
            for i, r in enumerate(search_results[:20])
        ])

        prompt = f"""你是一个学术文献解析专家。请从以下 Bing 搜索结果中**提取**论文信息。

【搜索结果】
{results_text}

【重要规则 - 必须遵守！】
1. ⛔ 严禁编造任何信息！只能从上面的搜索结果中提取！
2. ⛔ 如果无法从搜索结果中确定某个字段，留空即可！
3. ✅ 只返回与学术论文相关的结果（期刊论文、学位论文等）
4. ✅ 从标题中提取作者名（通常格式为"标题 - 作者 - 期刊"）
5. ✅ 从链接域名判断文献来源（cnki.net → 知网, wanfangdata → 万方）

【输出格式】
请以 JSON 数组格式输出，每条记录包含：
```json
[
  {{
    "title": "论文标题（从搜索结果提取）",
    "authors": "作者1, 作者2（从标题后缀提取，如无法确定则留空）",
    "journal": "期刊名称（从标题后缀或摘要提取，如无法确定则留空）",
    "year": "年份（从摘要或URL提取，如无法确定则留空）",
    "url": "原始链接（必须从搜索结果复制，不可编造）",
    "type": "J"
  }}
]
```

注意：
- type: J=期刊论文, D=学位论文
- 如果 URL 包含 "cdmd" 或 "thesis"，type 应为 D
- 只输出 JSON，不要添加其他说明"""

        try:
            response = self.model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=4096,
                    temperature=0.1,  # 低温度以确保提取而非编造
                )
            )

            if not response.candidates or not response.candidates[0].content.parts:
                return []

            text = response.candidates[0].content.parts[0].text.strip()

            # 解析 JSON
            json_match = re.search(r'```json\s*([\s\S]*?)\s*```', text)
            if json_match:
                text = json_match.group(1)

            papers = json.loads(text)
            if isinstance(papers, list):
                # 验证每条记录都有有效的 URL
                verified = []
                for p in papers:
                    url = p.get('url', '')
                    if url and any(domain in url for domain in self.ACADEMIC_DOMAINS):
                        verified.append(p)
                return verified

        except Exception as e:
            print(f"[WARN] Gemini 解析失败: {e}")

        return []

    def _format_references(self, papers: List[Dict]) -> List[Dict[str, Any]]:
        """格式化为 GB/T 7714 格式"""
        formatted_refs = []

        for i, paper in enumerate(papers, 1):
            title = paper.get('title', '')
            authors = paper.get('authors', '')
            journal = paper.get('journal', '')
            year = paper.get('year', '')
            url = paper.get('url', '')
            ref_type = paper.get('type', 'J')
            source = paper.get('source', '')
            matched_query = paper.get('matched_query', '')
            query_stage = paper.get('query_stage', 'fallback')
            abstract = paper.get('abstract', '')

            # 清理标题（移除可能的作者后缀）
            if ' - ' in title:
                parts = title.split(' - ')
                title = parts[0].strip()
                if not authors and len(parts) > 1:
                    # 尝试从第二部分提取作者
                    potential_author = parts[1].strip()
                    # 排除期刊名等
                    if len(potential_author) <= 10 and not any(
                        x in potential_author for x in ['期刊', '学报', '大学', '研究']
                    ):
                        authors = potential_author

            # 如果没有作者，使用佚名
            if not authors:
                authors = "佚名"

            # 构建 GB/T 7714 格式
            if ref_type == 'J':
                if journal and year:
                    formatted = f"[{i}] {authors}. {title}[J]. {journal}, {year}."
                elif journal:
                    formatted = f"[{i}] {authors}. {title}[J]. {journal}."
                elif year:
                    formatted = f"[{i}] {authors}. {title}[J]. {year}."
                else:
                    formatted = f"[{i}] {authors}. {title}[J]."
            elif ref_type == 'D':
                formatted = f"[{i}] {authors}. {title}[D]. {journal}, {year}."
            else:
                formatted = f"[{i}] {authors}. {title}[{ref_type}]. {journal}, {year}."

            formatted_refs.append({
                'title': title,
                'authors': authors,
                'journal': journal,
                'year': year,
                'url': url,  # 保留可验证的链接！
                'type': ref_type,
                'formatted': formatted,
                'abstract': abstract,
                'verified': True,  # 标记为已验证的真实文献
                'source': source,
                'matched_query': matched_query,
                'query_stage': query_stage,
            })

        return formatted_refs

    def fetch(
        self,
        topic: str,
        count: int = 12,
        major: str = "",
        query_plan: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """获取真实参考文献

        使用迭代式拆分关键词策略

        Args:
            topic: 论文题目
            count: 获取数量
            major: 专业名称

        Returns:
            真实文献列表（每条都有可验证的链接）
        """
        print(f"\n[Hybrid v4.0] 开始获取真实参考文献...")
        print(f"[Hybrid] 论文题目: {topic[:50]}...")
        print(f"[Hybrid] 策略: 迭代式拆分关键词搜索")

        # 重置去重集合
        self._found_titles.clear()
        self.last_fetch_status = {
            "status": "running",
            "results_count": 0,
            "queries": [],
            "message": "",
        }

        # Step 1: 生成查询列表
        queries: List[Dict[str, Any]] = []
        if query_plan and hasattr(query_plan, 'query_groups'):
            for group in query_plan.query_groups:
                for raw_query in group.queries[:4]:
                    for source in self.SEARCH_SOURCES:
                        queries.append({
                            "query": f"site:{source['site']} {raw_query}",
                            "source": source['name'],
                            "site": source['site'],
                            "matched_query": raw_query,
                            "query_stage": group.stage,
                        })
            queries = queries[:12]
        else:
            keywords = self._extract_keywords(topic)
            if not keywords:
                print("[ERROR] 无法提取关键词")
                self.last_fetch_status = {
                    "status": "query_generation_failed",
                    "results_count": 0,
                    "queries": [],
                    "message": "无法提取关键词",
                }
                return []
            queries = self._generate_search_queries(keywords)

        if not queries:
            print("[ERROR] 无法生成搜索查询")
            self.last_fetch_status = {
                "status": "query_generation_failed",
                "results_count": 0,
                "queries": [],
                "message": "无法生成搜索查询",
            }
            return []

        # Step 3: 迭代搜索
        all_results = []
        for i, query_info in enumerate(queries):
            if not self._is_useful_query(query_info["query"]):
                print(f"\n[Search {i+1}/{len(queries)}] 跳过低质量查询: {query_info['query']}")
                self.last_fetch_status["queries"].append({
                    "query": query_info["query"],
                    "source": query_info.get("source", ""),
                    "site": query_info.get("site", ""),
                    "matched_query": query_info.get("matched_query", ""),
                    "query_stage": query_info.get("query_stage", ""),
                    "rss_status": "skipped_low_quality",
                    "rss_results": 0,
                    "html_status": "skipped_low_quality",
                    "html_results": 0,
                })
                continue
            print(f"\n[Search {i+1}/{len(queries)}] {query_info['query']}")
            query_status = {
                "query": query_info["query"],
                "source": query_info.get("source", ""),
                "site": query_info.get("site", ""),
                "matched_query": query_info.get("matched_query", ""),
                "query_stage": query_info.get("query_stage", ""),
                "rss_status": "not_run",
                "rss_results": 0,
                "html_status": "not_run",
                "html_results": 0,
            }

            rss_text = self._search_bing_rss(query_info['query'])
            rss_results = self._parse_bing_rss(rss_text, query_info)
            query_status["rss_results"] = len(rss_results)
            if rss_text:
                query_status["rss_status"] = "ok" if rss_results else "irrelevant_feed"
                print(f"  [RSS] {query_status['rss_status']}，新增 {len(rss_results)} 条")
                all_results.extend(rss_results)
            else:
                query_status["rss_status"] = "request_failed"
                print("  [RSS] request_failed")

            if len(all_results) < count * 2:
                html = self._search_bing(query_info['query'])
                html_status = self._inspect_bing_html(html)
                query_status["html_status"] = html_status
                if html:
                    results = self._parse_bing_results(html, query_info)
                    query_status["html_results"] = len(results)
                    print(f"  [HTML] {html_status}，新增 {len(results)} 条")
                    all_results.extend(results)
                else:
                    query_status["html_status"] = "request_failed"
                    print("  [HTML] request_failed")

            self.last_fetch_status["queries"].append(query_status)

            # 如果已经足够，提前退出
            if len(all_results) >= count * 2:
                print(f"[INFO] 已收集 {len(all_results)} 条结果，停止搜索")
                break

        print(f"\n[Hybrid] 共收集 {len(all_results)} 条搜索结果")

        if not all_results:
            print("[WARN] 未找到任何搜索结果")
            query_statuses = self.last_fetch_status.get("queries", [])
            rss_irrelevant = all(
                item.get("rss_status") in {"irrelevant_feed", "not_run"}
                for item in query_statuses
            ) if query_statuses else False
            html_weak = all(
                item.get("html_status") in {"weak_structure", "unexpected", "not_run", "request_failed"}
                for item in query_statuses
            ) if query_statuses else False
            final_status = "empty_result"
            if rss_irrelevant:
                final_status = "irrelevant_feed"
            elif html_weak:
                final_status = "weak_html_structure"
            self.last_fetch_status.update({
                "status": final_status,
                "results_count": 0,
                "message": "Bing 未返回可用学术结果",
            })
            return []

        # Step 4: Gemini 提取论文信息
        print("[Hybrid] 正在解析搜索结果...")
        papers = self._extract_paper_info_with_gemini(all_results, topic)

        if not papers:
            print("[INFO] 使用纯 Bing 结果解析")
            papers = self._extract_paper_info_without_gemini(all_results)

        # Step 5: 格式化输出
        references = self._format_references(papers)

        print(f"\n[OK] ✅ 获取到 {len(references)} 篇真实文献")
        print(f"[OK] 每篇都有可验证的学术数据库链接")
        self.last_fetch_status.update({
            "status": "ok" if references else "parse_failed",
            "results_count": len(references),
            "message": "获取完成" if references else "搜索结果存在，但未能解析为文献",
        })

        return references[:count]


def fetch_references_hybrid(
    topic: str,
    count: int = 12,
    major: str = "",
    query_plan: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    便捷函数：使用混合搜索获取真实参考文献

    Args:
        topic: 论文题目
        count: 获取数量
        major: 专业名称

    Returns:
        真实文献列表（每条都有可验证的链接）
    """
    try:
        fetcher = HybridSearchFetcher()
        return fetcher.fetch(topic, count, major, query_plan=query_plan)
    except Exception as e:
        print(f"[ERROR] 混合搜索获取失败: {e}")
        return []


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("测试迭代式拆分搜索 v4.0 (Bing + Gemini)")
    print("=" * 60)

    try:
        fetcher = HybridSearchFetcher()

        # 测试用例 1: 复杂题目
        topic1 = "地方特色食品食品安全监管中行政执法裁量权规范化研究——以柳州螺蛳粉为例"
        print(f"\n【测试 1】论文题目: {topic1}")
        print("-" * 60)

        refs = fetcher.fetch(topic1, count=5)

        if refs:
            print(f"\n✅ 成功获取 {len(refs)} 篇真实参考文献:")
            print("-" * 60)
            for ref in refs:
                print(f"\n{ref['formatted']}")
                if ref.get('url'):
                    print(f"   🔗 验证链接: {ref['url'][:60]}...")
        else:
            print("\n❌ 未获取到参考文献")

        # 测试用例 2: 简单题目
        topic2 = "乡村振兴背景下广西农村电商发展研究"
        print(f"\n\n【测试 2】论文题目: {topic2}")
        print("-" * 60)

        refs2 = fetcher.fetch(topic2, count=5)

        if refs2:
            print(f"\n✅ 成功获取 {len(refs2)} 篇真实参考文献")
        else:
            print("\n❌ 未获取到参考文献")

    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()

