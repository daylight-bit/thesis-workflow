"""
渲染级验收。
重点处理“空白页只有页码”这类仅靠 XML 难以判断的问题。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
from typing import Any, Dict, List, Optional
import subprocess
import uuid

import fitz  # PyMuPDF

from .optional_features import (
    detect_optional_features,
    get_libreoffice_executable,
    get_libreoffice_user_installation_uri,
)
from src.utils.office_runtime import cleanup_new_office_processes, run_office_worker, snapshot_office_processes


SOFFICE_CONVERT_TIMEOUT_SECONDS = 120
RENDER_VALIDATION_TIMEOUT_SECONDS = 180


@dataclass
class RenderValidationResult:
    available: bool
    passed: bool
    message: str
    page_metrics: List[dict]
    render_backend: str = ""
    timed_out_stage: str = ""
    phase_timings: Dict[str, float] = field(default_factory=dict)
    pdf_export_succeeded: bool = False
    cleanup: Dict[str, Any] = field(default_factory=dict)
    export_stdout: str = ""
    export_stderr: str = ""
    output_pdf_path: str = ""
    full_render_regression_confirmed: bool = False

    def to_payload(self) -> Dict[str, Any]:
        return {
            "available": self.available,
            "passed": self.passed,
            "message": self.message,
            "page_metrics": list(self.page_metrics or []),
            "render_backend": self.render_backend,
            "timed_out_stage": self.timed_out_stage,
            "phase_timings": dict(self.phase_timings or {}),
            "pdf_export_succeeded": self.pdf_export_succeeded,
            "cleanup": dict(self.cleanup or {}),
            "export_stdout": self.export_stdout,
            "export_stderr": self.export_stderr,
            "output_pdf_path": self.output_pdf_path,
            "full_render_regression_confirmed": self.full_render_regression_confirmed,
        }


def _looks_like_visible_page_number(lines: List[str]) -> bool:
    if len(lines) != 1:
        return False
    token = str(lines[0] or "").strip().replace(" ", "")
    if not token:
        return False
    if re.fullmatch(r"\d{1,4}", token):
        return True
    if re.fullmatch(r"[IVXLCDMivxlcdm]{1,12}", token):
        return True
    return False


def _looks_like_heading_line(text: str) -> bool:
    value = str(text or "").strip()
    # “一、绪论：……”这类框架说明已经包含实质正文，不是悬在页末的纯标题。
    if re.match(r"^[^：:]+[：:].+", value):
        return False
    # 开题报告的论文框架位于可跨页表格内，二级标题会作为目录型单行出现；
    # 仅凭 PDF 页面末行无法判断其后的内容是否在下一页连续，故不将其误判为
    # 孤立标题。一级章标题仍保留页末检测。
    if re.match(r"^[（(][一二三四五六七八九十\d]+[）)]", value):
        return False
    # 静态目录中的“参考文献……页码”并非正文页底的孤立标题，不能误判。
    if re.match(r"^参考文献[.．·…\s]{3,}\d+\s*$", value):
        return False
    return bool(re.match(r"^(?:第[一二三四五六七八九十\d]+章|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[）)]|\d+(?:\.\d+){0,3}[、.]|绪论|引言|结论|参考文献)", value))


def _collect_page_layout_issues(page: Any, page_number: int) -> List[Dict[str, Any]]:
    """检查标题孤立在页底、图表题注孤立在页首/页尾等常见提交版式问题。"""
    blocks = [block for block in page.get_text("blocks") if str(block[4] or "").strip()]
    blocks.sort(key=lambda item: (float(item[1]), float(item[0])))
    issues: List[Dict[str, Any]] = []
    height = float(page.rect.height or 0.0)
    if blocks:
        block_lines = [line.strip() for line in str(blocks[-1][4] or "").strip().splitlines() if line.strip()]
        last_text = block_lines[-1] if block_lines else ""
        # 仅当页底文字块本身就是单行标题时才判为孤立标题。表格单元格中的
        # 多行正文可能恰好以章节名收尾，不能据此误报版式错误。
        if len(block_lines) == 1 and _looks_like_heading_line(last_text) and float(blocks[-1][3]) > height * 0.60:
            issues.append({"type": "orphan_heading_at_page_bottom", "text": last_text, "page_number": page_number})
        first_text = str(blocks[0][4] or "").strip().splitlines()[0].strip()
        caption_pattern = r"^(?:图|表)\s*\d+(?:[-.．]\d+)?"
        if re.match(caption_pattern, first_text) and float(blocks[0][1]) < height * 0.35:
            issues.append({"type": "caption_at_page_top_without_visible_object", "text": first_text, "page_number": page_number})
        if re.match(caption_pattern, last_text) and float(blocks[-1][3]) > height * 0.65:
            issues.append({"type": "caption_at_page_bottom_without_visible_object", "text": last_text, "page_number": page_number})
    return issues


def _without_visible_page_number(lines: List[str]) -> List[str]:
    result = [str(item or "").strip() for item in lines if str(item or "").strip()]
    if result and _looks_like_visible_page_number([result[0]]):
        result = result[1:]
    if result and _looks_like_visible_page_number([result[-1]]):
        result = result[:-1]
    return result


def _collect_sparse_body_continuation_issues(page_metrics: List[dict]) -> List[Dict[str, Any]]:
    """识别正文只剩一至三行、下一页另起参考文献等章节的孤立尾页。"""
    issues: List[Dict[str, Any]] = []
    terminal_headings = ("参考文献", "致谢", "谢辞", "附录")
    for index in range(1, max(1, len(page_metrics) - 1)):
        if index + 1 >= len(page_metrics):
            break
        current = page_metrics[index]
        next_page = page_metrics[index + 1]
        if int(current.get("image_count", 0) or 0) > 0:
            continue
        current_lines = _without_visible_page_number(list(current.get("lines", []) or []))
        next_lines = _without_visible_page_number(list(next_page.get("lines", []) or []))
        if not current_lines or len(current_lines) > 3 or not next_lines:
            continue
        compact_current = re.sub(r"\s+", "", "".join(current_lines))
        if len(compact_current) > 120:
            continue
        if any(compact_current.startswith(heading) for heading in terminal_headings):
            continue
        next_first = re.sub(r"\s+", "", next_lines[0])
        if not any(next_first.startswith(heading) for heading in terminal_headings):
            continue
        issues.append({
            "type": "sparse_body_continuation_page",
            "page_number": int(current.get("page_number", index + 1) or index + 1),
            "line_count": len(current_lines),
            "text": "".join(current_lines)[:120],
            "next_section": next_first[:40],
        })
    return issues


def _is_continuous_proposal_heading(issue: Dict[str, Any], page_metrics: List[dict]) -> bool:
    """LibreOffice 会忽略表格内 keepNext；前后页内容连续时不误报为断页。"""
    if issue.get("type") != "orphan_heading_at_page_bottom":
        return False
    page_number = int(issue.get("page_number", 0) or 0)
    current_page_text = ""
    if 1 <= page_number <= len(page_metrics):
        current_page_text = str(page_metrics[page_number - 1].get("text", "") or "")
    # 开题报告“论文框架”中的章节标题只是目录式清单；该表格可自然跨页，
    # LibreOffice 不能把清单末行误判为正文孤立标题。
    if "四、论文框架" in current_page_text and re.match(r"^[一二三四五六七八九十]+、", str(issue.get("text", "") or "").strip()):
        return True
    expected_prefix = {
        "三、论文工作进度安排": "第一阶段",
        "四、论文框架": "一、",
    }.get(str(issue.get("text", "") or "").strip())
    if not expected_prefix:
        return False
    next_page_index = page_number
    if next_page_index >= len(page_metrics):
        return False
    next_lines = list(page_metrics[next_page_index].get("lines", []) or [])
    return bool(next_lines and str(next_lines[0]).replace(" ", "").startswith(expected_prefix))


def _build_export_result(
    *,
    backend: str,
    pdf_path: Optional[Path],
    available: bool,
    success: bool,
    message: str,
    elapsed_sec: float,
    stdout: str = "",
    stderr: str = "",
    timed_out_stage: str = "",
    cleanup: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    phase_key = "soffice_convert_sec" if backend == "libreoffice" else "word_com_export_sec"
    return {
        "backend": backend,
        "pdf_path": str(pdf_path) if pdf_path else "",
        "available": available,
        "success": success,
        "message": message,
        "timed_out_stage": timed_out_stage,
        "phase_timings": {phase_key: round(elapsed_sec, 3)},
        "stdout": stdout,
        "stderr": stderr,
        "cleanup": dict(cleanup or {}),
    }


def _export_pdf_via_libreoffice(docx_path: Path, output_dir: Path) -> Dict[str, Any]:
    executable = get_libreoffice_executable()
    if not executable:
        return _build_export_result(
            backend="libreoffice",
            pdf_path=None,
            available=False,
            success=False,
            message="未检测到 LibreOffice 可执行文件。",
            elapsed_sec=0.0,
        )
    baseline_processes = snapshot_office_processes()
    started_at = time.perf_counter()
    started_timestamp = time.time()
    prior_pdfs = {item.resolve() for item in output_dir.glob("*.pdf")}
    user_installation_uri = get_libreoffice_user_installation_uri()

    def convert(profile_uri: str) -> subprocess.CompletedProcess[str]:
        command = [
            executable,
            "--headless",
            f"-env:UserInstallation={profile_uri}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(output_dir),
            str(docx_path),
        ]
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=SOFFICE_CONVERT_TIMEOUT_SECONDS,
        )
    try:
        completed = convert(user_installation_uri)
        # 固定 profile 被异常退出的 soffice 占用时，首次转换可能无输出失败。
        # 对同一份文件用唯一的临时 profile 重试一次，避免把瞬态锁竞争误报为
        # 文档渲染失败；重试仍失败才进入正式阻断。
        if completed.returncode != 0:
            retry_profile = (output_dir / f".libreoffice-profile-{uuid.uuid4().hex}").resolve()
            retry_uri = f"file:///{retry_profile.as_posix()}"
            completed = convert(retry_uri)
    except subprocess.TimeoutExpired as exc:
        cleanup = cleanup_new_office_processes(baseline_processes)
        elapsed_sec = round(time.perf_counter() - started_at, 3)
        return _build_export_result(
            backend="libreoffice",
            pdf_path=None,
            available=True,
            success=False,
            message="LibreOffice 转 PDF 超时。",
            elapsed_sec=elapsed_sec,
            stdout=str(exc.stdout or ""),
            stderr=str(exc.stderr or ""),
            timed_out_stage="soffice_convert",
            cleanup=cleanup,
        )

    cleanup = cleanup_new_office_processes(baseline_processes)
    elapsed_sec = round(time.perf_counter() - started_at, 3)
    pdf_path = output_dir / f"{docx_path.stem}.pdf"
    # 某些 Windows LibreOffice 版本在 --convert-to 遇到中文文件名时会成功
    # 导出，却把目标文件名截断为 ASCII 前缀。不能因文件名编码兼容问题把
    # 已生成的 PDF 误判成渲染失败；仅接受本次命令开始后新出现的 PDF。
    if not pdf_path.exists() and completed.returncode == 0:
        generated_pdfs = [
            item.resolve()
            for item in output_dir.glob("*.pdf")
            if item.resolve() not in prior_pdfs and item.stat().st_mtime >= started_timestamp - 1
        ]
        if len(generated_pdfs) == 1:
            pdf_path = generated_pdfs[0]
    success = completed.returncode == 0 and pdf_path.exists()
    return _build_export_result(
        backend="libreoffice",
        pdf_path=pdf_path if success else None,
        available=True,
        success=success,
        message="LibreOffice 导出 PDF 完成。" if success else "LibreOffice 未成功导出 PDF。",
        elapsed_sec=elapsed_sec,
        stdout=str(completed.stdout or ""),
        stderr=str(completed.stderr or ""),
        cleanup=cleanup,
    )


def _export_pdf_via_word_com(docx_path: Path, output_dir: Path, *, timeout_sec: int) -> Dict[str, Any]:
    baseline_processes = snapshot_office_processes()
    started_at = time.perf_counter()
    worker_result = run_office_worker(
        "export_pdf_via_word_com",
        args=[str(docx_path), str(output_dir)],
        timeout_sec=max(1, int(timeout_sec)),
    )
    cleanup = cleanup_new_office_processes(baseline_processes)
    elapsed_sec = round(time.perf_counter() - started_at, 3)
    if worker_result.get("timed_out", False):
        return _build_export_result(
            backend="word_com",
            pdf_path=None,
            available=True,
            success=False,
            message="Word COM 导出 PDF 超时。",
            elapsed_sec=elapsed_sec,
            stdout=str(worker_result.get("stdout", "") or ""),
            stderr=str(worker_result.get("stderr", "") or ""),
            timed_out_stage="render_validation_total",
            cleanup=cleanup,
        )

    payload = dict(worker_result.get("payload", {}) or {})
    pdf_path_text = str(payload.get("pdf_path", "") or "").strip()
    resolved_pdf_path = Path(pdf_path_text) if pdf_path_text else None
    return _build_export_result(
        backend="word_com",
        pdf_path=resolved_pdf_path if resolved_pdf_path and resolved_pdf_path.exists() else None,
        available=bool(payload.get("available", False)),
        success=bool(payload.get("success", False)),
        message=str(payload.get("message", "") or "").strip() or "Word COM 导出 PDF 未返回可用消息。",
        elapsed_sec=elapsed_sec,
        stdout=str(worker_result.get("stdout", "") or ""),
        stderr=str(worker_result.get("stderr", "") or ""),
        timed_out_stage=str(payload.get("timed_out_stage", "") or ""),
        cleanup=cleanup,
    )


def render_validation_to_payload(result: RenderValidationResult) -> Dict[str, Any]:
    return result.to_payload()


def validate_blank_numbered_pages(
    docx_path: str | Path, *, retain_pdf_dir: str | Path | None = None,
    allow_word_fallback: bool = True,
) -> RenderValidationResult:
    """检查是否存在“除页码外几乎空白”的页面。"""
    features = detect_optional_features()
    path = Path(docx_path).expanduser().resolve()
    if not path.exists():
        return RenderValidationResult(
            available=False,
            passed=False,
            message="目标文档不存在。",
            page_metrics=[],
            phase_timings={"render_validation_sec": 0.0},
        )

    started_at = time.perf_counter()
    from contextlib import nullcontext
    if retain_pdf_dir is not None:
        retained = Path(retain_pdf_dir).expanduser().resolve()
        retained.mkdir(parents=True, exist_ok=True)
        render_directory = nullcontext(str(retained))
    else:
        render_directory = TemporaryDirectory(prefix="render_validate_", dir=path.parent)
    with render_directory as temp_dir:
        temp_path = Path(temp_dir)
        export_result: Dict[str, Any] = {}
        if features.libreoffice:
            export_result = _export_pdf_via_libreoffice(path, temp_path)
        if not export_result.get("success", False) and features.win32com and allow_word_fallback:
            remaining_total_sec = max(0, RENDER_VALIDATION_TIMEOUT_SECONDS - int(time.perf_counter() - started_at))
            if remaining_total_sec <= 0:
                total_elapsed = round(time.perf_counter() - started_at, 3)
                phase_timings = dict(export_result.get("phase_timings", {}) or {})
                phase_timings["render_validation_sec"] = total_elapsed
                return RenderValidationResult(
                    available=True,
                    passed=False,
                    message="渲染校验总超时，未启动 Word COM 回退。",
                    page_metrics=[],
                    render_backend=str(export_result.get("backend", "") or ""),
                    timed_out_stage="render_validation_total",
                    phase_timings=phase_timings,
                    pdf_export_succeeded=False,
                    cleanup=dict(export_result.get("cleanup", {}) or {}),
                    export_stdout=str(export_result.get("stdout", "") or ""),
                    export_stderr=str(export_result.get("stderr", "") or ""),
                    output_pdf_path=str(export_result.get("pdf_path", "") or ""),
                )
            export_result = _export_pdf_via_word_com(path, temp_path, timeout_sec=remaining_total_sec)
        if not export_result:
            export_result = {
                "backend": "",
                "pdf_path": "",
                "available": False,
                "success": False,
                "message": "未检测到可用渲染器。",
                "timed_out_stage": "",
                "phase_timings": {},
                "stdout": "",
                "stderr": "",
                "cleanup": {},
            }

        total_elapsed = round(time.perf_counter() - started_at, 3)
        phase_timings = dict(export_result.get("phase_timings", {}) or {})
        phase_timings["render_validation_sec"] = total_elapsed

        pdf_path_text = str(export_result.get("pdf_path", "") or "").strip()
        if export_result.get("timed_out_stage"):
            return RenderValidationResult(
                available=True,
                passed=False,
                message=str(export_result.get("message", "") or "渲染校验超时。"),
                page_metrics=[],
                render_backend=str(export_result.get("backend", "") or ""),
                timed_out_stage=str(export_result.get("timed_out_stage", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=False,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=pdf_path_text,
            )
        if not export_result.get("success", False):
            return RenderValidationResult(
                available=False,
                passed=False,
                message=str(export_result.get("message", "") or "未检测到 Word/LibreOffice 渲染器，无法执行空白页渲染校验。"),
                page_metrics=[],
                render_backend=str(export_result.get("backend", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=False,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=pdf_path_text,
            )

        pdf_path = Path(pdf_path_text).expanduser().resolve()
        document = fitz.open(str(pdf_path))
        suspicious_pages: List[dict] = []
        page_metrics: List[dict] = []
        render_error_pages: List[dict] = []
        layout_issues: List[dict] = []
        render_error_markers = (
            "错误!未定义书签",
            "错误！未定义书签",
            "Error! Bookmark not defined",
            "Error! No table of contents entries found",
        )
        try:
            for page_index in range(document.page_count):
                page = document.load_page(page_index)
                text = page.get_text("text").strip()
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                metrics = {
                    "page_number": page_index + 1,
                    "line_count": len(lines),
                    "text_length": len(text),
                    "lines": lines[:10],
                    "text": text,
                    "image_count": len(page.get_images(full=True)),
                }
                page_metrics.append(metrics)
                layout_issues.extend(_collect_page_layout_issues(page, page_index + 1))
                if len(lines) <= 1 and len(text) <= 6 and _looks_like_visible_page_number(lines):
                    suspicious_pages.append(metrics)
                matched_markers = [marker for marker in render_error_markers if marker in text]
                if matched_markers:
                    render_error_pages.append({**metrics, "matched_markers": matched_markers})
        finally:
            document.close()

        layout_issues = [
            item for item in layout_issues
            if not _is_continuous_proposal_heading(item, page_metrics)
        ]
        sparse_body_continuations = _collect_sparse_body_continuation_issues(page_metrics)

        if render_error_pages:
            pages = ",".join(str(item["page_number"]) for item in render_error_pages)
            return RenderValidationResult(
                available=True,
                passed=False,
                message=f"渲染页检测到目录错误文本，页码页：{pages}",
                page_metrics=page_metrics,
                render_backend=str(export_result.get("backend", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=True,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=str(pdf_path),
            )
        if suspicious_pages:
            pages = ",".join(str(item["page_number"]) for item in suspicious_pages)
            return RenderValidationResult(
                available=True,
                passed=False,
                message=f"检测到疑似空白页且仍带页码，页码页：{pages}",
                page_metrics=page_metrics,
                render_backend=str(export_result.get("backend", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=True,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=str(pdf_path),
            )
        if sparse_body_continuations:
            pages = ",".join(str(item["page_number"]) for item in sparse_body_continuations)
            return RenderValidationResult(
                available=True,
                passed=False,
                message=f"检测到孤立正文尾页，正文仅剩一至三行后另起参考文献/附录，页码页：{pages}",
                page_metrics=page_metrics,
                render_backend=str(export_result.get("backend", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=True,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=str(pdf_path),
            )
        if layout_issues:
            examples = "；".join(f"第{item['page_number']}页:{item['text']}" for item in layout_issues[:3])
            return RenderValidationResult(
                available=True,
                passed=False,
                message="检测到标题或图表题注孤立的页面版式风险：" + examples,
                page_metrics=page_metrics,
                render_backend=str(export_result.get("backend", "") or ""),
                phase_timings=phase_timings,
                pdf_export_succeeded=True,
                cleanup=dict(export_result.get("cleanup", {}) or {}),
                export_stdout=str(export_result.get("stdout", "") or ""),
                export_stderr=str(export_result.get("stderr", "") or ""),
                output_pdf_path=str(pdf_path),
            )
        return RenderValidationResult(
            available=True,
            passed=True,
            message="未检测到空白编号页。",
            page_metrics=page_metrics,
            render_backend=str(export_result.get("backend", "") or ""),
            phase_timings=phase_timings,
            pdf_export_succeeded=True,
            cleanup=dict(export_result.get("cleanup", {}) or {}),
            export_stdout=str(export_result.get("stdout", "") or ""),
            export_stderr=str(export_result.get("stderr", "") or ""),
            output_pdf_path=str(pdf_path),
        )
