"""
参考文献管理器 - 统一接口适配器 (v4.0 聚合补充模式)
整合多源文献获取：CNKI关键词爬虫(扩搜) + DrissionPage + CNKI增强版 + 机构登录 + 百度学术/万方

v4.0 核心改进：
- 从"串行降级"改为"聚合补充"模式
- 集成同心圆扩搜策略（KeywordExpander）
- 集成 DrissionPage CNKI 获取器
- 保障最低 12 篇文献：不足时自动从多源补充

Author: Thesis Workflow Team
Version: 4.0.0
Date: 2026-02-06
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Any, Set
from urllib.parse import urlparse

import requests

# 添加项目根目录到路径
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.core.query_planner import QueryPlan, QueryPlanner

# 最低文献数量阈值
MIN_PAPERS_THRESHOLD = 12

SPECIAL_TOPIC_REQUIRED_TOKENS = [
    "新型城镇化",
    "公共文化服务",
    "绩效考核",
    "宜州",
    "铜鼓",
]
SPECIAL_TOPIC_PRIORITY_QUERIES = [
    "公共文化服务 绩效考核",
    "新型城镇化 公共文化服务",
    "基层文化机构 绩效评价",
    "宜州区铜鼓传承保护中心 绩效",
    "非物质文化遗产 保护 绩效评价",
    "县域公共文化服务 改革",
    "文化馆 绩效管理 广西",
    "河池 宜州 公共文化服务 绩效",
    "非遗传承保护中心 绩效考核",
    "广西 非物质文化遗产 传承保护 绩效评价",
]
SPECIAL_TOPIC_HYPERNYM_QUERIES = [
    "基本公共文化服务绩效评价",
    "公共文化机构绩效管理",
    "文化馆绩效考核",
    "县域公共文化服务绩效评价",
    "非遗保护中心绩效评价",
]
PUBSCHOLAR_ENDPOINTS = [
    "https://pubscholar.cn/api/scholar-search",
    "https://pubscholar.cn/api/search",
]
OPENALEX_API_URL = "https://api.openalex.org/works"
TOPIC_LIT_FINDER_ROOT = Path(r"F:\参考文献")
TOPIC_LIT_FINDER_OUTPUT_DIR = Path("outputs") / "feng_hao_temp"


def _normalize_generation_mode(value: str, default: str = "auto") -> str:
    mapping = {
        "auto": "auto",
        "automatic": "auto",
        "full_auto": "auto",
        "semi_auto": "semi_auto",
        "semi-auto": "semi_auto",
        "semi": "semi_auto",
    }
    normalized = str(value or "").strip().lower()
    return mapping.get(normalized, default)


class TopicLitFinderFetcher:
    """调用独立的 topic_lit_finder 项目，返回真实题录与摘要候选池。"""

    def __init__(
        self,
        project_root: Optional[Path] = None,
        output_dir: Optional[Path] = None,
        timeout_seconds: int = 300,
    ):
        self.project_root = Path(project_root or TOPIC_LIT_FINDER_ROOT)
        self.output_dir = Path(output_dir or TOPIC_LIT_FINDER_OUTPUT_DIR)
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return (self.project_root / "topic_lit_finder" / "__main__.py").exists()

    def search(
        self,
        topic: str,
        major: str = "",
        query_plan: Optional["QueryPlan"] = None,
        top_k: int = 20,
    ) -> Dict[str, Any]:
        if not self.is_available():
            raise FileNotFoundError(f"topic_lit_finder 项目不存在: {self.project_root}")

        keywords = self._build_keywords(topic, query_plan=query_plan)
        command = [
            sys.executable,
            "-m",
            "topic_lit_finder",
            "search",
            "--major",
            major or "行政管理",
            "--topic",
            topic,
            "--output-dir",
            self.output_dir.as_posix(),
            "--top-k",
            str(max(int(top_k or 20), 5)),
        ]
        for keyword in keywords:
            command.extend(["--keyword", keyword])

        completed = subprocess.run(
            command,
            cwd=str(self.project_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=self.timeout_seconds,
            check=False,
        )

        results_path = self.project_root / self.output_dir / "results.json"
        report_path = self.project_root / self.output_dir / "report.json"
        records = self._parse_results_json(results_path)
        return {
            "records": records,
            "results_path": str(results_path),
            "report_path": str(report_path),
            "command": " ".join(command),
            "keywords": keywords,
            "returncode": int(completed.returncode),
            "stdout": (completed.stdout or "").strip(),
            "stderr": (completed.stderr or "").strip(),
        }

    def _build_keywords(
        self,
        topic: str,
        query_plan: Optional["QueryPlan"] = None,
    ) -> List[str]:
        lowered_topic = str(topic or "")
        if all(token in lowered_topic for token in SPECIAL_TOPIC_REQUIRED_TOKENS):
            return SPECIAL_TOPIC_PRIORITY_QUERIES[:]

        if query_plan:
            queries = [
                str(item).strip()
                for item in query_plan.flat_queries()
                if str(item).strip()
            ]
            if queries:
                return queries[:8]

        fallback = re.split(r"[，、；;：:\s]+", lowered_topic)
        fallback = [item.strip() for item in fallback if item.strip()]
        return fallback[:6] or [lowered_topic[:24]]

    def _parse_results_json(self, results_path: Path) -> List[Dict[str, Any]]:
        if not results_path.exists():
            return []

        payload = json.loads(results_path.read_text(encoding="utf-8", errors="ignore"))
        records = payload.get("records", []) or []
        parsed: List[Dict[str, Any]] = []
        for item in records:
            if not isinstance(item, dict):
                continue
            authors = item.get("authors") or []
            authors_text = ", ".join(
                str(author).strip()
                for author in authors
                if str(author).strip()
            )
            abstract = str(
                item.get("abstract")
                or item.get("evidence_snippet")
                or ""
            ).strip()
            keywords = [
                str(keyword).strip()
                for keyword in (item.get("keywords") or [])
                if str(keyword).strip()
            ]
            source_name = str(item.get("source") or "").strip()
            venue = str(item.get("venue") or "").strip()
            parsed.append(
                {
                    "title": str(item.get("title", "") or "").strip(),
                    "authors": authors_text,
                    "journal": venue,
                    "source": f"topic_lit_finder:{source_name or 'unknown'}",
                    "year": str(item.get("year", "") or "").strip(),
                    "abstract_snippet": abstract[:1200],
                    "abstract": abstract[:1200],
                    "doi": str(item.get("doi", "") or "").strip(),
                    "url": str(item.get("url", "") or "").strip(),
                    "keywords": keywords,
                    "matched_query": str(item.get("matched_query", "") or "").strip(),
                    "matched_terms": keywords[:],
                    "relevance_score": float(item.get("score", 0) or 0),
                    "query_stage": "topic_lit_finder",
                    "query_plan_source": "topic_lit_finder",
                    "topic_lit_finder_source": True,
                    "user_supplied": False,
                    "source_file": str(results_path),
                    "authority_hint": self._infer_authority_hint(source_name, venue, abstract),
                }
            )
        return parsed

    @staticmethod
    def _infer_authority_hint(source_name: str, venue: str, abstract: str) -> str:
        text = " ".join([str(source_name or ""), str(venue or ""), str(abstract or "")]).lower()
        if any(token in text for token in ["gov", "政府", "公报", "统计局", "文旅厅"]):
            return "government"
        if any(token in text for token in ["cnki", "openalex", "crossref", "学报", "大学", "journal"]):
            return "academic"
        if any(token in text for token in ["出版社", "期刊", "报", "杂志"]):
            return "publication"
        return "publication"


class RequestsReferenceFetcher:
    """基于 requests 的文献抓取基类，统一超时与重试。"""

    def __init__(self, timeout: tuple = (5, 30), retry_limit: int = 2, retry_interval: int = 1):
        self.timeout = timeout
        self.retry_limit = retry_limit
        self.retry_interval = retry_interval
        self.session = requests.Session()

    def _safe_get_json(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Optional[Any]:
        last_error: Optional[Exception] = None
        for attempt in range(self.retry_limit + 1):
            try:
                response = self.session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                return response.json()
            except Exception as exc:
                last_error = exc
                if attempt >= self.retry_limit:
                    break
                time.sleep(self.retry_interval)
        return None


class PubScholarFetcher(RequestsReferenceFetcher):
    """PubScholar 文献抓取器。"""

    def fetch(self, topic: str, plan: "QueryPlan", target: int) -> List[Dict[str, Any]]:
        headers = {"Accept": "application/json, text/plain, */*"}
        results: List[Dict[str, Any]] = []
        seen_titles: Set[str] = set()
        queries = plan.flat_queries()[: min(max(target, 3), 8)] or [topic]

        for query in queries:
            for endpoint in PUBSCHOLAR_ENDPOINTS:
                payload = self._safe_get_json(
                    endpoint,
                    params={"q": query, "page": 1, "size": min(max(target, 5), 10)},
                    headers=headers,
                )
                if not payload:
                    continue
                items = []
                if isinstance(payload, dict):
                    items = (
                        payload.get("data")
                        or payload.get("items")
                        or payload.get("records")
                        or payload.get("result")
                        or []
                    )
                elif isinstance(payload, list):
                    items = payload
                for item in items or []:
                    title = str(
                        item.get("title")
                        or item.get("articleTitle")
                        or item.get("name")
                        or ""
                    ).strip()
                    normalized_title = re.sub(r"\s+", "", title.lower())
                    if not title or normalized_title in seen_titles:
                        continue
                    seen_titles.add(normalized_title)
                    results.append(
                        {
                            "title": title,
                            "authors": item.get("authors") or item.get("author") or item.get("creator") or "",
                            "journal": item.get("journal") or item.get("source") or item.get("periodical") or "PubScholar",
                            "source": "PubScholar",
                            "year": item.get("year") or item.get("pubYear") or item.get("publishYear") or "",
                            "abstract_snippet": item.get("abstract") or item.get("summary") or item.get("description") or "",
                            "url": item.get("url") or item.get("link") or item.get("detailUrl") or "",
                            "matched_query": query,
                            "query_stage": "pubscholar",
                            "query_plan_source": plan.planner_source,
                        }
                    )
                    if len(results) >= target:
                        return results
        return results


class OpenAlexFetcher(RequestsReferenceFetcher):
    """OpenAlex 文献抓取器。"""

    @staticmethod
    def _extract_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
        if not isinstance(inverted_index, dict):
            return ""
        ordered_tokens: List[tuple] = []
        for token, positions in inverted_index.items():
            for pos in positions or []:
                ordered_tokens.append((int(pos), str(token)))
        ordered_tokens.sort(key=lambda item: item[0])
        return " ".join(token for _, token in ordered_tokens).strip()

    def fetch(self, topic: str, plan: "QueryPlan", target: int) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        seen_titles: Set[str] = set()
        queries = plan.flat_queries()[: min(max(target, 3), 8)] or [topic]

        for query in queries:
            payload = self._safe_get_json(
                OPENALEX_API_URL,
                params={"search": query, "per-page": min(max(target, 5), 10)},
                headers={"Accept": "application/json"},
            )
            works = payload.get("results", []) if isinstance(payload, dict) else []
            for work in works:
                title = str(work.get("title") or "").strip()
                normalized_title = re.sub(r"\s+", "", title.lower())
                if not title or normalized_title in seen_titles:
                    continue
                seen_titles.add(normalized_title)
                authors = [
                    auth.get("author", {}).get("display_name", "")
                    for auth in (work.get("authorships") or [])
                    if auth.get("author", {}).get("display_name", "")
                ]
                primary_location = work.get("primary_location") or {}
                source_info = primary_location.get("source") or {}
                abstract_text = self._extract_openalex_abstract(
                    work.get("abstract_inverted_index")
                )
                results.append(
                    {
                        "title": title,
                        "authors": authors,
                        "journal": source_info.get("display_name", "") or "OpenAlex",
                        "source": "OpenAlex",
                        "year": work.get("publication_year") or "",
                        "abstract_snippet": abstract_text,
                        "url": work.get("doi") or work.get("id") or primary_location.get("landing_page_url") or "",
                        "matched_query": query,
                        "query_stage": "openalex",
                        "query_plan_source": plan.planner_source,
                    }
                )
                if len(results) >= target:
                    return results
        return results


def _deduplicate_terms(terms: List[str]) -> List[str]:
    """保持顺序去重，避免 query plan 中出现重复词。"""
    results: List[str] = []
    seen: Set[str] = set()
    for term in terms or []:
        normalized = str(term or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        results.append(normalized)
    return results


def _normalize_topic_text(topic: str) -> str:
    return re.sub(r"[\s,，。；;:：、/\\()（）\[\]【】<>《》“”\"'‘’!?！？+-]+", "", str(topic or ""))


def matches_special_public_culture_topic(topic: str) -> bool:
    """识别封浩题目的真实检索场景。"""
    normalized = _normalize_topic_text(topic)
    return bool(normalized) and all(token in normalized for token in SPECIAL_TOPIC_REQUIRED_TOKENS)


def enrich_query_plan_dict_for_topic(
    topic: str,
    plan_dict: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """为指定题目显式注入高优先级检索组合。"""
    plan = dict(plan_dict or {})
    if not matches_special_public_culture_topic(topic):
        return plan

    existing_groups = plan.get("query_groups", []) or []
    balanced_existing: List[str] = []
    fallback_existing: List[str] = []
    for group in existing_groups:
        stage = str(group.get("stage", "")).strip().lower()
        queries = group.get("queries", []) or []
        if stage == "balanced":
            balanced_existing.extend(queries)
        elif stage == "fallback":
            fallback_existing.extend(queries)

    precision_queries = _deduplicate_terms(
        SPECIAL_TOPIC_PRIORITY_QUERIES + balanced_existing
    )
    balanced_queries = _deduplicate_terms(
        SPECIAL_TOPIC_PRIORITY_QUERIES[1:] + balanced_existing + fallback_existing[:4]
    )
    fallback_queries = _deduplicate_terms(
        SPECIAL_TOPIC_HYPERNYM_QUERIES + fallback_existing
    )

    plan["core_keywords"] = _deduplicate_terms(
        list(plan.get("core_keywords", []) or [])
        + [
            "公共文化服务",
            "绩效考核",
            "新型城镇化",
            "铜鼓文化",
            "宜州",
            "非物质文化遗产",
            "基层文化机构",
        ]
    )
    plan["expanded_keywords"] = _deduplicate_terms(
        list(plan.get("expanded_keywords", []) or [])
        + SPECIAL_TOPIC_PRIORITY_QUERIES
        + SPECIAL_TOPIC_HYPERNYM_QUERIES
    )
    plan["query_groups"] = [
        {
            "stage": "precision",
            "label": "题目定制精准检索",
            "queries": precision_queries,
            "reason": "优先命中公共文化服务、绩效考核、宜州铜鼓等核心组合。",
        },
        {
            "stage": "balanced",
            "label": "题目定制扩展检索",
            "queries": balanced_queries,
            "reason": "在保留主题核心词的前提下提高召回率。",
        },
        {
            "stage": "fallback",
            "label": "上位词兜底检索",
            "queries": fallback_queries,
            "reason": "首轮不足时使用上位词和机构类词扩展。",
        },
    ]
    planner_source = str(plan.get("planner_source", "rule") or "rule")
    if "topic_profile" not in planner_source:
        plan["planner_source"] = f"{planner_source}+topic_profile"
    plan["debug_notes"] = _deduplicate_terms(
        list(plan.get("debug_notes", []) or [])
        + ["已注入公共文化服务/绩效考核/宜州铜鼓题目定制检索组合"]
    )
    plan["topic_profile"] = "public_culture_performance_yizhou_tonggu"
    return plan


def build_hypernym_retry_query_plan(
    topic: str,
    plan_dict: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """构造文献不足时的上位词扩展重试计划。"""
    enriched = enrich_query_plan_dict_for_topic(topic, plan_dict)
    if not matches_special_public_culture_topic(topic):
        return enriched

    retry_plan = dict(enriched)
    retry_plan["query_groups"] = [
        {
            "stage": "precision",
            "label": "上位词扩展重试",
            "queries": SPECIAL_TOPIC_HYPERNYM_QUERIES,
            "reason": "首轮合格文献不足后，使用上位词和机构类词仅重试 1 轮。",
        },
        {
            "stage": "balanced",
            "label": "原始定制组合补充",
            "queries": SPECIAL_TOPIC_PRIORITY_QUERIES,
            "reason": "保留原始高优先级组合，避免扩展后完全偏题。",
        },
    ]
    retry_plan["expanded_keywords"] = _deduplicate_terms(
        SPECIAL_TOPIC_HYPERNYM_QUERIES + list(retry_plan.get("expanded_keywords", []) or [])
    )
    retry_plan["debug_notes"] = _deduplicate_terms(
        list(retry_plan.get("debug_notes", []) or [])
        + ["qualified_count 未达阈值，已切换到上位词扩展重试计划"]
    )
    retry_plan["retry_round"] = "hypernym_expansion"
    return retry_plan


class ReferenceValidationError(Exception):
    """文献验证未通过时抛出的结构化异常。"""

    def __init__(self, validation_result: Dict[str, Any]):
        self.validation_result = validation_result
        message = validation_result.get("recommendation", "参考文献验证未通过")
        super().__init__(message)


class UserReferenceLoader:
    """加载用户提供的 PDF、Word、文本、Markdown、BibTeX 文献。"""

    SUPPORTED_SUFFIXES = {
        ".pdf",
        ".docx",
        ".txt",
        ".md",
        ".markdown",
        ".bib",
        ".bibtex",
    }

    def load(self, path: str) -> List[Dict[str, Any]]:
        root = Path(path)
        if not root.exists():
            raise FileNotFoundError(f"用户文献路径不存在: {root}")

        if root.is_dir():
            candidate_files = sorted(
                [
                    file_path
                    for file_path in root.rglob("*")
                    if file_path.is_file() and file_path.suffix.lower() in self.SUPPORTED_SUFFIXES
                ]
            )
        else:
            candidate_files = [root] if root.suffix.lower() in self.SUPPORTED_SUFFIXES else []

        results: List[Dict[str, Any]] = []
        seen_keys: Set[str] = set()
        for file_path in candidate_files:
            for record in self._load_single_file(file_path):
                unique_key = self._build_unique_key(record)
                if unique_key in seen_keys:
                    continue
                seen_keys.add(unique_key)
                results.append(record)
        return results

    def _load_single_file(self, file_path: Path) -> List[Dict[str, Any]]:
        if file_path.suffix.lower() in {".bib", ".bibtex"}:
            return self._load_bibtex(file_path)

        text = self._extract_text(file_path)
        if not text.strip():
            return []
        structured_records = self._parse_reference_list_text(file_path, text)
        if structured_records:
            return structured_records
        return [self._build_reference_record(file_path, text)]

    def _extract_text(self, file_path: Path) -> str:
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            return self._extract_pdf_text(file_path)
        if suffix == ".docx":
            return self._extract_docx_text(file_path)
        return file_path.read_text(encoding="utf-8", errors="ignore")

    def _extract_pdf_text(self, file_path: Path) -> str:
        try:
            import fitz  # type: ignore

            with fitz.open(file_path) as pdf:
                return "\n".join(page.get_text("text") for page in pdf).strip()
        except Exception:
            try:
                from pdfminer.high_level import extract_text  # type: ignore

                return extract_text(str(file_path)).strip()
            except Exception:
                return ""

    def _extract_docx_text(self, file_path: Path) -> str:
        try:
            from docx import Document

            document = Document(str(file_path))
            paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
            return "\n".join(paragraphs).strip()
        except Exception:
            return ""

    def _parse_reference_list_text(self, file_path: Path, text: str) -> List[Dict[str, Any]]:
        if file_path.suffix.lower() not in {".txt", ".md", ".markdown"}:
            return []

        normalized_text = re.sub(r"\r\n?", "\n", text)
        if len(re.findall(r"(?m)^\[\d+\]\s*", normalized_text)) < 2:
            return []

        blocks = [
            block.strip()
            for block in re.split(r"(?m)(?=^\[\d+\]\s*)", normalized_text)
            if block.strip()
        ]
        results: List[Dict[str, Any]] = []
        for block in blocks:
            first_line, *other_lines = block.splitlines()
            title_match = re.match(r"^\[(\d+)\]\s*(.+)$", first_line.strip())
            if not title_match:
                continue

            title = re.sub(r"\s+", " ", title_match.group(2)).strip()
            authors = ""
            journal = ""
            abstract = ""
            doi = ""
            year = ""

            for line in other_lines:
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith(("作者:", "作者：")):
                    authors = stripped.split(":", 1)[-1].split("：", 1)[-1].strip()
                elif stripped.startswith(("来源:", "来源：")):
                    journal = stripped.split(":", 1)[-1].split("：", 1)[-1].strip()
                elif stripped.startswith(("日期:", "日期：", "年份:", "年份：")):
                    year = self._extract_year(stripped)
                elif stripped.startswith(("摘要:", "摘要：", "内容提要:", "内容提要：")):
                    abstract = stripped.split(":", 1)[-1].split("：", 1)[-1].strip()
                elif "doi" in stripped.lower():
                    doi = self._extract_doi(stripped)

            results.append(
                {
                    "title": title,
                    "authors": authors,
                    "journal": journal,
                    "source": journal or f"UserUpload:{file_path.suffix.lower().lstrip('.')}",
                    "year": year,
                    "abstract_snippet": abstract[:1200],
                    "abstract": abstract[:1200],
                    "doi": doi,
                    "url": "",
                    "query_stage": "user",
                    "query_plan_source": "user_supplied",
                    "user_supplied": True,
                    "source_file": str(file_path),
                    "authority_hint": self._infer_authority_hint(journal, abstract or title),
                }
            )
        return results

    def _load_bibtex(self, file_path: Path) -> List[Dict[str, Any]]:
        raw_text = file_path.read_text(encoding="utf-8", errors="ignore")
        entry_pattern = re.compile(r"@(\w+)\s*\{\s*([^,]+),(.*?)\n\}", re.S)
        field_pattern = re.compile(r"(\w+)\s*=\s*[{\"'](.+?)[}\"']\s*,?", re.S)
        results: List[Dict[str, Any]] = []
        for entry_type, _, body in entry_pattern.findall(raw_text):
            fields: Dict[str, str] = {}
            for key, value in field_pattern.findall(body):
                fields[key.lower()] = re.sub(r"\s+", " ", value).strip()
            title = fields.get("title", "")
            if not title:
                continue
            authors = fields.get("author", "").replace(" and ", ", ")
            journal = fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or ""
            abstract = fields.get("abstract", "")
            results.append(
                {
                    "title": title,
                    "authors": authors,
                    "journal": journal,
                    "source": journal or f"UserBibTeX:{entry_type}",
                    "year": self._extract_year(fields.get("year", "")),
                    "abstract_snippet": abstract[:1200],
                    "abstract": abstract[:1200],
                    "doi": fields.get("doi", ""),
                    "url": fields.get("url", ""),
                    "query_stage": "user",
                    "query_plan_source": "user_supplied",
                    "user_supplied": True,
                    "source_file": str(file_path),
                    "authority_hint": self._infer_authority_hint(journal, abstract),
                }
            )
        return results

    def _build_reference_record(self, file_path: Path, text: str) -> Dict[str, Any]:
        normalized_text = re.sub(r"\r\n?", "\n", text)
        title = self._extract_title(normalized_text, file_path)
        authors = self._extract_authors(normalized_text)
        year = self._extract_year(normalized_text)
        abstract = self._extract_abstract(normalized_text)
        doi = self._extract_doi(normalized_text)
        journal = self._extract_journal(normalized_text)
        source = journal or f"UserUpload:{file_path.suffix.lower().lstrip('.')}"
        return {
            "title": title,
            "authors": authors,
            "journal": journal,
            "source": source,
            "year": year,
            "abstract_snippet": abstract[:1200],
            "abstract": abstract[:1200],
            "doi": doi,
            "url": "",
            "query_stage": "user",
            "query_plan_source": "user_supplied",
            "user_supplied": True,
            "source_file": str(file_path),
            "authority_hint": self._infer_authority_hint(journal, normalized_text),
        }

    def _extract_title(self, text: str, file_path: Path) -> str:
        lines = [line.strip(" #*\t") for line in text.splitlines() if line.strip()]
        for line in lines[:12]:
            cleaned = re.sub(r"\s+", " ", line).strip("：:.- ")
            if 6 <= len(cleaned) <= 120 and "摘要" not in cleaned and "abstract" not in cleaned.lower():
                return cleaned
        return file_path.stem

    def _extract_authors(self, text: str) -> str:
        author_match = re.search(r"(作者|Author[s]?)\s*[:：]\s*(.+)", text, re.I)
        if author_match:
            return re.sub(r"\s+", " ", author_match.group(2)).strip()[:120]

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines[1:8]:
            if len(line) > 80:
                continue
            if re.search(r"[A-Za-z]{2,}.*[,;].*[A-Za-z]{2,}", line):
                return line
            if re.search(r"[\u4e00-\u9fff]{2,4}[、,， ][\u4e00-\u9fff]{2,4}", line):
                return line
        return ""

    def _extract_abstract(self, text: str) -> str:
        abstract_match = re.search(
            r"(摘要|Abstract)\s*[:：]?\s*(.+?)(?=\n\s*(关键词|Key words|Keywords)\s*[:：]|\n\s*[一二三四五六七八九十]\s*[、.]|\Z)",
            text,
            re.I | re.S,
        )
        if abstract_match:
            return re.sub(r"\s+", " ", abstract_match.group(2)).strip()

        paragraphs = [
            re.sub(r"\s+", " ", paragraph).strip()
            for paragraph in re.split(r"\n{2,}", text)
            if re.sub(r"\s+", "", paragraph)
        ]
        for paragraph in paragraphs[:6]:
            if 80 <= len(paragraph) <= 1200:
                return paragraph
        return paragraphs[0][:1200] if paragraphs else ""

    def _extract_doi(self, text: str) -> str:
        match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", text, re.I)
        return match.group(0) if match else ""

    def _extract_journal(self, text: str) -> str:
        journal_match = re.search(r"(刊名|来源|期刊|Journal|Source)\s*[:：]\s*(.+)", text, re.I)
        if journal_match:
            return re.sub(r"\s+", " ", journal_match.group(2)).strip()[:120]

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        journal_keywords = ["学报", "期刊", "杂志", "出版社", "大学", "学院", "journal", "review"]
        for line in lines[:15]:
            lower_line = line.lower()
            if any(keyword in line or keyword in lower_line for keyword in journal_keywords):
                if 4 <= len(line) <= 120:
                    return line
        return ""

    def _extract_year(self, text: str) -> str:
        match = re.search(r"\b(19|20)\d{2}\b", str(text or ""))
        return match.group(0) if match else ""

    def _infer_authority_hint(self, journal: str, text: str) -> str:
        source_text = f"{journal} {text}".lower()
        if any(token in source_text for token in ["gov", "政府", "统计局", "财政部", "文化和旅游部", "教育部"]):
            return "government"
        if any(token in source_text for token in ["大学", "学院", "学报", "journal", "review"]):
            return "academic"
        if any(token in source_text for token in ["出版社", "报", "杂志", "cnki", "wanfang"]):
            return "publication"
        return "general"

    def _build_unique_key(self, record: Dict[str, Any]) -> str:
        doi = str(record.get("doi", "")).strip().lower()
        if doi:
            return doi
        title = re.sub(r"\s+", "", str(record.get("title", "")).lower())
        year = str(record.get("year", "")).strip()
        return f"{title}|{year}"


class ReferenceManager:
    """
    统一参考文献获取接口 (v4.0 聚合补充模式)

    核心策略：聚合补充（非串行降级）
    P0: DrissionPage 同心圆扩搜 → 检查数量
    P1: 不足时 Selenium 关键词扩搜补充
    P2: 仍不足时多源（百度学术/万方）补充
    最终: 去重合并，保障 >= 12 篇

    Usage:
        manager = ReferenceManager()
        refs = manager.fetch_all("机器学习", cn_limit=12, en_limit=3)
    """

    # 渠道禁用标记（保留代码，仅关闭调用）
    # P1: Selenium 关键词扩搜 — 当前无法获取文献，暂时禁用
    # P2: CNKI 增强版 — 当前无法获取文献，暂时禁用
    # P4: Bing 站内检索兜底（CNKI/万方）
    DISABLED_CHANNELS = {"P1", "P2"}

    def __init__(self, strict_mode: bool = True, headless: bool = False):
        self.strict_mode = strict_mode
        self.headless = headless
        self.query_planner = QueryPlanner()
        self.pubscholar_fetcher = PubScholarFetcher()
        self.openalex_fetcher = OpenAlexFetcher()
        self.topic_lit_finder_fetcher = TopicLitFinderFetcher()
        self.last_source_statuses: List[Dict[str, Any]] = []
        self.last_validation_result: Dict[str, Any] = {}
        self.last_standardized_references: List[Dict[str, Any]] = []

        # 模块可用性标记
        self.drission_available = False
        self.cnki_keyword_available = False
        self.cnki_enhanced_available = False
        self.cnki_institutional_available = False
        self.unified_fetcher_available = False
        self.multi_source_available = False
        self.arxiv_available = False
        self.expander_available = False
        self.topic_lit_finder_available = False

        self._init_modules()

    def _init_modules(self):
        """初始化各个模块"""
        print("\n" + "=" * 60)
        print("  [INFO] ReferenceManager v4.0 初始化 (聚合补充模式)")
        print("=" * 60)

        # 关键词扩展引擎
        try:
            from src.core.keyword_expander import KeywordExpander
            self.keyword_expander = KeywordExpander()
            self.expander_available = True
            self.query_planner = QueryPlanner(
                keyword_expander=self.keyword_expander
            )
            print("  [OK] 关键词扩展引擎 (KeywordExpander)")
        except ImportError as e:
            print(f"  [WARN] 关键词扩展引擎: {e}")

        try:
            self.topic_lit_finder_available = self.topic_lit_finder_fetcher.is_available()
            if self.topic_lit_finder_available:
                print(f"  [OK] topic_lit_finder 上游检索器 [P-Topic] ({self.topic_lit_finder_fetcher.project_root})")
            else:
                print(f"  [WARN] topic_lit_finder 项目未找到: {self.topic_lit_finder_fetcher.project_root}")
        except Exception as e:
            self.topic_lit_finder_available = False
            print(f"  [WARN] topic_lit_finder 初始化失败: {e}")

        # P0: DrissionPage CNKI 获取器（最高优先级）
        try:
            from src.fetchers.cnki.drission_fetcher import DrissionCNKIFetcher
            self.drission_fetcher = DrissionCNKIFetcher()
            self.drission_available = True
            print("  [OK] DrissionPage CNKI 获取器 [P0]")
        except ImportError as e:
            print(f"  [WARN] DrissionPage 获取器: {e}")

        # P1: CNKI 关键词爬虫 (Selenium 扩搜) — 暂时禁用
        if "P1" in self.DISABLED_CHANNELS:
            print("  [OFF] CNKI 关键词爬虫 (Selenium 扩搜) [P1] — 已禁用")
        else:
            try:
                from src.fetchers.cnki.cnki_keyword_crawler import (
                    CNKIKeywordCrawler,
                    fetch_cnki_by_keyword,
                    fetch_cnki_with_expansion
                )
                self.cnki_keyword_crawler_class = CNKIKeywordCrawler
                self.fetch_cnki_keyword = fetch_cnki_by_keyword
                self.fetch_cnki_expansion = fetch_cnki_with_expansion
                self.cnki_keyword_available = True
                print("  [OK] CNKI 关键词爬虫 (Selenium 扩搜) [P1]")
            except ImportError as e:
                print(f"  [WARN] CNKI 关键词爬虫: {e}")

        # P2: CNKI 增强版爬虫 (Selenium) — 暂时禁用
        if "P2" in self.DISABLED_CHANNELS:
            print("  [OFF] CNKI 增强版爬虫 (Selenium) [P2] — 已禁用")
        else:
            try:
                from src.fetchers.cnki.cnki_crawler_enhanced import (
                    CNKICrawler, fetch_cnki_references_enhanced
                )
                self.cnki_enhanced_crawler = CNKICrawler
                self.fetch_cnki_enhanced = fetch_cnki_references_enhanced
                self.cnki_enhanced_available = True
                print("  [OK] CNKI 增强版爬虫 (Selenium) [P2]")
            except ImportError as e:
                print(f"  [WARN] CNKI 增强版爬虫: {e}")

        # P3: CNKI 机构登录 (广东药科大学) — v2.2 会话优先扩搜
        try:
            from src.fetchers.institutional.gdpu_login import (
                GDPUInstitutionalLogin,
                login_to_cnki,
                fetch_cnki_references_institutional,
                fetch_cnki_with_expansion,
                fetch_cnki_with_expansion_status,
            )
            self.gdpu_login_class = GDPUInstitutionalLogin
            self.login_to_cnki = login_to_cnki
            self.fetch_institutional = fetch_cnki_references_institutional
            self.fetch_institutional_expansion = fetch_cnki_with_expansion
            self.fetch_institutional_expansion_status = fetch_cnki_with_expansion_status
            self.cnki_institutional_available = True
            print("  [OK] CNKI 机构登录 v2.2 (Playwright+会话复用) [P3]")
        except ImportError as e:
            print(f"  [WARN] CNKI 机构登录: {e}")

        # P4: Bing 站内检索兜底（CNKI/万方）
        if "P4" in self.DISABLED_CHANNELS:
            print("  [OFF] Bing 站内检索兜底 [P4] — 已禁用")
        else:
            try:
                from src.fetchers.hybrid_search_fetcher import (
                    HybridSearchFetcher,
                    fetch_references_hybrid,
                )
                self.multi_source_fetcher = HybridSearchFetcher()
                self.fetch_bing_fallback = fetch_references_hybrid
                self.multi_source_available = True
                print("  [OK] Bing 站内检索兜底 (CNKI/万方) [P4]")
            except ImportError as e:
                print(f"  [WARN] Bing 站内检索兜底: {e}")

        # arXiv 获取器
        try:
            from src.fetchers.arxiv.arxiv_fetcher import ArxivFetcher
            self.arxiv_fetcher = ArxivFetcher()
            self.arxiv_available = True
            print("  [OK] arXiv 获取器")
        except ImportError:
            try:
                from src.fetchers.arxiv import sotawhat
                self.arxiv_module = sotawhat
                self.arxiv_available = True
                print("  [OK] arXiv 获取器 (sotawhat)")
            except ImportError as e:
                print(f"  [WARN] arXiv 获取器: {e}")

        print("=" * 60 + "\n")

    # ==================== 辅助方法 ====================

    def _deduplicate(
        self,
        papers: List[Dict[str, Any]],
        seen_titles: Set[str]
    ) -> List[Dict[str, Any]]:
        """去重：基于标题归一化"""
        unique = []
        for p in papers:
            title = p.get('title', '')
            norm = re.sub(r'\s+', '', title.lower())
            if norm and norm not in seen_titles:
                seen_titles.add(norm)
                unique.append(p)
        return unique

    def _ensure_query_plan(
        self,
        keyword: str,
        query_plan: Optional[Any] = None,
        major: str = "",
    ) -> QueryPlan:
        """确保检索流程始终基于统一的 query plan。"""
        base_plan = self.query_planner.ensure_plan(
            topic=keyword,
            query_plan=query_plan,
            major=major,
            mode="precision",
        )
        enriched_plan = enrich_query_plan_dict_for_topic(
            keyword,
            base_plan.to_dict(),
        )
        return self.query_planner.ensure_plan(
            topic=keyword,
            query_plan=enriched_plan,
            major=major,
            mode="precision",
        )

    def _reset_source_statuses(self) -> None:
        """重置本轮来源状态。"""
        self.last_source_statuses = []

    def _record_source_status(
        self,
        source: str,
        status: str,
        count: int = 0,
        detail: str = "",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        """记录来源级检索状态，便于最终输出真实失败原因。"""
        payload: Dict[str, Any] = {
            "source": source,
            "status": status,
            "count": count,
            "detail": detail,
        }
        if extra:
            payload.update(extra)
        self.last_source_statuses.append(payload)

    def _print_source_status_summary(self) -> None:
        """打印来源级状态摘要。"""
        if not self.last_source_statuses:
            return
        print("\n[来源状态]")
        for item in self.last_source_statuses:
            detail = f" | {item['detail']}" if item.get("detail") else ""
            print(
                f"  - {item['source']}: {item['status']} | {item.get('count', 0)} 篇{detail}"
            )

    def _safe_get_json(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Optional[Any]:
        """统一 requests.get 超时配置，并吞掉网络异常。"""
        try:
            response = requests.get(
                url,
                params=params,
                headers=headers,
                timeout=(5, 30),
            )
            response.raise_for_status()
            return response.json()
        except Exception:
            return None

    def _extract_openalex_abstract(self, inverted_index: Optional[Dict[str, List[int]]]) -> str:
        if not isinstance(inverted_index, dict):
            return ""
        ordered_tokens: List[tuple] = []
        for token, positions in inverted_index.items():
            for pos in positions or []:
                ordered_tokens.append((int(pos), str(token)))
        ordered_tokens.sort(key=lambda item: item[0])
        return " ".join(token for _, token in ordered_tokens).strip()

    def _fetch_pubscholar_papers(
        self,
        topic: str,
        plan: QueryPlan,
        target: int,
    ) -> List[Dict[str, Any]]:
        """优先尝试 PubScholar 检索。接口异常时返回空列表。"""
        return self.pubscholar_fetcher.fetch(topic, plan, target)

    def _fetch_openalex_papers(
        self,
        topic: str,
        plan: QueryPlan,
        target: int,
    ) -> List[Dict[str, Any]]:
        """OpenAlex API 回退抓取，用于网络可用但 Codex CLI 不可用的场景。"""
        return self.openalex_fetcher.fetch(topic, plan, target)

    def _parse_local_reference_line(self, line: str) -> Optional[Dict[str, Any]]:
        text = str(line or "").strip()
        if not text:
            return None
        text = re.sub(r"^\[\d+\]\s*", "", text)
        match = re.match(
            r"^(?P<authors>.+?)\.\s*(?P<title>.+?)\[(?P<kind>[JDCM])\]\.\s*(?P<journal>.+?)(?:,\s*(?P<year>\d{4}))?\.?$",
            text,
        )
        if match:
            payload = match.groupdict()
            return {
                "title": payload.get("title", "").strip(),
                "authors": payload.get("authors", "").strip(),
                "journal": payload.get("journal", "").strip(),
                "source": "LocalReferences",
                "year": payload.get("year", "").strip(),
                "abstract_snippet": "",
                "url": "",
                "query_stage": "local",
            }
        return {
            "title": text[:120],
            "authors": "待核验作者",
            "journal": "LocalReferences",
            "source": "LocalReferences",
            "year": "",
            "abstract_snippet": "",
            "url": "",
            "query_stage": "local",
        }

    def _load_local_reference_files(
        self,
        topic: str,
        plan: QueryPlan,
        target: int,
    ) -> List[Dict[str, Any]]:
        """从本地 references 目录加载真实文献记录。"""
        references_dir = PROJECT_ROOT / "references"
        if not references_dir.exists():
            return []

        results: List[Dict[str, Any]] = []
        seen_titles: Set[str] = set()
        candidate_files = [
            path for path in references_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in {".json", ".jsonl", ".txt", ".md"}
        ]
        for path in candidate_files:
            try:
                if path.suffix.lower() == ".json":
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    items = payload if isinstance(payload, list) else payload.get("items", [])
                elif path.suffix.lower() == ".jsonl":
                    items = [
                        json.loads(line)
                        for line in path.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                else:
                    items = [
                        self._parse_local_reference_line(line)
                        for line in path.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                for item in items or []:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title") or "").strip()
                    normalized_title = re.sub(r"\s+", "", title.lower())
                    if not title or normalized_title in seen_titles:
                        continue
                    seen_titles.add(normalized_title)
                    item.setdefault("source", "LocalReferences")
                    item.setdefault("query_stage", "local")
                    item.setdefault("matched_query", (plan.flat_queries()[:1] or [topic])[0])
                    item.setdefault("query_plan_source", plan.planner_source)
                    results.append(item)
                    if len(results) >= target:
                        return results
            except Exception:
                continue
        return results

    def _score_relevance(
        self,
        paper: Dict[str, Any],
        topic: str,
        query_plan: Optional[QueryPlan] = None,
    ) -> Dict[str, Any]:
        """为候选文献打相关性分，支持后续排序和过滤。"""
        plan = self._ensure_query_plan(topic, query_plan=query_plan)
        title = str(paper.get('title', '') or '')
        abstract = str(paper.get('abstract', '') or '')
        keywords = paper.get('keywords', '')
        if isinstance(keywords, list):
            keywords_text = ' '.join(str(item) for item in keywords)
        else:
            keywords_text = str(keywords or '')

        title_text = title.lower()
        body_text = f"{title} {abstract} {keywords_text}".lower()

        matched_terms: List[str] = []
        score = 0.0
        for term in plan.anchor_terms:
            normalized = term.strip()
            if not normalized:
                continue
            lowered = normalized.lower()
            if lowered in title_text:
                score += 3.0
                matched_terms.append(normalized)
                continue
            if lowered in body_text:
                score += 1.5
                matched_terms.append(normalized)

        if plan.entities.get("region") and plan.entities["region"].lower() in title_text:
            score += 1.0
        if plan.entities.get("domain") and plan.entities["domain"].lower() in title_text:
            score += 1.0
        if plan.entities.get("object") and plan.entities["object"].lower() in title_text:
            score += 1.5

        year_text = str(paper.get('year', '') or paper.get('date', '') or '')
        year_match = re.search(r'(20\d{2})', year_text)
        if year_match:
            year = int(year_match.group(1))
            if year >= 2022:
                score += 0.5
            elif year >= 2019:
                score += 0.2

        matched_terms = list(dict.fromkeys(matched_terms))
        paper['matched_terms'] = matched_terms
        paper['relevance_score'] = round(score, 2)
        if not paper.get('query_stage'):
            paper['query_stage'] = 'auto'
        if not paper.get('matched_query'):
            queries = plan.flat_queries()
            if queries:
                paper['matched_query'] = queries[0]
        return paper

    def _filter_relevant(
        self,
        papers: List[Dict[str, Any]],
        topic: str,
        query_plan: Optional[QueryPlan] = None,
    ) -> List[Dict[str, Any]]:
        """
        基于 query plan 做相关性过滤和排序。
        """
        if not papers or not topic:
            return papers

        plan = query_plan or self._ensure_query_plan(topic)
        relevant: List[Dict[str, Any]] = []
        filtered_titles: List[str] = []

        for paper in papers:
            scored = self._score_relevance(paper, topic, plan)
            if scored.get('relevance_score', 0) >= 2.5:
                relevant.append(scored)
            else:
                filtered_titles.append(scored.get('title', '')[:30])

        relevant.sort(
            key=lambda item: (
                item.get('relevance_score', 0),
                str(item.get('year', item.get('date', '')))
            ),
            reverse=True,
        )

        if filtered_titles:
            print(f"  [过滤] 移除 {len(filtered_titles)} 篇不相关文献:")
            for title in filtered_titles[:5]:
                print(f"    - {title}...")
            if len(filtered_titles) > 5:
                print(f"    ... 等 {len(filtered_titles)} 篇")

        return relevant

    def _extract_relevance_anchors(
        self,
        topic: str,
        query_plan: Optional[QueryPlan] = None,
    ) -> List[str]:
        """从 query plan 或题目中提取相关性锚点词。"""
        if query_plan:
            ensured_plan = self._ensure_query_plan(topic, query_plan=query_plan)
            return ensured_plan.anchor_terms

        anchors = []

        if self.expander_available:
            kws = self.keyword_expander.extract_keywords(topic)
            for kw in kws:
                if len(kw) >= 2:
                    anchors.append(kw)

        domain_words = [
            "旅游", "文旅", "景区", "法律", "法治", "贸易",
            "教育", "金融", "农业", "电商", "管理", "经济",
            "文化", "生态", "医疗", "养老", "物流", "营销",
        ]
        for dw in domain_words:
            if dw in topic and dw not in anchors:
                anchors.append(dw)

        return anchors

    def _coerce_authors(self, authors: Any) -> str:
        if isinstance(authors, list):
            cleaned = [str(item).strip() for item in authors if str(item).strip()]
            return ", ".join(cleaned)
        return str(authors or "").strip()

    def _extract_year(self, year_value: Any) -> str:
        year_text = str(year_value or "").strip()
        match = re.search(r"(20\d{2}|19\d{2})", year_text)
        return match.group(1) if match else year_text

    def _normalize_abstract_snippet(self, ref: Dict[str, Any]) -> str:
        snippet = str(
            ref.get("abstract_snippet")
            or ref.get("abstract")
            or ref.get("summary")
            or ""
        ).strip()
        if len(snippet) > 300:
            return snippet[:300].rstrip() + "..."
        return snippet

    def _is_valid_url(self, url: str) -> bool:
        if not url:
            return False
        try:
            parsed = urlparse(url.strip())
            return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
        except Exception:
            return False

    def _is_suspicious_url(self, url: str) -> bool:
        if not url:
            return False
        if self._is_valid_url(url):
            return False
        lowered = url.strip().lower()
        return lowered.startswith(("http", "www.", "doi:"))

    def _score_reference_relevance_legacy(
        self,
        ref: Dict[str, Any],
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> int:
        if not topic:
            return 5

        keyword_candidates: List[str] = []
        raw_tokens = re.split(
            r"[\s,，。；;、:：()（）\[\]【】《》<>\"'“”‘’/\\|!?！？+-]+",
            topic,
        )
        for token in raw_tokens:
            cleaned = str(token).strip()
            if len(cleaned) >= 2 and cleaned not in keyword_candidates:
                keyword_candidates.append(cleaned)

        for anchor in self._extract_relevance_anchors(topic, query_plan=query_plan):
            cleaned = str(anchor).strip()
            if len(cleaned) >= 2 and cleaned not in keyword_candidates:
                keyword_candidates.append(cleaned)

        if not keyword_candidates:
            return 5

        search_text = " ".join([
            str(ref.get("title", "") or ""),
            str(ref.get("abstract_snippet", "") or ""),
        ]).lower()

        hit_count = 0
        for keyword in keyword_candidates:
            if keyword.lower() in search_text:
                hit_count += 1

        if hit_count >= 3:
            return 10
        if hit_count == 2:
            return 8
        if hit_count == 1:
            return 5
        return 2

    def _score_reference_relevance(
        self,
        ref: Dict[str, Any],
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> int:
        del query_plan

        normalized_topic = str(topic or "").strip()
        if not normalized_topic:
            return 5

        keywords: List[str] = []
        for token in re.split(
            r"[\s,，。；;:：、/\\()（）\[\]【】<>《》“”\"'‘’!?！？+-]+",
            normalized_topic,
        ):
            cleaned = str(token).strip()
            if len(cleaned) >= 2 and cleaned not in keywords:
                keywords.append(cleaned)

        if not keywords:
            return 5

        search_text = " ".join(
            [
                str(ref.get("title", "") or ""),
                str(ref.get("abstract_snippet", "") or ""),
            ]
        ).lower()

        hit_count = sum(1 for keyword in keywords if keyword.lower() in search_text)

        if hit_count >= 3:
            return 10
        if hit_count == 2:
            return 8
        if hit_count == 1:
            return 5
        return 2

    def standardize_reference(
        self,
        ref: Dict[str, Any],
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> Dict[str, Any]:
        raw_ref = ref if isinstance(ref, dict) else {"title": str(ref or "")}
        authors = self._coerce_authors(raw_ref.get("authors", raw_ref.get("author", "")))
        year = self._extract_year(raw_ref.get("year", raw_ref.get("pub_year", raw_ref.get("date", ""))))
        journal = str(raw_ref.get("journal", raw_ref.get("source", "")) or "").strip()
        source = str(raw_ref.get("source", journal) or "").strip()
        url = str(raw_ref.get("url", raw_ref.get("link", raw_ref.get("detail_url", ""))) or "").strip()

        standardized = {
            "title": str(raw_ref.get("title", "") or "").strip(),
            "authors": authors,
            "year": year,
            "journal": journal,
            "abstract_snippet": self._normalize_abstract_snippet(raw_ref),
            "source": source,
            "url": url,
            "doi": str(raw_ref.get("doi", "") or "").strip(),
            "user_supplied": bool(raw_ref.get("user_supplied", False)),
            "topic_lit_finder_source": bool(raw_ref.get("topic_lit_finder_source", False)),
            "source_file": str(raw_ref.get("source_file", "") or "").strip(),
            "authority_hint": str(raw_ref.get("authority_hint", "") or "").strip(),
            "reliability_score": 0,
            "verification_status": "unverified",
        }

        # 保留兼容字段，避免旧调用方读取失败
        standardized["abstract"] = standardized["abstract_snippet"]
        standardized["matched_query"] = raw_ref.get("matched_query", "")
        standardized["matched_terms"] = raw_ref.get("matched_terms", [])
        standardized["relevance_score"] = raw_ref.get("relevance_score", 0)
        standardized["query_stage"] = raw_ref.get("query_stage", "auto")
        standardized["query_plan_source"] = raw_ref.get("query_plan_source", "")
        standardized["formatted"] = raw_ref.get("formatted", "")
        standardized["keywords"] = raw_ref.get("keywords", [])

        standardized["reliability_score"] = self.score_reference(
            standardized,
            topic=topic,
            query_plan=query_plan,
        )
        standardized["verification_status"] = (
            "verified" if standardized["reliability_score"] >= 70 else "unverified"
        )
        return standardized

    def _score_authority(self, ref: Dict[str, Any]) -> int:
        hint = str(ref.get("authority_hint", "") or "").lower()
        if hint == "government":
            return 18
        if hint == "academic":
            return 15
        if hint == "publication":
            return 10

        source_text = " ".join(
            [
                str(ref.get("journal", "") or ""),
                str(ref.get("source", "") or ""),
                str(ref.get("source_file", "") or ""),
            ]
        ).lower()
        if any(token in source_text for token in ["政府", "gov", "统计局", "财政部", "文化和旅游部"]):
            return 18
        if any(token in source_text for token in ["大学", "学院", "学报", "journal", "review"]):
            return 15
        if any(token in source_text for token in ["出版社", "报", "杂志", "cnki", "wanfang", "维普"]):
            return 10
        return 4

    def _score_publication_year(self, ref: Dict[str, Any]) -> int:
        year = self._extract_year(str(ref.get("year", "") or ""))
        if not year or not year.isdigit():
            return 0
        year_value = int(year)
        current_year = datetime.now().year
        if year_value > current_year + 1 or year_value < 1950:
            return 0

        age = current_year - year_value
        if age <= 4:
            return 10
        if age <= 6:
            return 8
        if age <= 9:
            return 5
        if age <= 12:
            return 2
        return 0

    def _is_real_reference(self, ref: Dict[str, Any]) -> bool:
        title = str(ref.get("title", "") or "").strip()
        if not title:
            return False

        lowered_title = title.lower()
        if any(token in lowered_title for token in ["搜索结果", "search result", "结果列表"]):
            return False

        evidence_fields = [
            str(ref.get("authors", "") or "").strip(),
            str(ref.get("journal", "") or "").strip(),
            str(ref.get("year", "") or "").strip(),
            str(ref.get("doi", "") or "").strip(),
            str(ref.get("abstract_snippet", "") or "").strip(),
        ]
        evidence_count = sum(1 for value in evidence_fields if value)
        return evidence_count >= 2

    def score_reference(
        self,
        ref: Dict[str, Any],
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> int:
        source_text = str(ref.get("source", "")).lower()
        if any(token in source_text for token in ["cnki", "知网", "中国知网", "wanfang", "万方", "vip", "维普"]):
            source_score = 40
        elif "百度学术" in source_text or "baidu scholar" in source_text:
            source_score = 25
        elif ref.get("user_supplied"):
            source_score = 22
        elif source_text:
            source_score = 15
        else:
            source_score = 0

        detail_score = 0
        for field_name in ["title", "authors", "year", "journal"]:
            if str(ref.get(field_name, "")).strip():
                detail_score += 7
        if str(ref.get("abstract_snippet", "")).strip():
            detail_score += 2
        detail_score = min(detail_score, 30)

        url = str(ref.get("url", "")).strip()
        if self._is_valid_url(url):
            verification_score = 20
        elif self._is_suspicious_url(url):
            verification_score = 10
        elif str(ref.get("doi", "")).strip():
            verification_score = 16
        elif ref.get("user_supplied") and self._is_real_reference(ref):
            verification_score = 12
        else:
            verification_score = 0

        relevance_score = self._score_reference_relevance(
            ref,
            topic=topic,
            query_plan=query_plan,
        )
        authority_score = self._score_authority(ref)
        year_score = self._score_publication_year(ref)
        topic_lit_finder_bonus = 8 if ref.get("topic_lit_finder_source") else 0
        total_score = (
            source_score
            + detail_score
            + verification_score
            + relevance_score
            + authority_score
            + year_score
            + topic_lit_finder_bonus
        )
        return min(int(total_score), 100)

    def _normalize_reference(
        self, ref: Dict[str, Any], index: int
    ) -> Dict[str, Any]:
        """统一参考文献格式，确保有 formatted 字段"""
        ref = self.standardize_reference(ref)
        if 'formatted' not in ref or not ref['formatted']:
            authors_str = ref.get('authors', '')
            title = ref.get('title', '')
            journal = ref.get('journal', ref.get('source', ''))
            year = ref.get('year', ref.get('date', ''))
            ref['formatted'] = (
                f"[{index}] {authors_str}. {title}[J]. "
                f"{journal}, {year}."
            )
        else:
            ref['formatted'] = re.sub(
                r'^\[\d+\]', f'[{index}]', ref['formatted']
            )
        return ref

    # ==================== 核心方法：聚合补充 ====================

    def fetch_chinese_papers(
        self,
        keyword: str,
        limit: int = 12,
        mode: str = "auto",
        query_plan: Optional[Any] = None,
        major: str = "",
        user_references_path: str = "",
        generation_mode: str = "auto",
        use_topic_lit_finder: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        获取中文文献 (v4.0 聚合补充模式)

        策略：P0 获取 → 不足则扩搜 → 仍不足则多源补充 → 去重合并
        保障最低 MIN_PAPERS_THRESHOLD 篇

        Args:
            keyword: 搜索关键词（论文题目）
            limit: 目标数量（默认12）
            mode: "auto" 聚合补充 | "drission" | "selenium" | "multi"
        """
        target = max(limit, MIN_PAPERS_THRESHOLD)
        plan = self._ensure_query_plan(keyword, query_plan, major=major)
        all_papers: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        self._reset_source_statuses()
        effective_generation_mode = _normalize_generation_mode(
            generation_mode,
            default="semi_auto" if user_references_path else "auto",
        )
        use_user_references = effective_generation_mode == "semi_auto" and bool(user_references_path)

        print(f"\n{'=' * 60}")
        print(f"  [v4.0 聚合补充] 目标: {target} 篇")
        print(f"  题目: {keyword}")
        print(f"  运行模式: {effective_generation_mode}")
        print(f"  topic_lit_finder: {'enabled' if use_topic_lit_finder and effective_generation_mode == 'auto' else 'disabled'}")
        print(f"  清洗后题目: {plan.clean_topic}")
        print(f"  查询规划来源: {plan.planner_source}")
        print(f"  核心关键词: {', '.join(plan.core_keywords[:5])}")
        print(f"  首轮查询: {', '.join(plan.flat_queries()[:3])}")
        print(f"{'=' * 60}")

        if use_user_references and mode == "auto":
            print(f"\n[P-user] 加载用户提供文献: {user_references_path}")
            try:
                user_loader = UserReferenceLoader()
                user_papers = user_loader.load(user_references_path)
                user_papers = [
                    self._score_relevance(paper, keyword, plan)
                    for paper in user_papers
                ]
                new = self._deduplicate(user_papers, seen)
                all_papers.extend(new)
                status = "ok" if new else "empty_result"
                self._record_source_status("P-user", status, len(new), "用户提供文献已优先纳入评分")
                print(f"  [P-user] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
            except Exception as exc:
                self._record_source_status("P-user", "failed", 0, str(exc))
                print(f"  [P-user] 用户文献加载失败: {exc}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # 指定模式直接调用
        if mode != "auto":
            return self._fetch_by_mode(
                keyword,
                target,
                mode,
                query_plan=plan,
                major=major,
                user_references_path=user_references_path,
                generation_mode=effective_generation_mode,
                use_topic_lit_finder=use_topic_lit_finder,
            )

        if effective_generation_mode == "auto" and use_topic_lit_finder:
            print(f"\n[P-Topic] topic_lit_finder 上游检索 (还需 {target - len(all_papers)} 篇)...")
            try:
                if not self.topic_lit_finder_available:
                    raise FileNotFoundError(f"topic_lit_finder 不可用: {self.topic_lit_finder_fetcher.project_root}")
                topic_lit_payload = self.topic_lit_finder_fetcher.search(
                    topic=keyword,
                    major=major,
                    query_plan=plan,
                    top_k=max(target + 8, 20),
                )
                topic_lit_papers = [
                    self._score_relevance(paper, keyword, plan)
                    for paper in topic_lit_payload.get("records", [])
                ]
                new = self._deduplicate(topic_lit_papers, seen)
                all_papers.extend(new)
                status = "ok" if new else "empty_result"
                detail = (
                    f"results={topic_lit_payload.get('results_path', '')}"
                    if topic_lit_payload.get("results_path")
                    else topic_lit_payload.get("stderr", "")[:200]
                )
                self._record_source_status(
                    "P-TopicLitFinder",
                    status,
                    len(new),
                    detail,
                    {
                        "command": topic_lit_payload.get("command", ""),
                        "returncode": int(topic_lit_payload.get("returncode", 0) or 0),
                    },
                )
                print(f"  [P-Topic] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
            except Exception as e:
                self._record_source_status("P-TopicLitFinder", "failed", 0, str(e))
                print(f"  [P-Topic] topic_lit_finder 检索失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P0: DrissionPage 同心圆扩搜 ===
        if self.drission_available:
            print("\n[P0] DrissionPage 同心圆扩搜...")
            try:
                p0 = self.drission_fetcher.fetch_with_expansion(
                    keyword,
                    target_count=target,
                    query_plan=plan,
                )
                new = self._deduplicate(p0, seen)
                all_papers.extend(new)
                self._record_source_status("P0-Drission", "ok", len(new))
                print(f"  [P0] 获取 {len(new)} 篇 (累计 {len(all_papers)})")
            except Exception as e:
                self._record_source_status("P0-Drission", "failed", 0, str(e))
                print(f"  [P0] DrissionPage 失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P0.5: PubScholar ===
        print(f"\n[P0.5] PubScholar 检索 (还需 {target - len(all_papers)} 篇)...")
        try:
            pubscholar_papers = self._fetch_pubscholar_papers(
                keyword,
                plan,
                target - len(all_papers),
            )
            new = self._deduplicate(pubscholar_papers, seen)
            all_papers.extend(new)
            status = "ok" if new else "empty_result"
            self._record_source_status("P0.5-PubScholar", status, len(new))
            print(f"  [P0.5] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
        except Exception as e:
            self._record_source_status("P0.5-PubScholar", "failed", 0, str(e))
            print(f"  [P0.5] PubScholar 失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P0.6: OpenAlex API ===
        print(f"\n[P0.6] OpenAlex API 回退 (还需 {target - len(all_papers)} 篇)...")
        try:
            openalex_papers = self._fetch_openalex_papers(
                keyword,
                plan,
                target - len(all_papers),
            )
            new = self._deduplicate(openalex_papers, seen)
            all_papers.extend(new)
            status = "ok" if new else "empty_result"
            self._record_source_status("P0.6-OpenAlex", status, len(new))
            print(f"  [P0.6] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
        except Exception as e:
            self._record_source_status("P0.6-OpenAlex", "failed", 0, str(e))
            print(f"  [P0.6] OpenAlex 失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P1: Selenium 关键词扩搜补充（已禁用）===
        if "P1" not in self.DISABLED_CHANNELS and \
                self.cnki_keyword_available and len(all_papers) < target:
            print(f"\n[P1] Selenium 扩搜补充 (还需 "
                  f"{target - len(all_papers)} 篇)...")
            try:
                p1 = self.fetch_cnki_expansion(
                    keyword,
                    target_count=target - len(all_papers),
                    headless=self.headless
                )
                new = self._deduplicate(p1, seen)
                all_papers.extend(new)
                print(f"  [P1] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
            except Exception as e:
                print(f"  [P1] Selenium 扩搜失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P2: CNKI 增强版补充（已禁用）===
        if "P2" not in self.DISABLED_CHANNELS and \
                self.cnki_enhanced_available and len(all_papers) < target:
            remaining = target - len(all_papers)
            print(f"\n[P2] CNKI 增强版补充 (还需 {remaining} 篇)...")
            try:
                # 使用扩展关键词搜索
                search_kws = self._get_expanded_keywords(keyword, query_plan=plan)
                for kw in search_kws[:3]:
                    if len(all_papers) >= target:
                        break
                    p2 = self.fetch_cnki_enhanced(
                        kw, remaining,
                        save=False, headless=self.headless
                    )
                    new = self._deduplicate(p2, seen)
                    all_papers.extend(new)
                    remaining = target - len(all_papers)
                print(f"  [P2] 累计 {len(all_papers)} 篇")
            except Exception as e:
                print(f"  [P2] 增强版失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P3: 机构登录同心圆扩搜（v2.0 一次登录多关键词） ===
        if self.cnki_institutional_available and len(all_papers) < target:
            remaining = target - len(all_papers)
            print(f"\n[P3] 机构登录扩搜 (还需 {remaining} 篇)...")
            try:
                if hasattr(self, "fetch_institutional_expansion_status"):
                    payload = self.fetch_institutional_expansion_status(
                        topic=keyword,
                        target_count=remaining,
                        headless=self.headless,
                        query_plan=plan,
                    )
                    p3 = payload.get("results", [])
                    p3_status = payload.get("status", {}) or {}
                else:
                    p3 = self.fetch_institutional_expansion(
                        topic=keyword,
                        target_count=remaining,
                        headless=self.headless,
                        query_plan=plan,
                    )
                    p3_status = {}
                new = self._deduplicate(p3, seen)
                all_papers.extend(new)
                status_text = p3_status.get("status", "ok" if p3 else "empty_result")
                detail = p3_status.get("message", "")
                self._record_source_status(
                    "P3-CNKI机构",
                    status_text,
                    len(new),
                    detail,
                    {"raw_status": p3_status} if p3_status else None,
                )
                print(f"  [P3] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
            except Exception as e:
                print(f"  [P3] 机构登录失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P4: Bing 站内检索兜底（CNKI/万方）===
        if "P4" not in self.DISABLED_CHANNELS and \
                self.multi_source_available and len(all_papers) < target:
            remaining = target - len(all_papers)
            print(f"\n[P4] Bing 站内检索兜底 (还需 {remaining} 篇)...")
            try:
                search_kws = self._get_expanded_keywords(keyword, query_plan=plan)
                for kw in search_kws[:2]:
                    if len(all_papers) >= target:
                        break
                    p4 = self.multi_source_fetcher.fetch(
                        topic=kw,
                        count=remaining,
                        major=major,
                        query_plan=plan,
                    )
                    new = self._deduplicate(p4, seen)
                    all_papers.extend(new)
                    fetch_status = getattr(self.multi_source_fetcher, "last_fetch_status", {}) or {}
                    status_text = fetch_status.get("status", "unknown")
                    detail = fetch_status.get("message", "")
                    self._record_source_status(
                        f"P4-BingRSS:{kw[:24]}",
                        status_text,
                        len(new),
                        detail,
                        {"raw_status": fetch_status},
                    )
                    print(f"  [P4] {kw[:24]} -> {status_text}，新增 {len(new)} 篇")
                    remaining = target - len(all_papers)
                print(f"  [P4] 累计 {len(all_papers)} 篇")
            except Exception as e:
                print(f"  [P4] Bing 站内检索失败: {e}")

        if len(all_papers) >= target:
            return self._finalize(all_papers, target, keyword, query_plan=plan)

        # === P5: 本地 references 目录 ===
        print(f"\n[P5] 本地 references 目录加载 (还需 {target - len(all_papers)} 篇)...")
        try:
            local_papers = self._load_local_reference_files(
                keyword,
                plan,
                target - len(all_papers),
            )
            new = self._deduplicate(local_papers, seen)
            all_papers.extend(new)
            status = "ok" if new else "empty_result"
            self._record_source_status("P5-LocalReferences", status, len(new))
            print(f"  [P5] 新增 {len(new)} 篇 (累计 {len(all_papers)})")
        except Exception as e:
            self._record_source_status("P5-LocalReferences", "failed", 0, str(e))
            print(f"  [P5] 本地文献加载失败: {e}")

        return self._finalize(all_papers, target, keyword, query_plan=plan)

    def _get_expanded_keywords(
        self,
        topic: str,
        query_plan: Optional[QueryPlan] = None,
    ) -> List[str]:
        """获取扩展关键词列表"""
        if query_plan:
            queries = query_plan.flat_queries()
            if queries:
                return queries
        if self.expander_available:
            return self.keyword_expander.generate_search_strategies(topic)
        # 简单回退：清洗后的题目
        cleaned = re.sub(
            r'[,，、:：;；。.!！?？()（）\[\]【】""\'\'"\s]+', '', topic
        )
        return [cleaned[:12]] if cleaned else [topic[:10]]

    def _finalize(
        self,
        papers: List[Dict[str, Any]],
        target: int,
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> List[Dict[str, Any]]:
        """最终处理：相关性过滤 → 重新编号 → 截断"""
        # 相关性过滤（最后一道防线）
        if topic:
            papers = self._filter_relevant(papers, topic, query_plan=query_plan)

        standardized = [
            self.standardize_reference(ref, topic=topic, query_plan=query_plan)
            for ref in papers
        ]
        validation_result = self.validate_references(
            standardized,
            threshold=min(target, MIN_PAPERS_THRESHOLD),
            topic=topic,
            query_plan=query_plan,
        )
        self.last_validation_result = validation_result

        merged_result = (
            validation_result["qualified"]
            + validation_result["candidates"]
            + validation_result["failed"]
        )
        result = merged_result[:target]
        for i, ref in enumerate(result, 1):
            self._normalize_reference(ref, i)
            if query_plan:
                ref['query_plan_source'] = query_plan.planner_source
        self.last_standardized_references = result

        print(f"\n{'=' * 60}")
        print(f"  [v4.0 结果] 共获取 {len(result)} 篇中文文献")
        print(
            f"  [验证] 合格 {validation_result['qualified_count']} 篇 | "
            f"候选 {len(validation_result['candidates'])} 篇 | "
            f"失败 {len(validation_result['failed'])} 篇"
        )
        if not validation_result["passed"]:
            print(f"  [WARN] {validation_result['recommendation']}")
        print(f"{'=' * 60}")
        self._print_source_status_summary()
        if self.strict_mode and not validation_result["passed"]:
            raise ReferenceValidationError(validation_result)
        return result

    def validate_references(
        self,
        refs: List[Dict[str, Any]],
        threshold: int = 12,
        topic: str = "",
        query_plan: Optional[QueryPlan] = None,
    ) -> Dict[str, Any]:
        """按统一阈值验证文献质量，输出结构化闸门结果。"""
        qualified: List[Dict[str, Any]] = []
        candidates: List[Dict[str, Any]] = []
        failed: List[Dict[str, Any]] = []

        for ref in refs or []:
            standardized = self.standardize_reference(
                ref,
                topic=topic,
                query_plan=query_plan,
            )
            score = int(standardized.get("reliability_score", 0) or 0)
            if score >= 70:
                qualified.append(standardized)
            elif score >= 50:
                candidates.append(standardized)
            else:
                failed.append(standardized)

        qualified_count = len(qualified)
        gap = max(int(threshold) - qualified_count, 0)
        if gap > 0:
            anchors = self._extract_relevance_anchors(topic, query_plan=query_plan)[:5]
            suggestion = "、".join(anchors) if anchors else (topic[:30] or "核心主题词")
            recommendation = (
                f"当前真实文献仅 {qualified_count} 篇，缺口 {gap} 篇，"
                f"建议补充以下关键词检索：{suggestion}"
            )
        else:
            recommendation = "真实文献数量满足阈值要求。"

        return {
            "passed": qualified_count >= int(threshold),
            "qualified_count": qualified_count,
            "qualified": qualified,
            "candidates": candidates,
            "failed": failed,
            "gap": gap,
            "topic_lit_finder_count": sum(1 for ref in refs or [] if ref.get("topic_lit_finder_source")),
            "recommendation": recommendation,
        }

    def _fetch_by_mode(
        self,
        keyword: str,
        limit: int,
        mode: str,
        query_plan: Optional[QueryPlan] = None,
        major: str = "",
        user_references_path: str = "",
        generation_mode: str = "auto",
        use_topic_lit_finder: bool = False,
    ) -> List[Dict[str, Any]]:
        """指定模式直接抓取，并统一进入标准化校验出口。"""
        papers: List[Dict[str, Any]] = []
        effective_generation_mode = _normalize_generation_mode(
            generation_mode,
            default="semi_auto" if user_references_path else "auto",
        )
        if mode == "drission" and self.drission_available:
            papers = self.drission_fetcher.fetch_with_expansion(
                keyword,
                target_count=limit,
                query_plan=query_plan,
            )
        elif mode == "selenium" and self.cnki_keyword_available:
            papers = self.fetch_cnki_expansion(
                keyword,
                target_count=limit,
                headless=self.headless,
            )
        elif mode == "multi" and self.multi_source_available:
            papers = self.multi_source_fetcher.fetch(
                topic=keyword,
                count=limit,
                major=major,
                query_plan=query_plan,
            )
        else:
            print(f"[WARN] 模式 '{mode}' 不可用，回退到 auto")
            return self.fetch_chinese_papers(
                keyword,
                limit,
                mode="auto",
                query_plan=query_plan,
                major=major,
                user_references_path=user_references_path,
                generation_mode=effective_generation_mode,
                use_topic_lit_finder=use_topic_lit_finder,
            )

        if effective_generation_mode == "semi_auto" and user_references_path:
            user_loader = UserReferenceLoader()
            user_papers = [
                self._score_relevance(paper, keyword, query_plan)
                for paper in user_loader.load(user_references_path)
            ]
            papers = user_papers + papers

        return self._finalize(
            papers,
            limit,
            topic=keyword,
            query_plan=query_plan,
        )

    def fetch_english_papers(self, keyword: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        获取英文文献（arXiv）

        Args:
            keyword: 搜索关键词
            limit: 返回结果数量

        Returns:
            list: 文献列表
        """
        if not self.arxiv_available:
            print("❌ arXiv 获取器不可用")
            return []

        try:
            print(f"\n🔍 [arXiv] 搜索: {keyword}")

            if hasattr(self, 'arxiv_fetcher') and hasattr(self.arxiv_fetcher, 'fetch_papers'):
                results = self.arxiv_fetcher.fetch_papers(keyword, limit)
            elif hasattr(self, 'arxiv_module') and hasattr(self.arxiv_module, 'get_papers'):
                results = self.arxiv_module.get_papers(keyword, limit)
            else:
                print("❌ arXiv 获取器接口不兼容")
                return []

            print(f"✅ 找到 {len(results) if results else 0} 篇英文文献")
            return results or []

        except Exception as e:
            print(f"❌ arXiv 搜索失败: {e}")
            return []

    def fetch_all(
        self,
        keyword: str,
        cn_limit: int = 12,
        en_limit: int = 3,
        mode: str = "auto",
        major: str = "",
        generation_mode: str = "auto",
        use_topic_lit_finder: bool = False,
    ) -> Dict[str, Any]:
        """
        同时获取中英文文献

        Args:
            keyword: 搜索关键词
            cn_limit: 中文文献数量（默认12）
            en_limit: 英文文献数量
            mode: 中文获取模式
        """
        print(f"\n{'='*60}")
        print(f"  [v4.0] 开始获取参考文献: {keyword}")
        print(f"  中文: {cn_limit} 篇 | 英文: {en_limit} 篇 | 模式: {mode}")
        print(f"{'='*60}")

        chinese = self.fetch_chinese_papers(
            keyword,
            cn_limit,
            mode,
            major=major,
            generation_mode=generation_mode,
            use_topic_lit_finder=use_topic_lit_finder,
        )
        english = self.fetch_english_papers(keyword, en_limit)

        total = len(chinese) + len(english)

        print(f"\n{'='*60}")
        print(f"  [v4.0] 获取完成: {len(chinese)} 中文 + "
              f"{len(english)} 英文 = {total} 篇")
        print(f"{'='*60}\n")

        return {
            'chinese': chinese,
            'english': english,
            'total': total
        }

    def test_institutional_login(self) -> bool:
        """
        测试机构登录功能

        Returns:
            bool: 登录是否成功
        """
        if not self.cnki_institutional_available:
            print("❌ 机构登录模块不可用")
            return False

        print("\n🔐 测试广东药科大学机构登录...")
        success, message = self.login_to_cnki(headless=False)
        print(f"{'✅' if success else '❌'} {message}")
        return success

    def get_status(self) -> Dict[str, bool]:
        """获取各模块可用状态"""
        return {
            'drission': self.drission_available,
            'cnki_keyword': self.cnki_keyword_available,
            'keyword_expander': self.expander_available,
            'cnki_enhanced': self.cnki_enhanced_available,
            'cnki_institutional': self.cnki_institutional_available,
            'multi_source': self.multi_source_available,
            'arxiv': self.arxiv_available
        }

    def print_status(self):
        """打印模块状态"""
        print("\n[v4.0] 模块状态:")
        status = self.get_status()
        priority_map = {
            'drission': 'DrissionPage CNKI [P0]',
            'cnki_keyword': 'CNKI 关键词扩搜 [P1]',
            'keyword_expander': '关键词扩展引擎',
            'cnki_enhanced': 'CNKI 增强版 [P2]',
            'cnki_institutional': 'CNKI 机构登录/会话复用 [P3]',
            'multi_source': 'Bing 站内检索兜底 [P4]',
            'arxiv': 'arXiv 英文'
        }
        for name, available in status.items():
            icon = "[OK]" if available else "[--]"
            label = priority_map.get(name, name)
            print(f"  {icon} {label}: "
                  f"{'可用' if available else '不可用'}")


# 便捷函数
def get_references(
    keyword: str,
    cn_limit: int = 12,
    en_limit: int = 3,
    mode: str = "auto",
    strict_mode: bool = True,
    major: str = "",
    generation_mode: str = "auto",
    use_topic_lit_finder: bool = False,
) -> Dict[str, Any]:
    """
    便捷函数：获取参考文献 (v4.0 聚合补充)

    Args:
        keyword: 搜索关键词
        cn_limit: 中文文献数量（默认12）
        en_limit: 英文文献数量
        mode: 获取模式 ("auto"/"drission"/"selenium"/"multi")
        strict_mode: 严格模式
    """
    manager = ReferenceManager(strict_mode=strict_mode)
    return manager.fetch_all(
        keyword,
        cn_limit,
        en_limit,
        mode,
        major=major,
        generation_mode=generation_mode,
        use_topic_lit_finder=use_topic_lit_finder,
    )


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("  ReferenceManager v4.0 聚合补充模式 测试")
    print("=" * 60)

    manager = ReferenceManager()
    manager.print_status()

    # 测试搜索
    print("\n" + "=" * 60)
    keyword = "乡村振兴"
    results = manager.fetch_all(keyword, cn_limit=12, en_limit=2)

    print(f"\n[测试结果]:")
    print(f"  中文文献: {len(results['chinese'])} 篇")
    print(f"  英文文献: {len(results['english'])} 篇")
    print(f"  总计: {results['total']} 篇")
