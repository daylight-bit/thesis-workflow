# -*- coding: utf-8 -*-
"""论文流水线全自动验证脚本。"""

from __future__ import annotations

import builtins
import copy
import io
import json
import re
import sys
from contextlib import ExitStack, redirect_stdout
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from unittest.mock import patch

import yaml
from docx import Document

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

CONFIG_PATH = PROJECT_ROOT / "tests" / "integration" / "test_student.yaml"
REPORT_PATH = PROJECT_ROOT / "tests" / "integration" / "verification_report.json"

import thesis_assistant as thesis_module
from src.core.query_planner import QueryPlanner
from thesis_assistant import AssistantRuntimeOptions, ThesisAssistant
from tests.integration.mock_generator import MockGenerator


class DummyClaudeClient:
    def __init__(self, *args, **kwargs) -> None:
        pass


class DummyThesisGenerator:
    def __init__(self, client) -> None:
        self.client = client


@dataclass
class VerificationResult:
    name: str
    status: str
    details: str
    suggestion: str = ""
    payload: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        data = {
            "name": self.name,
            "status": self.status,
            "details": self.details,
        }
        if self.payload:
            data["payload"] = self.payload
        return data


def load_test_config() -> Dict[str, object]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def make_runtime_options(
    config_data: Dict[str, object],
    *,
    dry_run: bool = False,
    auto_verify: bool = False,
) -> AssistantRuntimeOptions:
    return AssistantRuntimeOptions(
        config_path=str(CONFIG_PATH),
        config_data=config_data,
        student_info_data=config_data.get("student", {}),
        mode=str(config_data.get("task", {}).get("mode", "both")),
        topic=str(config_data.get("task", {}).get("topic", "")),
        offline=bool(config_data.get("task", {}).get("offline_mode", False)),
        strict_references=bool(config_data.get("task", {}).get("strict_references", True)),
        reference_threshold=12,
        stage_timeout_seconds=120,
        interactive=False,
        dry_run=dry_run,
        auto_verify=auto_verify,
    )


def _fail_input(*args, **kwargs):
    return ""


def _create_assistant(
    stack: ExitStack,
    mock_generator: MockGenerator,
    temp_root: Path,
    *,
    config_data: Optional[Dict[str, object]] = None,
    dry_run: bool = False,
    auto_verify: bool = False,
) -> ThesisAssistant:
    config_payload = copy.deepcopy(config_data or load_test_config())
    runtime_options = make_runtime_options(
        config_payload,
        dry_run=dry_run,
        auto_verify=auto_verify,
    )

    stack.enter_context(patch.object(thesis_module, "WORKFLOW_STATES_DIR", temp_root / "workflow_states"))
    stack.enter_context(patch.object(thesis_module, "ClaudeClient", DummyClaudeClient))
    stack.enter_context(patch.object(thesis_module, "ThesisGenerator", DummyThesisGenerator))
    stack.enter_context(patch.object(builtins, "input", _fail_input))

    assistant = ThesisAssistant(ai_engine="claude", runtime_options=runtime_options)
    assistant.generator = mock_generator
    assistant.client = mock_generator.client
    assistant.query_planner = QueryPlanner(ai_generator=mock_generator)
    assistant.ai_engine = str(config_payload.get("generation", {}).get("ai_engine", "codex"))
    assistant.state.ai_engine = assistant.ai_engine
    assistant._apply_runtime_options_to_state()
    assistant._apply_loaded_or_configured_student_info()
    return assistant


def _execute_pipeline(
    scenario_name: str,
    mock_generator: MockGenerator,
    *,
    config_data: Optional[Dict[str, object]] = None,
    dry_run: bool = False,
    auto_verify: bool = False,
) -> Tuple[ThesisAssistant, str, Optional[BaseException]]:
    temp_root = PROJECT_ROOT / "tmp_integration_tests" / "full_auto_verification" / scenario_name
    temp_root.mkdir(parents=True, exist_ok=True)

    with ExitStack() as stack:
        assistant = _create_assistant(
            stack,
            mock_generator,
            temp_root,
            config_data=config_data,
            dry_run=dry_run,
            auto_verify=auto_verify,
        )
        output = io.StringIO()
        error: Optional[BaseException] = None
        with redirect_stdout(output):
            try:
                assistant.start(
                    resume=False,
                    topic=assistant.runtime_options.topic,
                    resume_from=assistant.runtime_options.resume_from,
                )
            except BaseException as exc:
                error = exc
        return assistant, output.getvalue(), error


def _collect_docx_text(doc: Document) -> Tuple[List[str], List[str], str]:
    paragraphs = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
    table_texts: List[str] = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    table_texts.append(cell_text)
    full_text = "\n".join(paragraphs + table_texts)
    return paragraphs, table_texts, full_text


def _extract_abstract_length(paragraphs: List[str]) -> int:
    for index, text in enumerate(paragraphs):
        if "摘要" in text and len(text.replace("摘要", "").strip()) >= 100:
            return len(text.replace("摘要", "").strip())
        if "摘要" in text:
            for candidate in paragraphs[index + 1:]:
                if len(candidate) >= 100 and "关键词" not in candidate:
                    return len(candidate)
    return max((len(text) for text in paragraphs if len(text) >= 100), default=0)


def _count_reference_paragraphs(paragraphs: List[str]) -> int:
    return sum(1 for text in paragraphs if re.match(r"^\[\d+\]", text))


def _qualified_reference_count(assistant: ThesisAssistant) -> int:
    summary = assistant.state.reference_quality_summary or {}
    qualified = int(summary.get("qualified_count", summary.get("qualified", 0)) or 0)
    if qualified:
        return qualified
    return sum(
        1
        for ref in (assistant.state.reference_details or [])
        if int(ref.get("reliability_score", 0) or 0) >= 70
    )


def _ensure_summary_path(assistant: ThesisAssistant) -> Path:
    summary = assistant._build_run_summary()
    summary_path = assistant._write_run_summary_report(summary)
    if summary_path is None:
        raise AssertionError("summary.json 未生成")
    return summary_path


def _run_check(
    results: List[VerificationResult],
    name: str,
    suggestion: str,
    check,
) -> None:
    try:
        details, payload = check()
        results.append(VerificationResult(name=name, status="PASS", details=details, suggestion=suggestion, payload=payload))
    except AssertionError as exc:
        results.append(VerificationResult(name=name, status="FAIL", details=str(exc), suggestion=suggestion))
    except Exception as exc:
        results.append(VerificationResult(name=name, status="FAIL", details=f"{type(exc).__name__}: {exc}", suggestion=suggestion))


def _validate_startup_config_log(stdout: str) -> Tuple[str, Dict[str, object]]:
    assert "[RUN]" in stdout, "未捕获到 [RUN] 启动日志"
    assert "strict_references=True" in stdout, "启动日志缺少 strict_references=True"
    assert "reference_threshold=12" in stdout, "启动日志缺少 reference_threshold=12"
    return "启动日志正确打印了 strict_references=True 与 reference_threshold=12。", {}


def _validate_strict_gate(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is not None, "严格文献闸门场景未触发异常"
    assert isinstance(error, RuntimeError), f"严格文献闸门异常类型不正确: {type(error).__name__}"
    assert assistant.state.stage == "references", f"流程未停在 references，当前为 {assistant.state.stage}"
    error_message = str((assistant.state.last_error or {}).get("message", ""))
    assert ("文献不足" in error_message) or ("参考文献不足" in error_message) or ("gap=" in error_message), "last_error 未包含“文献不足”语义"
    assert not assistant.state.sections, "严格文献闸门失败后仍进入了章节生成"
    qualified_count = _qualified_reference_count(assistant)
    assert qualified_count < 12, f"严格文献闸门测试数据错误，qualified_count={qualified_count}"
    return (
        f"流程正确停在 references 阶段，qualified_count={qualified_count}，last_error={error_message}",
        {"qualified_count": qualified_count, "last_error": error_message},
    )


def _validate_complete_run(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"正常全流程出现异常: {error}"
    assert assistant.state.stage == "complete", f"正常全流程未完成，当前阶段={assistant.state.stage}"
    thesis_path = Path(assistant.state.thesis_path)
    assert thesis_path.exists(), f"论文文件不存在: {thesis_path}"
    return (
        f"正常全流程完成，输出文件={thesis_path.name}，大小={thesis_path.stat().st_size} 字节。",
        {"thesis_path": str(thesis_path), "thesis_size_bytes": thesis_path.stat().st_size},
    )


def _validate_subsection_pipeline(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"小节流水线场景出现异常: {error}"
    chapter_titles = [chapter.get("title", "") for chapter in (assistant.state.chapters or []) if chapter.get("title")]
    assert len(chapter_titles) >= 3, f"章节数不足 3 个，当前为 {len(chapter_titles)}"

    fallback_found = False
    inspected: Dict[str, int] = {}
    for title in chapter_titles[:3]:
        artifact = assistant.state.stage_artifacts.get(title, {})
        meta_entries = [value for key, value in artifact.items() if key.endswith("_meta") and isinstance(value, dict)]
        assert len(meta_entries) >= 2, f"{title} 的小节记录不足 2 个"
        inspected[title] = len(meta_entries)
        if any(bool(meta.get("fallback")) for meta in meta_entries):
            fallback_found = True

    assert fallback_found, "未发现 fallback 标记的小节测试用例"
    return (
        "章节产物中至少有 3 个章节，每章至少 2 个小节记录，且存在 local_fallback 标记。",
        inspected,
    )


def _validate_local_abstract(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"摘要场景出现异常: {error}"
    assert assistant.state.abstract_source in {"local_rule", "local_minimal"}, f"摘要来源不是本地规则: {assistant.state.abstract_source}"
    abstract_length = len(str(assistant.state.abstract or "").strip())
    keyword_count = len(assistant.state.keywords or [])
    assert 300 <= abstract_length <= 500, f"摘要字数不在 300-500 之间: {abstract_length}"
    assert 5 <= keyword_count <= 8, f"关键词数量不在 5-8 之间: {keyword_count}"
    return (
        f"摘要来源={assistant.state.abstract_source}，摘要长度={abstract_length}，关键词数量={keyword_count}。",
        {"abstract_source": assistant.state.abstract_source, "abstract_length": abstract_length, "keyword_count": keyword_count},
    )


def _validate_word_structure(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"Word 结构验证前流程已失败: {error}"
    thesis_path = Path(assistant.state.thesis_path)
    assert thesis_path.exists(), f"Word 文档不存在: {thesis_path}"

    doc = Document(str(thesis_path))
    paragraphs, table_texts, full_text = _collect_docx_text(doc)
    abstract_length = _extract_abstract_length(paragraphs)
    reference_count = _count_reference_paragraphs(paragraphs)
    chapter_titles = [chapter.get("title", "") for chapter in (assistant.state.chapters or []) if chapter.get("title")]
    present_chapters = [title for title in chapter_titles if title and title in full_text]

    assert assistant.state.student_name in full_text, "封面缺少学生姓名"
    assert assistant.state.selected_topic in full_text, "封面缺少论文题目"
    assert abstract_length >= 100, f"摘要段落字数不足 100，当前为 {abstract_length}"
    assert len(present_chapters) >= 4, f"一级章节标题不足 4 个，当前为 {len(present_chapters)}"
    assert reference_count >= 5, f"参考文献记录不足 5 条，当前为 {reference_count}"

    return (
        f"Word 自动结构验证通过：摘要长度={abstract_length}，一级标题={len(present_chapters)}，参考文献={reference_count}。",
        {
            "thesis_path": str(thesis_path),
            "abstract_length": abstract_length,
            "chapter_count": len(present_chapters),
            "reference_count": reference_count,
            "paragraph_count": len(paragraphs),
            "table_text_count": len(table_texts),
        },
    )


def _validate_summary_consistency(assistant: ThesisAssistant, error: Optional[BaseException]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"summary.json 验证前流程已失败: {error}"
    summary_path = _ensure_summary_path(assistant)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    thesis_path = Path(assistant.state.thesis_path)
    actual_size = thesis_path.stat().st_size
    qualified_count = _qualified_reference_count(assistant)

    assert summary["reference_summary"]["qualified_count"] == qualified_count, "summary.json 的 qualified_count 与状态不一致"
    for stage in ["references", "outline", "chapters", "abstract", "document"]:
        status = summary["stage_summary"].get(stage, {}).get("status")
        assert status == "success", f"summary.json 中 {stage} 阶段状态不是 success，而是 {status}"
    assert summary["output"]["thesis_path"] == str(thesis_path), "summary.json 的输出路径与实际论文路径不一致"
    assert summary["output"]["thesis_size_bytes"] == actual_size, "summary.json 的文件大小与实际文件大小不一致"

    return (
        f"summary.json 一致性验证通过，qualified_count={qualified_count}，文件大小={actual_size}。",
        {"summary_path": str(summary_path), "qualified_count": qualified_count, "thesis_size_bytes": actual_size},
    )


def _validate_general_pipeline(assistant: ThesisAssistant, error: Optional[BaseException], config_data: Dict[str, object]) -> Tuple[str, Dict[str, object]]:
    assert error is None, f"通用流水线场景出现异常: {error}"
    expected_student = str(config_data.get("student", {}).get("name", ""))
    expected_topic = str(config_data.get("task", {}).get("topic", ""))
    thesis_path = Path(assistant.state.thesis_path)

    assert assistant.state.stage == "complete", f"通用流水线场景未完成，当前阶段={assistant.state.stage}"
    assert assistant.state.student_name == expected_student, "通用流水线未正确应用新的学生信息"
    assert assistant.state.selected_topic == expected_topic, "通用流水线未正确应用新的题目"
    assert thesis_path.exists(), f"通用流水线输出文件不存在: {thesis_path}"
    assert thesis_path.parent.name == expected_student, "输出目录未按学生姓名隔离"

    return (
        f"通用流水线验证通过，替换学生={expected_student}、题目={expected_topic} 后仍能稳定完成。",
        {"student_name": expected_student, "topic": expected_topic, "thesis_path": str(thesis_path)},
    )


def _validate_current_run_strict_config(assistant: ThesisAssistant) -> Tuple[str, Dict[str, object]]:
    assert assistant.state.stage == "complete", f"当前运行尚未完成，stage={assistant.state.stage}"
    assert bool(assistant.state.strict_references), "当前运行未启用 strict_references"
    assert int(assistant.state.reference_threshold or 0) >= 12, "当前运行的 reference_threshold 小于 12"
    qualified_count = _qualified_reference_count(assistant)
    assert qualified_count >= int(assistant.state.reference_threshold or 12), "当前运行未达到严格文献阈值"
    return (
        f"当前运行已在 strict_references={assistant.state.strict_references}、reference_threshold={assistant.state.reference_threshold} 配置下完成。",
        {"qualified_count": qualified_count},
    )


def _build_report(tested_topic: str, results: List[VerificationResult]) -> Dict[str, object]:
    overall_result = "PASS" if all(item.status == "PASS" for item in results) else "FAIL"
    recommendations = [item.suggestion for item in results if item.status == "FAIL" and item.suggestion]
    if not recommendations:
        recommendations = ["所有自动验证均已通过，可继续执行真实首跑。"]
    return {
        "overall_result": overall_result,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "tested_topic": tested_topic,
        "checks": [item.to_dict() for item in results],
        "recommendations": recommendations,
        "report_path": str(REPORT_PATH),
    }


def _write_report(report: Dict[str, object]) -> Dict[str, object]:
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _print_colored_summary(report: Dict[str, object]) -> None:
    color_map = {
        "PASS": "\033[92m",
        "FAIL": "\033[91m",
    }
    reset = "\033[0m"

    print("\n[AUTO VERIFY] 验证结果总览")
    for check in report.get("checks", []):
        status = str(check.get("status", "FAIL"))
        color = color_map.get(status, "")
        print(f"{color}{status:<4}{reset} {check.get('name')}: {check.get('details')}")
    print(f"[AUTO VERIFY] overall_result={report.get('overall_result')} -> {REPORT_PATH}")


def run_full_auto_verification() -> Dict[str, object]:
    base_config = load_test_config()
    tested_topic = str(base_config.get("task", {}).get("topic", ""))
    results: List[VerificationResult] = []

    strict_assistant, strict_stdout, strict_error = _execute_pipeline(
        "strict_gate",
        MockGenerator.generate_insufficient_references(),
    )
    _run_check(
        results,
        "startup_config_log",
        "检查 _run_workflow 开头的 [RUN] 日志是否输出 strict_references 和 reference_threshold。",
        lambda: _validate_startup_config_log(strict_stdout),
    )
    _run_check(
        results,
        "strict_references_gate",
        "确认 MockGenerator.generate_insufficient_references() 返回的合格文献数低于阈值，并检查 references 阶段中止逻辑。",
        lambda: _validate_strict_gate(strict_assistant, strict_error),
    )

    normal_assistant, normal_stdout, normal_error = _execute_pipeline(
        "normal_full_pipeline",
        MockGenerator(),
    )
    _run_check(
        results,
        "normal_full_pipeline",
        "检查完整流水线在 Mock 场景下是否可从 references 一直到 document 正常完成。",
        lambda: _validate_complete_run(normal_assistant, normal_error),
    )
    _run_check(
        results,
        "local_abstract",
        "若摘要来源不是本地规则，请检查 abstract 阶段是否意外走了模型增强或回退逻辑。",
        lambda: _validate_local_abstract(normal_assistant, normal_error),
    )
    _run_check(
        results,
        "word_structure",
        "若 Word 结构校验失败，请检查 DocxBuilder 输出的封面、摘要、章节标题与参考文献生成逻辑。",
        lambda: _validate_word_structure(normal_assistant, normal_error),
    )
    _run_check(
        results,
        "summary_consistency",
        "若 summary.json 不一致，请检查 completion summary 的写出时机与 output 路径记录。",
        lambda: _validate_summary_consistency(normal_assistant, normal_error),
    )

    fallback_assistant, fallback_stdout, fallback_error = _execute_pipeline(
        "fallback_subsections",
        MockGenerator.generate_with_fallback_chapter(),
    )
    _run_check(
        results,
        "subsection_pipeline",
        "若 fallback 未命中，请检查 generate_with_fallback_chapter() 是否真的让第 2 章触发了第三层本地兜底。",
        lambda: _validate_subsection_pipeline(fallback_assistant, fallback_error),
    )

    generic_config = copy.deepcopy(base_config)
    generic_config["student"]["name"] = "自动验证学生"
    generic_config["student"]["student_id"] = "AUTO2026001"
    generic_config["task"]["topic"] = "西江流域中小河流治理工程运行机制优化研究"
    generic_assistant, generic_stdout, generic_error = _execute_pipeline(
        "general_pipeline",
        MockGenerator(),
        config_data=generic_config,
    )
    _run_check(
        results,
        "general_pipeline_trait",
        "若更换学生和题目后失败，请检查 student/task 配置注入、输出路径命名和章节生成是否仍依赖硬编码。",
        lambda: _validate_general_pipeline(generic_assistant, generic_error, generic_config),
    )

    report = _build_report(tested_topic, results)
    _write_report(report)
    _print_colored_summary(report)
    return report


def verify_completed_run(assistant: ThesisAssistant) -> Dict[str, object]:
    results: List[VerificationResult] = []
    _run_check(
        results,
        "strict_references_gate",
        "若当前运行未启用 strict_references 或阈值不足，请检查 CLI/YAML 配置优先级。",
        lambda: _validate_current_run_strict_config(assistant),
    )
    _run_check(
        results,
        "normal_full_pipeline",
        "若当前运行未完成，请检查 document 阶段是否已正确落盘并保存 state。",
        lambda: _validate_complete_run(assistant, None),
    )
    _run_check(
        results,
        "local_abstract",
        "若摘要来源不是本地规则，请检查 abstract 阶段是否意外走了模型增强或回退逻辑。",
        lambda: _validate_local_abstract(assistant, None),
    )
    _run_check(
        results,
        "word_structure",
        "若 Word 结构校验失败，请检查 DocxBuilder 输出的封面、摘要、章节标题与参考文献生成逻辑。",
        lambda: _validate_word_structure(assistant, None),
    )
    _run_check(
        results,
        "summary_consistency",
        "若 summary.json 不一致，请检查 completion summary 的写出时机与 output 路径记录。",
        lambda: _validate_summary_consistency(assistant, None),
    )

    report = _build_report(assistant.state.selected_topic or "", results)
    _write_report(report)
    _print_colored_summary(report)
    return report


def test_full_auto_verification() -> None:
    report = run_full_auto_verification()
    assert report["overall_result"] == "PASS", json.dumps(report, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    report = run_full_auto_verification()
    raise SystemExit(0 if report["overall_result"] == "PASS" else 1)
