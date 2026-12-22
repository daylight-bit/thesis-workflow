# -*- coding: utf-8 -*-
"""桂林电子科技大学建环 2024 论文格式真值策略。

该模块只负责把用户提供的官方 `.doc` 格式要求锁定为桂电建环规则包的
最高排版真值，并生成机器可读的基线报告。实际 Word 生成仍走现有
`build_final_document(...)` 主链路。
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict
import hashlib
import shutil
import subprocess
import time
import zipfile

from docx import Document
from lxml import etree

from .docx_parser import quick_parse_docx
from .optional_features import get_libreoffice_executable, get_libreoffice_user_installation_uri
from .project_paths import get_project_paths


GUET_BUILDING_ENV_PROFILE_NAME = "guet_building_environment_2024_undergrad"
GUET_BUILDING_ENV_OFFICIAL_DOC = r"F:\Downloads\Browser\毕业设计（论文）撰写格式要求(建环2024年版）.doc"
GUET_BUILDING_ENV_MIRROR_DOCX = "templates/official_format_mirror.docx"
GUET_FORMAT_BASELINE_ARTIFACT_NAME = "guet_format_baseline_report.json"
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def is_guet_building_environment_profile(profile: Any) -> bool:
    """判断当前 profile 是否为桂电建环 2024 本科论文规则包。"""

    name = str(getattr(profile, "name", "") or "").strip().lower()
    school_scope_key = str(getattr(profile, "school_scope_key", "") or "").strip().lower()
    major_scope_key = str(getattr(profile, "major_scope_key", "") or "").strip().lower()
    return (
        name == GUET_BUILDING_ENV_PROFILE_NAME
        or (school_scope_key == "guet" and major_scope_key == "building_environment")
    )


def get_guet_official_format_doc_path(profile: Any = None, override_path: str | Path = "") -> Path:
    raw = str(override_path or "").strip() or str(getattr(profile, "official_format_doc", "") or "").strip()
    return Path(raw or GUET_BUILDING_ENV_OFFICIAL_DOC).expanduser().resolve()


def get_guet_official_format_mirror_path(
    *,
    profile: Any = None,
    rule_pack_root: str | Path = "",
    override_path: str | Path = "",
) -> Path:
    raw = str(override_path or "").strip() or str(getattr(profile, "official_format_mirror_docx", "") or "").strip()
    raw = raw or GUET_BUILDING_ENV_MIRROR_DOCX
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    if rule_pack_root:
        return (Path(rule_pack_root).expanduser().resolve() / candidate).resolve()
    return (get_project_paths().config_dir / "rule_packs" / "guet" / "building_environment_2024_undergrad" / candidate).resolve()


def file_sha256(path: str | Path) -> str:
    resolved = Path(path).expanduser().resolve()
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _convert_doc_to_docx(source_doc: Path, output_docx: Path) -> Dict[str, object]:
    executable = get_libreoffice_executable()
    if not executable:
        return {
            "converted": False,
            "error": "libreoffice_missing",
            "message": "未检测到 LibreOffice，无法将桂电官方 .doc 规范转换为 .docx 镜像。",
        }
    output_docx.parent.mkdir(parents=True, exist_ok=True)
    started_at = time.perf_counter()
    with TemporaryDirectory(prefix="guet_format_convert_") as temp_dir:
        command = [
            executable,
            "--headless",
            f"-env:UserInstallation={get_libreoffice_user_installation_uri()}",
            "--convert-to",
            "docx",
            "--outdir",
            temp_dir,
            str(source_doc),
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=120,
        )
        converted_candidates = sorted(Path(temp_dir).glob("*.docx"))
        if completed.returncode != 0 or not converted_candidates:
            return {
                "converted": False,
                "error": "libreoffice_convert_failed",
                "return_code": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }
        shutil.copy2(converted_candidates[0], output_docx)
    return {
        "converted": True,
        "elapsed_sec": round(time.perf_counter() - started_at, 3),
        "output_docx": str(output_docx),
    }


def ensure_guet_official_format_mirror(
    *,
    profile: Any = None,
    rule_pack_root: str | Path = "",
    official_format_doc: str | Path = "",
    mirror_docx: str | Path = "",
) -> Dict[str, object]:
    """确保外部官方 `.doc` 已转换为规则包内 `.docx` 镜像。"""

    source_path = get_guet_official_format_doc_path(profile, official_format_doc)
    mirror_path = get_guet_official_format_mirror_path(
        profile=profile,
        rule_pack_root=rule_pack_root,
        override_path=mirror_docx,
    )
    if not source_path.exists():
        return {
            "available": False,
            "passed": False,
            "official_format_doc": str(source_path),
            "official_format_mirror_docx": str(mirror_path),
            "mismatched_fields": ["official_format_doc_missing"],
            "error": f"桂电建环官方格式文档不存在：{source_path}",
        }
    needs_convert = not mirror_path.exists()
    if mirror_path.exists() and source_path.stat().st_mtime > mirror_path.stat().st_mtime:
        needs_convert = True
    conversion = {"converted": False, "reason": "mirror_up_to_date"}
    if needs_convert:
        conversion = _convert_doc_to_docx(source_path, mirror_path)
        if not conversion.get("converted", False):
            return {
                "available": False,
                "passed": False,
                "official_format_doc": str(source_path),
                "official_format_mirror_docx": str(mirror_path),
                "mismatched_fields": [str(conversion.get("error", "convert_failed"))],
                "conversion": conversion,
            }
    return {
        "available": mirror_path.exists(),
        "passed": mirror_path.exists(),
        "official_format_doc": str(source_path),
        "official_format_mirror_docx": str(mirror_path),
        "official_format_sha256": file_sha256(source_path),
        "official_format_mirror_sha256": file_sha256(mirror_path) if mirror_path.exists() else "",
        "conversion": conversion,
    }


def _section_page_number_formats(docx_path: Path) -> list[str]:
    formats: list[str] = []
    with zipfile.ZipFile(docx_path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    for section_node in root.xpath("//w:sectPr", namespaces=WORD_NS):
        page_number_node = section_node.find("w:pgNumType", namespaces=WORD_NS)
        if page_number_node is None:
            formats.append("")
            continue
        page_format = page_number_node.get(f"{{{WORD_NS['w']}}}fmt", "") or ""
        formats.append(page_format or "decimal")
    return formats


def _section_layouts(docx_path: Path) -> list[Dict[str, float]]:
    document = Document(str(docx_path))
    layouts: list[Dict[str, float]] = []
    for section in document.sections:
        layouts.append(
            {
                "top_margin_cm": round(float(section.top_margin.cm), 2),
                "bottom_margin_cm": round(float(section.bottom_margin.cm), 2),
                "left_margin_cm": round(float(section.left_margin.cm), 2),
                "right_margin_cm": round(float(section.right_margin.cm), 2),
                "header_distance_cm": round(float(section.header_distance.cm), 2),
                "footer_distance_cm": round(float(section.footer_distance.cm), 2),
            }
        )
    return layouts


def _first_table_signature(parsed) -> Dict[str, object]:
    if not parsed.tables:
        return {"shape": [], "texts": []}
    table = parsed.tables[0]
    texts: list[str] = []
    for row in table.rows:
        for cell in row:
            value = str(cell or "").strip()
            if value:
                texts.append(value)
    return {"shape": [len(row) for row in table.rows], "texts": texts[:30]}


def _required_text_checks(text: str) -> Dict[str, bool]:
    compact = str(text or "")
    no_space = "".join(compact.split())
    return {
        "cover": all(item in no_space for item in ("本科毕业设计（论文）", "封面由系统导出", "年月日")),
        "abstract_cn": all(item in no_space for item in ("摘要", "关键词：", "20磅行距")),
        "abstract_en": all(item in compact for item in ("Abstract", "Key words", "300-500")),
        "toc": all(item in no_space for item in ("目录", "至少有二个层次", "罗马字母")),
        "body": all(item in compact for item in ("页边距上下各为2.5", "行间距取固定值", "首行缩进两个字")),
        "header_image": "页眉是图片" in compact,
        "tables_figures": all(item in compact for item in ("表1-1", "图1-1", "三线表", "续表")),
        "acknowledgement": all(item in no_space for item in ("谢辞", "指导老师的姓名", "页面2/3")),
        "references": all(item in compact for item in ("参考文献", "另起一页", "五号Times New Roman")),
        "reference_count": "参考文献15篇以上，至少2篇英文" in compact,
        "appendix": all(item in no_space for item in ("附录", "附录的页码需要单独编号")),
        "binding_order": "(1)封面" in no_space and "(8)附录" in no_space,
    }


def extract_guet_format_signature(docx_path: str | Path) -> Dict[str, object]:
    resolved = Path(docx_path).expanduser().resolve()
    parsed = quick_parse_docx(resolved)
    first_table = _first_table_signature(parsed)
    searchable_text = "\n".join(str(item or "") for item in parsed.paragraphs)
    return {
        "path": str(resolved),
        "table_count": parsed.table_count,
        "section_count": parsed.section_count,
        "paragraph_count": parsed.paragraph_count,
        "toc_field_count": parsed.toc_field_count,
        "page_number_field_count": parsed.page_number_field_count,
        "first_table_shape": first_table["shape"],
        "first_table_texts": first_table["texts"],
        "section_page_number_formats": _section_page_number_formats(resolved),
        "section_layouts": _section_layouts(resolved),
        "required_text_checks": _required_text_checks(searchable_text),
    }


def collect_guet_format_baseline_report(
    *,
    profile: Any = None,
    rule_pack_root: str | Path = "",
    official_format_doc: str | Path = "",
    mirror_docx: str | Path = "",
) -> Dict[str, object]:
    if profile is not None and not is_guet_building_environment_profile(profile):
        return {
            "available": False,
            "required": False,
            "passed": True,
            "format_baseline_check": "SKIP",
            "official_format_doc": "",
            "official_format_mirror_docx": "",
            "official_format_signature": {},
            "mismatched_fields": [],
        }

    mirror_report = ensure_guet_official_format_mirror(
        profile=profile,
        rule_pack_root=rule_pack_root,
        official_format_doc=official_format_doc,
        mirror_docx=mirror_docx,
    )
    if not mirror_report.get("passed", False):
        return {
            "available": False,
            "required": True,
            "passed": False,
            "format_baseline_check": "FAIL",
            "official_format_doc": mirror_report.get("official_format_doc", ""),
            "official_format_mirror_docx": mirror_report.get("official_format_mirror_docx", ""),
            "official_format_sha256": mirror_report.get("official_format_sha256", ""),
            "official_format_mirror_sha256": mirror_report.get("official_format_mirror_sha256", ""),
            "official_format_signature": {},
            "mismatched_fields": list(mirror_report.get("mismatched_fields", []) or []),
            "conversion": dict(mirror_report.get("conversion", {}) or {}),
            "error": mirror_report.get("error", ""),
        }

    mirror_path = Path(str(mirror_report["official_format_mirror_docx"])).expanduser().resolve()
    signature = extract_guet_format_signature(mirror_path)
    required_checks = dict(signature.get("required_text_checks", {}) or {})
    failed_checks = [key for key, passed in required_checks.items() if not passed]
    passed = not failed_checks
    return {
        "available": True,
        "required": True,
        "passed": passed,
        "format_baseline_check": "PASS" if passed else "FAIL",
        "official_format_doc": mirror_report.get("official_format_doc", ""),
        "official_format_mirror_docx": str(mirror_path),
        "official_format_sha256": mirror_report.get("official_format_sha256", ""),
        "official_format_mirror_sha256": mirror_report.get("official_format_mirror_sha256", ""),
        "official_format_signature": signature,
        "mismatched_fields": failed_checks,
        "conversion": dict(mirror_report.get("conversion", {}) or {}),
    }


def ensure_guet_format_baseline(
    *,
    profile: Any = None,
    rule_pack_root: str | Path = "",
    official_format_doc: str | Path = "",
    mirror_docx: str | Path = "",
) -> Dict[str, object]:
    report = collect_guet_format_baseline_report(
        profile=profile,
        rule_pack_root=rule_pack_root,
        official_format_doc=official_format_doc,
        mirror_docx=mirror_docx,
    )
    if not report.get("required", False):
        return report
    if not report.get("available", False):
        raise FileNotFoundError(str(report.get("error", "桂电建环官方格式基线不可用。")))
    if not report.get("passed", False):
        raise AssertionError("桂电建环官方格式基线校验失败：" + ",".join(report.get("mismatched_fields", []) or []))
    return report
