"""
参考文献池构建、去重、引文编译与最终列表生成。

核心原则：
1. 先构建真实文献池，再让正文使用 cite_id。
2. 正文未引用的文献不进入最终参考文献页。
3. 正式流程禁止 AI 凭空补文献。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
import json
import re

from .optional_features import detect_optional_features


CSL_STYLE_FILE = "china-national-standard-gb-t-7714-2015-numeric.csl"


@dataclass
class ReferencePoolEntry:
    """结构化文献池条目。"""

    cite_id: str
    title: str
    authors: str
    year: str
    journal: str
    source: str
    abstract_snippet: str = ""
    doi: str = ""
    url: str = ""
    formatted: str = ""
    normalized_title: str = ""
    signature: str = ""
    reliability_score: int = 0
    metadata: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "cite_id": self.cite_id,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "journal": self.journal,
            "source": self.source,
            "abstract_snippet": self.abstract_snippet,
            "doi": self.doi,
            "url": self.url,
            "formatted": self.formatted,
            "normalized_title": self.normalized_title,
            "signature": self.signature,
            "reliability_score": self.reliability_score,
            "metadata": self.metadata,
        }


@dataclass
class ReferencePoolBuildResult:
    """文献池构建结果。"""

    pool: List[ReferencePoolEntry]
    duplicate_count: int
    total_count: int
    recent_count: int
    recent_ratio: float
    min_recent_ratio: float
    recent_window: int

    @property
    def passed(self) -> bool:
        return self.recent_ratio >= self.min_recent_ratio

    def to_dict(self) -> Dict[str, object]:
        return {
            "duplicate_count": self.duplicate_count,
            "total_count": self.total_count,
            "recent_count": self.recent_count,
            "recent_ratio": round(self.recent_ratio, 4),
            "min_recent_ratio": self.min_recent_ratio,
            "recent_window": self.recent_window,
            "passed": self.passed,
            "pool": [item.to_dict() for item in self.pool],
        }


def _normalize_title_key(value: str) -> str:
    normalized = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", str(value or "").lower())
    return normalized.strip()


def _normalize_author_key(value: str) -> str:
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", str(value or "").lower()).strip()


def _extract_year(value: str | int | None) -> str:
    if value is None:
        return ""
    matches = re.findall(r"(19\d{2}|20\d{2})", str(value))
    return matches[-1] if matches else ""


def _dedupe_signature(item: Dict[str, object]) -> str:
    doi = re.sub(r"\s+", "", str(item.get("doi", "") or "").lower())
    if doi:
        return f"doi:{doi}"

    title_key = _normalize_title_key(str(item.get("title", "") or ""))
    authors_key = _normalize_author_key(str(item.get("authors", "") or item.get("author", "") or ""))
    year_key = _extract_year(item.get("year", item.get("date", "")))
    if title_key and authors_key and year_key:
        return f"title_author_year:{title_key}:{authors_key}:{year_key}"
    if title_key and year_key:
        return f"title_year:{title_key}:{year_key}"
    return title_key or json.dumps(item, ensure_ascii=False, sort_keys=True)


def _fallback_gbt_reference(entry: ReferencePoolEntry, index: int) -> str:
    journal = entry.journal or entry.source or "未知来源"
    year = entry.year or "n.d."
    authors = entry.authors or "佚名"
    title = entry.title or "未命名文献"
    base = f"[{index}] {authors}. {title}[J]. {journal}, {year}."
    return re.sub(r"\s+", " ", base).strip()


def _load_csl_style_path() -> Optional[Path]:
    candidate = Path(__file__).resolve().parents[2] / "templates" / CSL_STYLE_FILE
    if candidate.exists():
        return candidate
    return None


def _try_citeproc_format(entry: ReferencePoolEntry, index: int) -> str:
    """优先尝试 citeproc + CSL，失败时回退到项目自身格式。"""
    features = detect_optional_features()
    if not features.citeproc:
        return _fallback_gbt_reference(entry, index)

    style_path = _load_csl_style_path()
    if style_path is None:
        return _fallback_gbt_reference(entry, index)

    try:
        from citeproc import CitationStylesStyle, CitationStylesBibliography
        from citeproc import Citation, CitationItem
        from citeproc.source.json import CiteProcJSON
        from citeproc import formatter
    except Exception:
        return _fallback_gbt_reference(entry, index)

    authors = []
    for raw_name in re.split(r"[;,，；、]\s*", entry.authors):
        name = raw_name.strip()
        if not name:
            continue
        authors.append({"literal": name})
    source_type = "article-journal" if (entry.journal or entry.source) else "article"
    bib_source = CiteProcJSON(
        [
            {
                "id": entry.cite_id,
                "type": source_type,
                "title": entry.title,
                "container-title": entry.journal or entry.source,
                "author": authors or [{"literal": "佚名"}],
                "issued": {"date-parts": [[int(entry.year)]]} if entry.year.isdigit() else None,
                "DOI": entry.doi or None,
                "URL": entry.url or None,
            }
        ]
    )
    style = CitationStylesStyle(str(style_path), validate=False)
    bibliography = CitationStylesBibliography(style, bib_source, formatter.plain)
    bibliography.register(Citation([CitationItem(entry.cite_id)]))
    rendered = str(next(iter(bibliography.bibliography()))).strip()
    if not rendered:
        return _fallback_gbt_reference(entry, index)
    return f"[{index}] {rendered}"


def build_reference_pool(
    reference_details: Sequence[Dict[str, object]],
    *,
    recent_years_window: int = 5,
    min_recent_ratio: float = 1.0,
) -> ReferencePoolBuildResult:
    """构建文献池并完成多级去重。"""
    unique_items: List[ReferencePoolEntry] = []
    seen_signatures: set[str] = set()
    duplicate_count = 0
    current_year = datetime.now().year
    recent_start_year = current_year - max(1, int(recent_years_window)) + 1

    for raw in reference_details or []:
        signature = _dedupe_signature(raw)
        if signature in seen_signatures:
            duplicate_count += 1
            continue
        seen_signatures.add(signature)

        entry = ReferencePoolEntry(
            cite_id=f"cite_{len(unique_items) + 1:03d}",
            title=str(raw.get("title", "") or "").strip(),
            authors=str(raw.get("authors", raw.get("author", "")) or "").strip(),
            year=_extract_year(raw.get("year", raw.get("date", ""))),
            journal=str(raw.get("journal", raw.get("source", "")) or "").strip(),
            source=str(raw.get("source", "") or "").strip(),
            abstract_snippet=str(raw.get("abstract_snippet", raw.get("abstract", "")) or "").strip(),
            doi=str(raw.get("doi", "") or "").strip(),
            url=str(raw.get("url", "") or "").strip(),
            formatted=str(raw.get("formatted", "") or "").strip(),
            normalized_title=_normalize_title_key(raw.get("title", "")),
            signature=signature,
            reliability_score=int(raw.get("reliability_score", 0) or 0),
            metadata=dict(raw),
        )
        unique_items.append(entry)

    recent_count = sum(
        1 for item in unique_items if item.year.isdigit() and int(item.year) >= recent_start_year
    )
    total_count = len(unique_items)
    recent_ratio = recent_count / max(1, total_count)
    return ReferencePoolBuildResult(
        pool=unique_items,
        duplicate_count=duplicate_count,
        total_count=total_count,
        recent_count=recent_count,
        recent_ratio=recent_ratio,
        min_recent_ratio=float(min_recent_ratio),
        recent_window=int(recent_years_window),
    )


def compile_citations_in_text(
    text: str,
    reference_pool: Sequence[ReferencePoolEntry],
    *,
    citation_order: Optional[List[str]] = None,
) -> Tuple[str, List[str]]:
    """把正文里的 {cite_xxx} 编译成 [n]。"""
    pool_map = {item.cite_id: item for item in reference_pool or []}
    order = list(citation_order or [])
    compiled = str(text or "")
    used_ids: List[str] = []

    for cite_id in re.findall(r"\{(cite_\d{3})\}", compiled):
        if cite_id not in pool_map:
            continue
        if cite_id not in order:
            order.append(cite_id)
        if cite_id not in used_ids:
            used_ids.append(cite_id)

    for cite_id in order:
        if cite_id not in pool_map:
            continue
        number = order.index(cite_id) + 1
        compiled = compiled.replace(f"{{{cite_id}}}", f"[{number}]")

    compiled = re.sub(r"\{cite_MISSING:[^}]+\}", "", compiled)
    compiled = re.sub(r"\s+\[", "[", compiled)
    compiled = re.sub(r"\n{3,}", "\n\n", compiled)
    return compiled.strip(), order


def compile_reference_list(
    reference_pool: Sequence[ReferencePoolEntry],
    used_citation_ids: Sequence[str],
) -> List[str]:
    """按正文实际引用顺序生成最终参考文献列表。"""
    pool_map = {item.cite_id: item for item in reference_pool or []}
    compiled: List[str] = []
    for index, cite_id in enumerate(used_citation_ids or [], start=1):
        entry = pool_map.get(cite_id)
        if entry is None:
            continue
        if entry.formatted:
            formatted = re.sub(r"^\[\d+\]", f"[{index}]", entry.formatted)
        else:
            formatted = _try_citeproc_format(entry, index)
        compiled.append(formatted)
    return compiled


def extract_used_reference_numbers(text_blocks: Iterable[str]) -> List[int]:
    """从正文中提取 [n] 引用序号。"""
    values: List[int] = []
    for text in text_blocks or []:
        for number in re.findall(r"\[(\d+)\]", str(text or "")):
            parsed = int(number)
            if parsed not in values:
                values.append(parsed)
    return values

def parse_formatted_reference_line(line: str) -> Dict[str, object]:
    """把已有格式化参考文献粗解析成结构化字段，便于去重和重建。"""
    raw_line = re.sub(r"\s+", " ", str(line or "")).strip()
    if not raw_line:
        return {}

    stripped = re.sub(r"^\[\d+\]\s*", "", raw_line).strip()
    year = _extract_year(stripped)
    doi_match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", stripped, re.I)
    url_match = re.search(r"https?://\S+", stripped, re.I)
    type_split = re.split(r"\[[A-Z/]+\]", stripped, maxsplit=1)
    before_type = type_split[0].strip() if type_split else stripped
    after_type = type_split[1].strip() if len(type_split) > 1 else ""

    authors = ""
    title = ""
    journal = ""

    dot_parts = [item.strip() for item in before_type.split(".") if item.strip()]
    if len(dot_parts) >= 2:
        authors = dot_parts[0]
        title = dot_parts[1]
    else:
        cn_parts = [item.strip() for item in re.split(r"[。．]", before_type) if item.strip()]
        if len(cn_parts) >= 2:
            authors = cn_parts[0]
            title = cn_parts[1]
        else:
            title = before_type

    if after_type:
        journal = after_type.split(",")[0].strip()
        if not journal:
            journal = after_type.split("，")[0].strip()

    return {
        "title": title,
        "authors": authors,
        "year": year,
        "journal": journal,
        "source": journal,
        "doi": doi_match.group(0) if doi_match else "",
        "url": url_match.group(0) if url_match else "",
        "formatted": raw_line,
    }

def build_reference_pool_from_formatted_references(
    references: Sequence[str],
    *,
    recent_years_window: int = 5,
    min_recent_ratio: float = 1.0,
) -> ReferencePoolBuildResult:
    """把已有参考文献字符串列表转换为去重后的文献池。"""
    details = [
        parse_formatted_reference_line(item)
        for item in (references or [])
        if str(item or "").strip()
    ]
    return build_reference_pool(
        details,
        recent_years_window=recent_years_window,
        min_recent_ratio=min_recent_ratio,
    )

def normalize_reference_lines(
    references: Sequence[str],
    *,
    recent_years_window: int = 5,
) -> Tuple[List[str], ReferencePoolBuildResult]:
    """对已有参考文献行做规范化、去重和重新编号。"""
    pool_result = build_reference_pool_from_formatted_references(
        references,
        recent_years_window=recent_years_window,
        min_recent_ratio=1.0,
    )
    normalized = compile_reference_list(
        pool_result.pool,
        [item.cite_id for item in pool_result.pool],
    )
    return normalized, pool_result
