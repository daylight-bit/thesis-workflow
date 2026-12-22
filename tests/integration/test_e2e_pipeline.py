# -*- coding: utf-8 -*-
"""论文流水线端到端集成测试。"""

from __future__ import annotations

import builtins
import io
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from typing import Dict
from unittest.mock import patch

import yaml
from docx import Document

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
CONFIG_PATH = PROJECT_ROOT / "tests" / "integration" / "test_student.yaml"

import thesis_assistant as thesis_module
from src.core.query_planner import QueryPlanner
from thesis_assistant import AssistantRuntimeOptions, ThesisAssistant, WorkflowState

from tests.integration.mock_generator import MockGenerator


class DummyClaudeClient:
    def __init__(self, *args, **kwargs) -> None:
        pass


class DummyThesisGenerator:
    def __init__(self, client) -> None:
        self.client = client


def load_test_config() -> Dict[str, object]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def make_runtime_options(config_data: Dict[str, object], dry_run: bool = False) -> AssistantRuntimeOptions:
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
    )


def verify_docx_structure(path: Path) -> Dict[str, object]:
    doc = Document(str(path))
    paragraphs = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
    table_texts = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    table_texts.append(cell_text)
    full_text = "\n".join(paragraphs + table_texts)
    chapter_titles = ["绪论", "理论基础与文献综述", "现状与问题分析", "对策建议", "结论"]
    present_chapters = [title for title in chapter_titles if title in full_text]
    reference_lines = [
        text for text in paragraphs
        if text.startswith("[") and "]" in text and ("[J]" in text or "[D]" in text)
    ]
    abstract_lines = [text for text in paragraphs if "摘要" in text or len(text) >= 100]
    return {
        "title_present": "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究" in full_text,
        "student_name_present": "原达鹏" in full_text,
        "student_id_present": "2445001250583" in full_text,
        "abstract_present": any(len(text) >= 100 for text in abstract_lines),
        "chapter_count": len(present_chapters),
        "reference_count": len(reference_lines),
        "file_size": path.stat().st_size,
    }


class IntegrationPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_root = PROJECT_ROOT / "tmp_integration_tests" / self._testMethodName
        self.temp_root.mkdir(parents=True, exist_ok=True)

    def _create_assistant(
        self,
        stack: ExitStack,
        mock_generator: MockGenerator,
        *,
        dry_run: bool = False,
    ) -> ThesisAssistant:
        config_data = load_test_config()
        runtime_options = make_runtime_options(config_data, dry_run=dry_run)

        stack.enter_context(patch.object(thesis_module, "WORKFLOW_STATES_DIR", self.temp_root / "workflow_states"))
        stack.enter_context(patch.object(thesis_module, "ClaudeClient", DummyClaudeClient))
        stack.enter_context(patch.object(thesis_module, "ThesisGenerator", DummyThesisGenerator))

        assistant = ThesisAssistant(ai_engine="claude", runtime_options=runtime_options)
        assistant.generator = mock_generator
        assistant.client = mock_generator.client
        assistant.query_planner = QueryPlanner(ai_generator=mock_generator)
        assistant.ai_engine = str(config_data.get("generation", {}).get("ai_engine", "codex"))
        assistant.state.ai_engine = assistant.ai_engine
        assistant._apply_runtime_options_to_state()
        assistant._apply_loaded_or_configured_student_info()
        return assistant

    def _run_pipeline(self, assistant: ThesisAssistant, *, resume: bool = False, resume_from: str = "") -> ThesisAssistant:
        assistant.start(
            resume=resume,
            topic=assistant.runtime_options.topic,
            resume_from=resume_from,
        )
        return assistant

    def test_tc01_normal_full_pipeline(self) -> None:
        with ExitStack() as stack:
            assistant = self._create_assistant(stack, MockGenerator())
            self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "complete")
            self.assertTrue(assistant.state.thesis_path)
            thesis_path = Path(assistant.state.thesis_path)
            self.assertTrue(thesis_path.exists())
            self.assertGreater(thesis_path.stat().st_size, 50 * 1024)

            structure = verify_docx_structure(thesis_path)
            self.assertTrue(structure["title_present"])
            self.assertTrue(structure["student_name_present"])
            self.assertTrue(structure["student_id_present"])
            self.assertTrue(structure["abstract_present"])
            self.assertGreaterEqual(structure["chapter_count"], 3)
            self.assertGreaterEqual(structure["reference_count"], 5)
            self.assertGreater(structure["file_size"], 30 * 1024)

    def test_tc02_resume_from_chapters(self) -> None:
        with ExitStack() as stack:
            interrupt_generator = MockGenerator(
                interrupt_once=("理论基础与文献综述", "相关理论基础"),
            )
            assistant = self._create_assistant(stack, interrupt_generator)
            self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "chapters")
            self.assertIn("绪论", assistant.state.completed_chapters)
            self.assertNotIn("理论基础与文献综述", assistant.state.completed_chapters)

            resume_generator = MockGenerator()
            resumed = self._create_assistant(stack, resume_generator)
            self._run_pipeline(resumed, resume=True, resume_from="chapters")

            self.assertEqual(resumed.state.stage, "complete")
            resumed_chapters = {chapter for chapter, _ in resume_generator.subsection_calls}
            self.assertNotIn("绪论", resumed_chapters)
            self.assertIn("理论基础与文献综述", resumed_chapters)

    def test_tc03_strict_reference_gate_blocks_pipeline(self) -> None:
        with ExitStack() as stack:
            assistant = self._create_assistant(
                stack,
                MockGenerator(qualified_reference_count=5),
            )
            with self.assertRaisesRegex(RuntimeError, "严格文献闸门未通过"):
                self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "references")
            self.assertIn("gap=", assistant.state.last_error.get("message", ""))
            self.assertFalse(assistant.state.sections)

    def test_tc04_abstract_local_fallback(self) -> None:
        with ExitStack() as stack:
            assistant = self._create_assistant(
                stack,
                MockGenerator(fail_abstract=True),
            )

            def short_local_abstract(state: WorkflowState) -> Dict[str, object]:
                return {
                    "abstract": "过短摘要",
                    "keywords": ["平陆运河", "水土保持", "工程治理"],
                    "abstract_source": "local_rule",
                }

            with patch.object(assistant, "generate_abstract_local", short_local_abstract):
                self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "complete")
            self.assertTrue(assistant.state.abstract)
            self.assertIn(assistant.state.abstract_source, {"local_rule", "local_minimal"})

    def test_tc05_non_interactive_no_input(self) -> None:
        with ExitStack() as stack:
            assistant = self._create_assistant(stack, MockGenerator())

            def fail_input(*args, **kwargs):
                raise AssertionError("non-interactive pipeline should not call input()")

            with patch.object(builtins, "input", fail_input):
                self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "complete")

    def test_tc06_partial_chapter_fallback(self) -> None:
        with ExitStack() as stack:
            fallback_chapter = "理论基础与文献综述"
            assistant = self._create_assistant(
                stack,
                MockGenerator(fallback_chapters=[fallback_chapter]),
            )
            self._run_pipeline(assistant)

            self.assertEqual(assistant.state.stage, "complete")
            artifact = assistant.state.stage_artifacts.get(fallback_chapter, {})
            fallback_flags = [
                value.get("fallback")
                for key, value in artifact.items()
                if key.endswith("_meta") and isinstance(value, dict)
            ]
            self.assertTrue(fallback_flags)
            self.assertTrue(all(fallback_flags))

            thesis_text = "\n".join(
                para.text.strip()
                for para in Document(assistant.state.thesis_path).paragraphs
                if para.text.strip()
            )
            self.assertIn("[本节内容待补充", thesis_text)

    def test_dry_run_does_not_execute_generation(self) -> None:
        with ExitStack() as stack:
            assistant = self._create_assistant(stack, MockGenerator(), dry_run=True)
            output = io.StringIO()
            with redirect_stdout(output):
                self._run_pipeline(assistant)
            captured = output.getvalue()

            self.assertIn("[DRY RUN] 当前状态:", captured)
            self.assertNotEqual(assistant.state.stage, "complete")
            self.assertFalse(assistant.state.thesis_path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
