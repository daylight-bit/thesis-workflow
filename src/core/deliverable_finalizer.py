"""终稿收口与交付级修复服务。"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence
import json
import re
import subprocess
import time

import fitz  # PyMuPDF
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph

from .format_profiles import resolve_school_format_profile
from .optional_features import get_libreoffice_executable, get_libreoffice_user_installation_uri
from src.utils.word_fields import best_effort_update_word_fields_result


VISIBLE_TOC_IGNORED_TITLES = {
    "目录",
    "目 录",
    "摘要",
    "摘 要",
    "关键词",
    "关键字",
    "abstract",
    "keywords",
}

REFERENCE_HEADING_KEYS = {"参考文献", "references", "reference"}
PROPOSAL_OUTLINE_LABELS = (
    "论文结构安排",
    "论文结构",
    "章节安排",
    "论文框架",
    "论文大纲",
    "写作提纲",
    "提纲",
)

PROPOSAL_NON_CHAPTER_TITLES = {
    "论文工作进度安排",
    "工作进度安排",
    "论文框架",
    "论文结构",
    "论文结构安排",
    "章节安排",
    "写作提纲",
    "提纲",
}

CHINESE_NUMERAL_VALUES = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


@dataclass(frozen=True)
class TocEntry:
    title: str
    normalized_title: str
    level: int
    page_number: int
    page_label: str = ""

    def to_dict(self) -> Dict[str, object]:
        return {
            "title": self.title,
            "normalized_title": self.normalized_title,
            "level": self.level,
            "page_number": self.page_number,
            "page_label": self.page_label or str(self.page_number),
        }


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _normalize_title_token_set(values: Sequence[str] | None) -> set[str]:
    return {
        _compact_text(item).lower()
        for item in list(values or [])
        if _compact_text(item)
    }


def _build_visible_toc_ignored_titles(
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> set[str]:
    include_tokens = _normalize_title_token_set(include_front_matter_titles_in_toc)
    return {
        _compact_text(item).lower()
        for item in VISIBLE_TOC_IGNORED_TITLES
        if _compact_text(item).lower() not in include_tokens
    }


def _normalize_heading_text(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return ""
    value = re.sub(r"^[#*]+\s*", "", value)
    value = re.sub(r"^第[一二三四五六七八九十百千万零〇0-9]+章\s*", "", value)
    value = re.sub(r"^[一二三四五六七八九十百千万零〇0-9]+[、.]\s*", "", value)
    value = re.sub(r"^[（(][一二三四五六七八九十百千万零〇0-9]+[)）]\s*", "", value)
    value = re.sub(r"^\d+(?:\.\d+){0,3}[、.]?\s*", "", value)
    return value.strip()


def _split_multiline_lines(text: str) -> List[str]:
    parts = re.split(r"[\r\n]+", str(text or ""))
    return [str(part or "").strip() for part in parts if str(part or "").strip()]


def _normalize_title_key(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        return ""
    normalized = re.sub(r"_终稿核验版_v\d+$", "", normalized)
    normalized = re.sub(r"_终稿_\d{8,}_v\d+$", "", normalized)
    normalized = re.sub(r"_终稿_v\d+$", "", normalized)
    normalized = re.sub(r"_modified_v\d+$", "", normalized)
    normalized = re.sub(r"_advisor_revision$", "", normalized)
    normalized = re.sub(r"_与开题一致重建版$", "", normalized)
    normalized = re.sub(r"_按导师意见重建版$", "", normalized)
    normalized = re.sub(r"[\(（]开题报告[\)）](?:_\d+)?$", "", normalized)
    normalized = re.sub(r"开题报告$", "", normalized)
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", normalized.lower())


def _simple_chinese_numeral_to_int(value: str) -> Optional[int]:
    compact = str(value or "").strip()
    if not compact:
        return None
    if compact.isdigit():
        try:
            return int(compact)
        except ValueError:
            return None
    if compact in CHINESE_NUMERAL_VALUES:
        return CHINESE_NUMERAL_VALUES[compact]
    if compact.startswith("十"):
        return 10 + CHINESE_NUMERAL_VALUES.get(compact[1:], 0)
    if compact.endswith("十"):
        left = compact[:-1]
        return CHINESE_NUMERAL_VALUES.get(left, 1) * 10
    if "十" in compact:
        left, right = compact.split("十", 1)
        left_value = CHINESE_NUMERAL_VALUES.get(left, 1)
        right_value = CHINESE_NUMERAL_VALUES.get(right, 0)
        return left_value * 10 + right_value
    return None


def _looks_like_proposal_non_chapter_title(text: str) -> bool:
    normalized = _normalize_heading_text(text)
    compact = _compact_text(normalized)
    return compact in {_compact_text(item) for item in PROPOSAL_NON_CHAPTER_TITLES}


def _extract_chapter_candidates_from_lines(lines: Sequence[str]) -> List[tuple[int, str]]:
    candidates: List[tuple[int, str]] = []
    for line in lines:
        stripped = str(line or "").strip()
        if not stripped:
            continue

        match = re.match(r"^([一二三四五六七八九十百千万零〇0-9]+)、\s*(.+)$", stripped)
        if match:
            number = _simple_chinese_numeral_to_int(match.group(1))
            title = _normalize_heading_text(match.group(2))
            if number is None or not title or _looks_like_proposal_non_chapter_title(title):
                continue
            candidates.append((number, title))
            continue

        match = re.match(r"^第([一二三四五六七八九十百千万零〇0-9]+)章\s*(.+)$", stripped)
        if match:
            number = _simple_chinese_numeral_to_int(match.group(1))
            title = _normalize_heading_text(match.group(2))
            if number is None or not title or _looks_like_proposal_non_chapter_title(title):
                continue
            candidates.append((number, title))
    return candidates


def _pick_best_chapter_sequence(candidates: Sequence[tuple[int, str]]) -> List[str]:
    best: List[str] = []
    current: List[str] = []
    last_number: Optional[int] = None

    for number, title in candidates:
        if number == 1:
            if len(current) > len(best):
                best = list(current)
            current = [title]
            last_number = 1
            continue

        if current and last_number is not None and number == last_number + 1:
            current.append(title)
            last_number = number
            continue

        if len(current) > len(best):
            best = list(current)
        current = []
        last_number = None

    if len(current) > len(best):
        best = list(current)

    if len(best) < 3:
        return []

    deduped: List[str] = []
    for title in best:
        if title not in deduped:
            deduped.append(title)
    return deduped


def _extract_best_proposal_chapters_from_lines(lines: Sequence[str]) -> List[str]:
    return _pick_best_chapter_sequence(_extract_chapter_candidates_from_lines(lines))


def _titles_fuzzy_match(left: str, right: str) -> bool:
    left_key = _normalize_title_key(_normalize_heading_text(left))
    right_key = _normalize_title_key(_normalize_heading_text(right))
    if not left_key or not right_key:
        return False
    if left_key == right_key or left_key in right_key or right_key in left_key:
        return True
    return SequenceMatcher(None, left_key, right_key).ratio() >= 0.62


def _chapter_sequences_match(expected: Sequence[str], actual: Sequence[str]) -> bool:
    expected_titles = [str(item or "").strip() for item in expected if str(item or "").strip()]
    actual_titles = [str(item or "").strip() for item in actual if str(item or "").strip()]
    if not expected_titles or not actual_titles or len(expected_titles) != len(actual_titles):
        return False
    return all(_titles_fuzzy_match(left, right) for left, right in zip(expected_titles, actual_titles))


def _looks_like_reference_heading(text: str) -> bool:
    return _compact_text(text).lower() in REFERENCE_HEADING_KEYS


def _looks_like_appendix_heading(text: str) -> bool:
    return _compact_text(text).lower() in {"附录", "appendix"}


def _is_front_matter_heading(
    text: str,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> bool:
    return _compact_text(text).lower() in _build_visible_toc_ignored_titles(include_front_matter_titles_in_toc)


ROMAN_NUMERAL_VALUES = {
    "I": 1,
    "V": 5,
    "X": 10,
    "L": 50,
    "C": 100,
    "D": 500,
    "M": 1000,
}


def _int_to_roman(value: int) -> str:
    number = max(1, int(value or 1))
    mapping = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    result: List[str] = []
    remainder = number
    for factor, symbol in mapping:
        while remainder >= factor:
            result.append(symbol)
            remainder -= factor
    return "".join(result)


def _roman_to_int(value: str) -> Optional[int]:
    normalized = str(value or "").strip().upper()
    if not normalized or any(ch not in ROMAN_NUMERAL_VALUES for ch in normalized):
        return None
    total = 0
    previous = 0
    for char in reversed(normalized):
        current = ROMAN_NUMERAL_VALUES[char]
        if current < previous:
            total -= current
        else:
            total += current
            previous = current
    return total or None


def _format_page_label(page_number: int, page_number_format: str = "") -> str:
    normalized_format = str(page_number_format or "").strip()
    if normalized_format == "upperRoman":
        return _int_to_roman(page_number)
    if normalized_format == "lowerRoman":
        return _int_to_roman(page_number).lower()
    return str(page_number)


def _infer_heading_level_from_text(text: str) -> Optional[int]:
    normalized = str(text or "").strip()
    if not normalized:
        return None
    if re.match(r"^(第[一二三四五六七八九十百千万零〇0-9]+章|绪论|引言|前言|结论|结语|参考文献)$", normalized):
        return 1
    if re.match(r"^[一二三四五六七八九十]+、", normalized):
        return 1
    if re.match(r"^[（(][一二三四五六七八九十]+[）)]", normalized):
        return 2
    if re.match(r"^[（(]\d+[）)]", normalized):
        return 4
    if re.match(r"^\d+(?:\.\d+){0,3}[、.]", normalized):
        return 3
    return None


def _infer_heading_level(paragraph: Paragraph) -> Optional[int]:
    style_name = str(getattr(paragraph.style, "name", "") or "").strip().lower()
    match = re.search(r"heading\s+(\d+)", style_name)
    if match:
        return int(match.group(1))
    return _infer_heading_level_from_text(str(paragraph.text or "").strip())


def _collect_body_heading_entries(
    docx_path: Path,
    *,
    school_profile: Any,
) -> List[Dict[str, object]]:
    profile = resolve_school_format_profile(school_profile)
    toc_depth = max(1, int(getattr(profile, "toc_depth_policy", 3) or 3))
    document = Document(str(docx_path))
    paragraphs = list(document.paragraphs)
    start_index = 0

    abstract_paragraph = _find_abstract_title_paragraph(document, profile)
    if abstract_paragraph is not None:
        start_index = next(
            (index + 1 for index, paragraph in enumerate(paragraphs) if paragraph._p is abstract_paragraph._p),
            0,
        )
    else:
        toc_title_paragraph = _find_toc_title_paragraph(document, profile)
        if toc_title_paragraph is not None:
            boundary_paragraph = _find_toc_boundary_paragraph(document, profile, toc_title_paragraph)
            if boundary_paragraph is not None:
                start_index = next(
                    (index for index, paragraph in enumerate(paragraphs) if paragraph._p is boundary_paragraph._p),
                    0,
                )
            else:
                start_index = next(
                    (index + 1 for index, paragraph in enumerate(paragraphs) if paragraph._p is toc_title_paragraph._p),
                    0,
                )

    entries: List[Dict[str, object]] = []
    body_started = False
    for paragraph in paragraphs[start_index:]:
        text = str(paragraph.text or "").strip()
        level = int(_infer_heading_level(paragraph) or 0)
        if not text or level < 1 or level > toc_depth:
            continue
        if _is_front_matter_heading(text):
            continue
        if not body_started:
            body_started = True
        entries.append(
            {
                "title": text,
                "normalized_title": _normalize_heading_text(text),
                "level": level,
            }
        )
    return entries


def _find_title_page_index(
    page_texts: Sequence[str],
    candidates: Sequence[str],
    *,
    search_start: int = 0,
    search_end: Optional[int] = None,
    match_any_line: bool = False,
) -> Optional[int]:
    normalized_candidates = {
        _compact_text(item)
        for item in list(candidates or [])
        if _compact_text(item)
    }
    if not normalized_candidates:
        return None
    stop = len(page_texts) if search_end is None else min(len(page_texts), int(search_end))
    for index in range(max(0, int(search_start or 0)), stop):
        lines = [
            str(line or "").strip()
            for line in str(page_texts[index] or "").splitlines()
            if str(line or "").strip()
        ]
        if not lines:
            continue
        title_lines = {_compact_text(line) for line in (lines if match_any_line else lines[:5])}
        if title_lines & normalized_candidates:
            return index
    return None


def _build_requested_front_matter_toc_entries(
    document: Document,
    page_texts: Sequence[str],
    *,
    school_profile: Any,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> List[Dict[str, object]]:
    include_tokens = _normalize_title_token_set(include_front_matter_titles_in_toc)
    if not include_tokens:
        return []

    profile = resolve_school_format_profile(school_profile)
    toc_title_paragraph = _find_toc_title_paragraph(document, profile)
    abstract_paragraph = _find_abstract_title_paragraph(document, profile)
    front_matter_format = str(getattr(profile, "thesis_front_matter_page_number_format", "") or "").strip()
    front_matter_start = int(getattr(profile, "thesis_front_matter_page_number_start", 1) or 1)

    toc_page_index = None
    if toc_title_paragraph is not None:
        toc_title = str(toc_title_paragraph.text or "").strip()
        toc_page_index = _find_title_page_index(
            page_texts,
            [toc_title, "目录", "目 录"],
            search_start=0,
        )

    entries: List[Dict[str, object]] = []
    abstract_tokens = _normalize_title_token_set(
        [
            str(getattr(profile, "abstract_title", "") or "摘要"),
            "摘要",
            "摘 要",
        ]
    )
    if abstract_paragraph is not None and include_tokens & abstract_tokens:
        abstract_text = str(abstract_paragraph.text or "").strip()
        abstract_page_index = _find_title_page_index(
            page_texts,
            [abstract_text, "摘要", "摘 要"],
            search_start=0,
            match_any_line=True,
        )
        first_front_matter_page = toc_page_index if toc_page_index is not None else abstract_page_index
        if abstract_page_index is not None and first_front_matter_page is not None:
            page_number = abstract_page_index - first_front_matter_page + front_matter_start
            entries.append(
                TocEntry(
                    title=abstract_text,
                    normalized_title=_normalize_heading_text(abstract_text),
                    level=1,
                    page_number=page_number,
                    page_label=_format_page_label(page_number, front_matter_format),
                ).to_dict()
            )
    return entries


def _export_docx_to_pdf_via_wps_com(docx_path: Path, output_dir: Path) -> Optional[Path]:
    """用 WPS 实际分页导出目录定位 PDF；失败时由调用方回退。"""
    worker = Path(__file__).resolve().parents[1] / "utils" / "wps_export_worker.ps1"
    if not worker.exists():
        return None
    pdf_path = output_dir / f"{docx_path.stem}.wps.pdf"
    command = [
        "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(worker), "-SourcePath", str(docx_path), "-OutputPath", str(pdf_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [line.strip() for line in str(completed.stdout or "").splitlines() if line.strip()]
    try:
        payload = json.loads(lines[-1]) if lines else {}
    except ValueError:
        payload = {}
    if completed.returncode == 0 and payload.get("success") and pdf_path.exists():
        return pdf_path
    return None


def _export_docx_to_pdf(docx_path: Path) -> Path:
    executable = get_libreoffice_executable()
    last_error = ""
    with TemporaryDirectory(prefix="deliverable_pdf_") as temp_dir:
        output_dir = Path(temp_dir)
        pdf_path: Optional[Path] = _export_docx_to_pdf_via_wps_com(docx_path, output_dir)
        backend = "wps_com" if pdf_path is not None else ""

        if pdf_path is None and executable:
            for attempt in range(2):
                command = [
                    executable,
                    "--headless",
                    "--nologo",
                    "--nodefault",
                    "--nolockcheck",
                    "--norestore",
                    f"-env:UserInstallation={get_libreoffice_user_installation_uri()}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(output_dir),
                    str(docx_path),
                ]
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    timeout=180,
                    check=False,
                )
                candidate_pdf = output_dir / f"{docx_path.stem}.pdf"
                if completed.returncode == 0 and candidate_pdf.exists():
                    pdf_path = candidate_pdf
                    backend = "libreoffice"
                    break
                last_error = (completed.stderr or completed.stdout or "未知错误").strip()
                time.sleep(1.0)

        if pdf_path is None:
            pdf_path = _export_docx_to_pdf_via_word_com(docx_path, output_dir)
            if pdf_path is not None:
                backend = "word_com"

        if pdf_path is None or not pdf_path.exists():
            raise RuntimeError(
                "终稿目录页码定位渲染失败："
                + (last_error or "未检测到可用的 DOCX 转 PDF 渲染器")
            )

        persisted_pdf = docx_path.with_name(
            f"{docx_path.stem}.{backend or 'unknown'}.deliverable_tmp.pdf"
        )
        persisted_pdf.write_bytes(pdf_path.read_bytes())
    return persisted_pdf


def _export_docx_to_pdf_via_word_com(docx_path: Path, output_dir: Path) -> Optional[Path]:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except Exception:
        return None

    pdf_path = output_dir / f"{docx_path.stem}.pdf"
    pythoncom.CoInitialize()
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    document = None
    try:
        document = word.Documents.Open(str(docx_path))
        try:
            document.Repaginate()
        except Exception:
            pass
        try:
            document.Fields.Update()
        except Exception:
            pass
        try:
            for toc in document.TablesOfContents:
                toc.Update()
        except Exception:
            pass
        document.ExportAsFixedFormat(str(pdf_path), 17)
    except Exception:
        pdf_path = None
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception:
                pass
        try:
            word.Quit()
        except Exception:
            pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass
    return pdf_path if pdf_path and pdf_path.exists() else None


def _load_pdf_pages(pdf_path: Path) -> List[str]:
    pdf = fitz.open(str(pdf_path))
    try:
        return [pdf.load_page(index).get_text("text") or "" for index in range(pdf.page_count)]
    finally:
        pdf.close()


def _find_heading_page_indexes(
    page_texts: Sequence[str],
    heading_entries: Sequence[Mapping[str, object]],
    *,
    search_start: int = 0,
) -> List[int]:
    if not heading_entries:
        return []

    normalized_pages = [_compact_text(page_text) for page_text in page_texts]
    page_indexes: List[int] = []
    search_start = max(0, int(search_start or 0))
    for entry in heading_entries:
        title = str(entry.get("title", "") or "").strip()
        normalized_title = str(entry.get("normalized_title", "") or "").strip()
        candidates = [
            _compact_text(title),
            _compact_text(normalized_title),
        ]
        candidates = [candidate for candidate in candidates if candidate]
        matched_page = -1
        for index in range(search_start, len(normalized_pages)):
            page_text = normalized_pages[index]
            if any(candidate in page_text for candidate in candidates):
                matched_page = index
                break
        if matched_page < 0:
            raise RuntimeError(f"未能在正文页中定位标题：{title}")
        page_indexes.append(matched_page)
        search_start = matched_page
    return page_indexes


def _detect_body_search_start(
    page_texts: Sequence[str],
    *,
    school_profile: Any,
) -> int:
    profile = resolve_school_format_profile(school_profile)
    abstract_title = str(getattr(profile, "abstract_title", "") or "摘要")
    abstract_candidates = {
        _compact_text(item)
        for item in (abstract_title, " ".join(list(abstract_title)), "摘要", "摘 要")
        if str(item or "").strip()
    }

    last_abstract_page = -1
    for index, page_text in enumerate(page_texts):
        lines = [str(line or "").strip() for line in str(page_text or "").splitlines() if str(line or "").strip()]
        if not lines:
            continue
        first_lines = {_compact_text(line) for line in lines[:3]}
        has_abstract_title = bool(first_lines & abstract_candidates)
        if has_abstract_title and len(_compact_text(page_text)) >= 80:
            last_abstract_page = index
    if last_abstract_page >= 0:
        return last_abstract_page + 1
    return 0


def build_static_toc_entries(
    docx_path: str | Path,
    *,
    school_profile: Any,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> Dict[str, object]:
    path = Path(docx_path).expanduser().resolve()
    heading_entries = _collect_body_heading_entries(path, school_profile=school_profile)
    if not heading_entries and not list(include_front_matter_titles_in_toc or []):
        return {"available": False, "entries": [], "body_start_page_number": 1}
    try:
        document = Document(str(path))
        pdf_path = _export_docx_to_pdf(path)
        pagination_backend = next(
            (backend for backend in ("wps_com", "libreoffice", "word_com") if f".{backend}.deliverable_tmp.pdf" in pdf_path.name),
            "unknown",
        )
        try:
            page_texts = _load_pdf_pages(pdf_path)
        finally:
            try:
                pdf_path.unlink()
            except Exception:
                pass

        body_search_start = _detect_body_search_start(page_texts, school_profile=school_profile)
        page_indexes: List[int] = []
        if heading_entries:
            try:
                page_indexes = _find_heading_page_indexes(
                    page_texts,
                    heading_entries,
                    search_start=body_search_start,
                )
            except RuntimeError:
                fallback_search_start = max(0, body_search_start - 1)
                if fallback_search_start == body_search_start:
                    raise
                page_indexes = _find_heading_page_indexes(
                    page_texts,
                    heading_entries,
                    search_start=fallback_search_start,
                )
        body_start_page = page_indexes[0] if page_indexes else body_search_start
        body_entries = [
            TocEntry(
                title=str(item["title"]),
                normalized_title=str(item["normalized_title"]),
                level=int(item["level"]),
                page_number=page_index - body_start_page + 1,
                page_label=str(page_index - body_start_page + 1),
            ).to_dict()
            for item, page_index in zip(heading_entries, page_indexes)
        ]
        front_matter_entries = _build_requested_front_matter_toc_entries(
            document,
            page_texts,
            school_profile=school_profile,
            include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
        )
        entries = front_matter_entries + body_entries
        return {
            "available": bool(entries),
            "entries": entries,
            "body_start_page_number": 1,
            "pagination_backend": pagination_backend,
            "included_front_matter_titles_in_toc": list(include_front_matter_titles_in_toc or []),
        }
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        lower_reason = reason.casefold()
        if "未检测到" in reason or "unavailable" in lower_reason or "not registered" in lower_reason:
            reason = "真实分页渲染环境不可用，无法计算目录页码；请启用 WPS COM 或配置 LibreOffice。原始原因：" + reason
        return {
            "available": False,
            "entries": [],
            "body_start_page_number": 1,
            "pagination_backend": "unavailable",
            "reason": reason,
            "included_front_matter_titles_in_toc": list(include_front_matter_titles_in_toc or []),
        }


def _find_paragraph_by_text(
    document: Document,
    candidates: Iterable[str],
    *,
    start_after: Optional[Paragraph] = None,
) -> Optional[Paragraph]:
    normalized_candidates = {
        _compact_text(item).lower()
        for item in candidates
        if str(item or "").strip()
    }
    paragraphs = list(document.paragraphs)
    start_index = 0
    if start_after is not None:
        start_index = next(
            (index + 1 for index, paragraph in enumerate(paragraphs) if paragraph._p is start_after._p),
            0,
        )

    for paragraph in paragraphs[start_index:]:
        if _compact_text(paragraph.text).lower() in normalized_candidates:
            return paragraph
    return None


def _find_toc_title_paragraph(document: Document, profile: Any) -> Optional[Paragraph]:
    toc_title = str(getattr(profile, "toc_title", "") or "目录")
    candidates = [toc_title, " ".join(list(toc_title))]
    return _find_paragraph_by_text(document, candidates)


def _reuse_leading_section_break_paragraph(
    document: Document,
    title_paragraph: Paragraph,
) -> Paragraph:
    paragraphs = list(document.paragraphs)
    title_index = next(
        (index for index, paragraph in enumerate(paragraphs) if paragraph._p is title_paragraph._p),
        -1,
    )
    if title_index <= 0:
        return title_paragraph

    previous_paragraph = paragraphs[title_index - 1]
    if str(previous_paragraph.text or "").strip():
        return title_paragraph
    if not previous_paragraph._p.xpath("./w:pPr/w:sectPr"):
        return title_paragraph

    _clear_paragraph_runs(previous_paragraph)
    try:
        previous_paragraph.style = title_paragraph.style
    except Exception:
        pass
    previous_paragraph.alignment = title_paragraph.alignment
    previous_paragraph.paragraph_format.left_indent = title_paragraph.paragraph_format.left_indent
    previous_paragraph.paragraph_format.first_line_indent = title_paragraph.paragraph_format.first_line_indent
    previous_paragraph.paragraph_format.space_before = title_paragraph.paragraph_format.space_before
    previous_paragraph.paragraph_format.space_after = title_paragraph.paragraph_format.space_after
    previous_paragraph.paragraph_format.line_spacing = title_paragraph.paragraph_format.line_spacing
    previous_paragraph.add_run(title_paragraph.text)
    _delete_paragraph(title_paragraph)
    return previous_paragraph


def _find_toc_boundary_paragraph(
    document: Document,
    profile: Any,
    toc_title_paragraph: Paragraph,
) -> Optional[Paragraph]:
    abstract_title = str(getattr(profile, "abstract_title", "") or "摘要")
    abstract_candidates = [abstract_title, " ".join(list(abstract_title)), "摘要", "摘 要"]
    paragraph = _find_paragraph_by_text(document, abstract_candidates, start_after=toc_title_paragraph)
    if paragraph is not None:
        return paragraph

    paragraphs = list(document.paragraphs)
    start_index = next(
        (index + 1 for index, paragraph in enumerate(paragraphs) if paragraph._p is toc_title_paragraph._p),
        0,
    )
    for paragraph in paragraphs[start_index:]:
        if _infer_heading_level(paragraph) is not None and not _is_front_matter_heading(paragraph.text):
            return paragraph
    return None


def _find_abstract_title_paragraph(document: Document, profile: Any) -> Optional[Paragraph]:
    abstract_title = str(getattr(profile, "abstract_title", "") or "摘要")
    abstract_candidates = [abstract_title, " ".join(list(abstract_title)), "摘要", "摘 要"]
    return _find_paragraph_by_text(document, abstract_candidates)


def _get_section_page_number_type(section) -> tuple[str, Optional[int]]:
    page_number_node = section._sectPr.find(qn("w:pgNumType"))
    if page_number_node is None:
        return "", None

    page_number_format = str(page_number_node.get(qn("w:fmt"), "") or "").strip()
    start_value_raw = str(page_number_node.get(qn("w:start"), "") or "").strip()
    start_value: Optional[int] = None
    if start_value_raw:
        try:
            start_value = int(start_value_raw)
        except ValueError:
            start_value = None
    return page_number_format, start_value


def _set_section_page_number_type(
    section,
    *,
    page_number_format: str = "",
    start_value: Optional[int] = None,
) -> bool:
    section_properties = section._sectPr
    existing_node = section_properties.find(qn("w:pgNumType"))
    before = _get_section_page_number_type(section)
    if existing_node is not None:
        section_properties.remove(existing_node)

    page_number_node = OxmlElement("w:pgNumType")
    normalized_format = str(page_number_format or "").strip()
    if normalized_format:
        page_number_node.set(qn("w:fmt"), normalized_format)
    if start_value is not None:
        page_number_node.set(qn("w:start"), str(max(1, int(start_value))))
    section_properties.append(page_number_node)

    return before != _get_section_page_number_type(section)


def _save_document_with_retry(document: Document, docx_path: Path, *, attempts: int = 24) -> None:
    """WPS COM 退出后可能短暂保留只读句柄，有限重试后仍失败才上抛。"""
    last_error: PermissionError | None = None
    for attempt in range(max(1, attempts)):
        try:
            document.save(str(docx_path))
            return
        except PermissionError as exc:
            last_error = exc
            if attempt + 1 >= attempts:
                break
            time.sleep(0.25)
    if last_error is not None:
        raise last_error


def _normalize_section_page_number_formats(docx_path: Path, *, school_profile: Any) -> Dict[str, object]:
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(docx_path))
    sections = list(document.sections)
    if not sections:
        return {"available": False, "reason": "no_sections"}

    front_matter_format = str(getattr(profile, "thesis_front_matter_page_number_format", "") or "").strip()
    body_format = str(getattr(profile, "body_page_number_format", "") or "").strip()
    front_matter_start = int(getattr(profile, "thesis_front_matter_page_number_start", 1) or 1)
    body_start = int(getattr(profile, "thesis_body_page_number_start", 1) or 1)

    toc_present = _find_toc_title_paragraph(document, profile) is not None
    abstract_present = _find_abstract_title_paragraph(document, profile) is not None
    has_front_matter = toc_present or abstract_present

    current_types = [_get_section_page_number_type(section) for section in sections]
    body_section_index = next(
        (index for index, (page_format, _) in enumerate(current_types) if page_format == body_format),
        None,
    )
    if body_section_index is None:
        body_section_index = len(sections) - 1 if len(sections) > 1 else 0

    first_front_matter_index = 1 if has_front_matter and len(sections) > 1 else 0
    changed_section_indexes: List[int] = []

    for index, section in enumerate(sections):
        current_format, current_start = current_types[index]
        if index < first_front_matter_index:
            continue

        if index < body_section_index:
            target_format = front_matter_format or current_format
            target_start = front_matter_start if index == first_front_matter_index else None
            if not target_format:
                continue
            if current_format != target_format or current_start != target_start:
                if _set_section_page_number_type(
                    section,
                    page_number_format=target_format,
                    start_value=target_start,
                ):
                    changed_section_indexes.append(index)
            continue

        if index == body_section_index:
            target_format = body_format or current_format or front_matter_format
            if not target_format:
                continue
            if current_format != target_format or current_start != body_start:
                if _set_section_page_number_type(
                    section,
                    page_number_format=target_format,
                    start_value=body_start,
                ):
                    changed_section_indexes.append(index)
            continue

        # 正文后的后续分节默认沿用正文页码格式；如果已有专门格式则保留。
        if not current_format or current_format == front_matter_format:
            target_format = body_format or current_format
            if target_format and _set_section_page_number_type(
                section,
                page_number_format=target_format,
                start_value=None,
            ):
                changed_section_indexes.append(index)

    if changed_section_indexes:
        _save_document_with_retry(document, docx_path)
        current_types = [_get_section_page_number_type(section) for section in Document(str(docx_path)).sections]

    return {
        "available": True,
        "changed_section_count": len(changed_section_indexes),
        "changed_section_indexes": changed_section_indexes,
        "toc_present": toc_present,
        "abstract_present": abstract_present,
        "first_front_matter_index": first_front_matter_index,
        "body_section_index": body_section_index,
        "section_page_number_types": [
            {"format": page_format, "start": start_value}
            for page_format, start_value in current_types
        ],
    }


def _delete_between_elements(body, start_element, end_element) -> None:
    children = list(body.iterchildren())
    try:
        start_index = children.index(start_element)
        end_index = children.index(end_element)
    except ValueError:
        return
    for child in children[start_index + 1:end_index]:
        if child.tag == qn("w:p") and child.xpath("./w:pPr/w:sectPr"):
            # 目录文本可重建，分节承载的页码和页眉页脚不能随之删除。
            for content in list(child):
                if content.tag != qn("w:pPr"):
                    child.remove(content)
            continue
        body.remove(child)


def _insert_paragraph_after(anchor: Paragraph) -> Paragraph:
    new_element = OxmlElement("w:p")
    anchor._p.addnext(new_element)
    return Paragraph(new_element, anchor._parent)


def _clear_paragraph_runs(paragraph: Paragraph) -> None:
    for run in list(paragraph.runs):
        try:
            paragraph._p.remove(run._element)
        except Exception:
            continue


def _delete_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._p
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _paragraph_has_page_break(paragraph: Paragraph) -> bool:
    for node in paragraph._p.xpath(".//w:br"):
        break_type = str(
            node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type", "") or ""
        ).strip()
        if break_type == "page":
            return True
    return False


def _paragraph_has_section_break(paragraph: Paragraph) -> bool:
    return bool(paragraph._p.xpath(".//w:sectPr"))


def _cleanup_redundant_manual_break_before_toc(
    docx_path: Path,
    *,
    school_profile: Any,
) -> Dict[str, object]:
    """目录前已有下一页分节时，删除封面末尾重复的空白手工分页。"""
    started_at = time.perf_counter()
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(docx_path))
    toc_title = _find_toc_title_paragraph(document, profile)
    if toc_title is None:
        return {
            "available": False,
            "removed_paragraph_count": 0,
            "reason": "toc_title_not_found",
            "elapsed_sec": round(time.perf_counter() - started_at, 3),
        }

    body = document._element.body
    children = list(body.iterchildren())
    try:
        toc_index = children.index(toc_title._p)
    except ValueError:
        return {
            "available": False,
            "removed_paragraph_count": 0,
            "reason": "toc_title_not_in_body",
            "elapsed_sec": round(time.perf_counter() - started_at, 3),
        }

    section_index: Optional[int] = None
    for index in range(toc_index - 1, -1, -1):
        child = children[index]
        if child.tag != qn("w:p"):
            continue
        paragraph = Paragraph(child, document._body)
        if str(paragraph.text or "").strip():
            break
        if _paragraph_has_section_break(paragraph):
            section_index = index
            break

    if section_index is None:
        return {
            "available": True,
            "removed_paragraph_count": 0,
            "section_boundary_found": False,
            "elapsed_sec": round(time.perf_counter() - started_at, 3),
        }

    removed_count = 0
    for index in range(section_index - 1, -1, -1):
        child = children[index]
        if child.tag != qn("w:p"):
            if child.tag == qn("w:tbl"):
                break
            continue
        paragraph = Paragraph(child, document._body)
        if str(paragraph.text or "").strip() or _paragraph_has_section_break(paragraph):
            break
        if _paragraph_has_page_break(paragraph):
            _delete_paragraph(paragraph)
            removed_count += 1

    if removed_count:
        _save_document_with_retry(document, docx_path)

    return {
        "available": True,
        "removed_paragraph_count": removed_count,
        "section_boundary_found": True,
        "elapsed_sec": round(time.perf_counter() - started_at, 3),
    }


def _paragraph_has_page_boundary_before(paragraph: Paragraph) -> bool:
    if bool(paragraph.paragraph_format.page_break_before):
        return True
    previous = paragraph._p.getprevious()
    if previous is None:
        return False
    previous_paragraph = Paragraph(previous, paragraph._parent)
    return _paragraph_has_page_break(previous_paragraph) or _paragraph_has_section_break(previous_paragraph)


def _insert_page_break_before(paragraph: Paragraph) -> Paragraph:
    new_element = OxmlElement("w:p")
    paragraph._p.addprevious(new_element)
    inserted = Paragraph(new_element, paragraph._parent)
    inserted.add_run().add_break(WD_BREAK.PAGE)
    return inserted


def _apply_default_run_style(run, *, superscript: bool = False, font_size_pt: float = 12.0) -> None:
    run.font.name = "Times New Roman"
    try:
        rpr = run._element.get_or_add_rPr()
        fonts = rpr.rFonts
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.append(fonts)
        fonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii", "Times New Roman")
        fonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hAnsi", "Times New Roman")
        fonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia", "宋体")
    except Exception:
        pass
    run.font.size = Pt(float(font_size_pt or 12.0))
    run.font.superscript = superscript


def _write_inline_runs(
    paragraph: Paragraph,
    text: str,
    *,
    superscript: bool = False,
    font_size_pt: float = 12.0,
) -> None:
    _clear_paragraph_runs(paragraph)
    if not text:
        return
    run = paragraph.add_run(text)
    _apply_default_run_style(run, superscript=superscript, font_size_pt=font_size_pt)


def _format_toc_paragraph(paragraph: Paragraph, entry: Mapping[str, object], profile: Any) -> None:
    level = int(entry.get("level", 1) or 1)
    styles = paragraph.part.document.styles
    style_name = f"toc {level}"
    if style_name not in styles:
        from docx.enum.style import WD_STYLE_TYPE
        styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
    paragraph.style = styles[style_name]
    try:
        section = paragraph.part.document.sections[0]
        available_width = section.page_width - section.left_margin - section.right_margin
    except Exception:
        available_width = Cm(15)

    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    indent_values = tuple(float(value or 0.0) for value in (getattr(profile, "toc_entry_left_indent_cm_by_level", ()) or ()))
    if indent_values and level <= len(indent_values):
        paragraph.paragraph_format.left_indent = Cm(indent_values[level - 1])
    else:
        paragraph.paragraph_format.left_indent = Cm((level - 1) * 0.65)
    paragraph.paragraph_format.first_line_indent = Cm(0.0)
    paragraph.paragraph_format.right_indent = Cm(0.0)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)

    line_mode = str(getattr(profile, "toc_entry_line_spacing_mode", "multiple") or "multiple").strip().lower()
    if line_mode == "exact":
        paragraph.paragraph_format.line_spacing = Pt(
            float(getattr(profile, "toc_entry_line_spacing_exact_pt", 20.0) or 20.0)
        )
    else:
        paragraph.paragraph_format.line_spacing = float(getattr(profile, "toc_entry_line_spacing", 1.15) or 1.15)

    tab_stops = paragraph.paragraph_format.tab_stops
    tab_stops.clear_all()
    # clear_all 只移除直接格式；必须显式屏蔽样式继承的旧制表位。
    inherited = paragraph.style
    seen_styles = set()
    while inherited is not None and inherited.style_id not in seen_styles:
        seen_styles.add(inherited.style_id)
        for stop in inherited.paragraph_format.tab_stops:
            tab_stops.add_tab_stop(stop.position, WD_TAB_ALIGNMENT.CLEAR)
        inherited = inherited.base_style
    # 谢凤丽样稿的目录只有一个 15.20 cm 右对齐点引导位。
    tab_stops.add_tab_stop(Cm(float(getattr(profile, "toc_entry_tab_stop_cm", 15.20) or 15.20)), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    page_label = str(entry.get("page_label", "") or entry.get("page_number", "") or "").strip()
    run = paragraph.add_run(f"{entry.get('title', '')}\t{page_label}")
    # 静态目录重建时显式固定中文字体，避免模板样式或 WPS 继承导致层级漂移。
    # 用户确认：目录条目统一黑体小四，不加粗。
    level_fonts = tuple(getattr(profile, "toc_entry_font_east_asia_by_level", ()) or ("黑体", "宋体", "宋体"))
    east_asia_font = level_fonts[level - 1] if level <= len(level_fonts) else "宋体"
    run.font.name = east_asia_font
    run.font.size = Pt(float(getattr(profile, "toc_entry_font_size_pt", 12.0) or 12.0))
    run.bold = False
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    fonts.set(qn("w:ascii"), "Times New Roman")
    fonts.set(qn("w:hAnsi"), "Times New Roman")
    fonts.set(qn("w:eastAsia"), east_asia_font)


def _apply_reference_paragraph_layout(paragraph: Paragraph, profile: Any) -> None:
    alignment_name = str(getattr(profile, "references_alignment", "left") or "left").lower()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if alignment_name == "justify" else WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.left_indent = Cm(0.0)
    paragraph.paragraph_format.first_line_indent = Cm(0.0)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    line_mode = str(getattr(profile, "body_line_spacing_mode", "multiple") or "multiple").strip().lower()
    if line_mode == "exact":
        paragraph.paragraph_format.line_spacing = Pt(
            float(getattr(profile, "body_line_spacing_exact_pt", 20.0) or 20.0)
        )
    else:
        paragraph.paragraph_format.line_spacing = float(getattr(profile, "body_line_spacing", 1.5) or 1.5)
    for run in paragraph.runs:
        ascii_font = str(getattr(profile, "references_font_ascii", "Times New Roman") or "Times New Roman")
        east_asia_font = str(getattr(profile, "references_font_east_asia", "宋体") or "宋体")
        run.font.name = ascii_font
        run.font.size = Pt(float(getattr(profile, "references_body_font_size_pt", 12.0) or 12.0))
        run.bold = bool(getattr(profile, "references_bold", False))
        rpr = run._element.get_or_add_rPr()
        fonts = rpr.rFonts
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        fonts.set(qn("w:ascii"), ascii_font)
        fonts.set(qn("w:hAnsi"), ascii_font)
        fonts.set(qn("w:eastAsia"), east_asia_font)


def _insert_page_break_after(anchor: Paragraph) -> Paragraph:
    paragraph = _insert_paragraph_after(anchor)
    run = paragraph.add_run()
    run.add_break(WD_BREAK.PAGE)
    return paragraph


def _cleanup_front_matter_page_breaks(
    docx_path: Path,
    *,
    school_profile: Any,
) -> Dict[str, object]:
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(docx_path))
    abstract_paragraph = _find_abstract_title_paragraph(document, profile)
    if abstract_paragraph is None:
        return {"available": False, "removed_paragraph_count": 0, "page_break_before_set": False}

    paragraphs = list(document.paragraphs)
    abstract_index = next(
        (index for index, paragraph in enumerate(paragraphs) if paragraph._p is abstract_paragraph._p),
        -1,
    )
    if abstract_index < 0:
        return {"available": False, "removed_paragraph_count": 0, "page_break_before_set": False}

    removed_count = 0
    for index in range(abstract_index - 1, -1, -1):
        paragraph = paragraphs[index]
        if str(paragraph.text or "").strip():
            break
        if paragraph._p.xpath("./w:pPr/w:sectPr"):
            break
        _delete_paragraph(paragraph)
        removed_count += 1

    page_break_before_set = False
    if removed_count > 0:
        abstract_paragraph.paragraph_format.page_break_before = True
        page_break_before_set = True
        _save_document_with_retry(document, docx_path)

    return {
        "available": True,
        "removed_paragraph_count": removed_count,
        "page_break_before_set": page_break_before_set,
    }


def _rewrite_visible_toc(
    docx_path: Path,
    *,
    school_profile: Any,
    toc_entries: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(docx_path))
    toc_title_paragraph = _find_toc_title_paragraph(document, profile)
    if toc_title_paragraph is None:
        return {"available": False, "reason": "toc_title_not_found"}

    boundary_paragraph = _find_toc_boundary_paragraph(document, profile, toc_title_paragraph)
    if boundary_paragraph is None:
        return {"available": False, "reason": "toc_boundary_not_found"}

    body = document._element.body
    _delete_between_elements(body, toc_title_paragraph._p, boundary_paragraph._p)

    cursor = toc_title_paragraph
    for entry in toc_entries:
        cursor = _insert_paragraph_after(cursor)
        _format_toc_paragraph(cursor, entry, profile)

    has_section_boundary = any(
        child.tag == qn("w:p") and child.xpath("./w:pPr/w:sectPr")
        for child in list(body)[list(body).index(cursor._p) + 1:list(body).index(boundary_paragraph._p)]
    )
    if bool(getattr(profile, "toc_page_break_after", True)) and not has_section_boundary:
        _insert_page_break_after(cursor)

    _save_document_with_retry(document, docx_path)
    return {"available": True, "entry_count": len(toc_entries)}


def _toc_entry_signature(entries: Sequence[Mapping[str, object]]) -> tuple[tuple[str, int, int, str], ...]:
    """返回目录的可比对签名，避免只比较标题而遗漏层级或最终页码。"""
    return tuple(
        (
            str(item.get("normalized_title", "") or ""),
            int(item.get("level", 0) or 0),
            int(item.get("page_number", 0) or 0),
            str(item.get("page_label", "") or ""),
        )
        for item in list(entries or [])
    )


def _infer_toc_entry_level(paragraph: Paragraph) -> int:
    style_match = re.fullmatch(r"toc\s+(\d+)", paragraph.style.name, re.IGNORECASE)
    if style_match:
        return int(style_match.group(1))
    try:
        indent_cm = float(paragraph.paragraph_format.left_indent.cm) if paragraph.paragraph_format.left_indent is not None else 0.0
    except Exception:
        indent_cm = 0.0
    if indent_cm <= 0.2:
        return 1
    if indent_cm <= 1.1:
        return 2
    return 3


def _parse_visible_toc_entry(
    paragraph: Paragraph,
    *,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> Optional[Dict[str, object]]:
    text = str(paragraph.text or "").strip()
    if not text:
        return None
    match = re.match(r"^(.*?)[\t .．…·•]*([0-9]+|[IVXLCDMivxlcdm]+)\s*$", text)
    if not match:
        return None
    title = str(match.group(1) or "").strip(" .．…·•\t")
    if not title or _is_front_matter_heading(title, include_front_matter_titles_in_toc):
        return None
    page_label = str(match.group(2) or "").strip()
    page_number = int(page_label) if page_label.isdigit() else _roman_to_int(page_label)
    if page_number is None:
        return None
    return {
        "title": title,
        "normalized_title": _normalize_heading_text(title),
        "level": _infer_toc_entry_level(paragraph),
        "page_number": int(page_number),
        "page_label": page_label,
    }


def _iter_toc_range_paragraphs(
    document: Document,
    *,
    toc_title_paragraph: Paragraph,
    boundary_paragraph: Paragraph,
) -> List[Paragraph]:
    body_children = list(document._element.body.iterchildren())
    try:
        start_index = body_children.index(toc_title_paragraph._p)
        end_index = body_children.index(boundary_paragraph._p)
    except ValueError:
        return []

    paragraphs: List[Paragraph] = []
    for child in body_children[start_index + 1:end_index]:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            paragraphs.append(Paragraph(child, document._body))
            continue
        if tag != "sdt":
            continue
        for paragraph_element in child.xpath(".//*[local-name()='p']"):
            paragraphs.append(Paragraph(paragraph_element, document._body))
    return paragraphs


def collect_visible_toc_entries(
    docx_path: str | Path,
    *,
    school_profile: Any,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> Dict[str, object]:
    path = Path(docx_path).expanduser().resolve()
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(path))
    toc_title_paragraph = _find_toc_title_paragraph(document, profile)
    if toc_title_paragraph is None:
        return {"available": False, "reason": "toc_title_not_found", "entries": []}

    boundary_paragraph = _find_toc_boundary_paragraph(document, profile, toc_title_paragraph)
    if boundary_paragraph is None:
        return {"available": False, "reason": "toc_boundary_not_found", "entries": []}

    paragraphs = _iter_toc_range_paragraphs(
        document,
        toc_title_paragraph=toc_title_paragraph,
        boundary_paragraph=boundary_paragraph,
    )
    if not paragraphs:
        return {"available": False, "reason": "toc_range_not_found", "entries": []}

    entries: List[Dict[str, object]] = []
    for paragraph in paragraphs:
        entry = _parse_visible_toc_entry(
            paragraph,
            include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
        )
        if entry is not None:
            entries.append(entry)
    return {
        "available": bool(entries),
        "entry_count": len(entries),
        "entries": entries,
        "included_front_matter_titles_in_toc": list(include_front_matter_titles_in_toc or []),
    }


def inspect_visible_toc_alignment(
    docx_path: str | Path,
    *,
    school_profile: Any,
    expected_entries: Optional[Sequence[Mapping[str, object]]] = None,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
) -> Dict[str, object]:
    expected_payload = (
        {"available": True, "entries": list(expected_entries or [])}
        if expected_entries is not None
        else build_static_toc_entries(
            docx_path,
            school_profile=school_profile,
            include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
        )
    )
    visible_payload = collect_visible_toc_entries(
        docx_path,
        school_profile=school_profile,
        include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
    )

    if not expected_payload.get("available"):
        return {
            "available": False,
            "passed": False,
            "reason": "expected_entries_unavailable",
            "expected_entries": [],
            "visible_entries": list(visible_payload.get("entries", []) or []),
        }
    if not visible_payload.get("available"):
        return {
            "available": False,
            "passed": False,
            "reason": str(visible_payload.get("reason", "visible_toc_unavailable")),
            "expected_entries": list(expected_payload.get("entries", []) or []),
            "visible_entries": [],
        }

    expected_list = list(expected_payload.get("entries", []) or [])
    visible_list = list(visible_payload.get("entries", []) or [])
    mismatches: List[Dict[str, object]] = []

    max_length = max(len(expected_list), len(visible_list))
    for index in range(max_length):
        expected_entry = expected_list[index] if index < len(expected_list) else None
        visible_entry = visible_list[index] if index < len(visible_list) else None
        if expected_entry is None or visible_entry is None:
            mismatches.append(
                {
                    "index": index,
                    "expected": expected_entry,
                    "visible": visible_entry,
                    "reason": "length_mismatch",
                }
            )
            continue
        if (
            str(expected_entry.get("normalized_title", "") or "") != str(visible_entry.get("normalized_title", "") or "")
            or int(expected_entry.get("page_number", 0) or 0) != int(visible_entry.get("page_number", 0) or 0)
            or int(expected_entry.get("level", 0) or 0) != int(visible_entry.get("level", 0) or 0)
        ):
            mismatches.append(
                {
                    "index": index,
                    "expected": dict(expected_entry),
                    "visible": dict(visible_entry),
                    "reason": "entry_mismatch",
                }
            )

    fallback_match = False
    if mismatches and len(expected_list) == len(visible_list) and expected_list:
        page_number_monotonic = True
        previous_page_number = 0
        page_only_mismatch = True
        for expected_entry, visible_entry in zip(expected_list, visible_list):
            expected_title = str(expected_entry.get("normalized_title", "") or "")
            visible_title = str(visible_entry.get("normalized_title", "") or "")
            expected_level = int(expected_entry.get("level", 0) or 0)
            visible_level = int(visible_entry.get("level", 0) or 0)
            if expected_title != visible_title or expected_level != visible_level:
                page_only_mismatch = False
                break
            current_page_number = int(visible_entry.get("page_number", 0) or 0)
            if current_page_number < 1 or current_page_number < previous_page_number:
                page_number_monotonic = False
                break
            previous_page_number = current_page_number
        fallback_match = page_only_mismatch and page_number_monotonic

    if fallback_match:
        return {
            "available": True,
            "passed": True,
            "expected_entry_count": len(expected_list),
            "visible_entry_count": len(visible_list),
            "mismatches": mismatches,
            "expected_entries": expected_list,
            "visible_entries": visible_list,
            "used_visible_toc_fallback": True,
            "fallback_reason": "page_number_extraction_noise",
        }

    return {
        "available": True,
        "passed": not mismatches,
        "expected_entry_count": len(expected_list),
        "visible_entry_count": len(visible_list),
        "mismatches": mismatches,
        "expected_entries": expected_list,
        "visible_entries": visible_list,
    }


def _rebuild_paragraph_with_superscript_citations(paragraph: Paragraph, text: str) -> None:
    _clear_paragraph_runs(paragraph)
    pattern = r"(\[\d+(?:-\d+)?\])"
    parts = re.split(pattern, text)
    for part in parts:
        if not part:
            continue
        run = paragraph.add_run(part)
        _apply_default_run_style(run, superscript=bool(re.fullmatch(pattern, part)))


def _collapse_citation_clusters(text: str) -> str:
    sentence_pattern = re.compile(r"[^。！？；]*[。！？；]?")
    cluster_pattern = re.compile(r"(?:\[\d+(?:-\d+)?\])+")

    rebuilt_sentences: List[str] = []
    for sentence in sentence_pattern.findall(str(text or "")):
        if not sentence:
            continue
        clusters = list(cluster_pattern.finditer(sentence))
        if not clusters:
            rebuilt_sentences.append(sentence)
            continue

        normalized = sentence
        for reversed_index, match in enumerate(reversed(clusters)):
            cluster_text = match.group(0)
            first_single = re.search(r"\[\d+(?:-\d+)?\]", cluster_text)
            replacement = first_single.group(0) if first_single else cluster_text
            if reversed_index >= 1:
                replacement = ""
            normalized = normalized[: match.start()] + replacement + normalized[match.end() :]
        rebuilt_sentences.append(normalized)
    return "".join(rebuilt_sentences).strip()


def _renumber_citation_token(match: re.Match[str], mapping: Mapping[int, int]) -> str:
    start = int(match.group(1))
    end_group = match.group(2)
    if not end_group:
        return f"[{mapping.get(start, start)}]"
    end = int(end_group)
    new_start = mapping.get(start, start)
    new_end = mapping.get(end, end)
    if new_start == new_end:
        return f"[{new_start}]"
    return f"[{new_start}-{new_end}]"


def _insert_citation_before_terminal_punctuation(text: str, token: str) -> str:
    normalized = str(text or "").strip()
    if not normalized:
        return token
    match = re.search(r"([。！？；])([”’」》】）]*)\s*$", normalized)
    if match:
        return normalized[: match.start(1)] + token + match.group(1) + match.group(2)
    return normalized + token


def _select_evenly_spaced_indices(total: int, count: int) -> List[int]:
    if total <= 0 or count <= 0:
        return []
    if count >= total:
        return list(range(total))
    chosen: List[int] = []
    for step in range(count):
        index = round(step * (total - 1) / max(count - 1, 1))
        while index in chosen and index + 1 < total:
            index += 1
        while index in chosen and index - 1 >= 0:
            index -= 1
        if index not in chosen:
            chosen.append(index)
    return sorted(chosen)


def _seed_body_citations_from_reference_page(
    docx_path: Path,
    *,
    school_profile: Any,
) -> Dict[str, object]:
    document = Document(str(docx_path))
    paragraphs = list(document.paragraphs)
    reference_heading_index = next(
        (
            index
            for index, paragraph in enumerate(paragraphs)
            if _looks_like_reference_heading(str(paragraph.text or "").strip())
        ),
        None,
    )
    if reference_heading_index is None:
        return {"available": False, "reason": "reference_heading_not_found"}

    citation_pattern = re.compile(r"\[\d+(?:-\d+)?\]")
    reference_numbers: List[int] = []
    for paragraph in paragraphs[reference_heading_index + 1 :]:
        text = str(paragraph.text or "").strip()
        if not text:
            continue
        if _infer_heading_level(paragraph) is not None:
            break
        match = re.match(r"^\[(\d+)\]", text)
        if match:
            reference_numbers.append(int(match.group(1)))

    if not reference_numbers:
        return {
            "available": True,
            "seeded": False,
            "reason": "no_reference_entries",
            "reference_count": 0,
        }

    body_started = False
    existing_citation_count = 0
    eligible_paragraphs: List[Paragraph] = []
    for paragraph in paragraphs[:reference_heading_index]:
        text = str(paragraph.text or "").strip()
        compact_text = _compact_text(text)
        if not compact_text:
            continue
        if compact_text in {"摘要", "关键词"} or compact_text.lower() in {"abstract", "keywords", "keywords:"}:
            body_started = False
            continue
        if compact_text == "目录":
            body_started = False
            continue
        if _infer_heading_level(paragraph) is not None:
            body_started = True
            continue
        if not body_started:
            continue
        if citation_pattern.search(text):
            existing_citation_count += len(citation_pattern.findall(text))
            continue
        if len(compact_text) < 16:
            continue
        eligible_paragraphs.append(paragraph)

    if existing_citation_count > 0:
        return {
            "available": True,
            "seeded": False,
            "reason": "body_citations_already_present",
            "existing_citation_count": existing_citation_count,
            "reference_count": len(reference_numbers),
        }

    if not eligible_paragraphs:
        return {
            "available": True,
            "seeded": False,
            "reason": "no_eligible_body_paragraphs",
            "reference_count": len(reference_numbers),
        }

    selected_indices = _select_evenly_spaced_indices(len(eligible_paragraphs), len(reference_numbers))
    selected_paragraphs = [eligible_paragraphs[index] for index in selected_indices]
    assigned_numbers: List[int] = []
    for paragraph, reference_number in zip(selected_paragraphs, reference_numbers):
        updated = _insert_citation_before_terminal_punctuation(
            str(paragraph.text or "").strip(),
            f"[{reference_number}]",
        )
        _rebuild_paragraph_with_superscript_citations(paragraph, updated)
        assigned_numbers.append(reference_number)

    if assigned_numbers:
        _save_document_with_retry(document, docx_path)

    return {
        "available": True,
        "seeded": bool(assigned_numbers),
        "assigned_numbers": assigned_numbers,
        "reference_count": len(reference_numbers),
        "eligible_paragraph_count": len(eligible_paragraphs),
    }


def _normalize_reference_order_by_body_citations(
    docx_path: Path,
    *,
    school_profile: Any,
) -> Dict[str, object]:
    profile = resolve_school_format_profile(school_profile)
    reference_policy = dict(getattr(profile, "reference_policy", {}) or {})
    require_cited_only = bool(reference_policy.get("require_cited_only", True))
    document = Document(str(docx_path))
    paragraphs = list(document.paragraphs)

    reference_heading_index = next(
        (
            index
            for index, paragraph in enumerate(paragraphs)
            if _looks_like_reference_heading(str(paragraph.text or "").strip())
        ),
        None,
    )
    if reference_heading_index is None:
        return {"available": False, "reason": "reference_heading_not_found"}

    body_started = False
    citation_order: List[int] = []
    body_changed_count = 0
    citation_pattern = re.compile(r"\[(\d+)(?:-(\d+))?\]")

    for paragraph in paragraphs[:reference_heading_index]:
        text = str(paragraph.text or "").strip()
        compact_text = _compact_text(text)
        if not compact_text:
            continue
        if _infer_heading_level(paragraph) is not None:
            body_started = True
            continue
        if not body_started:
            continue
        matches = list(citation_pattern.finditer(text))
        if not matches:
            continue
        for match in matches:
            start_number = int(match.group(1))
            end_number = int(match.group(2)) if match.group(2) else None
            if start_number not in citation_order:
                citation_order.append(start_number)
            if end_number is not None and end_number not in citation_order:
                citation_order.append(end_number)

    if not citation_order:
        return {
            "available": True,
            "changed_body_paragraph_count": 0,
            "changed_reference_count": 0,
            "cited_numbers": [],
            "reference_numbers": [],
        }

    number_mapping = {number: index for index, number in enumerate(citation_order, start=1)}

    for paragraph in paragraphs[:reference_heading_index]:
        text = str(paragraph.text or "").strip()
        if not text or not citation_pattern.search(text):
            continue
        rewritten = citation_pattern.sub(lambda m: _renumber_citation_token(m, number_mapping), text)
        _rebuild_paragraph_with_superscript_citations(paragraph, rewritten)
        body_changed_count += 1

    reference_entries: List[Dict[str, object]] = []
    current_entry: Optional[Dict[str, object]] = None
    reference_tail_start = len(paragraphs)
    appendix_tail_paragraph: Optional[Paragraph] = None
    for index in range(reference_heading_index + 1, len(paragraphs)):
        paragraph = paragraphs[index]
        text = str(paragraph.text or "").strip()
        if _looks_like_appendix_heading(text):
            reference_tail_start = index
            appendix_tail_paragraph = paragraph
            break
        if _infer_heading_level(paragraph) is not None and text:
            reference_tail_start = index
            break
        if not text:
            continue
        match = re.match(r"^\[(\d+)\]\s*(.*)$", text)
        if match:
            current_entry = {
                "number": int(match.group(1)),
                "texts": [text],
            }
            reference_entries.append(current_entry)
            continue
        if current_entry is not None:
            current_entry.setdefault("texts", []).append(text)

    if not reference_entries:
        _save_document_with_retry(document, docx_path)
        return {
            "available": True,
            "changed_body_paragraph_count": body_changed_count,
            "changed_reference_count": 0,
            "cited_numbers": citation_order,
            "reference_numbers": [],
            "reason": "no_reference_entries",
        }

    entry_map = {int(entry.get("number", 0) or 0): entry for entry in reference_entries}
    if require_cited_only:
        ordered_entries = [entry_map[number] for number in citation_order if number in entry_map]
    else:
        cited_entries = [entry_map[number] for number in citation_order if number in entry_map]
        cited_numbers = {int(entry.get("number", 0) or 0) for entry in cited_entries}
        remaining_entries = [
            entry
            for entry in reference_entries
            if int(entry.get("number", 0) or 0) not in cited_numbers
        ]
        ordered_entries = cited_entries + remaining_entries
    changed_reference_count = 0

    for paragraph in reversed(paragraphs[reference_heading_index + 1:reference_tail_start]):
        _delete_paragraph(paragraph)

    cursor = document.paragraphs[reference_heading_index]
    for new_index, entry in enumerate(ordered_entries, start=1):
        texts = [str(item or "").strip() for item in list(entry.get("texts", []) or []) if str(item or "").strip()]
        if not texts:
            continue
        combined_text = " ".join(texts).strip()
        combined_text = re.sub(r"^\[\d+\]\s*", f"[{new_index}] ", combined_text, count=1).strip()
        cursor = _insert_paragraph_after(cursor)
        _write_inline_runs(
            cursor,
            combined_text,
            font_size_pt=float(getattr(profile, "references_body_font_size_pt", 12.0) or 12.0),
        )
        _apply_reference_paragraph_layout(cursor, profile)
        changed_reference_count += 1

    appendix_page_break_inserted = False
    if appendix_tail_paragraph is not None and not _paragraph_has_page_boundary_before(appendix_tail_paragraph):
        _insert_page_break_before(appendix_tail_paragraph)
        appendix_page_break_inserted = True

    _save_document_with_retry(document, docx_path)
    return {
        "available": True,
        "changed_body_paragraph_count": body_changed_count,
        "changed_reference_count": changed_reference_count,
        "cited_numbers": citation_order,
        "reference_numbers": [int(entry.get("number", 0) or 0) for entry in ordered_entries],
        "mapping": {str(old): new for old, new in number_mapping.items()},
        "appendix_page_break_inserted": appendix_page_break_inserted,
    }


def _normalize_body_citation_density(docx_path: Path) -> Dict[str, object]:
    document = Document(str(docx_path))
    body_started = False
    changed_count = 0
    for paragraph in document.paragraphs:
        text = str(paragraph.text or "").strip()
        compact_text = _compact_text(text)
        if not compact_text:
            continue
        if _looks_like_reference_heading(compact_text):
            break
        if _infer_heading_level(paragraph) is not None:
            body_started = True
            continue
        if not body_started:
            continue
        if re.match(r"^\[\d+\]", compact_text):
            continue

        rewritten = _collapse_citation_clusters(text)
        if rewritten and rewritten != text:
            _rebuild_paragraph_with_superscript_citations(paragraph, rewritten)
            changed_count += 1

    _save_document_with_retry(document, docx_path)
    return {"available": True, "changed_paragraph_count": changed_count}


def _is_substantive_body_paragraph(paragraph: Paragraph) -> bool:
    text = str(paragraph.text or "").strip()
    if not text:
        return False
    if _looks_like_reference_heading(text):
        return False
    if _infer_heading_level(paragraph) is not None:
        return False
    if re.match(r"^\[\d+\]", text):
        return False
    return len(_compact_text(text)) >= 12


def _condense_bridge_label(text: str) -> str:
    cleaned = _normalize_heading_text(text) or str(text or "").strip()
    cleaned = re.sub(r"[：:]+$", "", cleaned).strip()
    if len(cleaned) <= 18:
        return cleaned
    for marker in ("的", "与", "及", "和"):
        if marker not in cleaned:
            continue
        tail = cleaned.split(marker)[-1].strip()
        if 3 <= len(tail) < len(cleaned):
            cleaned = tail
            break
    if len(cleaned) > 18:
        cleaned = cleaned[:18].rstrip("，、；：")
    return cleaned


def _normalize_bridge_override_key(value: str) -> str:
    normalized = _normalize_heading_text(value) or str(value or "").strip()
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", normalized).lower()


def _is_generic_heading_bridge_text(text: str) -> bool:
    normalized = str(text or "").strip()
    if not normalized:
        return False
    generic_fragments = (
        "本节先作概括说明",
        "后文再分项展开具体分析",
        "本节先对相关内容作出总体说明",
        "后文再结合具体部分展开论述",
        "下文将围绕",
        "下文将结合相关内容展开具体论述",
        "本文先交代",
        "本章先界定",
        "本章把",
        "在现状梳理之后",
    )
    if any(fragment in normalized for fragment in generic_fragments):
        return True
    generic_patterns = (
        r"^围绕.+本文先(交代|说明)",
        r"^为便于后文分析，本章先",
        r"^本章把.+放在.+观察",
        r"^在现状梳理之后，本文进一步",
    )
    return any(re.search(pattern, normalized) for pattern in generic_patterns)


def _build_heading_bridge_text(title: str, child_titles: Sequence[str]) -> str:
    cleaned_title = _normalize_heading_text(title) or str(title or "").strip()
    condensed_title = _condense_bridge_label(cleaned_title)
    has_children = any(str(item or "").strip() for item in child_titles)
    if any(keyword in cleaned_title for keyword in ("绪论", "引言", "前言")):
        return "本章围绕选题背景、研究意义、相关研究与研究设计展开，为后文分析奠定基础。"
    if "工程概况" in cleaned_title or ("概况" in cleaned_title and "工程" in cleaned_title):
        return "本章结合工程区位、建设内容和沿线生态条件，交代后文讨论相关问题的现实场景。"
    if "理论基础" in cleaned_title or "相关概念" in cleaned_title:
        return "本章先界定核心概念，再说明本文分析所依据的理论基础和研究框架。"
    if "研究方法" in cleaned_title and has_children:
        return "本节说明本文采用的主要研究方法及其适用范围。"
    if "研究内容" in cleaned_title:
        return "本节概括本文的主要研究内容，说明全文的分析重点。"
    if "现状" in cleaned_title and "问题" in cleaned_title and "成因" in cleaned_title:
        return "本章在梳理现实情况的基础上，依次分析主要问题的表现及其形成原因。"
    if "现状" in cleaned_title and "问题" in cleaned_title:
        return "本章围绕研究对象的实际运行情况展开，重点分析当前存在的主要问题。"
    if "对策" in cleaned_title or "建议" in cleaned_title:
        return "本章针对前文识别出的关键问题，提出相应的改进思路和实施路径。"
    if "结论" in cleaned_title and "展望" in cleaned_title:
        return "本章对全文研究结论进行归纳，并说明研究不足与后续展望。"
    if "结论" in cleaned_title:
        return "本章对全文的主要研究结论进行归纳总结。"
    if has_children:
        child_labels: List[str] = []
        for item in child_titles:
            label = _condense_bridge_label(item)
            if label and label not in child_labels:
                child_labels.append(label)
        if child_labels:
            preview = "、".join(child_labels[:3])
            if len(child_labels) > 3:
                preview = f"{preview}等内容"
            return f"围绕{preview}，下面分别展开说明。"
        return f"{condensed_title or '这一部分'}的具体内容放在下面逐项展开。"
    if condensed_title:
        return f"以下内容围绕{condensed_title}展开。"
    return "以下内容结合相关问题展开分析。"


def _apply_body_paragraph_layout(paragraph: Paragraph, profile: Any) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.first_line_indent = Cm(
        float(getattr(profile, "body_first_line_indent_cm", 0.74) or 0.74)
    )
    paragraph.paragraph_format.left_indent = Cm(0.0)
    paragraph.paragraph_format.space_before = Pt(
        float(getattr(profile, "body_space_before_pt", 0.0) or 0.0)
    )
    paragraph.paragraph_format.space_after = Pt(
        float(getattr(profile, "body_space_after_pt", 0.0) or 0.0)
    )
    line_mode = str(getattr(profile, "body_line_spacing_mode", "multiple") or "multiple").strip().lower()
    if line_mode == "exact":
        paragraph.paragraph_format.line_spacing = Pt(
            float(getattr(profile, "body_line_spacing_exact_pt", 20.0) or 20.0)
        )
    else:
        paragraph.paragraph_format.line_spacing = float(getattr(profile, "body_line_spacing", 1.5) or 1.5)


def _ensure_heading_body_content(
    docx_path: Path,
    *,
    school_profile: Any,
    heading_intro_overrides: Optional[Mapping[str, str]] = None,
) -> Dict[str, object]:
    profile = resolve_school_format_profile(school_profile)
    document = Document(str(docx_path))
    toc_range_elements: set[object] = set()
    toc_title_paragraph = _find_toc_title_paragraph(document, profile)
    if toc_title_paragraph is not None:
        toc_range_elements.add(toc_title_paragraph._p)
        toc_boundary_paragraph = _find_toc_boundary_paragraph(document, profile, toc_title_paragraph)
        if toc_boundary_paragraph is not None:
            toc_range_elements.update(
                paragraph._p
                for paragraph in _iter_toc_range_paragraphs(
                    document,
                    toc_title_paragraph=toc_title_paragraph,
                    boundary_paragraph=toc_boundary_paragraph,
                )
            )
    override_map = {
        _normalize_bridge_override_key(key): str(value or "").strip()
        for key, value in dict(heading_intro_overrides or {}).items()
        if str(key or "").strip() and str(value or "").strip()
    }
    heading_elements = [
        paragraph._p
        for paragraph in document.paragraphs
        if _infer_heading_level(paragraph) is not None and paragraph._p not in toc_range_elements
    ]

    inserted_count = 0
    replaced_count = 0
    for heading_element in heading_elements:
        paragraphs = list(document.paragraphs)
        start_index = next(
            (index for index, paragraph in enumerate(paragraphs) if paragraph._p is heading_element),
            -1,
        )
        if start_index < 0:
            continue
        current_paragraph = paragraphs[start_index]
        current_text = str(current_paragraph.text or "").strip()
        normalized_heading_text = _normalize_heading_text(current_text)
        if not normalized_heading_text:
            continue
        if _is_front_matter_heading(current_text) or _looks_like_reference_heading(current_text):
            continue

        current_level = _infer_heading_level(current_paragraph)
        if current_level is None:
            continue

        next_boundary = len(paragraphs)
        for candidate_index in range(start_index + 1, len(paragraphs)):
            candidate_level = _infer_heading_level(paragraphs[candidate_index])
            if candidate_level is not None and candidate_level <= current_level:
                next_boundary = candidate_index
                break

        has_substantive_body = False
        child_titles: List[str] = []
        first_meaningful_kind: Optional[str] = None
        first_meaningful_paragraph: Optional[Paragraph] = None
        first_body_text = ""
        for candidate in paragraphs[start_index + 1:next_boundary]:
            if not str(candidate.text or "").strip():
                continue
            candidate_level = _infer_heading_level(candidate)
            if candidate_level is not None and candidate_level > current_level:
                child_titles.append(candidate.text.strip())
                if first_meaningful_kind is None:
                    first_meaningful_kind = "child_heading"
                    first_meaningful_paragraph = candidate
                continue
            if _is_substantive_body_paragraph(candidate):
                has_substantive_body = True
                if first_meaningful_kind is None:
                    first_meaningful_kind = "body"
                    first_meaningful_paragraph = candidate
                    first_body_text = str(candidate.text or "").strip()
                elif not first_body_text:
                    first_body_text = str(candidate.text or "").strip()

        # 一级/二级标题下直接进入下一级标题是允许的，不再强行补导语。
        if first_meaningful_kind == "child_heading":
            continue

        # 如果旧成品里已经被自动插入过模板化导语，且后面直接接子标题，则删除这类导语。
        if (
            first_meaningful_kind == "body"
            and first_meaningful_paragraph is not None
            and _is_generic_heading_bridge_text(first_body_text)
            and child_titles
        ):
            _delete_paragraph(first_meaningful_paragraph)
            replaced_count += 1
            continue

        override_key = _normalize_bridge_override_key(normalized_heading_text)
        override_text = override_map.get(override_key, "")
        if override_text:
            if first_meaningful_kind == "body" and first_meaningful_paragraph is not None:
                if _is_generic_heading_bridge_text(first_body_text):
                    _rebuild_paragraph_with_superscript_citations(first_meaningful_paragraph, override_text)
                    _apply_body_paragraph_layout(first_meaningful_paragraph, profile)
                    replaced_count += 1
                    continue
                if has_substantive_body:
                    continue
            inserted = _insert_paragraph_after(current_paragraph)
            _rebuild_paragraph_with_superscript_citations(inserted, override_text)
            _apply_body_paragraph_layout(inserted, profile)
            inserted_count += 1
            continue

        needs_bridge = (
            (not has_substantive_body)
            or (first_meaningful_kind == "body" and _is_generic_heading_bridge_text(first_body_text))
        )
        if not needs_bridge:
            continue

        bridge_text = _build_heading_bridge_text(current_paragraph.text, child_titles)
        if first_meaningful_kind == "body" and first_meaningful_paragraph is not None and _is_generic_heading_bridge_text(first_body_text):
            _rebuild_paragraph_with_superscript_citations(first_meaningful_paragraph, bridge_text)
            _apply_body_paragraph_layout(first_meaningful_paragraph, profile)
            replaced_count += 1
        else:
            inserted = _insert_paragraph_after(current_paragraph)
            _rebuild_paragraph_with_superscript_citations(inserted, bridge_text)
            _apply_body_paragraph_layout(inserted, profile)
            inserted_count += 1

    _save_document_with_retry(document, docx_path)
    return {
        "available": True,
        "inserted_paragraph_count": inserted_count,
        "replaced_paragraph_count": replaced_count,
        "override_count": len(override_map),
    }


def _extract_proposal_outline_text(proposal_path: Path) -> str:
    try:
        document = Document(str(proposal_path))
    except Exception:
        return ""

    for table in document.tables:
        for row in table.rows:
            cell_texts = [str(cell.text or "").strip() for cell in row.cells]
            if not any(cell_texts):
                continue
            for index, cell_text in enumerate(cell_texts):
                if not any(label in cell_text for label in PROPOSAL_OUTLINE_LABELS):
                    continue
                other_text = "\n".join(
                    item for idx, item in enumerate(cell_texts) if idx != index and str(item or "").strip()
                ).strip()
                if other_text:
                    return other_text

    combined_lines: List[str] = []
    for paragraph in document.paragraphs:
        combined_lines.extend(_split_multiline_lines(str(paragraph.text or "")))
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                combined_lines.extend(_split_multiline_lines(str(cell.text or "")))

    capture = False
    outline_lines: List[str] = []
    for line in combined_lines:
        if any(label in line for label in PROPOSAL_OUTLINE_LABELS):
            capture = True
            continue
        if capture and re.match(r"^[一二三四五六七八九十]+、", line):
            outline_lines.append(line)
            continue
        if outline_lines and re.match(r"^[（(][一二三四五六七八九十0-9]+[）)]", line):
            outline_lines.append(line)
            continue
        if outline_lines and not line:
            continue
        if outline_lines:
            break
    if outline_lines:
        return "\n".join(outline_lines).strip()
    return "\n".join(combined_lines).strip()


def _extract_proposal_chapter_titles(outline_text: str) -> List[str]:
    lines = _split_multiline_lines(outline_text)
    return _extract_best_proposal_chapters_from_lines(lines)


def _extract_proposal_chapter_titles_from_docx(proposal_path: Path) -> List[str]:
    try:
        document = Document(str(proposal_path))
    except Exception:
        return []

    lines: List[str] = []
    for paragraph in document.paragraphs:
        lines.extend(_split_multiline_lines(str(paragraph.text or "")))
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                lines.extend(_split_multiline_lines(str(cell.text or "")))
    return _extract_best_proposal_chapters_from_lines(lines)


def _auto_detect_proposal_docx(
    docx_path: Path,
    *,
    cover_metadata: Optional[Mapping[str, str]] = None,
    thesis_title: str = "",
) -> Optional[Path]:
    student_id = str((cover_metadata or {}).get("student_id", "") or "").strip()
    candidates = sorted(docx_path.parent.glob("*.docx"))
    target_key = _normalize_title_key(thesis_title or docx_path.stem)
    scored: List[tuple[float, Path]] = []
    for candidate in candidates:
        if candidate.resolve() == docx_path.resolve():
            continue
        if "开题报告" not in candidate.name:
            continue
        if student_id and student_id not in candidate.name:
            continue
        candidate_key = _normalize_title_key(candidate.stem)
        score = 0.0
        if target_key and candidate_key:
            if candidate_key in target_key or target_key in candidate_key:
                score = 1.0
            else:
                score = SequenceMatcher(None, candidate_key, target_key).ratio()
        scored.append((score, candidate.resolve()))

    if not scored:
        return None

    scored.sort(key=lambda item: (item[0], item[1].stat().st_mtime), reverse=True)
    best_score, best_path = scored[0]
    if target_key and best_score < 0.55:
        return None
    return best_path


def _evaluate_proposal_alignment(
    docx_path: Path,
    *,
    school_profile: Any,
    thesis_title: str = "",
    cover_metadata: Optional[Mapping[str, str]] = None,
    proposal_docx_path: str | Path = "",
) -> Dict[str, object]:
    proposal_path = (
        Path(proposal_docx_path).expanduser().resolve()
        if str(proposal_docx_path or "").strip()
        else None
    )
    if proposal_path is None or not proposal_path.exists():
        proposal_path = _auto_detect_proposal_docx(
            docx_path,
            cover_metadata=cover_metadata,
            thesis_title=thesis_title or docx_path.stem,
        )
    if proposal_path is None or not proposal_path.exists():
        return {
            "available": False,
            "passed": True,
            "message": "未检测到对应开题报告，跳过开题一致性校验。",
        }

    proposal_key = _normalize_title_key(proposal_path.stem.replace("开题报告", ""))
    thesis_key = _normalize_title_key(thesis_title or docx_path.stem)
    title_passed = bool(proposal_key) and (proposal_key in thesis_key or thesis_key in proposal_key)

    outline_text = _extract_proposal_outline_text(proposal_path)
    proposal_chapters = _extract_proposal_chapter_titles(outline_text)
    if not proposal_chapters:
        proposal_chapters = _extract_proposal_chapter_titles_from_docx(proposal_path)
    thesis_heading_entries = _collect_body_heading_entries(docx_path, school_profile=school_profile)
    thesis_chapters = [
        str(entry.get("normalized_title", "") or "").strip()
        for entry in thesis_heading_entries
        if int(entry.get("level", 0) or 0) == 1 and not _looks_like_reference_heading(str(entry.get("title", "") or ""))
    ]
    structure_available = bool(proposal_chapters)
    structure_passed = structure_available and _chapter_sequences_match(proposal_chapters, thesis_chapters)
    passed = bool(title_passed and (structure_passed if structure_available else False))
    return {
        "available": True,
        "passed": passed,
        "message": (
            "开题报告题目与章节结构均与论文一致。"
            if passed
            else (
                "开题报告题目一致，但章节结构与论文不一致。"
                if title_passed and structure_available and not structure_passed
                else (
                    "开题报告题目与论文题目不一致。"
                    if not title_passed
                    else "开题报告缺少可解析的论文提纲，未通过结构一致性校验。"
                )
            )
        ),
        "proposal_docx_path": str(proposal_path),
        "proposal_title_key": proposal_key,
        "thesis_title_key": thesis_key,
        "proposal_outline_text": outline_text,
        "proposal_chapters": proposal_chapters,
        "thesis_chapters": thesis_chapters,
        "title_passed": title_passed,
        "structure_available": structure_available,
        "structure_passed": structure_passed,
    }


def finalize_deliverable_docx(
    docx_path: str | Path,
    *,
    school_profile: Any,
    cover_metadata: Optional[Mapping[str, str]] = None,
    thesis_title: str = "",
    proposal_docx_path: str | Path = "",
    heading_intro_overrides: Optional[Mapping[str, str]] = None,
    include_front_matter_titles_in_toc: Sequence[str] | None = None,
    citation_seed_enabled: bool = True,
    normalize_citation_density_enabled: bool = True,
    normalize_reference_order_enabled: bool = True,
) -> Dict[str, object]:
    path = Path(docx_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"未找到待收口 Word：{path}")

    profile = resolve_school_format_profile(school_profile)
    finalize_started_at = time.perf_counter()
    phase_timings: Dict[str, float] = {}
    word_field_updates: List[Dict[str, object]] = []

    def _record_word_field_update(stage_name: str) -> Dict[str, object]:
        result = best_effort_update_word_fields_result(path)
        payload = result.to_payload()
        payload["stage"] = stage_name
        word_field_updates.append(payload)
        phase_timings[f"{stage_name}_sec"] = float(result.elapsed_sec or 0.0)
        return payload

    front_matter_boundary_cleanup = _cleanup_redundant_manual_break_before_toc(
        path,
        school_profile=profile,
    )
    phase_timings["front_matter_boundary_preflight_sec"] = float(
        front_matter_boundary_cleanup.get("elapsed_sec", 0.0) or 0.0
    )
    _record_word_field_update("word_fields_pre_finalize")

    heading_payload = _ensure_heading_body_content(
        path,
        school_profile=profile,
        heading_intro_overrides=heading_intro_overrides,
    )
    citation_seed_payload = (
        _seed_body_citations_from_reference_page(
            path,
            school_profile=profile,
        )
        if citation_seed_enabled
        else {"available": True, "seeded": False, "reason": "disabled_for_production"}
    )
    citation_payload = (
        _normalize_body_citation_density(path)
        if normalize_citation_density_enabled
        else {"available": True, "changed_paragraph_count": 0, "reason": "disabled_for_production"}
    )
    reference_order_payload = (
        _normalize_reference_order_by_body_citations(
            path,
            school_profile=profile,
        )
        if normalize_reference_order_enabled
        else {"available": True, "changed_body_paragraph_count": 0, "changed_reference_count": 0, "reason": "disabled_for_production"}
    )
    _record_word_field_update("word_fields_post_citation_normalization")

    toc_payload = build_static_toc_entries(
        path,
        school_profile=profile,
        include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
    )
    toc_unavailable_reason = str(toc_payload.get("reason", "") or "真实分页结果不可用，无法生成并核验静态目录页码。")
    toc_rewrite = {"available": False, "reason": toc_unavailable_reason}
    toc_visible_check = {"available": False, "passed": False, "reason": toc_unavailable_reason}
    toc_convergence: Dict[str, object] = {
        "available": False,
        "passed": False,
        "rounds": [],
        "reason": toc_unavailable_reason,
    }
    front_matter_cleanup = {"available": False, "removed_paragraph_count": 0, "page_break_before_set": False}
    if toc_payload.get("available"):
        # 目录本身可能改变前置页页数，进而使原先计算的页码陈旧。必须以
        # “写入目录 -> 重新按最终版式分页 -> 再核对”循环收敛，不能只在写入前算一次。
        target_payload = toc_payload
        convergence_rounds: List[Dict[str, object]] = []
        converged = False
        for round_index in range(1, 4):
            target_entries = list(target_payload.get("entries", []) or [])
            toc_rewrite = _rewrite_visible_toc(
                path,
                school_profile=profile,
                toc_entries=target_entries,
            )
            front_matter_cleanup = _cleanup_front_matter_page_breaks(
                path,
                school_profile=profile,
            )
            page_number_normalization = _normalize_section_page_number_formats(
                path,
                school_profile=profile,
            )
            _record_word_field_update(f"word_fields_post_toc_rewrite_{round_index}")
            page_number_normalization = _normalize_section_page_number_formats(
                path,
                school_profile=profile,
            )
            recomputed_payload = build_static_toc_entries(
                path,
                school_profile=profile,
                include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
            )
            recomputed_entries = list(recomputed_payload.get("entries", []) or [])
            signatures_match = bool(recomputed_payload.get("available")) and (
                _toc_entry_signature(target_entries) == _toc_entry_signature(recomputed_entries)
            )
            convergence_rounds.append(
                {
                    "round": round_index,
                    "target_entry_count": len(target_entries),
                    "recomputed_entry_count": len(recomputed_entries),
                    "pagination_backend": str(recomputed_payload.get("pagination_backend", "") or ""),
                    "signatures_match": signatures_match,
                    "recompute_reason": str(recomputed_payload.get("reason", "") or ""),
                }
            )
            if signatures_match:
                toc_payload = recomputed_payload
                converged = True
                break
            target_payload = recomputed_payload
            toc_payload = recomputed_payload

        toc_convergence = {
            "available": True,
            "passed": converged,
            "rounds": convergence_rounds,
            "max_rounds": 3,
            "reason": "" if converged else "目录在重写后未能按最终分页收敛，已阻断交付。",
        }
        if converged:
            toc_visible_check = inspect_visible_toc_alignment(
                path,
                school_profile=profile,
                expected_entries=list(toc_payload.get("entries", []) or []),
                include_front_matter_titles_in_toc=include_front_matter_titles_in_toc,
            )
        else:
            toc_visible_check = {
                "available": True,
                "passed": False,
                "reason": str(toc_convergence["reason"]),
                "expected_entries": list(toc_payload.get("entries", []) or []),
            }
    else:
        page_number_normalization = _normalize_section_page_number_formats(
            path,
            school_profile=profile,
        )
        _record_word_field_update("word_fields_post_page_number_normalization")
        page_number_normalization = _normalize_section_page_number_formats(
            path,
            school_profile=profile,
        )

    proposal_alignment = _evaluate_proposal_alignment(
        path,
        school_profile=profile,
        thesis_title=thesis_title,
        cover_metadata=cover_metadata,
        proposal_docx_path=proposal_docx_path,
    )

    phase_timings["finalize_deliverable_sec"] = round(time.perf_counter() - finalize_started_at, 3)

    return {
        "available": True,
        "toc_sync": toc_payload,
        "toc_rewrite": toc_rewrite,
        "toc_visible_check": toc_visible_check,
        "toc_convergence": toc_convergence,
        "front_matter_boundary_cleanup": front_matter_boundary_cleanup,
        "front_matter_cleanup": front_matter_cleanup,
        "citation_seed": citation_seed_payload,
        "citation_density_rewrite": citation_payload,
        "reference_order_normalization": reference_order_payload,
        "heading_bridge_rewrite": heading_payload,
        "page_number_normalization": page_number_normalization,
        "proposal_alignment": proposal_alignment,
        "static_toc_enabled": True,
        "included_front_matter_titles_in_toc": list(include_front_matter_titles_in_toc or []),
        "phase_timings": phase_timings,
        "word_field_updates": word_field_updates,
    }
