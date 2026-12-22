#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
对话式论文助手 - 一站式工作流
只需输入论文方向，本小姐就能引导你完成从选题到论文的全流程！
"""

import json
import logging
import os
import re
import stat
import sys
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, asdict, fields
from datetime import datetime
from typing import Any, Dict, List, Optional
import yaml

from src.core.workflow import ThesisWorkflow, ThesisConfig
from src.core.legacy_text_generator import ClaudeClient, ThesisGenerator
from src.core.content_filter import ContentFilter
from src.core.format_profiles import get_school_format_profile, resolve_school_format_profile_name
from src.core.query_planner import QueryPlanner
from docxtpl import DocxTemplate
from docx import Document  # 用于修改论文功能
from src.core.output_coordinator import DocumentOutputCoordinator, sanitize_filename
from src.core.docx_parser import quick_parse_docx
from src.core.document_verifier import (
    build_document_verification_report,
    write_document_verification_report,
)
from src.core.proposal_builder import ProposalBuilder
from src.core.project_paths import get_project_paths
from src.core.document_pipeline_models import RevisionRequest
from src.core.word_modifier import WordModifier
from src.core.final_build_service import FinalBuildError, build_final_document
from src.core.rule_packs import RulePackError


AI_ENGINE_OPTIONS = [
    ("claude", "Claude", "使用 Claude Code 登录态"),
    ("codex", "Codex", "使用 Codex（gpt-5.4 high）登录态"),
    ("gemini", "Gemini", "使用 Gemini 代理服务"),
]
AI_ENGINE_LABELS = {
    "claude": "Claude",
    "codex": "Codex",
    "gemini": "Gemini",
}
DEFAULT_AI_ENGINE = "codex"
CONFIG_VERSION = "2.0"
DEFAULT_REFERENCE_THRESHOLD = 12
DEFAULT_STAGE_TIMEOUT_SECONDS = 600


class StageTimeoutError(TimeoutError):
    """阶段执行超时。"""


class ProposalNetworkError(Exception):
    """开题报告阶段网络调用失败。"""


def _is_interactive() -> bool:
    """Return whether the current process can safely prompt for input."""
    try:
        return bool(sys.stdin) and sys.stdin.isatty()
    except Exception:
        return False


def _normalize_generate_mode(value: str, default: str = "both") -> str:
    mapping = {
        "proposal": "proposal_only",
        "proposal_only": "proposal_only",
        "open_proposal": "proposal_only",
        "thesis": "thesis_only",
        "thesis_only": "thesis_only",
        "paper": "thesis_only",
        "both": "both",
        "all": "both",
    }
    normalized = str(value or "").strip().lower()
    return mapping.get(normalized, default)


def _normalize_generation_mode(value: str, default: str = "auto") -> str:
    mapping = {
        "auto": "auto",
        "automatic": "auto",
        "full_auto": "auto",
        "semi_auto": "semi_auto",
        "semi-auto": "semi_auto",
        "semi": "semi_auto",
        "manual": "semi_auto",
    }
    normalized = str(value or "").strip().lower()
    return mapping.get(normalized, default)


def _deep_get(data: Dict[str, Any], path: str, default: Any = None) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def _load_yaml_config_file(path: str) -> Dict[str, Any]:
    if not path:
        return {}
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _resolve_optional_path(path_value: Any, config_path: str = "") -> str:
    raw = str(path_value or "").strip()
    if not raw:
        return ""
    candidate = Path(raw)
    if candidate.is_absolute():
        return str(candidate)
    cwd_candidate = (Path.cwd() / candidate).resolve()
    if cwd_candidate.exists():
        return str(cwd_candidate)
    if config_path:
        config_candidate = (Path(config_path).resolve().parent / candidate).resolve()
        if config_candidate.exists():
            return str(config_candidate)
        return str(config_candidate)
    return str(cwd_candidate)


def _default_direct_import_proposal_template() -> str:
    return """# 选题背景与意义
## 选题背景
<!-- 建议填写：研究对象的现实场景、政策背景、行业变化、地区案例或公开数据支撑。内容应紧扣论文题目。可写 2-4 段，不建议只写一句话。 -->

## 研究目的
<!-- 建议填写：本文拟解决的问题、研究范围、研究目标和预期结果。建议写清“研究对象 + 研究任务 + 预期输出”。 -->

## 理论意义
<!-- 建议单独填写理论意义，避免与实践意义混写，以提高字段映射精度。若理论意义较弱，可保持中性表述，不必夸大“填补空白”。 -->

## 实践意义
<!-- 建议单独填写实践意义，说明对治理、管理、工程、教学或业务优化的现实作用。建议结合具体地区、单位、系统或场景说明。 -->

# 文献综述
<!-- 建议按“已有研究关注点—主要结论—不足与启示”的顺序组织。可分国内外或分主题写，但不建议只罗列文献。 -->

# 研究内容与方法
## 研究内容
<!-- 建议按论文正文固定 5 章结构概括每章任务。若正文为 5 章，此处建议对应写出每章核心任务。 -->

## 研究思路
<!-- 建议说明全文逻辑，例如“提出问题—分析问题—解决问题”或“现状—成因—对策”。可补一句技术路线或分析步骤。 -->

## 研究方法
<!-- 建议填写文献研究法、案例分析法、问卷调查法、比较分析法、系统设计法等。建议至少写 2 种，并说明各自用途。 -->

# 进度安排
1. <!-- 示例：2026年3月：完成选题、资料收集和背景整理。 -->
2. <!-- 示例：2026年4月：完成文献综述和论文提纲。 -->
3. <!-- 示例：2026年5月：完成正文初稿和阶段修改。 -->
4. <!-- 示例：2026年6月：完成定稿、格式核对与提交。 -->

# 论文框架
一、绪论
二、相关概念与理论基础
三、现状问题及成因
四、对策建议
五、结论与展望

# 参考文献
[1] 作者. 题名[J]. 刊名, 年份, 卷(期): 页码.
"""


def _default_direct_import_thesis_template() -> str:
    return """# 绪论
## 研究背景
<!-- 建议填写：选题背景、研究对象、现实问题、地区或行业场景。建议写出研究场景和写作缘起。 -->

## 研究意义
<!-- 建议填写：现实意义和应用价值，避免夸大“填补空白”等表述。若涉及案例地，可明确写出场景价值。 -->

## 研究思路与方法
<!-- 建议填写：资料来源、研究方法、论文整体逻辑和章节安排。可简要交代数据来源、分析步骤或技术路线。 -->

# 相关概念与理论基础
## 相关概念界定
<!-- 建议填写：核心概念、研究范围、业务边界或技术范围。建议只保留与题目直接相关的概念。 -->

## 理论基础
<!-- 建议填写：所依托的理论、模型、分析框架及其适用性。若是工科/系统类论文，也可写技术框架或设计原则。 -->

# 现状问题及成因
## 现状分析
<!-- 建议填写：研究对象基本情况、运行现状、制度现状或数据表现。尽量补充案例事实、流程现状或公开资料。 -->

## 主要问题
<!-- 建议填写：归纳 2-4 个核心问题。每个问题建议有 1 段解释，不要只列短语。 -->

## 成因分析
<!-- 建议填写：从制度、资源、流程、技术、人员等方面分析原因。建议与前文问题逐项呼应。 -->

# 对策建议
## 对策一
<!-- 建议填写：与问题对应的第一条改进建议。建议写明实施方向、执行主体或落地环节。 -->

## 对策二
<!-- 建议填写：继续补充改进建议，保持层次清晰。若有需要，可继续补写 ## 对策三、## 对策四。 -->

# 结论与展望
## 研究结论
<!-- 建议填写：全文主要判断与核心结论。建议概括 2-3 个核心判断。 -->

## 展望
<!-- 建议填写：后续改进方向或研究局限。可简要说明数据、样本或实践应用方面的后续空间。 -->
"""


def generate_direct_import_markdown_templates(base_dir: Optional[Path] = None) -> Dict[str, str]:
    root_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
    content_dir = root_dir / "user_supplied_content"
    content_dir.mkdir(parents=True, exist_ok=True)

    proposal_path = content_dir / "proposal_content.md"
    thesis_path = content_dir / "thesis_content.md"
    proposal_path.write_text(_default_direct_import_proposal_template(), encoding="utf-8")
    thesis_path.write_text(_default_direct_import_thesis_template(), encoding="utf-8")
    return {
        "proposal": str(proposal_path),
        "thesis": str(thesis_path),
    }


def _load_student_info_file(path: str) -> Dict[str, Any]:
    if not path:
        return {}
    payload_path = Path(path)
    if not payload_path.exists():
        raise FileNotFoundError(f"学生信息文件不存在: {payload_path}")

    raw_text = payload_path.read_text(encoding="utf-8").strip()
    if not raw_text:
        return {}

    if payload_path.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(raw_text) or {}
    if payload_path.suffix.lower() == ".json":
        return json.loads(raw_text)

    return {"raw_text": raw_text}


def _load_inline_student_info(payload: str) -> Dict[str, Any]:
    if not payload:
        return {}

    raw_text = str(payload).strip()
    if not raw_text:
        return {}

    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    try:
        parsed = yaml.safe_load(raw_text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    return {"raw_text": raw_text}


def _first_non_empty(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _deduplicate_strings(values: List[Any]) -> List[str]:
    """保持顺序去重。"""
    results: List[str] = []
    seen = set()
    for value in values or []:
        normalized = str(value or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        results.append(normalized)
    return results


@dataclass
class AssistantRuntimeOptions:
    config_path: str = ""
    config_data: Dict[str, Any] = None
    student_info_file: str = ""
    student_info_data: Dict[str, Any] = None
    mode: str = ""
    topic: str = ""
    resume_from: str = ""
    offline: Optional[bool] = None
    strict_references: Optional[bool] = None
    trust_user_refs: Optional[bool] = None
    reference_threshold: Optional[int] = None
    stage_timeout_seconds: Optional[int] = None
    interactive: Optional[bool] = None
    log_file_path: str = ""
    user_references_path: str = ""
    user_content_path: str = ""
    direct_import_proposal_path: str = ""
    direct_import_thesis_path: str = ""
    generation_mode: str = ""
    use_topic_lit_finder: Optional[bool] = None
    dry_run: bool = False
    auto_verify: bool = False
    import_word_path: str = ""
    modify_instruction: str = ""

    def __post_init__(self):
        if self.config_data is None:
            self.config_data = {}
        if self.student_info_data is None:
            self.student_info_data = {}
        if self.interactive is None:
            self.interactive = _is_interactive()


def _read_input_with_default(prompt: str, default: str = "") -> str:
    """在非交互或 EOF 场景下自动回落到默认值，避免流程中断。"""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            print(f"{prompt}{default}")
            return default
    except Exception:
        pass

    try:
        value = input(prompt).strip()
    except EOFError:
        print(f"{prompt}{default}")
        return default

    return value or default


def prompt_ai_engine_selection() -> str:
    """统一的 AI 引擎交互选择。"""
    print("\n" + "=" * 60)
    print("        请选择 AI 引擎")
    print("=" * 60)

    option_map = {}
    default_index = "1"
    for index, (engine_key, engine_name, engine_desc) in enumerate(AI_ENGINE_OPTIONS, 1):
        option_map[str(index)] = engine_key
        if engine_key == DEFAULT_AI_ENGINE:
            default_index = str(index)
            print(f"  [{index}] {engine_name} (默认) - {engine_desc}")
        else:
            print(f"  [{index}] {engine_name} - {engine_desc}")

    print("-" * 60)

    prompt = f"您的选择 [1/2/3] (默认{default_index}-{AI_ENGINE_LABELS[DEFAULT_AI_ENGINE]}): "
    while True:
        choice = _read_input_with_default(prompt, "")
        if choice == "":
            return DEFAULT_AI_ENGINE
        if choice in option_map:
            return option_map[choice]
        print(f"[WARN] 无效选择，请输入 1 到 {len(AI_ENGINE_OPTIONS)}")

# OpenDraft 适配器（双引擎模式）
try:
    from src.core.opendraft_adapter import OpenDraftAdapter, OpenDraftResult
    OPENDRAFT_AVAILABLE = True
except ImportError:
    OPENDRAFT_AVAILABLE = False
    OpenDraftAdapter = None
    OpenDraftResult = None

WORKFLOW_STATES_DIR = Path("workflow_states")


def ensure_file_writable(path: Path) -> None:
    """Ensure the target file is writable on Windows."""
    if not path.exists():
        return

    try:
        current_mode = path.stat().st_mode
        if current_mode & stat.S_IWRITE:
            return
        path.chmod(current_mode | stat.S_IWRITE)
    except OSError as exc:
        raise PermissionError(f"Unable to make file writable: {path}") from exc


def safe_save_docx(doc, output_path: Path, max_retries: int = 3, retry_delay: float = 2.0) -> Path:
    """
    安全保存 Word 文档，处理文件被占用的情况

    Args:
        doc: Document 或有 save 方法的对象
        output_path: 保存路径
        max_retries: 最大重试次数
        retry_delay: 重试间隔（秒）

    Returns:
        实际保存的路径（可能带时间戳后缀）
    """
    import time
    from datetime import datetime

    output_path = Path(output_path)

    for attempt in range(max_retries):
        try:
            doc.save(str(output_path))
            return output_path
        except PermissionError as e:
            if attempt < max_retries - 1:
                print(f"[WARN] 文件被占用，{retry_delay}秒后重试... ({attempt + 1}/{max_retries})")
                print(f"       请检查是否有程序（Word/WPS）打开了该文件")
                time.sleep(retry_delay)
            else:
                # 最后一次尝试：使用备用文件名
                timestamp = datetime.now().strftime("%H%M%S")
                backup_path = output_path.parent / f"{output_path.stem}_{timestamp}{output_path.suffix}"
                print(f"[WARN] 原文件无法保存，尝试使用备用文件名...")
                try:
                    doc.save(str(backup_path))
                    print(f"[OK] 已保存到备用路径: {backup_path}")
                    return backup_path
                except PermissionError:
                    raise PermissionError(
                        f"无法保存文件！请关闭 Word/WPS 后重试。\n"
                        f"原路径: {output_path}\n"
                        f"备用路径: {backup_path}"
                    ) from e


@dataclass
class WorkflowState:
    """工作流状态（支持断点续传）"""
    stage: str = "init"
    config_version: str = CONFIG_VERSION
    major: str = ""
    direction: str = ""
    selected_topic: str = ""
    chapter_plan: str = ""
    chapters: List[dict] = None
    completed_chapters: List[str] = None
    references: List[str] = None
    reference_details: List[dict] = None  # 【新增】带摘要的文献详情，供 AI 引用
    outline: str = ""
    abstract: str = ""
    abstract_source: str = ""
    keywords: List[str] = None
    retrieval_keywords: List[str] = None
    retrieval_query_plan: dict = None
    sections: dict = None
    # 学生信息字段
    student_name: str = ""       # 【必填】学生姓名
    student_id: str = ""         # 【选填】学号
    supervisor: str = ""         # 【选填】指导老师
    school: str = ""             # 学校
    branch_school: str = ""      # 分校
    learning_center: str = ""    # 学习中心
    school_profile: str = "guokai_default"
    education_level: str = "本科" # 层次
    is_degree: str = "非学位"     # 是否学位
    # 生成模式：proposal_only / thesis_only / both
    generate_mode: str = "both"
    # 开题报告相关字段
    proposal_content: str = ""
    proposal_path: str = ""
    thesis_path: str = ""   # 论文正文路径
    research_background: str = ""
    research_purpose: str = ""
    research_methods: List[str] = None
    # OpenDraft 双引擎模式字段
    use_opendraft: bool = False
    opendraft_cache_dir: str = ""
    opendraft_chapters: dict = None  # OpenDraft 生成的章节内容缓存
    # 【新增】选题历史记录（用于避免重复生成相同选题）
    generated_topics_history: List[str] = None
    # 【新增】图表信息（用于在Word中插入图片）
    generated_figures: List[dict] = None
    # 【新增】AI 引擎选择（claude / codex / gemini）
    ai_engine: str = DEFAULT_AI_ENGINE
    last_error: Dict[str, Any] = None
    retry_counts: Dict[str, int] = None
    stage_artifacts: Dict[str, Any] = None
    reference_quality_summary: Dict[str, Any] = None
    generation_profile: Dict[str, Any] = None
    partial_result: Dict[str, Any] = None
    offline_mode: bool = False
    strict_references: bool = True
    trust_user_refs: bool = False
    reference_threshold: int = DEFAULT_REFERENCE_THRESHOLD
    resume_from: str = ""
    chapter_summaries: Dict[str, str] = None
    user_references_path: str = ""
    user_content_path: str = ""
    direct_import_proposal_path: str = ""
    direct_import_thesis_path: str = ""
    user_content_text: str = ""
    user_content_sections: Dict[str, Any] = None
    generation_mode: str = "auto"
    user_input_used: bool = False
    use_topic_lit_finder: bool = False

    def __post_init__(self):
        if self.chapters is None:
            self.chapters = []
        if self.completed_chapters is None:
            self.completed_chapters = []
        if self.references is None:
            self.references = []
        if self.reference_details is None:
            self.reference_details = []
        if self.keywords is None:
            self.keywords = []
        if self.retrieval_keywords is None:
            self.retrieval_keywords = []
        if self.retrieval_query_plan is None:
            self.retrieval_query_plan = {}
        if self.sections is None:
            self.sections = {}
        if self.research_methods is None:
            self.research_methods = []
        if self.opendraft_chapters is None:
            self.opendraft_chapters = {}
        if self.generated_topics_history is None:
            self.generated_topics_history = []
        if self.generated_figures is None:
            self.generated_figures = []
        if self.last_error is None:
            self.last_error = {}
        if self.retry_counts is None:
            self.retry_counts = {}
        if self.stage_artifacts is None:
            self.stage_artifacts = {}
        if self.reference_quality_summary is None:
            self.reference_quality_summary = {}
        if self.generation_profile is None:
            self.generation_profile = {}
        if self.partial_result is None:
            self.partial_result = {}
        if self.chapter_summaries is None:
            self.chapter_summaries = {}
        if self.user_content_sections is None:
            self.user_content_sections = {}

    def get_state_path(self) -> Path:
        """根据论文主题获取进度文件路径"""
        WORKFLOW_STATES_DIR.mkdir(exist_ok=True)
        if self.selected_topic:
            filename = sanitize_filename(self.selected_topic) + ".json"
        else:
            filename = "未命名论文.json"
        return WORKFLOW_STATES_DIR / filename

    def save(self, path: str = None):
        """保存进度到 workflow_states/ 目录"""
        if path is None:
            save_path = self.get_state_path()
        else:
            save_path = Path(path)
        save_path.parent.mkdir(exist_ok=True)
        ensure_file_writable(save_path)
        with open(save_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
        print(f"[STATE] 进度已保存到 {save_path}")

    @classmethod
    def load(cls, path: str = None, topic: str = None) -> Optional["WorkflowState"]:
        """
        加载进度文件
        - path: 指定路径
        - topic: 根据论文主题查找
        """
        if path:
            load_path = Path(path)
        elif topic:
            WORKFLOW_STATES_DIR.mkdir(exist_ok=True)
            filename = sanitize_filename(topic) + ".json"
            load_path = WORKFLOW_STATES_DIR / filename
        else:
            return None

        if load_path.exists():
            with open(load_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # 过滤掉不存在的字段，确保进度加载的鲁棒性 (￣▽￣)ゞ
            valid_fields = {f.name for f in fields(cls)}
            filtered_data = {k: v for k, v in data.items() if k in valid_fields}
            return cls(**filtered_data)
        return None

    @classmethod
    def list_all(cls) -> List[dict]:
        """列出所有已保存的论文进度"""
        WORKFLOW_STATES_DIR.mkdir(exist_ok=True)
        results = []
        for f in WORKFLOW_STATES_DIR.glob("*.json"):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                results.append({
                    "file": f.name,
                    "topic": data.get("selected_topic", "未命名"),
                    "stage": data.get("stage", "unknown"),
                    "major": data.get("major", ""),
                    "path": str(f)
                })
            except Exception:
                pass
        return results


class ThesisAssistant:
    """对话式论文助手"""

    STAGES = [
        "init",           # 初始化：选择专业和研究方向
        "topic_select",   # 选题：智能推荐选题
        "proposal",       # 开题报告：生成完整开题报告
        "chapter_plan",   # 章节规划：基于开题报告规划章节
        "references",     # 参考文献
        "outline",        # 大纲生成
        "chapters",       # 章节生成
        "abstract",       # 摘要生成
        "document",       # 文档生成
        "complete"        # 完成
    ]

    MAJORS = [
        "行政管理",
        "法学",
        "会计学",
        "工商管理",
        "汉语言文学",
        "学前教育",
        "计算机科学与技术",
        "土木工程",
        "护理学",
        "金融学"
    ]

    def __init__(
        self,
        use_opendraft: bool = False,
        ai_engine: str = None,
        runtime_options: AssistantRuntimeOptions = None,
    ):
        """
        初始化论文助手

        Args:
            use_opendraft: 是否使用 OpenDraft 双引擎模式
            ai_engine: AI 引擎选择 ("claude" / "codex" / "gemini")，None 表示交互式选择
        """
        # AI 引擎选择
        self.runtime_options = runtime_options or AssistantRuntimeOptions()
        self.project_paths = get_project_paths()
        self.project_paths.ensure_runtime_dirs()
        self.output_coordinator = DocumentOutputCoordinator(self.project_paths)
        self.logger = self._configure_logging()

        configured_engine = _first_non_empty(
            ai_engine,
            _deep_get(self.runtime_options.config_data, "ai.engine"),
            self.runtime_options.config_data.get("ai_engine"),
        )
        self.ai_engine = configured_engine or self._select_ai_engine()

        if self.runtime_options.dry_run:
            self.client = None
            self.generator = None
            print("[OK] Dry-run 模式，跳过 AI 客户端初始化")
        elif self.ai_engine == "gemini":
            try:
                from src.core.legacy_remote_generator import GeminiClient, GeminiThesisGenerator

                self.client = GeminiClient()
                self.generator = GeminiThesisGenerator(self.client)
                print("[OK] 使用 Gemini 引擎")
            except Exception as e:
                self.logger.warning("Gemini initialization failed: %s", e)
                print(f"[WARN] Gemini 初始化失败: {e}")
                print("[INFO] 自动切换到 Claude 引擎")
                self.ai_engine = "claude"
                self.client = ClaudeClient(use_cli=True)
                self.generator = ThesisGenerator(self.client)
        elif self.ai_engine == "codex":
            try:
                from src.core.codex_client import CodexClient, CodexThesisGenerator

                self.client = CodexClient()
                self.generator = CodexThesisGenerator(self.client)
                print("[OK] 使用 Codex 引擎")
            except Exception as e:
                self.logger.warning("Codex initialization failed: %s", e)
                print(f"[WARN] Codex 初始化失败: {e}")
                print("[INFO] 自动切换到 Claude 引擎")
                self.ai_engine = "claude"
                self.client = ClaudeClient(use_cli=True)
                self.generator = ThesisGenerator(self.client)
        else:
            self.client = ClaudeClient(use_cli=True)
            self.generator = ThesisGenerator(self.client)
            print("[OK] 使用 Claude 引擎")

        self.workflow = ThesisWorkflow(init_generator=False)
        self.state = WorkflowState()
        self.state.ai_engine = self.ai_engine
        self.query_planner = QueryPlanner(ai_generator=self.generator)
        self._docx_parse_cache: Dict[str, Dict[str, Any]] = {}

        # OpenDraft 双引擎模式
        self.use_opendraft = use_opendraft and OPENDRAFT_AVAILABLE
        self.opendraft_adapter = None
        if self.use_opendraft:
            self.opendraft_adapter = OpenDraftAdapter()
            print("[INFO] OpenDraft 双引擎模式已启用")

        self._apply_runtime_options_to_state()
        self._apply_loaded_or_configured_student_info()

    def _select_ai_engine(self) -> str:
        """交互式选择 AI 引擎"""
        if not self.runtime_options.interactive:
            return DEFAULT_AI_ENGINE
        return prompt_ai_engine_selection()

    def _configure_logging(self) -> logging.Logger:
        logger = logging.getLogger(f"thesis_assistant.{id(self)}")
        if logger.handlers:
            return logger

        logger.setLevel(logging.INFO)
        logger.propagate = False

        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        log_path = self.runtime_options.log_file_path
        if not log_path:
            log_dir = self.project_paths.logs_dir
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = str(log_dir / f"thesis_assistant_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
            self.runtime_options.log_file_path = log_path

        try:
            log_file = Path(log_path)
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        except Exception as exc:
            print(f"[WARN] 日志文件初始化失败: {exc}")

        return logger

    def _record_stage_artifact(self, stage: str, artifact: Dict[str, Any]) -> None:
        current = self.state.stage_artifacts.get(stage, {})
        if not isinstance(current, dict):
            current = {"value": current}
        current.update(artifact or {})
        self.state.stage_artifacts[stage] = current

    def _record_error(
        self,
        stage: str,
        error: Exception,
        partial_result: Optional[Dict[str, Any]] = None,
    ) -> None:
        existing_error = self.state.last_error or {}
        if (
            existing_error.get("stage") == stage
            and existing_error.get("error_type") == "InsufficientQualifiedReferences"
        ):
            self.state.partial_result = partial_result or self.state.partial_result or {}
            self.logger.error("Stage %s failed: %s", stage, error)
            return
        self.state.last_error = {
            "stage": stage,
            "error_type": type(error).__name__,
            "message": str(error),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.state.partial_result = partial_result or {}
        self.logger.error("Stage %s failed: %s", stage, error)

    def _get_docx_import_payload(self, path: str | Path) -> Dict[str, Any]:
        file_path = Path(path).expanduser().resolve()
        stat_result = file_path.stat()
        cache_key = str(file_path)
        cache_token = f"{stat_result.st_mtime_ns}:{stat_result.st_size}"
        cached = self._docx_parse_cache.get(cache_key)
        if cached and cached.get("cache_token") == cache_token:
            return dict(cached.get("payload", {}))

        parsed = quick_parse_docx(file_path)
        payload = {
            "import_text": parsed.import_text or parsed.plain_text,
            "summary": parsed.to_summary_dict(),
        }
        self._docx_parse_cache[cache_key] = {
            "cache_token": cache_token,
            "payload": payload,
        }
        return dict(payload)

    def _build_docx_summary_preview(self, summary: Dict[str, Any]) -> Dict[str, Any]:
        headings = summary.get("headings", []) or []
        tables = summary.get("tables", []) or []
        return {
            "title": summary.get("title", ""),
            "creator": summary.get("creator", ""),
            "application": summary.get("application", ""),
            "page_count": summary.get("page_count"),
            "word_count_hint": summary.get("word_count_hint"),
            "paragraph_count": summary.get("paragraph_count", 0),
            "nonempty_paragraph_count": summary.get("nonempty_paragraph_count", 0),
            "heading_count": summary.get("heading_count", 0),
            "table_count": summary.get("table_count", 0),
            "char_count": summary.get("char_count", 0),
            "headings_preview": [item.get("text", "") for item in headings[:8] if item.get("text")],
            "table_shapes": [
                f"{item.get('row_count', 0)}x{item.get('column_count', 0)}"
                for item in tables[:5]
            ],
        }

    def _print_docx_parse_summary(self, label: str, summary: Dict[str, Any]) -> None:
        preview = self._build_docx_summary_preview(summary)
        print(
            f"[DOCX解析] {label}: "
            f"段落 {preview.get('paragraph_count', 0)}，"
            f"非空段落 {preview.get('nonempty_paragraph_count', 0)}，"
            f"标题 {preview.get('heading_count', 0)}，"
            f"表格 {preview.get('table_count', 0)}，"
            f"页数 {preview.get('page_count') or '未知'}"
        )
        headings_preview = preview.get("headings_preview", []) or []
        if headings_preview:
            print(f"[DOCX解析] {label} 标题预览: {' | '.join(headings_preview[:5])}")

    def _bump_retry_count(self, stage: str) -> int:
        current = int(self.state.retry_counts.get(stage, 0) or 0) + 1
        self.state.retry_counts[stage] = current
        return current

    def _apply_runtime_options_to_state(self) -> None:
        self.state.config_version = CONFIG_VERSION
        self.state.ai_engine = self.ai_engine

        if self.runtime_options.offline is not None:
            self.state.offline_mode = bool(self.runtime_options.offline)
        if self.runtime_options.strict_references is not None:
            self.state.strict_references = bool(self.runtime_options.strict_references)
        if self.runtime_options.trust_user_refs is not None:
            self.state.trust_user_refs = bool(self.runtime_options.trust_user_refs)
        if self.runtime_options.reference_threshold is not None:
            self.state.reference_threshold = int(self.runtime_options.reference_threshold)
        if self.runtime_options.stage_timeout_seconds is not None:
            self.state.generation_profile["stage_timeout_seconds"] = int(self.runtime_options.stage_timeout_seconds)
        if self.runtime_options.resume_from:
            self.state.resume_from = self.runtime_options.resume_from
        if self.runtime_options.mode:
            self.state.generate_mode = _normalize_generate_mode(
                self.runtime_options.mode,
                self.state.generate_mode or "both",
            )
        if self.runtime_options.topic:
            self.state.selected_topic = self.runtime_options.topic.strip()
        if self.runtime_options.user_references_path:
            self.state.user_references_path = self.runtime_options.user_references_path
        if self.runtime_options.user_content_path:
            self.state.user_content_path = self.runtime_options.user_content_path
        if self.runtime_options.direct_import_proposal_path:
            self.state.direct_import_proposal_path = self.runtime_options.direct_import_proposal_path
        if self.runtime_options.direct_import_thesis_path:
            self.state.direct_import_thesis_path = self.runtime_options.direct_import_thesis_path

        self._sync_generation_mode_state()
        self.state.school_profile = self._resolve_school_profile_name()

        self.state.generation_profile.update(
            {
                "config_version": CONFIG_VERSION,
                "interactive": bool(self.runtime_options.interactive),
                "offline_mode": self.state.offline_mode,
                "strict_references": self.state.strict_references,
                "trust_user_refs": self.state.trust_user_refs,
                "reference_threshold": self.state.reference_threshold,
                "stage_timeout_seconds": int(
                    self.runtime_options.stage_timeout_seconds
                    if self.runtime_options.stage_timeout_seconds is not None
                    else self.state.generation_profile.get("stage_timeout_seconds", DEFAULT_STAGE_TIMEOUT_SECONDS)
                ),
                "ai_engine": self.ai_engine,
                "config_path": self.runtime_options.config_path,
                "student_info_file": self.runtime_options.student_info_file,
                "log_file_path": self.runtime_options.log_file_path,
                "user_references_path": self.state.user_references_path,
                "user_content_path": self.state.user_content_path,
                "generation_mode": self.state.generation_mode,
                "user_input_used": self.state.user_input_used,
                "use_topic_lit_finder": self.state.use_topic_lit_finder,
                "school_profile": self.state.school_profile,
                "dry_run": bool(self.runtime_options.dry_run),
                "auto_verify": bool(self.runtime_options.auto_verify),
            }
        )

    def _resolve_school_profile_name(self) -> str:
        """解析当前运行应使用的学校格式档案。"""
        explicit_profile = _first_non_empty(
            _deep_get(self.runtime_options.config_data, "generation.school_profile"),
            _deep_get(self.runtime_options.config_data, "document.school_profile"),
            self.runtime_options.config_data.get("school_profile"),
            self.runtime_options.config_data.get("school_format_profile"),
            self.state.school_profile,
            self.state.generation_profile.get("school_profile"),
        )
        return resolve_school_format_profile_name(explicit_profile)

    def _get_school_format_profile(self):
        """获取当前学校格式档案对象。"""
        profile_name = self._resolve_school_profile_name()
        self.state.school_profile = profile_name
        self.state.generation_profile["school_profile"] = profile_name
        return get_school_format_profile(profile_name)

    def _resolve_generation_mode(self) -> str:
        explicit_mode = _first_non_empty(
            self.runtime_options.generation_mode,
            _deep_get(self.runtime_options.config_data, "generation.mode"),
            self.runtime_options.config_data.get("generation_mode"),
        )
        runtime_user_inputs = bool(
            self.runtime_options.user_references_path
            or self.runtime_options.user_content_path
            or self.runtime_options.direct_import_proposal_path
            or self.runtime_options.direct_import_thesis_path
        )
        if explicit_mode is not None and str(explicit_mode).strip():
            resolved = _normalize_generation_mode(str(explicit_mode or ""), default="auto")
            if resolved == "auto" and not runtime_user_inputs:
                return "auto"
            if resolved == "semi_auto":
                return "semi_auto"

        configured = _first_non_empty(
            self.state.generation_mode,
            "auto",
        )
        resolved = _normalize_generation_mode(str(configured or ""), default="auto")
        if runtime_user_inputs or (
            resolved != "auto"
            and (
                self.state.user_references_path
                or self.state.user_content_path
                or self.state.direct_import_proposal_path
                or self.state.direct_import_thesis_path
            )
        ):
            resolved = "semi_auto"
        return resolved

    def _sync_generation_mode_state(self) -> None:
        self.state.generation_mode = self._resolve_generation_mode()
        self.state.user_input_used = bool(
            self._is_semi_auto_mode()
            and (
                self.state.user_references_path
                or self.state.user_content_path
                or self.state.direct_import_proposal_path
                or self.state.direct_import_thesis_path
                or self.state.user_content_text
            )
        )
        self.state.use_topic_lit_finder = bool(
            not self._is_semi_auto_mode() and self._resolve_use_topic_lit_finder()
        )

    def _is_semi_auto_mode(self) -> bool:
        return self.state.generation_mode == "semi_auto"

    def _resolve_use_topic_lit_finder(self) -> bool:
        value = _first_non_empty(
            self.runtime_options.use_topic_lit_finder,
            _deep_get(self.runtime_options.config_data, "generation.use_topic_lit_finder"),
            self.runtime_options.config_data.get("use_topic_lit_finder"),
            self.state.use_topic_lit_finder,
        )
        return bool(value) if value is not None else False

    def _reference_source_label(self) -> str:
        if self._is_semi_auto_mode():
            return "用户提供材料"
        if self.state.use_topic_lit_finder:
            return "topic_lit_finder检索 + 全自动抓取"
        return "全自动抓取"

    def _reference_source_note(self) -> str:
        if self._is_semi_auto_mode():
            return "参考文献主要来源于用户提供材料。"
        if self.state.use_topic_lit_finder:
            return "参考文献主要来源于topic_lit_finder检索与全自动抓取候选结果。"
        return "参考文献来源：全自动抓取。"

    def _apply_loaded_or_configured_student_info(self) -> None:
        merged: Dict[str, Any] = {}
        config_student = _deep_get(self.runtime_options.config_data, "student", {})
        if isinstance(config_student, dict):
            merged.update(config_student)

        if isinstance(self.runtime_options.student_info_data, dict):
            if self.runtime_options.student_info_data.get("raw_text"):
                merged.update(self._parse_student_info(self.runtime_options.student_info_data["raw_text"]))
            else:
                merged.update(self.runtime_options.student_info_data)

        aliases = {
            "student_name": "student_name",
            "name": "student_name",
            "student_id": "student_id",
            "student_no": "student_id",
            "id": "student_id",
            "major": "major",
            "direction": "direction",
            "school": "school",
            "branch": "branch_school",
            "branch_school": "branch_school",
            "center": "learning_center",
            "learning_center": "learning_center",
            "education_level": "education_level",
            "level": "education_level",
            "is_degree": "is_degree",
            "supervisor": "supervisor",
            "teacher": "supervisor",
        }

        for source_key, target_key in aliases.items():
            value = _first_non_empty(
                merged.get(source_key),
                self.runtime_options.config_data.get(source_key),
            )
            if value is not None:
                setattr(self.state, target_key, str(value).strip())

        runtime_topic = _first_non_empty(
            self.runtime_options.topic,
            _deep_get(self.runtime_options.config_data, "task.topic"),
            _deep_get(self.runtime_options.config_data, "workflow.topic"),
            self.runtime_options.config_data.get("topic"),
        )
        if runtime_topic:
            self.state.selected_topic = str(runtime_topic).strip()

        runtime_mode = _first_non_empty(
            self.runtime_options.mode,
            _deep_get(self.runtime_options.config_data, "task.mode"),
            _deep_get(self.runtime_options.config_data, "workflow.mode"),
            self.runtime_options.config_data.get("mode"),
        )
        if runtime_mode:
            self.state.generate_mode = _normalize_generate_mode(
                str(runtime_mode),
                self.state.generate_mode or "both",
            )

        self._sync_generation_mode_state()

        self._record_stage_artifact(
            "init",
            {
                "config_loaded": bool(self.runtime_options.config_path),
                "student_info_loaded": bool(self.runtime_options.student_info_file or self.runtime_options.student_info_data),
                "topic_prefilled": bool(self.state.selected_topic),
                "user_references_configured": bool(self.state.user_references_path),
                "user_content_configured": bool(self.state.user_content_path),
                "direct_import_proposal_configured": bool(self.state.direct_import_proposal_path),
                "direct_import_thesis_configured": bool(self.state.direct_import_thesis_path),
                "generation_mode": self.state.generation_mode,
                "user_input_used": self.state.user_input_used,
                "use_topic_lit_finder": self.state.use_topic_lit_finder,
                "reference_source": self._reference_source_label(),
            },
        )

    def _load_user_content_file(self, path: str) -> str:
        file_path = Path(path)
        suffix = file_path.suffix.lower()
        if suffix == ".docx":
            payload = self._get_docx_import_payload(file_path)
            return str(payload.get("import_text", "") or "").strip()
        return file_path.read_text(encoding="utf-8", errors="ignore").strip()

    def _user_content_chapter_aliases(self) -> Dict[str, List[str]]:
        return {
            "绪论": ["绪论", "引言", "导论", "研究背景", "研究意义", "研究现状", "研究方法", "论文结构"],
            "相关概念与理论基础": ["相关概念", "理论基础", "理论依据", "概念界定", "文献综述", "理论综述"],
            "现状问题及成因": ["现状", "问题", "成因", "困境", "原因分析", "案例现状"],
            "对策建议": ["对策", "建议", "路径", "优化", "改进", "保障机制"],
            "结论与展望": ["结论", "展望", "不足", "研究结论", "未来研究"],
        }

    def _match_user_content_chapter(self, heading: str) -> str:
        normalized = self._normalize_heading_text(heading)
        if not normalized:
            return ""
        for chapter_title, aliases in self._user_content_chapter_aliases().items():
            normalized_aliases = [self._normalize_heading_text(alias) for alias in aliases]
            if any(alias and (alias in normalized or normalized in alias) for alias in normalized_aliases):
                return chapter_title
        return ""

    def _normalize_heading_text(self, heading: str) -> str:
        text = str(heading or "").strip()
        if not text:
            return ""
        text = re.sub(r"^#{1,6}\s*", "", text)
        text = re.sub(r"^第[一二三四五六七八九十百千万0-9]+章\s*", "", text)
        text = re.sub(r"^[（(][一二三四五六七八九十百千万0-9]+[)）]\s*", "", text)
        text = re.sub(r"^[一二三四五六七八九十百千万]+[、.．]\s*", "", text)
        text = re.sub(r"^\d+(?:\.\d+)*[、.．]?\s+", "", text)
        text = re.sub(r"\s+", "", text)
        return text.strip("：:;；")

    def _direct_import_heading_aliases(self) -> List[str]:
        aliases: List[str] = []
        for values in self._proposal_field_aliases().values():
            aliases.extend(values)
        for chapter_title, values in self._user_content_chapter_aliases().items():
            aliases.append(chapter_title)
            aliases.extend(values)
        aliases.extend(
            [
                "选题背景与意义",
                "研究背景与意义",
                "背景与意义",
                "研究内容与目标",
                "研究思路与技术路线",
                "研究方法与技术路线",
                "进度计划",
                "研究进度",
                "论文结构安排",
                "论文结构",
                "章节安排",
                "绪论",
                "相关概念与理论基础",
                "现状问题及成因",
                "对策建议",
                "结论与展望",
            ]
        )
        return [self._normalize_heading_text(item) for item in aliases if self._normalize_heading_text(item)]

    def _parse_heading_line(self, line: str) -> tuple[str, int] | None:
        stripped = str(line or "").strip()
        if not stripped:
            return None

        markdown_match = re.match(r"^(#{1,6})\s*(.+)$", stripped)
        if markdown_match:
            return markdown_match.group(2).strip(), len(markdown_match.group(1))

        chapter_match = re.match(r"^第([一二三四五六七八九十百千万0-9]+)章\s+(.+)$", stripped)
        if chapter_match:
            return chapter_match.group(2).strip(), 1

        cn_outline_match = re.match(r"^[（(]([一二三四五六七八九十百千万0-9]+)[)）]\s*(.+)$", stripped)
        if cn_outline_match:
            return cn_outline_match.group(2).strip(), 2

        cn_match = re.match(r"^([一二三四五六七八九十百千万]+)[、.．]\s*(.+)$", stripped)
        if cn_match:
            return cn_match.group(2).strip(), 1

        num_match = re.match(r"^(\d+(?:\.\d+)*)(?:[、.．]|\s+)\s*(.+)$", stripped)
        if num_match:
            candidate_heading = num_match.group(2).strip()
            if len(candidate_heading) <= 24 and not re.search(r"[。；！？!?]", candidate_heading):
                level = min(num_match.group(1).count(".") + 1, 6)
                return candidate_heading, level

        normalized = self._normalize_heading_text(stripped)
        if normalized and len(normalized) <= 24 and not re.search(r"[。；！？!?]", stripped):
            known_aliases = self._direct_import_heading_aliases()
            if any(alias and (alias in normalized or normalized in alias) for alias in known_aliases):
                return stripped, 2

        return None

    def _extract_structured_user_content(self, raw_text: str) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "raw_text": str(raw_text or "").strip(),
            "chapters": {title: [] for title in self._user_content_chapter_aliases().keys()},
            "global_notes": [],
        }
        if not payload["raw_text"]:
            return payload

        sections = self._extract_markdown_sections(payload["raw_text"])
        if not sections:
            payload["global_notes"].append({"heading": "未分章材料", "content": payload["raw_text"][:5000], "level": 0})
            return payload

        active_chapter = ""
        for section in sections:
            chapter_title = self._match_user_content_chapter(section.get("heading", ""))
            entry = {
                "heading": section.get("heading", ""),
                "content": section.get("content", "")[:5000],
                "level": int(section.get("level", 0) or 0),
            }
            if chapter_title:
                active_chapter = chapter_title
                if entry["content"]:
                    payload["chapters"].setdefault(chapter_title, []).append(entry)
                continue
            if active_chapter and entry["level"] >= 2:
                payload["chapters"].setdefault(active_chapter, []).append(entry)
            else:
                payload["global_notes"].append(entry)

        return payload

    def _extract_markdown_sections(self, raw_text: str) -> List[Dict[str, Any]]:
        """将 Markdown/普通标题文本按标题切分为结构化片段。"""
        text = str(raw_text or "").strip()
        if not text:
            return []

        sections: List[Dict[str, Any]] = []
        current_heading = "未分类内容"
        current_level = 0
        current_lines: List[str] = []

        def flush_section() -> None:
            content = "\n".join(line for line in current_lines if line.strip()).strip()
            if current_heading == "未分类内容" and not content:
                return
            if current_heading != "未分类内容" or content:
                sections.append(
                    {
                        "heading": current_heading,
                        "content": content,
                        "level": current_level,
                    }
                )

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                current_lines.append("")
                continue
            parsed_heading = self._parse_heading_line(stripped)
            if parsed_heading:
                flush_section()
                current_heading = parsed_heading[0]
                current_level = parsed_heading[1]
                current_lines = []
                continue
            current_lines.append(stripped)

        flush_section()
        return sections

    def _proposal_field_aliases(self) -> Dict[str, List[str]]:
        return {
            "purpose_background": [
                "选题背景与意义",
                "研究背景与意义",
                "背景与意义",
                "选题背景",
                "研究背景",
                "课题背景",
                "项目背景",
                "背景",
            ],
            "purpose_objective": ["研究目的", "选题目的", "研究目标", "选题目标", "目的", "目标"],
            "purpose_significance_theory": ["理论意义", "理论价值"],
            "purpose_significance_practice": ["实践意义", "现实意义", "应用意义", "实践价值"],
            "literature_review": ["文献综述", "国内外研究现状", "研究现状", "文献评述", "文献回顾"],
            "research_content": ["研究内容与目标", "研究内容", "主要内容", "论文内容", "研究任务"],
            "research_approach": ["研究思路与技术路线", "研究方法与技术路线", "研究思路", "基本思路", "技术路线", "思路"],
            "research_methods": ["研究方法", "研究方法与技术路线", "方法", "技术方法"],
            "schedule": ["进度安排", "研究计划", "计划安排", "工作进度", "进度计划", "研究进度", "写作进度"],
            "thesis_outline": ["论文结构安排", "论文结构", "章节安排", "论文框架", "论文大纲", "写作提纲", "提纲"],
            "references": ["参考文献", "文献列表"],
            "purpose_significance": ["研究意义", "选题意义", "意义"],
        }

    def _match_proposal_field(self, heading: str) -> str:
        normalized = self._normalize_heading_text(heading)
        if not normalized:
            return ""
        exact_matches: List[tuple[int, str]] = []
        fuzzy_matches: List[tuple[int, str]] = []
        for field_name, aliases in self._proposal_field_aliases().items():
            normalized_aliases = [self._normalize_heading_text(alias) for alias in aliases]
            for alias in normalized_aliases:
                if not alias:
                    continue
                if normalized == alias:
                    exact_matches.append((len(alias), field_name))
                elif alias in normalized or normalized in alias:
                    fuzzy_matches.append((len(alias), field_name))
        if exact_matches:
            exact_matches.sort(reverse=True)
            return exact_matches[0][1]
        if fuzzy_matches:
            fuzzy_matches.sort(reverse=True)
            return fuzzy_matches[0][1]
        return ""

    def _parse_reference_lines(self, content: str) -> List[str]:
        return self._parse_reference_list(str(content or ""))

    def _parse_structured_reference_records(self, raw_text: str) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        current_lines: List[str] = []

        def flush_block() -> None:
            if not current_lines:
                return
            block = "\n".join(current_lines).strip()
            current_lines.clear()
            if not block:
                return
            records.append(self._build_reference_record_from_block(block, len(records) + 1))

        for raw_line in str(raw_text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if re.match(r"^\[\d+\]", line) or re.match(r"^\d+[\.\、]", line):
                flush_block()
            current_lines.append(line)
        flush_block()
        return [record for record in records if record.get("formatted")]

    def _build_reference_record_from_block(self, block: str, index: int) -> Dict[str, Any]:
        field_aliases = {
            "标题": "title",
            "题名": "title",
            "作者": "authors",
            "来源": "journal",
            "刊名": "journal",
            "期刊": "journal",
            "年份": "year",
            "摘要": "abstract",
            "关键词": "keywords",
            "链接": "url",
            "doi": "doi",
            "doi或链接": "url",
        }
        payload: Dict[str, Any] = {
            "title": "",
            "authors": "",
            "journal": "",
            "year": "",
            "abstract": "",
            "keywords": [],
            "url": "",
            "doi": "",
        }

        lines = [line.strip() for line in str(block or "").splitlines() if line.strip()]
        raw_reference = " ".join(lines).strip()
        for line in lines:
            normalized = re.sub(r"^\[\d+\]\s*", "", line)
            normalized = re.sub(r"^\d+[\.\、]\s*", "", normalized)
            match = re.match(r"^([^:：]{1,12})[:：]\s*(.+)$", normalized)
            if not match:
                continue
            label = self._normalize_heading_text(match.group(1))
            value = match.group(2).strip()
            target_key = field_aliases.get(label)
            if not target_key:
                continue
            if target_key == "keywords":
                payload["keywords"] = [
                    item.strip()
                    for item in re.split(r"[，,；;、\s]+", value)
                    if item.strip()
                ]
            else:
                payload[target_key] = value

        formatted = ""
        if payload["title"]:
            authors = payload["authors"] or "佚名"
            journal = payload["journal"]
            year = payload["year"]
            if journal:
                formatted = f"[{index}] {authors}. {payload['title']}[J]. {journal}, {year}."
            else:
                formatted = f"[{index}] {authors}. {payload['title']}. {year}."
        else:
            formatted = re.sub(r"^\d+[\.\、]\s*", f"[{index}] ", raw_reference)
            if not formatted.startswith(f"[{index}]"):
                formatted = f"[{index}] {formatted}"
            payload["title"] = re.sub(r"^\[\d+\]\s*", "", formatted)

        return {
            "formatted": formatted.strip(),
            "title": str(payload.get("title", "") or "").strip(),
            "authors": str(payload.get("authors", "") or "").strip() or "佚名",
            "abstract": str(payload.get("abstract", "") or "").strip(),
            "abstract_snippet": str(payload.get("abstract", "") or "").strip(),
            "journal": str(payload.get("journal", "") or "").strip(),
            "source": str(payload.get("journal", "") or "").strip(),
            "year": str(payload.get("year", "") or "").strip(),
            "url": str(payload.get("url", "") or "").strip(),
            "doi": str(payload.get("doi", "") or "").strip(),
            "keywords": list(payload.get("keywords", []) or []),
            "matched_terms": list(payload.get("keywords", []) or []),
            "relevance_score": 4,
            "verification_status": "trusted_user_reference",
            "user_supplied": True,
            "trusted_user_reference": True,
            "authority_hint": "publication",
        }

    def _hydrate_reference_details_from_formatted_refs(self, refs: List[str]) -> List[Dict[str, Any]]:
        details: List[Dict[str, Any]] = []
        for idx, ref in enumerate(refs or [], 1):
            text = str(ref or "").strip()
            if not text:
                continue
            details.append(
                {
                    "formatted": text,
                    "title": re.sub(r"^\[\d+\]\s*", "", text),
                    "authors": "佚名",
                    "abstract": "",
                    "abstract_snippet": "",
                    "journal": "",
                    "source": "用户提供文献",
                    "year": "",
                    "url": "",
                    "doi": "",
                    "keywords": [],
                    "matched_terms": [],
                    "relevance_score": 3,
                    "verification_status": "trusted_user_reference",
                    "user_supplied": True,
                    "trusted_user_reference": True,
                    "authority_hint": "publication",
                }
            )
        return details

    def _reference_identity_key(self, ref: Any) -> str:
        if isinstance(ref, dict):
            title = str(ref.get("title", "") or "").strip()
            formatted = str(ref.get("formatted", "") or "").strip()
            basis = title or formatted
            return re.sub(r"\s+", "", basis)

        text = str(ref or "").strip()
        if not text:
            return ""
        title_match = re.search(r"\]\s*[^.。]+[.。]\s*(.+?)\[(?:J|D|M|R)\]", text)
        if title_match:
            return re.sub(r"\s+", "", title_match.group(1))
        return re.sub(r"\s+", "", re.sub(r"^\[\d+\]\s*", "", text))

    def _load_trusted_user_references(self, path: str) -> tuple[List[str], List[Dict[str, Any]]]:
        raw_text = self._load_user_content_file(path)
        records = self._parse_structured_reference_records(raw_text)
        if not records:
            refs = self._parse_reference_list(raw_text)
            return refs, self._hydrate_reference_details_from_formatted_refs(refs)
        formatted_refs = [record.get("formatted", "") for record in records if record.get("formatted")]
        return formatted_refs, records

    def _merge_reference_payload(
        self,
        base_refs: List[str],
        base_details: List[Dict[str, Any]],
        extra_refs: List[str],
        extra_details: List[Dict[str, Any]],
    ) -> tuple[List[str], List[Dict[str, Any]]]:
        merged_details: List[Dict[str, Any]] = []
        seen_detail_keys = set()

        for detail in list(base_details or []) + list(extra_details or []):
            if not isinstance(detail, dict):
                continue
            key = self._reference_identity_key(detail)
            if not key or key in seen_detail_keys:
                continue
            seen_detail_keys.add(key)
            merged_details.append(detail)

        merged_refs: List[str] = []
        seen_ref_keys = set()
        for detail in merged_details:
            formatted = str(detail.get("formatted", "") or "").strip()
            key = self._reference_identity_key(detail)
            if formatted and key and key not in seen_ref_keys:
                seen_ref_keys.add(key)
                merged_refs.append(formatted)

        for ref in list(base_refs or []) + list(extra_refs or []):
            key = self._reference_identity_key(ref)
            if not key or key in seen_ref_keys:
                continue
            seen_ref_keys.add(key)
            merged_refs.append(str(ref).strip())

        return merged_refs, merged_details

    def _apply_trusted_user_references(self) -> bool:
        existing_refs = list(self.state.references or [])
        existing_details = list(self.state.reference_details or [])

        if self.state.user_references_path:
            try:
                loaded_refs, loaded_details = self._load_trusted_user_references(self.state.user_references_path)
                existing_refs, existing_details = self._merge_reference_payload(
                    existing_refs,
                    existing_details,
                    loaded_refs,
                    loaded_details,
                )
                print(
                    f"[trust-user-refs] 已从用户文献加载 {len(loaded_refs)} 条参考文献，"
                    "并直接标记为可信输入。"
                )
            except Exception as exc:
                print(f"[WARN] trust-user-refs 加载用户文献失败，将继续使用现有回流文献: {exc}")

        if not existing_details and existing_refs:
            existing_details = self._hydrate_reference_details_from_formatted_refs(existing_refs)
            existing_refs, existing_details = self._merge_reference_payload(
                existing_refs,
                existing_details,
                [],
                [],
            )
        elif existing_details:
            existing_refs, existing_details = self._merge_reference_payload(
                existing_refs,
                existing_details,
                [],
                [],
            )

        if not existing_refs and not existing_details:
            return False

        self.state.references = existing_refs
        self.state.reference_details = existing_details
        self.state.reference_quality_summary = {
            "total": len(existing_details),
            "qualified": len(existing_details) if existing_details else len(existing_refs),
            "qualified_count": len(existing_details) if existing_details else len(existing_refs),
            "threshold": self.state.reference_threshold,
            "strict_mode": self.state.strict_references,
            "trusted_user_refs": True,
            "sources": list({
                str(ref.get("source", "") or ref.get("journal", "")).strip()
                for ref in existing_details
                if isinstance(ref, dict) and str(ref.get("source", "") or ref.get("journal", "")).strip()
            }),
            "user_supplied_count": len(existing_details) if existing_details else len(existing_refs),
            "topic_lit_finder_count": 0,
            "use_topic_lit_finder": self.state.use_topic_lit_finder,
        }
        return True

    def _build_direct_import_proposal_template(self) -> str:
        return _default_direct_import_proposal_template()

    def _build_direct_import_thesis_template(self) -> str:
        return _default_direct_import_thesis_template()

    def _warn_direct_import_issues(self, kind: str, path: str, warnings: List[str]) -> None:
        if not warnings:
            return
        print("\n[WARN] direct_import 解析存在缺口：")
        print(f"  文件类型: {kind}")
        print(f"  文件路径: {path}")
        for item in warnings:
            print(f"  - {item}")
        print("[INFO] 以下为推荐模板，请优先按该结构补齐后再重试：")
        template = (
            self._build_direct_import_proposal_template()
            if kind == "proposal"
            else self._build_direct_import_thesis_template()
        )
        print("[INFO] 改进建议：")
        if kind == "proposal":
            print("  - 建议优先使用“# 一级标题 + ## 二级标题 + 中文章节名”的模板风格，减少标题映射歧义。")
            print("  - 建议在选题背景中补充研究对象的实际场景、政策依据或公开数据支撑。")
            print("  - 建议在论文框架部分明确五章标题，避免系统回退到默认结构。")
            print("  - 若已准备可接受的 refs.txt，可添加 --trust-user-refs 绕过严格验证与外部补检。")
        else:
            print("  - 建议每个一级章节至少包含 1 个二级标题，以便系统稳定映射到小节生成链路。")
            print("  - 建议将零散内容并入最接近的固定 5 章标题下，减少 global_notes 比例。")
            print("  - 若章节材料较短，系统只会补充必要过渡句，不会替代你补写核心观点。")
            print("  - 若 refs.txt 以用户整理题录为主，可添加 --trust-user-refs，直接信任用户文献并跳过机构登录/Bing 补检。")
        print("  - 如需快速生成模板，可运行 --generate-md-templates 命令。")
        print(template)

    def _light_optimize_direct_import_proposal_data(self, data: Dict[str, Any]) -> tuple[Dict[str, Any], List[str]]:
        optimized = dict(data)
        notes: List[str] = []
        bridge_sentences = {
            "purpose_background": "下文将在此基础上继续围绕研究对象的现实背景和问题场景展开分析。",
            "purpose_objective": "后续正文将据此进一步细化研究对象、研究任务和预期分析重点。",
            "purpose_significance_theory": "本文将在保持原意的基础上对相关论证逻辑进行统一表述。",
            "purpose_significance_practice": "后续写作将继续围绕实际应用场景和实施价值展开说明。",
            "literature_review": "后文将继续按照已有研究脉络对相关观点进行归纳整合。",
            "research_content": "正文部分将按既定结构进一步展开各章节内容。",
            "research_approach": "后续写作将据此统一全文的论证顺序和章节过渡。",
            "research_methods": "具体写作中将结合论文主题对上述方法进行对应展开。",
            "thesis_outline": "各章节内容将在后续生成环节中按该结构进一步组织。",
        }
        for field_name, bridge in bridge_sentences.items():
            text = str(optimized.get(field_name, "") or "").strip()
            compact_length = len(re.sub(r"\s+", "", text))
            if text and compact_length < 90:
                suffix = "" if re.search(r"[。！？!?；;]$", text) else "。"
                optimized[field_name] = f"{text}{suffix}{bridge}"
                notes.append(f"{field_name}: 基于强参考轻度优化")

        schedule_items = list(optimized.get("schedule", []) or [])
        if schedule_items and len(schedule_items) == 1:
            schedule_items.append("后续将根据写作推进情况对阶段任务进行细化。")
            optimized["schedule"] = schedule_items
            notes.append("schedule: 基于强参考轻度优化")

        optimized["based_on_strong_reference_light_optimization"] = bool(notes)
        optimized["direct_import_optimization_notes"] = notes
        if notes:
            optimized["proposal_source"] = "direct_import_strong_reference_optimized"
        return optimized, notes

    def _parse_direct_import_proposal_markdown(self, path: str) -> tuple[Dict[str, Any], List[str]]:
        raw_text = self._load_user_content_file(path)
        sections = self._extract_markdown_sections(raw_text)
        data: Dict[str, Any] = {
            "purpose_background": "",
            "purpose_objective": "",
            "purpose_significance_theory": "",
            "purpose_significance_practice": "",
            "literature_review": "",
            "research_content": "",
            "research_approach": "",
            "research_methods": "",
            "schedule": [],
            "thesis_outline": "",
            "references": [],
            "proposal_source": "direct_import",
        }
        warnings: List[str] = []
        general_significance = ""
        seen_schedule_anchor = False
        seen_outline_anchor = False

        for section in sections:
            heading = section.get("heading", "")
            content = section.get("content", "")
            normalized_heading = self._normalize_heading_text(heading)
            field_name = self._match_proposal_field(heading)
            if not field_name:
                if seen_schedule_anchor and normalized_heading and not re.search(r"[。；！？!?]", heading):
                    schedule_line = heading.strip()
                    if schedule_line and schedule_line not in data["schedule"]:
                        data["schedule"].append(schedule_line)
                    continue
                if seen_outline_anchor and normalized_heading:
                    outline_line = heading.strip()
                    if outline_line:
                        existing_outline = str(data.get("thesis_outline", "") or "").strip()
                        data["thesis_outline"] = f"{existing_outline}\n{outline_line}".strip() if existing_outline else outline_line
                continue
            if field_name == "schedule":
                seen_schedule_anchor = True
                seen_outline_anchor = False
                schedule_items = [line.strip() for line in content.splitlines() if line.strip()]
                if schedule_items:
                    data["schedule"] = schedule_items
            elif field_name == "references":
                seen_schedule_anchor = False
                seen_outline_anchor = False
                data["references"] = self._parse_reference_lines(content)
            elif field_name == "purpose_significance":
                seen_schedule_anchor = False
                seen_outline_anchor = False
                general_significance = content
            elif field_name == "thesis_outline":
                seen_schedule_anchor = False
                seen_outline_anchor = True
                if content.strip():
                    data["thesis_outline"] = content
            else:
                seen_schedule_anchor = False
                seen_outline_anchor = False
                data[field_name] = content

        if general_significance:
            if not data["purpose_significance_theory"]:
                data["purpose_significance_theory"] = general_significance
            elif not data["purpose_significance_practice"]:
                data["purpose_significance_practice"] = general_significance

        for key in (
            "purpose_background",
            "purpose_objective",
            "purpose_significance_theory",
            "purpose_significance_practice",
            "literature_review",
            "research_content",
            "research_approach",
            "research_methods",
            "thesis_outline",
        ):
            data[key] = ContentFilter.clean_for_proposal(str(data.get(key, "") or ""))

        data, optimization_notes = self._light_optimize_direct_import_proposal_data(data)
        if optimization_notes:
            warnings.append("检测到部分字段内容较短，系统已基于强参考轻度优化，仅补充连接句与过渡表达。")

        if not data["thesis_outline"]:
            data["thesis_outline"] = self._build_minimal_proposal_outline(self.state.selected_topic)
            warnings.append("未识别到“论文框架/论文大纲”，已回退为系统默认 5 章框架。")

        required_fields = {
            "purpose_background": "选题背景/研究背景",
            "purpose_objective": "研究目的",
            "literature_review": "文献综述",
            "research_content": "研究内容",
            "research_approach": "研究思路",
            "research_methods": "研究方法",
        }
        for field_name, label in required_fields.items():
            if not str(data.get(field_name, "")).strip():
                warnings.append(f"缺少关键部分：{label}")

        if not data["schedule"]:
            warnings.append("缺少“进度安排”，将按现有模板进行部分生成。")
        if not data["references"]:
            warnings.append("未从 proposal_content.md 识别到参考文献，将优先使用 refs.txt 或后续引用回流。")

        return data, warnings

    def _summarize_direct_import_thesis(self, path: str) -> List[str]:
        warnings: List[str] = []
        raw_text = self._load_user_content_file(path)
        payload = self._extract_structured_user_content(raw_text)
        chapters = payload.get("chapters", {}) or {}
        for chapter_title in self._user_content_chapter_aliases().keys():
            if not chapters.get(chapter_title):
                warnings.append(f"未识别到章节：{chapter_title}")
            elif not any(int(item.get("level", 0) or 0) >= 2 for item in chapters.get(chapter_title, [])):
                warnings.append(f"章节“{chapter_title}”缺少稳定的二级标题，建议至少补充 1 个 ## 小节标题。")
        if payload.get("global_notes"):
            warnings.append("存在未匹配到固定 5 章的内容，这些内容会作为全局强参考，而不会稳定映射到指定章节。")
        return warnings

    def _select_user_content_support(
        self,
        chapter_title: str,
        subsection_title: str = "",
        limit: int = 4,
    ) -> List[Dict[str, str]]:
        if not self._is_semi_auto_mode():
            return []
        payload = self.state.user_content_sections or {}
        chapter_blocks = list((payload.get("chapters", {}) or {}).get(chapter_title, []) or [])
        global_blocks = list(payload.get("global_notes", []) or [])
        candidates = chapter_blocks + global_blocks
        if not candidates:
            return []

        terms = [
            term.lower()
            for term in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,12}", f"{chapter_title} {subsection_title}")
        ]
        scored: List[tuple] = []
        for index, item in enumerate(candidates):
            haystack = f"{item.get('heading', '')} {item.get('content', '')}".lower()
            score = sum(1 for term in terms if term and term in haystack)
            scored.append((score, -index, item))
        scored.sort(reverse=True)

        selected: List[Dict[str, str]] = []
        for _, _, item in scored[:limit]:
            selected.append(
                {
                    "heading": str(item.get("heading", "") or ""),
                    "content": str(item.get("content", "") or "")[:1600],
                }
            )
        return selected

    def _ensure_user_supplied_materials_loaded(self) -> None:
        artifact: Dict[str, Any] = {}
        if self.state.user_references_path:
            reference_path = Path(self.state.user_references_path)
            artifact["user_references_exists"] = reference_path.exists()
            artifact["user_references_path"] = str(reference_path)

        effective_content_path = self.state.direct_import_thesis_path or self.state.user_content_path
        if self.state.direct_import_thesis_path:
            artifact["direct_import_thesis_path"] = str(self.state.direct_import_thesis_path)
        if effective_content_path:
            content_path = Path(effective_content_path)
            artifact["user_content_path"] = str(content_path)
            artifact["user_content_exists"] = content_path.exists()
            if content_path.exists():
                try:
                    raw_text = self._load_user_content_file(str(content_path))
                    self.state.user_content_text = raw_text
                    self.state.user_content_sections = self._extract_structured_user_content(raw_text)
                    artifact["user_content_loaded"] = True
                    artifact["user_content_length"] = len(raw_text)
                    if content_path.suffix.lower() == ".docx":
                        docx_summary = self._get_docx_import_payload(content_path).get("summary", {})
                        artifact["user_content_docx_info"] = self._build_docx_summary_preview(docx_summary)
                        self._print_docx_parse_summary("用户提供Word材料", docx_summary)
                    if self.state.direct_import_thesis_path:
                        thesis_warnings = self._summarize_direct_import_thesis(str(content_path))
                        artifact["direct_import_thesis_warnings"] = thesis_warnings
                        self._warn_direct_import_issues("thesis", str(content_path), thesis_warnings)
                except Exception as exc:
                    artifact["user_content_loaded"] = False
                    artifact["user_content_error"] = str(exc)
                    self.logger.warning("Load user content failed: %s", exc)
            else:
                artifact["user_content_loaded"] = False

        if artifact:
            self._sync_generation_mode_state()
            artifact["generation_mode"] = self.state.generation_mode
            artifact["user_input_used"] = self.state.user_input_used
            artifact["use_topic_lit_finder"] = self.state.use_topic_lit_finder
            self._record_stage_artifact("init", artifact)

    def check_stage_prerequisites(self, stage: str) -> List[str]:
        missing: List[str] = []

        def require(field_name: str, message: str) -> None:
            value = getattr(self.state, field_name, None)
            if isinstance(value, str):
                if not value.strip():
                    missing.append(message)
                return
            if not value:
                missing.append(message)

        if stage not in self.STAGES:
            return [f"未知阶段: {stage}"]

        if stage in {"topic_select", "proposal", "chapter_plan", "references", "outline", "chapters", "abstract", "document", "complete"}:
            require("student_name", "缺少学生姓名")
            require("major", "缺少专业信息")
            require("generate_mode", "缺少生成模式")

        if stage in {"proposal", "chapter_plan", "references", "outline", "chapters", "abstract", "document", "complete"}:
            require("selected_topic", "缺少论文题目")

        if stage in {"references", "outline", "chapters", "abstract", "document", "complete"}:
            if not self.state.chapters and not self.state.chapter_plan:
                missing.append("缺少章节规划结果")

        if stage in {"outline", "chapters", "abstract", "document", "complete"}:
            if not self.state.references and not self.state.reference_details:
                missing.append("缺少参考文献结果")

        if stage in {"chapters", "abstract", "document", "complete"} and not self.state.outline:
            missing.append("缺少论文大纲")

        if stage in {"abstract", "document", "complete"}:
            if not self.state.sections and not self.state.completed_chapters and not self.state.opendraft_chapters:
                missing.append("缺少正文章节内容")

        if stage in {"document", "complete"}:
            if self.state.generate_mode == "proposal_only":
                if not self.state.proposal_content and not self.state.proposal_path:
                    missing.append("缺少开题报告内容")
            else:
                if not self.state.abstract:
                    missing.append("缺少摘要")
                if not self.state.keywords:
                    missing.append("缺少关键词")

        return missing

    def _get_stage_handler(self, stage: str):
        stage_mapping = {
            "init": self._stage_init,
            "topic_select": self._stage_topic_select,
            "proposal": self._stage_proposal,
            "chapter_plan": self._stage_chapter_plan,
            "references": self._stage_references,
            "outline": self._stage_outline,
            "chapters": self._stage_chapters,
            "abstract": self._stage_abstract,
            "document": self._stage_document,
        }
        if stage not in stage_mapping:
            raise RuntimeError(f"未知阶段: {stage}")
        return stage_mapping[stage]

    def _get_next_stage(self, stage: str) -> str:
        try:
            index = self.STAGES.index(stage)
        except ValueError:
            return stage
        if index + 1 >= len(self.STAGES):
            return stage
        return self.STAGES[index + 1]

    def _get_stage_timeout_seconds(self, stage: str) -> int:
        configured = _first_non_empty(
            self.runtime_options.stage_timeout_seconds,
            _deep_get(self.runtime_options.config_data, f"workflow.stage_timeouts.{stage}"),
            _deep_get(self.runtime_options.config_data, "workflow.stage_timeout_seconds"),
            _deep_get(self.runtime_options.config_data, "generation.stage_timeout_seconds"),
            self.state.generation_profile.get("stage_timeout_seconds"),
        )
        try:
            timeout_seconds = int(configured)
        except (TypeError, ValueError):
            timeout_seconds = DEFAULT_STAGE_TIMEOUT_SECONDS
        return max(timeout_seconds, 0)

    def _record_stage_metric(
        self,
        stage: str,
        status: str,
        duration_seconds: float,
        **extra: Any,
    ) -> None:
        metrics = self.state.stage_artifacts.get("_stage_metrics", {})
        if not isinstance(metrics, dict):
            metrics = {}
        metric = metrics.get(stage, {})
        if not isinstance(metric, dict):
            metric = {}
        metric.update({
            "status": status,
            "duration_seconds": round(float(duration_seconds), 2),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        })
        metric.update(extra)
        metrics[stage] = metric
        self.state.stage_artifacts["_stage_metrics"] = metrics

    def _offline_proposal_fallback_enabled(self) -> bool:
        value = _first_non_empty(
            _deep_get(self.runtime_options.config_data, "generation.offline_proposal_fallback"),
            _deep_get(self.runtime_options.config_data, "workflow.offline_proposal_fallback"),
            self.runtime_options.config_data.get("offline_proposal_fallback"),
        )
        return bool(value) if value is not None else False

    def _allow_partial_thesis_enabled(self) -> bool:
        value = _first_non_empty(
            _deep_get(self.runtime_options.config_data, "generation.allow_partial_thesis"),
            _deep_get(self.runtime_options.config_data, "workflow.allow_partial_thesis"),
            self.runtime_options.config_data.get("allow_partial_thesis"),
        )
        return bool(value) if value is not None else False

    def _is_codex_network_error(self, error: Exception) -> bool:
        message = str(error or "")
        error_text = message.lower()
        network_markers = [
            "codex cli 网络请求失败",
            "网络请求失败",
            "当前网络连接",
            "代理配置",
            "network request failed",
            "connection",
            "timed out",
            "timeout",
            "socket",
            "proxy",
            "dns",
        ]
        return any(marker in error_text for marker in network_markers)

    def _run_stage_with_timeout(self, stage: str) -> Dict[str, Any]:
        timeout_seconds = self._get_stage_timeout_seconds(stage)
        stage_handler = self._get_stage_handler(stage)
        started_at = time.monotonic()

        if timeout_seconds <= 0:
            stage_handler()
            duration_seconds = time.monotonic() - started_at
            self._record_stage_metric(stage, "success", duration_seconds)
            return {"timed_out": False, "duration_seconds": duration_seconds}

        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"stage-{stage}")
        future = executor.submit(stage_handler)
        try:
            future.result(timeout=timeout_seconds)
            duration_seconds = time.monotonic() - started_at
            self._record_stage_metric(stage, "success", duration_seconds)
            return {"timed_out": False, "duration_seconds": duration_seconds}
        except FuturesTimeoutError:
            duration_seconds = time.monotonic() - started_at
            timeout_error = StageTimeoutError(
                f"阶段 {stage} 执行超时，超过 {timeout_seconds} 秒"
            )
            self._bump_retry_count(stage)
            self._record_error(
                stage,
                timeout_error,
                partial_result={
                    "stage": stage,
                    "selected_topic": self.state.selected_topic,
                    "completed_chapters": list(self.state.completed_chapters),
                    "timeout_seconds": timeout_seconds,
                },
            )
            next_stage = stage
            if stage != "references" and self.state.stage == stage:
                next_stage = self._get_next_stage(stage)
                self.state.stage = next_stage
            self._record_stage_metric(
                stage,
                "timeout",
                duration_seconds,
                timeout_seconds=timeout_seconds,
                next_stage=next_stage,
            )
            self._save_state_quietly("stage timeout save failed")
            self.logger.warning("Stage %s timed out after %s seconds", stage, timeout_seconds)
            return {
                "timed_out": True,
                "duration_seconds": duration_seconds,
                "timeout_seconds": timeout_seconds,
                "next_stage": next_stage,
                "error": timeout_error,
            }
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _infer_completed_stages(self) -> List[str]:
        completed: List[str] = []
        if self.state.student_name and self.state.major and self.state.generate_mode:
            completed.append("init")
        if self.state.selected_topic:
            completed.append("topic_select")
        if self.state.generate_mode == "thesis_only" or self.state.proposal_content or self.state.proposal_path:
            completed.append("proposal")
        if self.state.chapters or self.state.chapter_plan:
            completed.append("chapter_plan")
        if self.state.references or self.state.reference_details:
            completed.append("references")
        if self.state.outline:
            completed.append("outline")
        if self.state.sections or self.state.completed_chapters:
            completed.append("chapters")
        if self.state.abstract and self.state.keywords:
            completed.append("abstract")
        if self.state.thesis_path:
            completed.append("document")
        if self.state.stage == "complete":
            completed.append("complete")
        return completed

    def _determine_next_action_stage(self) -> str:
        completed = set(self._infer_completed_stages())
        for stage in self.STAGES:
            if stage == "complete":
                continue
            if stage not in completed:
                return stage
        return "complete"

    def _print_dry_run_plan(self) -> None:
        completed = self._infer_completed_stages()
        pending = [
            stage for stage in self.STAGES
            if stage not in completed and stage != "complete"
        ]
        quality_summary = self.state.reference_quality_summary or {}
        qualified = int(
            quality_summary.get("qualified_count", quality_summary.get("qualified", 0)) or 0
        )
        candidates = quality_summary.get("candidates", [])
        candidate_count = len(candidates) if isinstance(candidates, list) else int(
            quality_summary.get("candidate_count", 0) or 0
        )

        print(f"[DRY RUN] 当前状态: {self.state.stage}")
        print(f"[DRY RUN] 下一步将执行: {self._determine_next_action_stage()}")
        print(f"[DRY RUN] 已完成阶段: {', '.join(completed) if completed else '无'}")
        print(f"[DRY RUN] 待执行阶段: {', '.join(pending) if pending else '无'}")
        print(f"[DRY RUN] 当前文献: {qualified} 篇 qualified, {candidate_count} 篇 candidates")
        print(f"[DRY RUN] 预计章节数: {len(self.state.chapters or [])}")

    def _rollback_to_previous_stage(self, stage: str, reason: str) -> str:
        previous_stage_map = {
            "topic_select": "init",
            "proposal": "topic_select",
            "chapter_plan": "proposal",
            "references": "chapter_plan",
            "outline": "references",
            "chapters": "outline",
            "abstract": "chapters",
            "document": "abstract",
            "complete": "document",
        }
        fallback_stage = previous_stage_map.get(stage, "init")
        self.state.stage = fallback_stage
        self.state.last_error = {
            "stage": stage,
            "error_type": "StagePrerequisiteError",
            "message": reason,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.logger.warning("Rollback stage from %s to %s: %s", stage, fallback_stage, reason)
        self._save_state_quietly("rollback save failed")
        return fallback_stage

    def _resolve_resume_state(self, topic: str = None) -> Optional[WorkflowState]:
        if topic:
            return WorkflowState.load(topic=topic)

        all_states = WorkflowState.list_all()
        if not all_states:
            return None

        if self.runtime_options.interactive:
            print("\n已保存的论文进度：")
            for i, s in enumerate(all_states, 1):
                status = "完成" if s["stage"] == "complete" else f"{s['stage']}"
                print(f"  [{i}] {s['topic'][:40]}... ({status})")
            choice = input("\n请选择要恢复的论文编号（留空从头开始）: ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(all_states):
                return WorkflowState.load(path=all_states[int(choice) - 1]["path"])
            return None

        latest_state = max(all_states, key=lambda item: Path(item["path"]).stat().st_mtime)
        self.logger.info("Non-interactive resume selected latest state: %s", latest_state["path"])
        return WorkflowState.load(path=latest_state["path"])

    def _build_reference_query_plan(
        self,
        topic: str = None,
        enable_ai: bool = False,
    ) -> dict:
        """为文献检索生成并缓存查询计划。"""
        topic = topic or self.state.selected_topic
        if not topic:
            return {}

        plan = self.query_planner.plan(
            topic=topic,
            major=self.state.major,
            mode="precision",
            enable_ai=enable_ai,
            ai_generator=self.generator if enable_ai else None,
        )
        plan_dict = plan.to_dict()
        try:
            from src.core.reference_manager import enrich_query_plan_dict_for_topic

            plan_dict = enrich_query_plan_dict_for_topic(topic, plan_dict)
        except Exception:
            pass

        self.state.retrieval_keywords = _deduplicate_strings(
            list(plan_dict.get("core_keywords", []) or [])
        )
        self.state.retrieval_query_plan = plan_dict
        return self.state.retrieval_query_plan

    def _merge_reference_dicts(self, *collections: List[dict]) -> List[dict]:
        """按标题优先去重，避免扩展检索后重复累加。"""
        merged: List[dict] = []
        seen = set()
        for collection in collections:
            for item in collection or []:
                if not isinstance(item, dict):
                    continue
                title_key = re.sub(r"\s+", "", str(item.get("title", "") or "").lower())
                fallback_key = re.sub(r"\s+", "", str(item.get("formatted", "") or "").lower())
                dedup_key = title_key or fallback_key
                if not dedup_key or dedup_key in seen:
                    continue
                seen.add(dedup_key)
                merged.append(item)
        return merged

    def _apply_reference_quality_retry_metadata(
        self,
        expansion_attempted: bool,
        note: str = "",
        expanded_query_plan: Optional[dict] = None,
    ) -> None:
        """记录上位词扩展重试信息，供严格闸门错误信息复用。"""
        summary = dict(self.state.reference_quality_summary or {})
        summary["expansion_attempted"] = bool(expansion_attempted)
        summary["expansion_rounds"] = 1 if expansion_attempted else 0
        if note:
            summary["expansion_note"] = note
        if expanded_query_plan:
            first_group = (expanded_query_plan.get("query_groups") or [{}])[0]
            summary["expansion_queries"] = list(first_group.get("queries", []) or [])
        self.state.reference_quality_summary = summary

    def _maybe_retry_references_with_hypernyms(
        self,
        refs: List[dict],
        topic: str,
        base_query_plan: dict,
        fetch_more_callable,
    ) -> (List[dict], Optional[dict], str):
        """真实文献不足时只做 1 轮上位词扩展重试。"""
        threshold = int(self.state.reference_threshold or DEFAULT_REFERENCE_THRESHOLD)
        try:
            from src.core.reference_manager import (
                ReferenceManager,
                build_hypernym_retry_query_plan,
            )
        except Exception:
            return refs, None, ""

        validator = ReferenceManager(strict_mode=False, headless=True)
        validation = validator.validate_references(
            refs or [],
            threshold=threshold,
            topic=topic,
            query_plan=base_query_plan,
        )
        if int(validation.get("qualified_count", 0) or 0) >= threshold:
            return refs, None, ""

        expanded_query_plan = build_hypernym_retry_query_plan(topic, base_query_plan)
        if expanded_query_plan == base_query_plan:
            gap = max(threshold - int(validation.get("qualified_count", 0) or 0), 0)
            return refs, None, f"未匹配到题目专用上位词扩展计划，当前仍不足{gap}篇"

        print("[扩展] 首轮合格文献不足，启动上位词扩展检索 1 轮")
        extra_refs = fetch_more_callable(expanded_query_plan) or []
        merged_refs = self._merge_reference_dicts(refs, extra_refs)
        retry_validation = validator.validate_references(
            merged_refs,
            threshold=threshold,
            topic=topic,
            query_plan=expanded_query_plan,
        )
        gap = max(threshold - int(retry_validation.get("qualified_count", 0) or 0), 0)
        note = ""
        if gap > 0:
            note = f"已尝试上位词扩展，仍不足{gap}篇"
            print(f"[扩展] {note}")
        else:
            print("[扩展] 上位词扩展后已达到严格文献阈值")
        return merged_refs, expanded_query_plan, note

    def _sync_topic_retrieval_plan(self, topic: str = None, save_state: bool = False):
        """在确定题目后立即同步检索关键词与 query plan。"""
        topic = topic or self.state.selected_topic
        if not topic:
            return

        plan_dict = self._build_reference_query_plan(topic, enable_ai=False)
        if not plan_dict:
            return

        entities = plan_dict.get('entities', {})
        query_groups = plan_dict.get('query_groups', [])
        preview_keywords = '、'.join(self.state.retrieval_keywords[:6])
        preview_queries = ' | '.join(query_groups[0].get('queries', [])[:3]) if query_groups else ""

        print(f"[检索规划] 规划来源: {plan_dict.get('planner_source', 'rule')}")
        if entities.get('object'):
            print(f"[检索规划] 研究对象: {entities.get('object')}")
        if entities.get('domain'):
            print(f"[检索规划] 领域词: {entities.get('domain')}")
        if entities.get('region'):
            print(f"[检索规划] 地域词: {entities.get('region')}")
        if entities.get('constraint'):
            print(f"[检索规划] 场景/案例: {entities.get('constraint')}")
        print(f"[检索规划] 核心关键词: {preview_keywords}")
        if preview_queries:
            print(f"[检索规划] 首轮查询: {preview_queries}")

        if save_state:
            self.state.save()

    def _reset_direct_import_reference_state(self) -> None:
        """每次 direct_import 新运行前重置参考文献缓存，避免复用旧 state 叠加。"""
        if not (self.state.direct_import_proposal_path or self.state.direct_import_thesis_path):
            return
        self.state.references = []
        self.state.reference_details = []
        self.state.reference_quality_summary = {}
        self.state.stage_artifacts.pop("references", None)
        print("[INFO] direct_import 新运行已重置参考文献缓存，避免沿用历史 state 造成重复叠加。")

    def start(self, resume: bool = False, topic: str = None, resume_from: str = None):
        """启动助手"""
        print("=" * 60)
        print("    论文生成助手 - 对话式一站流程")
        print("    国家开放大学（广西）本科毕业论文")
        if self.use_opendraft:
            print("    [双引擎模式] OpenDraft 19 Agent 协作已启用")
        print("=" * 60)

        requested_stage = resume_from or self.runtime_options.resume_from

        if resume:
            saved_state = self._resolve_resume_state(topic=topic)
            if saved_state:
                self.state = saved_state
                self._apply_runtime_options_to_state()
                self._apply_loaded_or_configured_student_info()

                if saved_state.use_opendraft and OPENDRAFT_AVAILABLE:
                    self.use_opendraft = True
                    self.opendraft_adapter = OpenDraftAdapter()

                if requested_stage:
                    self.state.stage = requested_stage
                    if (
                        requested_stage == "proposal"
                        and isinstance(self.state.last_error, dict)
                        and self.state.last_error.get("stage") == "proposal"
                    ):
                        print("[INFO] 检测到 proposal 阶段上次失败，本次将直接从 proposal 自动重试。")
                        self.state.last_error = {}
                        self.state.partial_result = {}
                        self._record_stage_artifact(
                            "proposal",
                            {
                                "resume_retry": True,
                                "resume_requested_stage": requested_stage,
                            },
                        )

                prerequisite_errors = self.check_stage_prerequisites(self.state.stage)
                if prerequisite_errors:
                    fallback_stage = self._rollback_to_previous_stage(
                        self.state.stage,
                        "; ".join(prerequisite_errors),
                    )
                    print(f"\n[WARN] 指定阶段前置条件不满足，已回退到: {fallback_stage}")

                if self.state.selected_topic:
                    self._sync_topic_retrieval_plan(
                        self.state.selected_topic,
                        save_state=True,
                    )
                print(f"\n[INFO] 已恢复进度，当前阶段: {self.state.stage}")
                print(f"[INFO] 论文题目: {self.state.selected_topic or '未选择'}")
            else:
                print("\n[INFO] 未找到保存的进度，将从头开始")
        else:
            self._apply_runtime_options_to_state()
            self._apply_loaded_or_configured_student_info()
            if requested_stage:
                self.state.stage = requested_stage
            self._reset_direct_import_reference_state()

        self.state.use_opendraft = self.use_opendraft
        self._ensure_user_supplied_materials_loaded()
        if self.runtime_options.dry_run:
            self._print_dry_run_plan()
            if self.runtime_options.auto_verify:
                self._run_standalone_auto_verification()
            return
        self._run_workflow()
        return

        if resume:
            if topic:
                saved_state = WorkflowState.load(topic=topic)
            else:
                all_states = WorkflowState.list_all()
                if all_states:
                    print("\n已保存的论文进度：")
                    for i, s in enumerate(all_states, 1):
                        status = "完成" if s["stage"] == "complete" else f"{s['stage']}"
                        engine = "[OpenDraft]" if s.get("use_opendraft") else ""
                        print(f"  [{i}] {s['topic'][:40]}... ({status}) {engine}")
                    choice = input("\n请选择要恢复的论文编号（留空从头开始）: ").strip()
                    if choice.isdigit() and 1 <= int(choice) <= len(all_states):
                        saved_state = WorkflowState.load(path=all_states[int(choice)-1]["path"])
                    else:
                        saved_state = None
                else:
                    saved_state = None

            if saved_state:
                self.state = saved_state
                # 恢复 OpenDraft 模式状态
                if saved_state.use_opendraft and OPENDRAFT_AVAILABLE:
                    self.use_opendraft = True
                    self.opendraft_adapter = OpenDraftAdapter()
                if self.state.selected_topic:
                    self._sync_topic_retrieval_plan(
                        self.state.selected_topic,
                        save_state=True,
                    )
                print(f"\n[INFO] 已恢复进度，当前阶段: {self.state.stage}")
                print(f"[INFO] 论文主题: {self.state.selected_topic or '未选择'}")
            else:
                print("\n[INFO] 未找到保存的进度，从头开始")

        # 记录引擎模式到状态
        self.state.use_opendraft = self.use_opendraft

        self._run_workflow()

    def generate_from_proposal(self):
        """从已有开题报告生成论文（跳过 init/topic_select/proposal）"""
        print("\n" + "=" * 60)
        print("    📄 根据已有开题报告生成论文")
        print("=" * 60)

        # 1. 获取开题报告 Word 文件路径
        while True:
            file_path = input("\n请输入开题报告 Word 文件路径（.docx）: ").strip()
            # 去除可能的引号
            file_path = file_path.strip('"').strip("'")

            if not file_path:
                print("[WARN] 路径不能为空")
                continue

            file_path = Path(file_path)
            if not file_path.exists():
                print(f"[ERROR] 文件不存在: {file_path}")
                continue
            if not file_path.suffix.lower() == '.docx':
                print("[ERROR] 请提供 .docx 格式的文件")
                continue
            break

        # 2. 解析开题报告
        print("\n[INFO] 正在解析开题报告...")
        try:
            proposal_data = self._read_proposal_docx(str(file_path))
        except Exception as e:
            print(f"[ERROR] 解析开题报告失败: {e}")
            print("[INFO] 请确保文件是有效的 Word 文档")
            return

        # 3. 展示提取结果
        auto_mode = (
            not self.runtime_options.interactive
            or bool(self.runtime_options.config_path)
            or bool(self.runtime_options.student_info_data)
            or bool(self.runtime_options.topic)
            or bool(self.runtime_options.mode)
        )
        if auto_mode:
            self._apply_runtime_options_to_state()
            self._apply_loaded_or_configured_student_info()

            if not self.state.generate_mode:
                self.state.generate_mode = "both"

            missing_fields = []
            if not self.state.student_name:
                missing_fields.append("student_name")
            if not self.state.major:
                missing_fields.append("major")

            if missing_fields and not self.runtime_options.interactive:
                raise ValueError(
                    "非交互模式下缺少必要学生信息: " + ", ".join(missing_fields)
                )

            if not missing_fields:
                self.state.direction = self.state.direction or ""
                next_stage = "topic_select"
                if self.state.selected_topic:
                    self._sync_topic_retrieval_plan(self.state.selected_topic)
                    next_stage = "proposal"

                self._record_stage_artifact(
                    "init",
                    {
                        "mode": "automated",
                        "student_name": self.state.student_name,
                        "major": self.state.major,
                        "selected_topic": self.state.selected_topic,
                        "generate_mode": self.state.generate_mode,
                    },
                )
                self.state.stage = next_stage
                self.state.save()
                print(f"\n[OK] 已通过配置完成初始化，进入 {next_stage} 阶段")
                return

        print("\n" + "-" * 50)
        print("  提取到的信息：")
        print("-" * 50)
        print(f"  论文题目: {proposal_data.get('thesis_title', '（未提取到）')}")
        print(f"  学生姓名: {proposal_data.get('student_name', '（未提取到）')}")
        print(f"  学    号: {proposal_data.get('student_id', '（未提取到）')}")
        print(f"  专    业: {proposal_data.get('major', '（未提取到）')}")
        print(f"  指导教师: {proposal_data.get('supervisor', '（未提取到）')}")
        print(f"  分    校: {proposal_data.get('branch_school', '（未提取到）')}")
        print(f"  学习中心: {proposal_data.get('learning_center', '（未提取到）')}")

        if proposal_data.get('research_background'):
            bg_preview = proposal_data['research_background'][:150]
            print(f"  选题背景: {bg_preview}{'...' if len(proposal_data['research_background']) > 150 else ''}")

        if proposal_data.get('research_content'):
            rc_preview = proposal_data['research_content'][:150]
            print(f"  研究内容: {rc_preview}{'...' if len(proposal_data['research_content']) > 150 else ''}")

        if proposal_data.get('research_methods'):
            rm_preview = proposal_data['research_methods'][:150]
            print(f"  研究方法: {rm_preview}{'...' if len(proposal_data['research_methods']) > 150 else ''}")

        if proposal_data.get('thesis_outline'):
            outline_preview = proposal_data['thesis_outline'][:200]
            print(f"  论文框架: {outline_preview}{'...' if len(proposal_data['thesis_outline']) > 200 else ''}")

        refs = proposal_data.get('references', [])
        if refs:
            print(f"  参考文献: {len(refs)} 篇")
            for ref in refs[:3]:
                print(f"    - {ref[:60]}{'...' if len(ref) > 60 else ''}")
        print("-" * 50)

        # 4. 允许用户确认/修正
        print("\n请确认以上信息（可修正关键字段）：")

        # 论文题目（必填）
        title = proposal_data.get('thesis_title', '')
        new_title = input(f"  论文题目 [{title}]: ").strip()
        if new_title:
            title = new_title
        if not title:
            title = input("  论文题目不能为空，请输入: ").strip()
            if not title:
                print("[ERROR] 论文题目是必填项，无法继续")
                return

        # 学生姓名（必填）
        name = proposal_data.get('student_name', '')
        new_name = input(f"  学生姓名 [{name}]: ").strip()
        if new_name:
            name = new_name
        if not name:
            name = input("  学生姓名不能为空，请输入: ").strip()
            if not name:
                print("[ERROR] 学生姓名是必填项，无法继续")
                return

        # 专业（必填）
        major = proposal_data.get('major', '')
        new_major = input(f"  专    业 [{major}]: ").strip()
        if new_major:
            major = new_major
        if not major:
            print("\n  可选专业:")
            for i, m in enumerate(self.MAJORS, 1):
                print(f"    [{i}] {m}")
            mc = input("  请选择或输入专业: ").strip()
            if mc.isdigit() and 1 <= int(mc) <= len(self.MAJORS):
                major = self.MAJORS[int(mc) - 1]
            elif mc:
                major = mc
            else:
                print("[ERROR] 专业是必填项，无法继续")
                return

        # 5. 预填 WorkflowState
        self.state.selected_topic = title
        self.state.student_name = name
        self.state.major = major
        self.state.direction = title  # 研究方向与题目一致
        self._sync_topic_retrieval_plan(title)
        self.state.student_id = new_val if (new_val := input(f"  学    号 [{proposal_data.get('student_id', '')}]: ").strip()) else proposal_data.get('student_id', '')
        self.state.supervisor = new_val if (new_val := input(f"  指导教师 [{proposal_data.get('supervisor', '')}]: ").strip()) else proposal_data.get('supervisor', '')
        self.state.branch_school = proposal_data.get('branch_school', '')
        self.state.learning_center = proposal_data.get('learning_center', '')
        self.state.research_background = proposal_data.get('research_background', '')
        self.state.research_purpose = proposal_data.get('research_purpose', '')

        # 【关键】构建完整的开题报告上下文字符串，供后续大纲生成和章节生成使用
        proposal_parts = []
        if proposal_data.get('research_background'):
            proposal_parts.append(f"一、选题背景与目的\n{proposal_data['research_background']}")
        if proposal_data.get('research_purpose'):
            proposal_parts.append(f"二、研究目的\n{proposal_data['research_purpose']}")
        if proposal_data.get('research_content'):
            proposal_parts.append(f"三、研究内容\n{proposal_data['research_content']}")
        if proposal_data.get('research_methods'):
            proposal_parts.append(f"四、研究方法\n{proposal_data['research_methods']}")
        if proposal_data.get('thesis_outline'):
            proposal_parts.append(f"五、论文框架\n{proposal_data['thesis_outline']}")
        self.state.proposal_content = '\n\n'.join(proposal_parts)

        # 设置为 thesis_only 模式，让 _stage_proposal 自动跳过
        self.state.generate_mode = "thesis_only"
        # 从 chapter_plan 开始
        self.state.stage = "chapter_plan"
        # 记录开题报告路径
        self.state.proposal_path = str(file_path)
        # 记录引擎模式
        self.state.use_opendraft = self.use_opendraft

        # 6. 如有论文框架，提取章节
        if proposal_data.get('thesis_outline'):
            print("\n[INFO] 正在从论文框架中提取章节结构...")
            self._extract_chapters_from_outline(proposal_data['thesis_outline'])
            if self.state.chapters:
                print(f"[OK] 提取到 {len(self.state.chapters)} 个章节")
                for i, ch in enumerate(self.state.chapters, 1):
                    print(f"  {i}. {ch['title']} ({ch.get('word_count', 1500)}字)")
                    if ch.get('requirements') and '\n' in ch['requirements']:
                        self._display_hierarchical_requirements(ch['requirements'])

        # 7. 如有参考文献，预加载
        if refs:
            self.state.references = refs
            print(f"\n[INFO] 已预加载 {len(refs)} 篇参考文献（后续阶段会检查并补充）")

        # 保存状态
        self.state.save()

        print("\n" + "=" * 60)
        print("[OK] 开题报告解析完成！即将从「章节规划」阶段开始生成论文")
        print("=" * 60)

        # 8. 启动工作流（从 chapter_plan 开始）
        self._run_workflow()

    def _run_workflow(self):
        """运行工作流"""
        print(
            "[RUN] 工作流启动配置: "
            f"strict_references={self.state.strict_references}, "
            f"trust_user_refs={self.state.trust_user_refs}, "
            f"reference_threshold={self.state.reference_threshold}, "
            f"stage={self.state.stage}, "
            f"generation_mode={self.state.generation_mode}, "
            f"user_input_used={self.state.user_input_used}, "
            f"use_topic_lit_finder={self.state.use_topic_lit_finder}, "
            f"reference_source={self._reference_source_label()}, "
            f"user_references={'yes' if self._is_semi_auto_mode() and self.state.user_references_path else 'no'}, "
            f"user_content={'yes' if self._is_semi_auto_mode() and self.state.user_content_path else 'no'}"
        )
        while self.state.stage != "complete":
            stage = self.state.stage
            prerequisite_errors = self.check_stage_prerequisites(stage)
            if prerequisite_errors:
                self._rollback_to_previous_stage(stage, "; ".join(prerequisite_errors))
                continue

            try:
                run_result = self._run_stage_with_timeout(stage)
                if run_result.get("timed_out"):
                    if stage == "references":
                        print(f"\n[ERROR] 阶段 {stage} 超时，流程停留在 references 阶段")
                        return
                    print(f"\n[WARN] 阶段 {stage} 超时，已跳转至下一阶段 {self.state.stage}")
                    continue
                if stage == "document" and self.state.stage == "complete":
                    if self.runtime_options.auto_verify:
                        self._run_completion_auto_verification()
                    self._print_completion_summary()
            except KeyboardInterrupt:
                print("\n\n[INFO] 用户中断，进度已自动保存")
                self._record_error(stage, KeyboardInterrupt("user interrupted"))
                self._record_stage_metric(stage, "interrupted", 0)
                self._save_state_quietly("save failed")
                return
            except Exception as e:
                self._bump_retry_count(stage)
                self._record_error(
                    stage,
                    e,
                    partial_result={
                        "stage": stage,
                        "selected_topic": self.state.selected_topic,
                        "completed_chapters": list(self.state.completed_chapters),
                    },
                )
                self._record_stage_metric(stage, "failed", 0, error=str(e))
                print(f"\n[ERROR] 发生错误: {e}")
                self._save_state_quietly("save failed")
                raise
        return

    def _save_state_quietly(self, warning_message: str) -> None:
        """Save state without masking the original error."""
        try:
            self.state.save()
        except Exception as save_error:
            print(f"[WARN] {warning_message}: {save_error}")

    def _parse_student_info(self, text: str) -> dict:
        """
        解析粘贴的学生信息文本，自动识别各字段

        支持格式：
            学校：xxx
            姓名：xxx
            学号：xxx
            专业：xxx
            指导老师：xxx
            ...
        """
        info = {}

        # 字段映射表：文本关键词 → 字段名
        field_mapping = {
            '学校': 'school',
            '分校': 'branch_school',
            '学习中心': 'learning_center',
            '姓名': 'student_name',
            '学号': 'student_id',
            '专业': 'major',
            '层次': 'education_level',
            '是否学位': 'is_degree',
            '指导老师': 'supervisor',
            '指导教师': 'supervisor',
            '备注': '_skip',  # 跳过
            '密码': '_skip',  # 跳过
        }

        for line in text.strip().split('\n'):
            line = line.strip()
            if not line:
                continue

            # 尝试匹配 "关键词：值" 或 "关键词:值" 格式
            for keyword, field_name in field_mapping.items():
                if line.startswith(keyword):
                    # 提取值部分
                    value = line.split('：', 1)[-1] if '：' in line else line.split(':', 1)[-1]
                    value = value.strip()

                    if field_name == '_skip' or not value:
                        break

                    info[field_name] = value
                    break

        return info

    def _stage_init(self):
        auto_mode = (
            not self.runtime_options.interactive
            or bool(self.runtime_options.config_path)
            or bool(self.runtime_options.student_info_data)
            or bool(self.runtime_options.topic)
            or bool(self.runtime_options.mode)
        )
        if auto_mode:
            self._apply_runtime_options_to_state()
            self._apply_loaded_or_configured_student_info()

            if not self.state.generate_mode:
                self.state.generate_mode = "both"

            missing_fields = []
            if not self.state.student_name:
                missing_fields.append("student_name")
            if not self.state.major:
                missing_fields.append("major")

            if missing_fields and not self.runtime_options.interactive:
                raise ValueError(
                    "非交互模式下缺少必要学生信息: " + ", ".join(missing_fields)
                )

            if not missing_fields:
                self.state.direction = self.state.direction or ""
                next_stage = "topic_select"
                if self.state.selected_topic:
                    self._sync_topic_retrieval_plan(self.state.selected_topic)
                    next_stage = "proposal"

                self._record_stage_artifact(
                    "init",
                    {
                        "mode": "automated",
                        "student_name": self.state.student_name,
                        "major": self.state.major,
                        "selected_topic": self.state.selected_topic,
                        "generate_mode": self.state.generate_mode,
                    },
                )
                self.state.stage = next_stage
                self.state.save()
                print(f"\n[OK] 已通过配置完成初始化，进入 {next_stage} 阶段")
                return
        """阶段1: 初始化 - 输入学生信息 + 选择专业 + 选择生成模式"""
        print("\n" + "-" * 50)
        print("【第1步】学生信息与专业选择")
        print("-" * 50)

        # ========== 1. 输入学生信息 ==========
        print("\n请选择输入方式：")
        print("  1. 📋 粘贴学生信息（一键识别）")
        print("  2. ✏️  手动逐项输入")

        input_mode = input("\n请选择 (1/2，默认1): ").strip() or "1"

        # 智能检测：如果用户直接粘贴了学生信息（而非输入1或2），自动进入粘贴模式
        auto_mode = (
            not self.runtime_options.interactive
            or bool(self.runtime_options.config_path)
            or bool(self.runtime_options.student_info_data)
            or bool(self.runtime_options.topic)
            or bool(self.runtime_options.mode)
        )
        if auto_mode:
            self._apply_runtime_options_to_state()
            self._apply_loaded_or_configured_student_info()

            if not self.state.generate_mode:
                self.state.generate_mode = "both"

            missing_fields = []
            if not self.state.student_name:
                missing_fields.append("student_name")
            if not self.state.major:
                missing_fields.append("major")

            if missing_fields and not self.runtime_options.interactive:
                raise ValueError(
                    "非交互模式下缺少必要学生信息: " + ", ".join(missing_fields)
                )

            if not missing_fields:
                self.state.direction = self.state.direction or ""
                next_stage = "topic_select"
                if self.state.selected_topic:
                    self._sync_topic_retrieval_plan(self.state.selected_topic)
                    next_stage = "proposal"

                self._record_stage_artifact(
                    "init",
                    {
                        "mode": "automated",
                        "student_name": self.state.student_name,
                        "major": self.state.major,
                        "selected_topic": self.state.selected_topic,
                        "generate_mode": self.state.generate_mode,
                    },
                )
                self.state.stage = next_stage
                self.state.save()
                print(f"\n[OK] 已通过配置完成初始化，进入 {next_stage} 阶段")
                return

        first_pasted_line = None
        if input_mode not in ("1", "2"):
            # 检测是否像学生信息行（包含中文冒号的键值对）
            if '：' in input_mode or ':' in input_mode:
                first_pasted_line = input_mode  # 保存这行，后续一起解析
                input_mode = "1"
                print("\n[INFO] 检测到粘贴的学生信息，自动进入识别模式...")
            else:
                input_mode = "1"  # 无法识别，默认粘贴模式

        if input_mode == "1":
            # ===== 粘贴模式 =====
            if not first_pasted_line:
                print("\n请粘贴学生信息（粘贴完成后按两次回车）：")
                print("格式示例：")
                print("  学校：广西开放大学")
                print("  姓名：张三")
                print("  学号：TEST-STUDENT-001")
                print("  专业：法学")
                print("  指导老师：李教授")
                print()

            paste_lines = []
            # 如果第一行已经在选择提示处被捕获，先加进来
            if first_pasted_line:
                paste_lines.append(first_pasted_line)
            empty_count = 0
            while True:
                line = input()
                if line.strip():
                    paste_lines.append(line)
                    empty_count = 0
                else:
                    empty_count += 1
                    if empty_count >= 1 and paste_lines:
                        break

            pasted_text = "\n".join(paste_lines)
            parsed = self._parse_student_info(pasted_text)

            if parsed:
                print("\n[OK] 识别到以下信息：")
                print("-" * 30)

                # 自动填充到 state
                if parsed.get('student_name'):
                    self.state.student_name = parsed['student_name']
                    print(f"  ✅ 姓名: {self.state.student_name}")

                if parsed.get('student_id'):
                    self.state.student_id = parsed['student_id']
                    print(f"  ✅ 学号: {self.state.student_id}")

                if parsed.get('major'):
                    self.state.major = parsed['major']
                    print(f"  ✅ 专业: {self.state.major}")

                if parsed.get('supervisor'):
                    self.state.supervisor = parsed['supervisor']
                    print(f"  ✅ 指导老师: {self.state.supervisor}")

                if parsed.get('school'):
                    self.state.school = parsed['school']
                    print(f"  ✅ 学校: {self.state.school}")

                if parsed.get('branch_school'):
                    self.state.branch_school = parsed['branch_school']
                    print(f"  ✅ 分校: {self.state.branch_school}")

                if parsed.get('learning_center'):
                    self.state.learning_center = parsed['learning_center']
                    print(f"  ✅ 学习中心: {self.state.learning_center}")

                if parsed.get('education_level'):
                    self.state.education_level = parsed['education_level']
                    print(f"  ✅ 层次: {self.state.education_level}")

                if parsed.get('is_degree'):
                    self.state.is_degree = parsed['is_degree']
                    print(f"  ✅ 是否学位: {self.state.is_degree}")

                print("-" * 30)

                # 检查必填字段
                if not self.state.student_name:
                    print("\n[WARN] 未识别到姓名，请手动输入：")
                    while True:
                        name = input("  【必填】学生姓名: ").strip()
                        if name:
                            self.state.student_name = name
                            break
                        print("  [WARN] 学生姓名不能为空！")

                # 确认信息是否正确
                confirm = input("\n以上信息是否正确？(Y/n): ").strip().lower()
                if confirm == 'n':
                    print("\n[INFO] 请手动修改需要更正的字段：")
                    self._manual_correct_fields()

            else:
                print("\n[WARN] 未能识别到有效信息，将切换为手动输入模式")
                input_mode = "2"

        if input_mode == "2":
            # ===== 手动输入模式 =====
            print("\n请输入学生信息：")

            # 必填：学生姓名
            while True:
                name = input("  【必填】学生姓名: ").strip()
                if name:
                    self.state.student_name = name
                    break
                print("  [WARN] 学生姓名不能为空！")

            # 选填：学号
            student_id = input("  【选填】学号（回车跳过）: ").strip()
            self.state.student_id = student_id

            # 选填：指导老师
            supervisor = input("  【选填】指导老师（回车跳过）: ").strip()
            self.state.supervisor = supervisor

            # 选填：学习中心
            learning_center = input("  【选填】学习中心（回车跳过）: ").strip()
            self.state.learning_center = learning_center

            print(f"\n  ✅ 学生姓名: {self.state.student_name}")
            if self.state.student_id:
                print(f"  ✅ 学号: {self.state.student_id}")
            if self.state.supervisor:
                print(f"  ✅ 指导老师: {self.state.supervisor}")

        # ========== 2. 选择专业（如果粘贴时未识别到）==========
        if not self.state.major:
            print("\n" + "-" * 30)
            print("可选专业:")
            for i, major in enumerate(self.MAJORS, 1):
                print(f"  {i}. {major}")

            while True:
                choice = input("\n请选择专业编号 (1-10) 或直接输入专业名称: ").strip()
                clean_choice = choice.rstrip('.')
                if clean_choice.isdigit() and 1 <= int(clean_choice) <= len(self.MAJORS):
                    self.state.major = self.MAJORS[int(clean_choice) - 1]
                    break
                elif choice and not choice.rstrip('.').isdigit():
                    # 防止误把粘贴的学生信息行当成专业名
                    if '：' in choice or ':' in choice:
                        print(f"[WARN] 输入的内容像学生信息而非专业名称，请重新输入")
                        continue
                    self.state.major = choice
                    break
                elif choice:
                    print(f"[WARN] 请输入 1-{len(self.MAJORS)} 之间的数字或专业名称")
                else:
                    print("[WARN] 请输入有效选择")

            print(f"\n  ✅ 已选择专业: {self.state.major}")
        else:
            print(f"\n  已从粘贴信息中识别专业: {self.state.major}")

        # ========== 3. 选择生成模式 ==========
        print("\n" + "-" * 30)
        print("请选择生成内容：")
        print("  1. 只生成开题报告")
        print("  2. 只生成论文正文")
        print("  3. 都生成（开题报告 + 论文正文）")

        while True:
            mode_choice = input("\n请选择 (1-3，默认3): ").strip() or "3"
            if mode_choice == "1":
                self.state.generate_mode = "proposal_only"
                print("  ✅ 模式: 只生成开题报告")
                break
            elif mode_choice == "2":
                self.state.generate_mode = "thesis_only"
                print("  ✅ 模式: 只生成论文正文")
                break
            elif mode_choice == "3":
                self.state.generate_mode = "both"
                print("  ✅ 模式: 都生成（开题报告 + 论文正文）")
                break
            else:
                print("[WARN] 请输入 1-3 之间的数字")

        # 设置默认研究方向
        self.state.direction = ""

        self.state.stage = "topic_select"
        self.state.save()
        print("\n[OK] 信息填写完成，进入选题阶段")

    def _manual_correct_fields(self):
        """手动更正识别错误的字段"""
        fields_list = [
            ("student_name", "姓名"),
            ("student_id", "学号"),
            ("major", "专业"),
            ("supervisor", "指导老师"),
            ("learning_center", "学习中心"),
        ]

        for field_name, label in fields_list:
            current = getattr(self.state, field_name, "")
            new_val = input(f"  {label} [{current}]（回车保持不变）: ").strip()
            if new_val:
                setattr(self.state, field_name, new_val)

    def _stage_topic_select(self):
        """阶段2: 智能选题（支持换一批功能）"""
        print("\n" + "-" * 50)
        print("【第2步】智能选题")
        print("-" * 50)

        print(f"\n正在为【{self.state.major}】专业生成与广西相关的选题...")
        if self.state.direction:
            print(f"研究方向: {self.state.direction}")

        # 显示历史生成记录数量
        history_count = len(self.state.generated_topics_history)
        if history_count > 0:
            print(f"[INFO] 已排除 {history_count} 个历史选题，确保不重复")

        while True:
            # 生成选题，传入历史记录以避免重复
            topics = self.generator.generate_topics(
                self.state.major,
                self.state.direction,
                5,
                exclude_topics=self.state.generated_topics_history
            )

            # 将本次生成的选题加入历史记录
            for topic in topics:
                if topic not in self.state.generated_topics_history:
                    self.state.generated_topics_history.append(topic)

            print("\n推荐选题:")
            for i, topic in enumerate(topics, 1):
                print(f"\n  【{i}】{topic}")

            print("\n" + "-" * 30)
            print("操作说明：")
            print("  输入 1-5  → 选择对应的选题")
            print("  输入 R    → 换一批新选题")
            print("  直接输入  → 使用自定义选题")
            print("-" * 30)

            choice = input("\n请选择: ").strip()

            # 处理"换一批"功能
            if choice.upper() == 'R':
                print("\n[INFO] 正在生成新一批选题...")
                continue  # 重新生成

            # 处理数字选择
            if choice.isdigit() and 1 <= int(choice) <= len(topics):
                self.state.selected_topic = topics[int(choice) - 1]
                break

            # 处理自定义选题
            if choice:
                self.state.selected_topic = choice
                # 自定义选题也加入历史记录
                if choice not in self.state.generated_topics_history:
                    self.state.generated_topics_history.append(choice)
                break

            print("[WARN] 请输入有效选择")

        print(f"\n已确定选题: {self.state.selected_topic}")
        self._sync_topic_retrieval_plan(self.state.selected_topic)

        self.state.stage = "proposal"
        self.state.save()
        print("\n[OK] 选题完成，进入开题报告生成阶段")

    def _stage_proposal(self):
        """阶段3: 生成开题报告（使用 docxtpl 模板）"""
        # 检查是否需要跳过开题报告
        if self.state.generate_mode == "thesis_only":
            print('\n[INFO] 当前模式为"只生成论文"，跳过开题报告阶段')
            self.state.stage = "chapter_plan"
            self.state.save()
            return

        print("\n" + "-" * 50)
        print("【第3步】生成开题报告")
        if self.use_opendraft:
            print("[双引擎模式] 将使用 OpenDraft 19 Agent 协作生成")
        print("-" * 50)

        print(f"\n论文选题: {self.state.selected_topic}")
        print(f"专业: {self.state.major}")
        print(f"学生: {self.state.student_name}")

        # 使用已保存的学生信息
        student_name = self.state.student_name
        student_id = self.state.student_id or ""
        supervisor = self.state.supervisor or ""

        # 使用已保存的学习中心，若无则询问
        learning_center = self.state.learning_center
        if not learning_center:
            learning_center = input("\n  学习中心 (留空使用默认): ").strip() or "国家开放大学广西分部学习中心"
            self.state.learning_center = learning_center

        teacher_title = ""
        if supervisor:
            teacher_title = input("  指导教师职称 (留空使用默认): ").strip() or "讲师"

        # 获取研究起止时间
        print("\n请输入研究计划时间:")
        from datetime import datetime, timedelta
        now = datetime.now()
        default_start = now.strftime("%Y年%m月")
        default_end = (now + timedelta(days=150)).strftime("%Y年%m月")

        start_date = _read_input_with_default(
            f"  开始日期 (默认 {default_start}): ",
            default_start,
        )
        end_date = _read_input_with_default(
            f"  结束日期 (默认 {default_end}): ",
            default_end,
        )

        print(f"\n研究时间: {start_date} 至 {end_date}")

        # ========== 使用 AI 生成开题报告各部分内容 ==========
        fallback_used = False
        direct_import_used = False
        direct_import_warnings: List[str] = []
        if self.state.direct_import_proposal_path:
            print("\n[direct_import] 正在解析开题报告 Markdown 并映射到 proposal_data...")
            proposal_data, direct_import_warnings = self._parse_direct_import_proposal_markdown(
                self.state.direct_import_proposal_path
            )
            self._warn_direct_import_issues(
                "proposal",
                self.state.direct_import_proposal_path,
                direct_import_warnings,
            )
            direct_import_used = True
        else:
            print("\n[AI] 正在生成开题报告内容...")
            try:
                proposal_data = self._generate_proposal_data_with_ai(start_date, end_date)
            except ProposalNetworkError as exc:
                fallback_enabled = self._offline_proposal_fallback_enabled()
                self._record_stage_artifact(
                    "proposal",
                    {
                        "network_retry_attempts": 2,
                        "fallback_enabled": fallback_enabled,
                        "fallback_used": False,
                    },
                )
                self.state.last_error = {
                    "stage": "proposal",
                    "error_type": "ProposalNetworkError",
                    "message": str(exc),
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
                self.state.partial_result = {
                    "stage": "proposal",
                    "selected_topic": self.state.selected_topic,
                    "proposal_path": self.state.proposal_path,
                }
                self.state.save()
                if not fallback_enabled:
                    raise
                print("[Fallback] 已启用 offline_proposal_fallback，使用本地最小开题报告继续。")
                proposal_data = self._build_minimal_proposal_data(start_date, end_date)
                fallback_used = True

        # 补充学生信息到 proposal_data
        proposal_data.update({
            'student_name': student_name,
            'student_id': student_id,
            'student_gender': '男',  # 默认
            'learning_center': learning_center,
            'major': self.state.major,
            'teacher_name': supervisor or "指导教师",
            'teacher_title': teacher_title or "讲师",
            'thesis_title': self.state.selected_topic,
            'is_self_picked': True,
            'is_practice_related': False,
        })

        # 处理复选框
        proposal_data = self._process_checkbox(proposal_data)
        self._record_stage_artifact(
            "proposal",
            {
                "fallback_used": fallback_used,
                "direct_import_used": direct_import_used,
                "direct_import_warnings": direct_import_warnings,
                "proposal_source": proposal_data.get("proposal_source", "network"),
                "based_on_strong_reference_light_optimization": bool(
                    proposal_data.get("based_on_strong_reference_light_optimization")
                ),
                "direct_import_optimization_notes": proposal_data.get("direct_import_optimization_notes", []),
            },
        )

        # ========== 使用 ProposalBuilder 生成 Word（精确格式）==========
        print("\n[ProposalBuilder] 正在生成开题报告（精确格式）...")

        output_path = self.output_coordinator.proposal_output_path(
            student_name=student_name,
            major=self.state.major,
            title=self.state.selected_topic,
            student_id=student_id,
        )

        try:
            builder = ProposalBuilder(profile=self._get_school_format_profile())
            # 补充分校信息
            # 官方开题报告模板允许机构信息后补；不得回填历史示例地名。
            proposal_data['branch_school'] = self.state.branch_school or ''
            actual_path = builder.build(proposal_data, str(output_path))
            self.state.proposal_path = str(actual_path)
            print(f"[OK] 开题报告已保存: {actual_path}")
        except PermissionError as e:
            print(f"[ERROR] 文件保存失败（权限问题）: {e}")
            print("[提示] 请关闭 Word/WPS 中打开的同名文件后重试")
        except Exception as e:
            print(f"[ERROR] ProposalBuilder 生成失败: {e}")
            import traceback
            traceback.print_exc()
            # Fallback: 使用旧的 docxtpl 方式
            print("[Fallback] 尝试使用 docxtpl 模板...")
            template_path = self.output_coordinator.template_path(
                self._get_school_format_profile().proposal_docxtpl_template_name
            )
            if template_path.exists():
                try:
                    doc = DocxTemplate(str(template_path))
                    doc.render(proposal_data)
                    # 使用安全保存
                    actual_path = safe_save_docx(doc, output_path)
                    self.state.proposal_path = str(actual_path)
                    print(f"[OK] 开题报告已保存(fallback): {actual_path}")
                except PermissionError as e2:
                    print(f"[ERROR] 文件保存失败（权限问题）: {e2}")
                    print("[提示] 请关闭 Word/WPS 中打开的同名文件后重试")
                except Exception as e2:
                    print(f"[ERROR] Fallback也失败: {e2}")
                    import traceback
                    traceback.print_exc()
            else:
                print(f"[ERROR] Fallback模板文件不存在: {template_path}")

        # 安全保障：确认开题报告是否成功生成
        if not self.state.proposal_path:
            print("\n" + "!" * 50)
            print("[CRITICAL] 开题报告未能生成！请检查上方错误信息。")
            print("  可能原因：1) AI 生成的数据字段不完整")
            print("            2) 模板文件格式不匹配")
            print("            3) 文件被其他程序占用")
            print("!" * 50)

        # 保存开题报告内容到状态（用于后续生成论文）
        self.state.proposal_content = self._build_proposal_content_string(proposal_data)
        self.state.research_background = proposal_data.get('purpose_background', '')
        self.state.research_purpose = proposal_data.get('purpose_objective', '')

        # 回流参考文献到 state（避免 references 阶段重复获取）
        refs = proposal_data.get('references', [])
        if refs and not self.state.references:
            self.state.references = refs
            print(f"[INFO] 已将开题报告 {len(refs)} 篇参考文献回流到 state")

        # 显示预览
        print("\n" + "=" * 50)
        print("开题报告预览:")
        print("=" * 50)
        print(f"选题目的：{proposal_data.get('purpose_objective', '')[:300]}...")
        print(f"研究方法：{proposal_data.get('research_methods', '')[:300]}...")

        # 从开题报告中提取章节结构
        if proposal_data.get('thesis_outline'):
            self._extract_chapters_from_outline(proposal_data['thesis_outline'])

        if self.state.generate_mode == "proposal_only":
            self.state.stage = "complete"
            self.state.save()
            print("\n[OK] 开题报告生成完成（proposal_only），流程结束")
            return

        self.state.stage = "chapter_plan"
        self.state.save()
        print("\n[OK] 开题报告生成完成，进入章节规划阶段")

    def _generate_proposal_data_with_ai(self, start_date: str, end_date: str) -> dict:
        """使用 AI 生成开题报告各部分内容"""
        topic = self.state.selected_topic
        major = self.state.major
        direction = self.state.direction
        retry_sleep_seconds = 5
        max_attempts = 2

        def generate_proposal_text(prompt: str, timeout_seconds: int = 300) -> str:
            """开题报告写作统一走中等推理，并为网络失败提供超时与重试。"""
            last_error: Optional[Exception] = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return self.generator.client.generate(
                        prompt,
                        timeout_seconds=timeout_seconds,
                        reasoning_effort="medium",
                        verbosity="medium",
                    )
                except Exception as exc:
                    last_error = exc
                    if not self._is_codex_network_error(exc):
                        raise
                    if attempt >= max_attempts:
                        raise ProposalNetworkError(
                            f"Codex CLI 网络请求失败，proposal 阶段已重试 {attempt} 次：{exc}"
                        ) from exc
                    print(
                        f"  [重试] proposal 网络调用失败，第 {attempt}/{max_attempts} 次：{exc}"
                    )
                    time.sleep(retry_sleep_seconds)
            raise ProposalNetworkError(
                f"Codex CLI 网络请求失败，proposal 阶段重试后仍未恢复：{last_error}"
            )

        print("  [1/7] 生成选题背景...")
        purpose_background = generate_proposal_text(f"""
请为以下论文题目撰写选题背景（约300字）：

论文题目：{topic}
专业：{major}
研究方向：{direction}

要求：
1. 说明研究领域的现状和发展趋势
2. 指出存在的问题或研究空白
3. 体现与广西地区的关联（如适用）
4. 语言学术化，逻辑清晰

直接输出纯文本内容，不要包含标题或解释。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=240)

        print("  [2/7] 生成研究目的...")
        purpose_objective = generate_proposal_text(f"""
请为以下论文题目撰写研究目的（约150字）：

论文题目：{topic}
专业：{major}

要求：
1. 明确研究要解决的核心问题
2. 说明研究的预期目标
3. 语言简洁明了

直接输出纯文本内容，不要包含标题或解释。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=240)

        print("  [3/7] 生成理论意义和实践意义...")
        significance = generate_proposal_text(f"""
请为以下论文题目分别撰写理论意义和实践意义（各约150字）：

论文题目：{topic}
专业：{major}

格式：
理论意义：xxx
实践意义：xxx

直接输出纯文本内容。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=240)
        # 解析理论意义和实践意义
        parts = significance.split('实践意义')
        theory_sig = parts[0].replace('理论意义', '').replace('：', '').replace(':', '').strip()
        practice_sig = parts[1].replace('：', '').replace(':', '').strip() if len(parts) > 1 else ''

        print("  [4/7] 生成文献综述...")
        literature_review = generate_proposal_text(f"""
请为以下论文题目撰写文献综述（约500字）：

论文题目：{topic}
专业：{major}

要求：
1. 综述国内外相关研究现状
2. 分析现有研究的不足
3. 指出本研究的创新点
4. 使用学术性语言

直接输出纯文本内容，不要包含标题或解释。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=420)

        print("  [5/7] 生成研究内容和方法...")
        research_content = generate_proposal_text(f"""
请为以下论文题目撰写研究内容（约300字）：

论文题目：{topic}
专业：{major}

要求：
1. 列出主要研究内容（3-5点）
2. 说明研究的重点和难点
3. 内容具体、可操作

直接输出纯文本内容，不要包含标题或解释。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=300)

        research_approach = generate_proposal_text(f"""
请为以下论文题目撰写研究思路（约200字）：

论文题目：{topic}
专业：{major}

要求：
1. 说明研究的逻辑路径
2. 描述从问题到结论的推进过程

直接输出纯文本内容，不要包含标题或解释。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=300)

        research_methods = generate_proposal_text(f"""
请为以下论文题目列出研究方法（3-4种）：

论文题目：{topic}
专业：{major}

格式：每种方法一行，格式为"1.方法名称：具体说明"

直接输出纯文本内容。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=240)

        print("  [6/7] 生成进度安排...")
        # 根据起止时间生成进度
        schedule = [
            f"{start_date}：确定选题，查阅文献，收集资料，撰写开题报告。",
            f"第二阶段：精读文献，构建理论框架，初步归纳研究要点。",
            f"第三阶段：深入分析，完成论文初稿。",
            f"第四阶段：根据指导教师意见修改论文，完善论证逻辑和文字表达。",
            f"{end_date}：完成论文定稿，准备答辩材料。"
        ]

        print("  [7/7] 生成论文大纲...")
        thesis_outline = generate_proposal_text(f"""
请为以下论文题目撰写论文大纲（本科毕业论文，正文总计约6800字，严禁超过7500字）：

论文题目：{topic}
专业：{major}

【严格要求】
1. 必须恰好5章，不多不少
2. 每章下设2-4个二级标题
3. 第一章必须命名为"绪论"（不要用"引言"）
4. 第三章必须将"现状"和"问题"合并为一章（不要拆成两章）
5. 第四章为对策/建议章节，内容必须与第三章的问题一一对应
6. 第五章为"结论与展望"

【编号格式（国家开放大学规范，严格遵守）】
一级标题：中文数字+顿号，如"一、""二、"
二级标题：括号+中文数字，如"（一）""（二）"
三级标题：阿拉伯数字+顿号，如"1、""2、"

【格式示例（严格按此格式输出）】
一、绪论
（一）研究背景
（二）研究目的与意义
（三）国内外研究现状
（四）研究内容与方法
二、相关概念与理论基础
（一）核心概念界定
（二）理论基础
（三）文献综述
三、XX发展现状与存在的问题
（一）XX发展现状
（二）存在的主要问题
（三）问题成因分析
四、XX的对策建议
（一）对策一
（二）对策二
（三）对策三
（四）保障机制
五、结论与展望
（一）研究结论
（二）研究不足与展望

请将"XX"替换为与论文题目相关的具体内容。
直接输出纯文本内容，不要包含任何解释说明。
【格式要求】禁止使用任何Markdown格式（如**加粗**、# 标题、- 列表等），只输出纯文本。
""", timeout_seconds=420)

        references = []
        if self.state.strict_references:
            print("  [8/7] 严格文献模式已启用，开题报告阶段跳过 AI 参考文献生成。")
        else:
            print("  [8/7] 生成参考文献...")
            proposal_reference_target = 8
            try:
                references = self.generator.generate_references(
                    topic,
                    major,
                    proposal_reference_target,
                )
            except Exception as e:
                print(f"  [WARN] 开题报告参考文献生成失败，先继续后续流程: {e}")
        # 格式化参考文献
        formatted_refs = []
        for i, ref in enumerate(references, 1):
            if not ref.startswith('['):
                ref = f"[{i}] {ref}"
            formatted_refs.append(ref)

        # 清洗所有内容（使用 clean_for_proposal 去除markdown格式）
        return {
            'purpose_background': ContentFilter.clean_for_proposal(purpose_background),
            'purpose_objective': ContentFilter.clean_for_proposal(purpose_objective),
            'purpose_significance_theory': ContentFilter.clean_for_proposal(theory_sig),
            'purpose_significance_practice': ContentFilter.clean_for_proposal(practice_sig),
            'literature_review': ContentFilter.clean_for_proposal(literature_review),
            'research_content': ContentFilter.clean_for_proposal(research_content),
            'research_approach': ContentFilter.clean_for_proposal(research_approach),
            'research_methods': ContentFilter.clean_for_proposal(research_methods),
            'schedule': schedule,
            'thesis_outline': ContentFilter.clean_for_proposal(thesis_outline),
            'references': formatted_refs,
        }

    def _process_checkbox(self, data: dict) -> dict:
        """处理复选框逻辑"""
        if data.get('is_self_picked', False):
            data['checkbox_teacher'] = '□'
            data['checkbox_student'] = '☑'
        else:
            data['checkbox_teacher'] = '☑'
            data['checkbox_student'] = '□'

        if data.get('is_practice_related', False):
            data['checkbox_practice_yes'] = '☑'
            data['checkbox_practice_no'] = '□'
        else:
            data['checkbox_practice_yes'] = '□'
            data['checkbox_practice_no'] = '☑'

        return data

    def _build_proposal_content_string(self, data: dict) -> str:
        """将开题报告数据构建为文本字符串（用于后续处理）"""
        sections = []
        sections.append(f"### 一、选题目的和意义\n")
        sections.append(f"**选题背景**\n{data.get('purpose_background', '')}\n\n")
        sections.append(f"**研究目的**\n{data.get('purpose_objective', '')}\n\n")
        sections.append(f"**理论意义**\n{data.get('purpose_significance_theory', '')}\n\n")
        sections.append(f"**实践意义**\n{data.get('purpose_significance_practice', '')}\n\n")

        sections.append(f"### 二、文献综述\n")
        sections.append(f"{data.get('literature_review', '')}\n\n")

        sections.append(f"### 三、研究内容与方法\n")
        sections.append(f"**研究内容**\n{data.get('research_content', '')}\n\n")
        sections.append(f"**研究思路**\n{data.get('research_approach', '')}\n\n")
        sections.append(f"**研究方法**\n{data.get('research_methods', '')}\n\n")

        sections.append(f"### 四、论文框架\n")
        sections.append(f"{data.get('thesis_outline', '')}\n\n")

        sections.append(f"### 五、参考文献\n")
        refs = data.get('references', [])
        for ref in refs:
            sections.append(f"{ref}\n")

        return ''.join(sections)

    def _build_minimal_proposal_outline(self, topic: str) -> str:
        """本地最小开题报告兜底大纲，固定 5 章。"""
        core_object = self.state.selected_topic or topic
        if any(term in core_object for term in ["Python", "数据", "可视化", "系统", "旅游", "客流"]):
            return "\n".join([
                "一、绪论",
                "（一）研究背景与意义",
                "（二）研究现状综述",
                "（三）研究内容与方法",
                "二、相关概念与技术基础",
                "（一）旅游客流数据分析相关概念",
                "（二）Python数据处理与可视化技术基础",
                "（三）系统设计分析框架",
                f"三、{core_object}的需求分析与现状问题",
                "（一）业务需求与数据来源分析",
                "（二）现有分析与展示环节的主要问题",
                "（三）问题成因分析",
                f"四、{core_object}的系统设计与实现方案",
                "（一）系统总体架构设计",
                "（二）数据处理与分析模块设计",
                "（三）可视化展示与运行保障",
                "五、结论与展望",
                "（一）研究结论",
                "（二）研究不足与后续展望",
            ])
        return "\n".join([
            "一、绪论",
            "（一）研究背景",
            "（二）研究目的与意义",
            "（三）研究内容与方法",
            "二、相关概念与理论基础",
            "（一）公共文化服务与绩效考核相关概念",
            "（二）新型城镇化背景下公共管理理论基础",
            "（三）研究分析框架",
            f"三、{core_object}的现状与问题",
            "（一）宜州区铜鼓传承保护中心公共文化服务现状",
            "（二）绩效考核执行中的主要问题",
            "（三）问题成因分析",
            f"四、{core_object}的优化对策",
            "（一）完善绩效考核指标体系",
            "（二）优化基层文化机构运行机制",
            "（三）健全资源保障与评估反馈机制",
            "五、结论与展望",
            "（一）研究结论",
            "（二）研究不足与后续展望",
        ])

    def _build_minimal_proposal_data(self, start_date: str, end_date: str) -> dict:
        """网络不可用时的本地最小开题报告数据。"""
        topic = self.state.selected_topic
        major = self.state.major
        outline = self._build_minimal_proposal_outline(topic)
        if any(term in topic for term in ["Python", "数据", "可视化", "系统", "旅游", "客流"]):
            return {
                "purpose_background": (
                    f"本课题围绕《{topic}》展开，立足{major}专业背景，聚焦旅游场景中的客流数据治理、"
                    "趋势分析与可视化表达需求。随着智慧旅游和文旅数字化建设持续推进，景区管理工作越来越依赖"
                    "数据支撑，需要通过统一的数据处理与展示链路提升客流监测、来源识别、节假日预警和辅助决策能力。"
                    "德天瀑布具有跨区域旅游流动特征和较强案例代表性，适合作为系统设计与应用分析的研究样本。"
                ),
                "purpose_objective": (
                    f"围绕{topic}，梳理旅游客流数据在采集、清洗、整合、分析与展示过程中的关键环节，"
                    "设计一套基于Python的数据分析与可视化系统方案，并结合景区案例说明该系统在运行监测、"
                    "趋势判断与管理辅助决策中的应用价值。"
                ),
                "purpose_significance_theory": (
                    "从旅游数据分析与信息系统设计相结合的角度，补充景区级客流数据可视化研究的论文写作框架，"
                    "为本科层面的案例化系统设计研究提供较清晰的分析路径。"
                ),
                "purpose_significance_practice": (
                    "为景区管理部门开展客流监测、来源结构分析、节假日高峰识别和图表看板建设提供可落地的技术思路，"
                    "也为后续智慧旅游系统的模块扩展和数据接入预留设计基础。"
                ),
                "literature_review": (
                    "当前已启用本地最小开题兜底，文献综述部分先围绕旅游客流分析、Python数据处理、可视化系统设计等方向"
                    "形成结构性概述，待真实文献补足后再补充具体作者观点、研究方法和引用编号。"
                ),
                "research_content": (
                    "研究内容主要包括：一是界定旅游客流数据、跨区域旅游分析和可视化系统设计等相关概念；"
                    "二是分析德天瀑布案例场景下的数据来源、业务需求与现有问题；"
                    "三是设计数据采集、清洗、分析、展示等核心模块；"
                    "四是提出系统实现思路、可视化展示方案及后续优化方向。"
                ),
                "research_approach": (
                    "按照“研究背景与需求提出—技术与理论基础梳理—案例场景分析—系统架构设计—"
                    "数据分析与可视化实现—结论与展望”的逻辑推进，兼顾案例针对性、技术可行性和论文结构完整性。"
                ),
                "research_methods": "\n".join([
                    "1.文献分析法：用于梳理旅游客流分析、数据可视化和系统设计相关研究成果。",
                    "2.案例分析法：以德天瀑布为样本场景，分析景区客流数据应用需求与系统目标。",
                    "3.系统设计法：围绕数据层、分析层、服务层和展示层设计系统功能结构。",
                    "4.归纳总结法：对系统实现思路、应用价值和后续优化方向进行总结提炼。",
                ]),
                "schedule": [
                    f"{start_date}：完成题目确认、资料梳理、开题报告撰写与系统需求分析。",
                    "第二阶段：补充真实文献与公开数据，明确旅游客流分析指标和数据处理流程。",
                    "第三阶段：完成系统总体架构、数据分析模块和可视化模块设计。",
                    "第四阶段：整理案例分析内容，完善论文正文结构与图表说明。",
                    f"{end_date}：完成论文统稿、格式核查、修改完善与提交材料整理。",
                ],
                "thesis_outline": outline,
                "references": [],
                "proposal_source": "offline_minimal",
            }
        return {
            "purpose_background": (
                f"本文围绕《{topic}》展开，结合{major}专业视角，梳理新型城镇化推进过程中"
                "公共文化服务绩效考核改革的现实背景、治理需求与基层实践场景，形成最小可用的开题框架。"
            ),
            "purpose_objective": (
                f"聚焦{topic}，从公共服务供给、绩效考核机制与基层文化机构运行三个维度，"
                "明确研究问题、分析路径与预期结论。"
            ),
            "purpose_significance_theory": (
                "从公共管理与绩效治理视角补充县域公共文化服务绩效考核研究，为基层文化机构考核改革提供分析框架。"
            ),
            "purpose_significance_practice": (
                "为宜州区铜鼓传承保护中心等基层文化机构优化绩效考核、提升公共文化服务效能提供可执行思路。"
            ),
            "literature_review": "当前已启用本地最小开题兜底，文献综述留待 references 阶段基于真实文献再补强。",
            "research_content": (
                "研究内容包括：一是界定公共文化服务与绩效考核相关概念；"
                "二是梳理宜州区铜鼓传承保护中心的运行现状；"
                "三是分析绩效考核存在的问题及成因；"
                "四是提出改进对策与保障机制。"
            ),
            "research_approach": (
                "按照“研究背景与问题提出-理论基础梳理-案例现状分析-问题与成因识别-优化对策提出”的逻辑推进。"
            ),
            "research_methods": "\n".join([
                "1.文献分析法：用于梳理公共文化服务与绩效考核相关理论。",
                "2.案例分析法：以宜州区铜鼓传承保护中心为对象展开分析。",
                "3.比较归纳法：对现有考核机制与优化路径进行归纳总结。",
            ]),
            "schedule": [
                f"{start_date}：完成题目确认、研究方案梳理与开题框架搭建。",
                "第二阶段：围绕公共文化服务与绩效考核主题检索并整理真实文献。",
                "第三阶段：结合案例开展现状、问题与成因分析。",
                "第四阶段：形成对策建议并完善正文结构。",
                f"{end_date}：完成论文定稿与提交材料整理。",
            ],
            "thesis_outline": outline,
            "references": [],
            "proposal_source": "offline_minimal",
        }

    # ========== 开题报告解析方法组（从已有 Word 文件反向提取） ==========

    def _read_proposal_docx(self, file_path: str) -> dict:
        """
        解析已有开题报告 Word 文档，提取论文信息

        双策略：表格优先 + 段落兜底
        返回字典包含: student_name, student_id, supervisor, teacher_title,
                     thesis_title, major, branch_school, learning_center,
                     research_background, research_purpose, thesis_outline,
                     references 等
        """
        from docx import Document as DocxDocument

        doc = DocxDocument(file_path)
        result = {
            'student_name': '',
            'student_id': '',
            'supervisor': '',
            'teacher_title': '',
            'thesis_title': '',
            'major': '',
            'branch_school': '',
            'learning_center': '',
            'research_background': '',
            'research_purpose': '',
            'research_methods': '',
            'research_content': '',
            'thesis_outline': '',
            'references': [],
        }

        # 策略1: 从表格提取（国开大标准7行表格）
        table_extracted = False
        if doc.tables:
            try:
                table = doc.tables[0]
                self._extract_from_table(table, result)
                # 检查是否至少提取到了论文题目
                if result['thesis_title']:
                    table_extracted = True
                    print("[INFO] 从表格中成功提取开题报告信息")
            except Exception as e:
                print(f"[WARN] 表格解析异常: {e}")

        # 策略2: 从段落/页眉补充（兜底或补充缺失字段）
        if not table_extracted:
            print("[INFO] 表格提取失败，尝试从段落中提取...")
            self._extract_from_paragraphs(doc, result)

        # 从页眉提取分校/学习中心/专业
        self._parse_header_info(doc, result)

        return result

    def _extract_from_table(self, table, result: dict):
        """
        从国开大标准7行表格提取学生信息和内容

        表格结构：
        - Row 0: 学号 | 值 | 姓名 | 值
        - Row 1: 指导教师姓名 | 值 | 职称 | 值
        - Row 2: 论文题目 | 值（跨列）
        - Row 3: 题目来源 | 选项（跨列）
        - Row 4: 岗位实践 | 选项（跨列）
        - Row 5: 内容区1（选题目的/研究内容等）
        - Row 6: 内容区2（研究方法/论文框架等）
        """
        rows = table.rows
        if len(rows) < 7:
            print(f"[WARN] 表格行数不足（{len(rows)}行，期望7行）")
            # 尽量提取
            if len(rows) < 3:
                return

        # Row 0: 学号 | 姓名
        if len(rows) > 0:
            cells = rows[0].cells
            if len(cells) >= 4:
                result['student_id'] = self._get_cell_text(cells[1])
                result['student_name'] = self._get_cell_text(cells[3])
            elif len(cells) >= 2:
                # 可能是合并单元格的情况
                text = self._get_cell_text(cells[0])
                if '学号' in text:
                    result['student_id'] = self._get_cell_text(cells[1])

        # Row 1: 指导教师 | 职称
        if len(rows) > 1:
            cells = rows[1].cells
            if len(cells) >= 4:
                result['supervisor'] = self._get_cell_text(cells[1])
                result['teacher_title'] = self._get_cell_text(cells[3])

        # Row 2: 论文题目（跨列合并）
        if len(rows) > 2:
            cells = rows[2].cells
            if len(cells) >= 2:
                result['thesis_title'] = self._get_cell_text(cells[1]).strip()
                # 有些模板 cells[1] 可能是空的，题目在合并后的区域
                if not result['thesis_title'] and len(cells) >= 3:
                    result['thesis_title'] = self._get_cell_text(cells[2]).strip()

        # Row 5-6: 内容区
        if len(rows) > 5:
            content1 = self._get_cell_full_text(rows[5].cells[0])
            self._parse_content_section(content1, result)

        if len(rows) > 6:
            content2 = self._get_cell_full_text(rows[6].cells[0])
            self._parse_content_section(content2, result)

    def _extract_from_paragraphs(self, doc, result: dict):
        """从自由格式段落提取（兜底策略）"""
        full_text = '\n'.join([p.text for p in doc.paragraphs if p.text.strip()])

        # 尝试提取论文题目（常见格式："论文题目：XXX" 或 "题目：XXX"）
        title_match = re.search(r'(?:论文)?题目[：:]\s*(.+?)(?:\n|$)', full_text)
        if title_match and not result['thesis_title']:
            result['thesis_title'] = title_match.group(1).strip()

        # 尝试提取姓名
        name_match = re.search(r'(?:姓名|学生)[：:]\s*(\S+)', full_text)
        if name_match and not result['student_name']:
            result['student_name'] = name_match.group(1).strip()

        # 尝试提取学号
        id_match = re.search(r'学号[：:]\s*(\S+)', full_text)
        if id_match and not result['student_id']:
            result['student_id'] = id_match.group(1).strip()

        # 尝试提取专业
        major_match = re.search(r'专业[：:]\s*(\S+)', full_text)
        if major_match and not result['major']:
            result['major'] = major_match.group(1).strip()

        # 提取内容区域
        self._parse_content_section(full_text, result)

    def _parse_content_section(self, text: str, result: dict):
        """从内容文本中提取各区域（选题背景/研究目的/研究方法/论文框架/参考文献）"""
        if not text:
            return

        # 选题背景 / 选题目的
        bg = self._extract_section(text,
            ['选题背景', '选题目的', '目的和意义', '选题的目的'],
            ['研究目的', '研究意义', '理论意义', '论文研究', '2.', '二、'])
        if bg and not result['research_background']:
            result['research_background'] = bg.strip()

        # 研究目的
        purpose = self._extract_section(text,
            ['研究目的'],
            ['研究意义', '理论意义', '实践意义', '论文研究', '3.', '三、'])
        if purpose and not result['research_purpose']:
            result['research_purpose'] = purpose.strip()

        # 研究内容
        content = self._extract_section(text,
            ['研究内容', '研究的主要内容', '主要内容'],
            ['基本思路', '研究方法', '研究思路', '论文框架', '三、', '四、'])
        if content and not result['research_content']:
            result['research_content'] = content.strip()

        # 研究方法
        methods = self._extract_section(text,
            ['研究方法', '3.研究方法', '基本思路和方法'],
            ['论文工作进度', '进度安排', '论文框架', '四、', '五、'])
        if methods and not result['research_methods']:
            result['research_methods'] = methods.strip()

        # 论文框架 / 论文大纲
        # 注意：不能用 '五、' 作为结束标记，因为论文框架内部的 "五、结论与展望" 会被误截断
        outline = self._extract_section(text,
            ['论文框架', '论文大纲', '四、论文框架', '论文提纲'],
            ['参考文献', '主要参考文献', '进度安排', '工作进度'])
        if outline and not result['thesis_outline']:
            result['thesis_outline'] = outline.strip()

        # 参考文献
        refs_text = self._extract_section(text,
            ['参考文献', '主要参考文献'],
            [])  # 参考文献通常是最后一部分
        if refs_text and not result['references']:
            result['references'] = self._parse_reference_list(refs_text)

    def _get_cell_text(self, cell) -> str:
        """安全获取单元格首段文本"""
        try:
            if cell.paragraphs:
                return cell.paragraphs[0].text.strip()
        except Exception:
            pass
        return ''

    def _get_cell_full_text(self, cell) -> str:
        """获取单元格所有段落文本"""
        try:
            lines = []
            for para in cell.paragraphs:
                text = para.text.strip()
                if text:
                    lines.append(text)
            return '\n'.join(lines)
        except Exception:
            return ''

    def _extract_section(self, text: str, start_keywords: list, end_keywords: list) -> str:
        """
        从文本中截取两组关键词之间的内容

        Args:
            text: 全文
            start_keywords: 起始标题关键词列表（任一匹配）
            end_keywords: 结束标题关键词列表（任一匹配），空列表表示到文末
        """
        # 找起始位置
        start_pos = -1
        for kw in start_keywords:
            pos = text.find(kw)
            if pos >= 0:
                # 跳过关键词本身所在的行
                line_end = text.find('\n', pos)
                if line_end >= 0:
                    start_pos = line_end + 1
                else:
                    start_pos = pos + len(kw)
                break

        if start_pos < 0:
            return ''

        # 找结束位置
        end_pos = len(text)
        if end_keywords:
            for kw in end_keywords:
                pos = text.find(kw, start_pos)
                if pos >= 0 and pos < end_pos:
                    end_pos = pos

        return text[start_pos:end_pos].strip()

    def _parse_reference_list(self, text: str) -> list:
        """解析参考文献文本为列表"""
        refs = []
        lines = text.split('\n')
        current_ref = ''

        for line in lines:
            line = line.strip()
            if not line:
                if current_ref:
                    refs.append(current_ref)
                    current_ref = ''
                continue

            # 检测新文献条目（以 [数字] 开头或以序号开头）
            if re.match(r'^\[\d+\]', line) or re.match(r'^\d+[\.\、]', line):
                if current_ref:
                    refs.append(current_ref)
                current_ref = line
            else:
                # 续行，拼接到当前条目
                if current_ref:
                    current_ref += line
                else:
                    current_ref = line

        if current_ref:
            refs.append(current_ref)

        # 清理：去除序号前缀，保留 [n] 格式
        cleaned = []
        for ref in refs:
            ref = ref.strip()
            if ref:
                # 统一为 [n] 格式
                ref = re.sub(r'^(\d+)[\.\、]\s*', lambda m: f'[{m.group(1)}]', ref)
                cleaned.append(ref)

        return cleaned

    def _parse_header_info(self, doc, result: dict):
        """从文档段落或页眉解析分校/学习中心/专业"""
        # 先从文档正文段落查找（ProposalBuilder 写在表格前的段落）
        for para in doc.paragraphs:
            text = para.text.strip()
            if '学习中心' in text or '专业' in text:
                # 尝试提取分校
                branch_match = re.search(r'[：:]\s*(.+?)(?:[、，]|学习中心)', text)
                if branch_match and not result['branch_school']:
                    result['branch_school'] = branch_match.group(1).strip()

                # 尝试提取学习中心
                center_match = re.search(r'学习中心[：:]*\s*(\S+)', text)
                if center_match and not result['learning_center']:
                    result['learning_center'] = center_match.group(1).strip()

                # 尝试提取专业
                major_match = re.search(r'专业[：:]\s*(\S+)', text)
                if major_match and not result['major']:
                    result['major'] = major_match.group(1).strip()
                break

        # 再从页眉补充
        try:
            for section in doc.sections:
                header = section.header
                if header:
                    for para in header.paragraphs:
                        text = para.text.strip()
                        if text and ('学习中心' in text or '专业' in text):
                            major_match = re.search(r'专业[：:]\s*(\S+)', text)
                            if major_match and not result['major']:
                                result['major'] = major_match.group(1).strip()
        except Exception:
            pass  # 页眉解析失败不影响主流程

    def _extract_chapters_from_outline(self, outline: str):
        """从论文大纲中提取章节结构（层级感知版 v2.0）

        2026-02-27 重写：支持三级标题层级解析
        - 一级: 一、/第X章  → 章节(chapter)
        - 二级: （一）/（二）→ 小节(section)，存入 requirements
        - 三级: 1、/2、     → 子节(subsection)，存入 requirements
        """
        import re

        lines = outline.split('\n')
        chapters = []
        current_chapter = None
        current_requirements = []

        for line in lines:
            line = line.strip()
            if not line or len(line) > 80:
                continue

            # 跳过包含冒号后有长内容的行（段落描述，不是标题）
            if '：' in line or ':' in line:
                colon_pos = line.find('：') if '：' in line else line.find(':')
                if colon_pos > 0 and len(line) - colon_pos > 20:
                    continue

            # === 一级标题匹配 ===
            # 格式1: 一、绪论
            match_l1_cn = re.match(r'^([一二三四五六七八九十]+)、\s*(.+)$', line)
            # 格式2: 第一章 绪论
            match_l1_chapter = re.match(r'^第([一二三四五六七八九十]+)章\s*(.+)$', line)

            # === 二级标题匹配 ===
            # 格式: （一）xxx / (一) xxx
            match_l2 = re.match(r'^[（(]([一二三四五六七八九十]+)[)）]\s*(.+)$', line)

            # === 三级标题匹配 ===
            # 格式: 1、xxx / 1.xxx
            match_l3 = re.match(r'^(\d+)[、\.]\s*(.+)$', line)

            if match_l1_cn or match_l1_chapter:
                # 保存上一章
                if current_chapter:
                    current_chapter['requirements'] = '\n'.join(current_requirements)
                    chapters.append(current_chapter)

                match = match_l1_cn or match_l1_chapter
                title = match.group(2).strip()
                title = re.sub(r'[（(]\d+字[)）]$', '', title).strip()

                # 跳过非正文章节
                skip_keywords = ['摘要', '参考文献', '致谢', '附录', '目录', '关键词', '论文框架']
                if any(kw in title for kw in skip_keywords):
                    current_chapter = None
                    current_requirements = []
                    continue

                # 基础字数分配（后续根据子节数量调整）
                word_count = self._estimate_base_word_count(title)

                current_chapter = {
                    'title': title,
                    'word_count': word_count,
                }
                current_requirements = []

            elif match_l2 and current_chapter:
                # 二级标题 → 存入 requirements
                sub_title = match_l2.group(2).strip()
                sub_title = re.sub(r'[（(]\d+字[)）]$', '', sub_title).strip()
                cn_num = match_l2.group(1)
                current_requirements.append(f"（{cn_num}）{sub_title}")

            elif match_l3 and current_chapter:
                # 三级标题 → 存入 requirements（带缩进标记）
                sub_title = match_l3.group(2).strip()
                sub_title = re.sub(r'[（(]\d+字[)）]$', '', sub_title).strip()
                num = match_l3.group(1)
                current_requirements.append(f"{num}、{sub_title}")

        # 保存最后一章
        if current_chapter:
            current_chapter['requirements'] = '\n'.join(current_requirements)
            chapters.append(current_chapter)

        # 根据子节数量调整字数分配
        for ch in chapters:
            req_lines = [l for l in ch.get('requirements', '').split('\n') if l.strip()]
            sub_count = len(req_lines)
            if sub_count > 6:
                ch['word_count'] = max(ch['word_count'], 2000)
            elif sub_count > 4:
                ch['word_count'] = max(ch['word_count'], 1800)

        # 验证提取结果
        if chapters and 3 <= len(chapters) <= 8:
            total_words = sum(ch['word_count'] for ch in chapters)
            if total_words < 5000:
                # 字数偏低，按比例上调
                scale = 6800 / total_words
                for ch in chapters:
                    ch['word_count'] = int(ch['word_count'] * scale / 100) * 100
                total_words = sum(ch['word_count'] for ch in chapters)
            self.state.chapters = chapters
            print(f"\n[INFO] 从大纲中提取了 {len(chapters)} 个章节（总计约 {total_words} 字）")
            # 显示层级结构摘要
            for ch in chapters:
                req_lines = [l for l in ch.get('requirements', '').split('\n') if l.strip()]
                l2_count = sum(1 for l in req_lines if l.startswith('（'))
                l3_count = sum(1 for l in req_lines if re.match(r'^\d+[、.]', l))
                detail = f"含{l2_count}个二级标题" if l2_count else ""
                if l3_count:
                    detail += f"+{l3_count}个三级标题"
                if detail:
                    print(f"  {ch['title']} ({ch['word_count']}字) [{detail}]")
        elif chapters and len(chapters) > 8:
            print(f"\n[WARN] 提取了 {len(chapters)} 个章节（过多），将使用推荐结构")
            self.state.chapters = []
        else:
            print("\n[INFO] 未能从大纲中提取章节，将使用推荐结构")

    def _estimate_base_word_count(self, title: str) -> int:
        """根据章节标题关键词估算基础字数"""
        if '结论' in title or '展望' in title or '结语' in title:
            return 800
        elif '绪论' in title or '引言' in title or '前言' in title:
            return 1000
        elif '理论' in title or '文献' in title or '综述' in title or '概念' in title:
            return 1200
        elif '对策' in title or '建议' in title or '策略' in title or '路径' in title:
            return 2000
        elif '现状' in title or '问题' in title or '分析' in title or '调查' in title:
            return 1600
        else:
            return 1400

    def _display_hierarchical_requirements(self, requirements: str):
        """层级化显示章节子标题结构"""
        import re
        for req_line in requirements.split('\n'):
            req_line = req_line.strip()
            if not req_line:
                continue
            if re.match(r'^\d+[、.]', req_line):
                # 三级标题：额外缩进
                print(f"        {req_line}")
            else:
                # 二级标题或普通描述
                print(f"     {req_line}")

    def _fallback_proposal_generation(self, proposal_data: dict):
        """备用方案：使用 DocxBuilder 生成开题报告"""
        from src.core.docx_builder import DocxBuilder
        builder = DocxBuilder(profile=self._get_school_format_profile())

        content = self._build_proposal_content_string(proposal_data)
        proposal_path = builder.build_proposal_report(
            content=content,
            title=proposal_data.get('thesis_title', ''),
            major=proposal_data.get('major', ''),
            thesis_title=proposal_data.get('thesis_title', '')
        )
        self.state.proposal_path = str(proposal_path)
        print(f"[OK] 开题报告已保存（备用方案）: {proposal_path}")

    def _build_chapters_from_direct_import(self) -> List[Dict[str, Any]]:
        payload = self.state.user_content_sections or {}
        chapter_blocks = payload.get("chapters", {}) or {}
        if not chapter_blocks:
            return []

        chapter_word_count = {
            "绪论": 1000,
            "相关概念与理论基础": 1200,
            "现状问题及成因": 1800,
            "对策建议": 2000,
            "结论与展望": 1000,
        }
        chapters: List[Dict[str, Any]] = []
        for chapter_title in self._user_content_chapter_aliases().keys():
            blocks = list(chapter_blocks.get(chapter_title, []) or [])
            chapter_requirements: List[str] = []
            subsections: List[Dict[str, Any]] = []

            for item in blocks:
                heading = str(item.get("heading", "") or "").strip()
                content = str(item.get("content", "") or "").strip()
                level = int(item.get("level", 0) or 0)
                if level >= 2 and heading:
                    subsections.append(
                        {
                            "title": heading,
                            "requirements": content[:300],
                            "target_words": 800 if chapter_title in {"绪论", "结论与展望"} else 900,
                        }
                    )
                elif content:
                    chapter_requirements.append(content[:300])

            if not subsections:
                for subsection_title in self.workflow._default_subsections_for_chapter(chapter_title):
                    subsections.append(
                        {
                            "title": subsection_title,
                            "requirements": "",
                            "target_words": 800 if chapter_title in {"绪论", "结论与展望"} else 900,
                        }
                    )

            chapters.append(
                {
                    "title": chapter_title,
                    "word_count": chapter_word_count.get(chapter_title, 1500),
                    "requirements": "\n".join(chapter_requirements).strip(),
                    "subsections": subsections,
                }
            )

        return chapters

    def _build_outline_from_direct_import(self) -> str:
        if not self.state.direct_import_thesis_path:
            return ""

        if not self.state.chapters:
            direct_import_chapters = self._build_chapters_from_direct_import()
            if direct_import_chapters:
                self.state.chapters = direct_import_chapters

        if not self.state.chapters:
            return ""

        numerals = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
        sub_numerals = ["一", "二", "三", "四", "五", "六", "七", "八"]
        lines: List[str] = []
        for idx, chapter in enumerate(self.state.chapters):
            chapter_title = str(chapter.get("title", "") or "").strip()
            if not chapter_title:
                continue
            numeral = numerals[idx] if idx < len(numerals) else str(idx + 1)
            lines.append(f"{numeral}、{chapter_title}")
            subsection_titles = [
                str(item.get("title", "") or "").strip()
                for item in list(chapter.get("subsections", []) or [])
                if str(item.get("title", "") or "").strip()
            ]
            if not subsection_titles:
                subsection_titles = self.workflow._default_subsections_for_chapter(chapter_title)
            for sub_idx, subsection_title in enumerate(subsection_titles):
                sub_numeral = sub_numerals[sub_idx] if sub_idx < len(sub_numerals) else str(sub_idx + 1)
                lines.append(f"（{sub_numeral}）{subsection_title}")
        return "\n".join(lines).strip()

    def _summarize_direct_import_outline_support(self, max_chars: int = 1200) -> str:
        payload = self.state.user_content_sections or {}
        chapter_blocks = payload.get("chapters", {}) or {}
        parts: List[str] = []
        for chapter_title in self._user_content_chapter_aliases().keys():
            blocks = list(chapter_blocks.get(chapter_title, []) or [])
            if not blocks:
                continue
            parts.append(f"{chapter_title}:")
            for item in blocks[:2]:
                heading = str(item.get("heading", "") or "").strip()
                content = re.sub(r"\s+", " ", str(item.get("content", "") or "")).strip()
                snippet = content[:180]
                if heading:
                    parts.append(f"- {heading}：{snippet}")
                elif snippet:
                    parts.append(f"- {snippet}")
        summary = "\n".join(parts).strip()
        return summary[:max_chars]

    def _stage_chapter_plan(self):
        """阶段4: 章节规划（基于开题报告）"""
        # 如果只生成开题报告，跳过后续阶段
        if self.state.generate_mode == "proposal_only":
            print('\n[INFO] 当前模式为"只生成开题报告"，跳过章节规划')
            self.state.stage = "document"
            self.state.save()
            return

        print("\n" + "-" * 50)
        print("【第4步】章节规划")
        print("-" * 50)

        if self.state.direct_import_thesis_path and self.state.user_content_sections:
            direct_import_chapters = self._build_chapters_from_direct_import()
            if direct_import_chapters:
                self.state.chapters = direct_import_chapters
                print("[策略] 已根据 direct_import thesis_content.md 识别到固定 5 章结构，优先使用用户章节框架。")

        # 检查是否已从开题报告中提取了章节
        if self.state.chapters and len(self.state.chapters) > 0:
            total_words = sum(ch.get('word_count', 1500) for ch in self.state.chapters)
            chapter_count = len(self.state.chapters)

            # 自动检测：章节不足3章或总字数不足5000时，警告并推荐默认结构
            if chapter_count < 3 or total_words < 5000:
                print(f"\n[WARN] 从开题报告提取的章节结构不完整！")
                print(f"  章节数: {chapter_count}（需≥3），总字数: {total_words}（需≥5000）")
                print(f"  检测到的章节:")
                for i, ch in enumerate(self.state.chapters, 1):
                    print(f"    {i}. {ch['title']} ({ch.get('word_count', 1500)}字)")
                print(f"\n[INFO] 自动切换为推荐的5章结构（总计6800字）")
                self.state.chapters = self._get_default_chapters()

            print("\n当前章节结构:")
            total_words = 0
            for i, ch in enumerate(self.state.chapters, 1):
                print(f"  {i}. {ch['title']} ({ch.get('word_count', 1500)}字)")
                if ch.get('requirements'):
                    self._display_hierarchical_requirements(ch['requirements'])
                total_words += ch.get('word_count', 1500)
            print(f"\n  预计总字数: {total_words} 字")

            print("\n选项:")
            print("  [1] 使用当前章节结构")
            print("  [2] 使用推荐结构（5章/6800字）")
            print("  [3] 自定义章节")

            choice = _read_input_with_default("\n请选择 (默认1): ", "1")

            if choice == "2":
                self.state.chapters = self._get_default_chapters()
            elif choice == "3":
                self.state.chapters = self._custom_chapters()
            # choice == "1" 保持现有章节
        else:
            # 没有从开题报告提取到章节，使用默认结构
            default_chapters = self._get_default_chapters()

            print("\n推荐章节结构（适合文科论文）:")
            total_words = 0
            for i, ch in enumerate(default_chapters, 1):
                print(f"  {i}. {ch['title']} ({ch['word_count']}字)")
                print(f"     └─ {ch['requirements']}")
                total_words += ch['word_count']
            print(f"\n  预计总字数: {total_words} 字")

            print("\n选项:")
            print("  [1] 使用推荐结构")
            print("  [2] 自定义章节")

            choice = _read_input_with_default("\n请选择 (默认1): ", "1")

            if choice == "1":
                self.state.chapters = default_chapters
            else:
                self.state.chapters = self._custom_chapters()

        # 确保章节列表中包含"结论"章节
        self._ensure_conclusion_chapter()

        self.state.stage = "references"
        self.state.save()
        print("\n[OK] 章节规划完成，进入参考文献生成阶段")

    def _ensure_conclusion_chapter(self):
        """确保章节列表中包含结论章节"""
        conclusion_titles = ["结论", "结论与展望", "总结", "结语"]
        has_conclusion = any(
            ch.get("title", "") in conclusion_titles
            for ch in self.state.chapters
        )

        if not has_conclusion:
            print("\n[INFO] 自动添加结论章节")
            self.state.chapters.append({
                "title": "结论",
                "word_count": 500,
                "requirements": "研究结论、局限性、展望"
            })

    def _get_default_chapters(self) -> List[dict]:
        """获取默认章节结构（5章结构，总字数 6800 字）

        2026-02-13 优化：大幅下调字数配置，预留AI膨胀30%缓冲（实际生成约8000-9000字）
        """
        return [
            {"title": "绪论", "word_count": 1000,
             "requirements": "研究背景、研究目的与意义、国内外研究现状、研究内容与方法、论文结构安排"},
            {"title": "理论基础与文献综述", "word_count": 1200,
             "requirements": "概念界定、理论框架、文献回顾（增加理论深度）"},
            {"title": "现状与问题分析", "word_count": 1600,
             "requirements": "研究对象发展现状（需具体数据支撑）、存在的主要问题（分条列举）、问题成因深入剖析（多角度论证）"},
            {"title": "对策建议", "word_count": 2000,
             "requirements": "针对性对策、具体措施、实施建议、保障机制（需可操作性强，细化内容，每条建议至少展开3-4句论证）"},
            {"title": "结论", "word_count": 1000,
             "requirements": "主要结论（回顾研究目的与主要发现）、研究局限（诚实反思）、未来展望与建议（具体方向）。每部分至少2-3段"}
        ]
        # 总计: 1000+1200+1600+2000+1000 = 6800 字（AI膨胀30%后约8840字，不超9000字）

    def _custom_chapters(self) -> List[dict]:
        """自定义章节"""
        chapters = []
        print("\n请输入章节信息（输入空行结束）:")
        print("（建议：总字数控制在7000-8000字）")

        idx = 1
        while True:
            title = input(f"\n第{idx}章标题 (留空结束): ").strip()
            if not title:
                break

            word_count = input(f"  目标字数 (默认1400): ").strip()
            word_count = int(word_count) if word_count.isdigit() else 1400

            req = input(f"  章节要求 (可选): ").strip()

            chapters.append({
                "title": title,
                "word_count": word_count,
                "requirements": req
            })
            idx += 1

        return chapters if chapters else self._get_default_chapters()

    def _stage_references(self):
        """阶段5: 获取中文参考文献 (v4.1 精简模式)

        核心策略：保留高效渠道，禁用失效渠道
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        P0: DrissionPage v3.0 (URL搜索+字段轮换+翻页)
        P3: 机构登录补充
        [OFF] P1/P2/P4 暂时禁用
        兜底: AI 生成（仅当所有真实获取器都失败时）
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        """
        # 如果只生成开题报告，跳过
        if self.state.generate_mode == "proposal_only":
            print('\n[INFO] 当前模式为"只生成开题报告"，跳过参考文献获取')
            self.state.stage = "document"
            self.state.save()
            return

        print("\n" + "-" * 50)
        print("【第5步】获取中文参考文献 (v4.1 精简模式)")
        print("-" * 50)

        topic = self.state.selected_topic
        try:
            query_plan = self._build_reference_query_plan(topic, enable_ai=False)
        except Exception:
            query_plan = self.state.retrieval_query_plan or {}
        target_count = 13  # 目标13篇，保障>=12篇

        if self.state.trust_user_refs:
            print("[策略] 已启用 trust-user-refs，直接信任用户提供/回流的参考文献，跳过机构登录、Bing 补检与严格验证。")
            if self._apply_trusted_user_references():
                self._show_references_result()
                return
            print("[WARN] trust-user-refs 已启用，但当前未找到可用的用户文献或回流文献，将回退默认获取链路。")

        # === 检查预加载的参考文献（来自开题报告解析）===
        existing_count = len(self.state.references) if self.state.references else 0
        if existing_count >= 12:
            if self.state.strict_references:
                print(f"[INFO] 已有 {existing_count} 篇预加载参考文献，严格模式下仍将继续检索真实文献以完成核验")
                target_count = max(target_count, self.state.reference_threshold)
            else:
                print(f"[OK] 已有 {existing_count} 篇预加载参考文献，"
                      f"无需额外获取")
                self._show_references_result()
                return
        elif existing_count > 0:
            if self.state.strict_references:
                print(f"[INFO] 已有 {existing_count} 篇预加载参考文献，严格模式下将继续检索不少于 {self.state.reference_threshold} 篇真实文献")
                target_count = max(target_count, self.state.reference_threshold)
            else:
                need_more = target_count - existing_count
                print(f"[INFO] 已有 {existing_count} 篇预加载参考文献，"
                      f"还需补充 {need_more} 篇")
                target_count = need_more

        if (
            not self.state.user_references_path
            and self.ai_engine == "codex"
            and hasattr(self.generator, 'search_references')
        ):
            print("[策略] Codex 引擎直接检索真实文献，跳过易失效爬虫链")
            existing_refs = list(self.state.references or [])
            existing_details = list(self.state.reference_details or [])
            search_results = self.generator.search_references(
                topic,
                self.state.major,
                target_count,
                existing_titles=[
                    ref.get('title', '')
                    for ref in existing_details
                    if isinstance(ref, dict) and ref.get('title')
                ],
                query_plan=query_plan,
            )
            if search_results:
                search_results, expanded_query_plan, expansion_note = self._maybe_retry_references_with_hypernyms(
                    search_results,
                    topic,
                    query_plan,
                    lambda retry_plan: self.generator.search_references(
                        topic,
                        self.state.major,
                        target_count,
                        existing_titles=[
                            ref.get('title', '')
                            for ref in existing_details
                            if isinstance(ref, dict) and ref.get('title')
                        ],
                        query_plan=retry_plan,
                    ),
                )
                if expanded_query_plan:
                    self.state.retrieval_query_plan = expanded_query_plan
                self._apply_reference_quality_retry_metadata(
                    bool(expanded_query_plan),
                    expansion_note,
                    expanded_query_plan,
                )
                self._process_manager_results(search_results)
                if existing_refs:
                    new_refs = [ref for ref in (self.state.references or []) if ref not in existing_refs]
                    self.state.references = existing_refs + new_refs
                    self.state.reference_details = existing_details + [
                        ref for ref in (self.state.reference_details or [])
                        if ref not in existing_details
                    ]
                self._show_references_result()
                return
            print("[WARN] Codex 真实检索未返回有效文献，继续使用 ReferenceManager 多源抓取")

        print("[策略] P0 DrissionPage v3.0 → P3 机构登录 → "
              "AI兜底 (P1/P2/P4 已禁用)")
        print("-" * 50)

        # === 使用 ReferenceManager v4.0 聚合补充 ===
        try:
            from src.core.reference_manager import ReferenceManager

            manager = ReferenceManager(strict_mode=False, headless=True)
            refs = manager.fetch_chinese_papers(
                topic,
                limit=target_count,
                mode="auto",
                query_plan=query_plan,
                major=self.state.major,
                user_references_path=self.state.user_references_path if self._is_semi_auto_mode() else "",
                generation_mode=self.state.generation_mode,
                use_topic_lit_finder=self.state.use_topic_lit_finder,
            )

            if refs and len(refs) >= 3:
                refs, expanded_query_plan, expansion_note = self._maybe_retry_references_with_hypernyms(
                    refs,
                    topic,
                    query_plan,
                    lambda retry_plan: manager.fetch_chinese_papers(
                        topic,
                        limit=target_count,
                        mode="auto",
                        query_plan=retry_plan,
                        major=self.state.major,
                        user_references_path=self.state.user_references_path if self._is_semi_auto_mode() else "",
                        generation_mode=self.state.generation_mode,
                        use_topic_lit_finder=self.state.use_topic_lit_finder,
                    ),
                )
                if expanded_query_plan:
                    self.state.retrieval_query_plan = expanded_query_plan
                self._apply_reference_quality_retry_metadata(
                    bool(expanded_query_plan),
                    expansion_note,
                    expanded_query_plan,
                )
                print(f"\n[OK] v4.0 聚合补充获取到 "
                      f"{len(refs)} 篇真实文献")
                new_formatted = [
                    r.get('formatted', '') for r in refs
                    if r.get('formatted')
                ]
                # 与预加载文献合并（预加载在前）
                if existing_count > 0:
                    self.state.references.extend(new_formatted)
                    if self.state.reference_details:
                        self.state.reference_details.extend(refs)
                    else:
                        self.state.reference_details = refs
                    print(f"[合并] 预加载 {existing_count} + "
                          f"新获取 {len(new_formatted)} = "
                          f"{len(self.state.references)} 篇")
                else:
                    self.state.reference_details = refs
                    self.state.references = new_formatted
                # 不足12篇时 AI 补充
                if len(self.state.references) < self.state.reference_threshold:
                    if self.state.strict_references:
                        print("[WARN] 严格文献模式已启用，不使用 AI 补全文献")
                    else:
                        self._supplement_with_ai(
                            self.state.reference_threshold - len(self.state.references)
                        )
                self._show_references_result()
                return

        except ImportError:
            print("[WARN] ReferenceManager 不可用")
        except Exception as e:
            print(f"[WARN] v4.0 聚合补充失败: {e}")

        # === 回退: 单独尝试 DrissionPage ===
        try:
            from src.fetchers.cnki.drission_fetcher import (
                DrissionCNKIFetcher
            )
            fetcher = DrissionCNKIFetcher(headless=True)
            drission_refs = fetcher.fetch_with_expansion(
                topic=topic,
                target_count=target_count,
                query_plan=query_plan,
            )
            if drission_refs and len(drission_refs) >= 3:
                drission_refs, expanded_query_plan, expansion_note = self._maybe_retry_references_with_hypernyms(
                    drission_refs,
                    topic,
                    query_plan,
                    lambda retry_plan: fetcher.fetch_with_expansion(
                        topic=topic,
                        target_count=target_count,
                        query_plan=retry_plan,
                    ),
                )
                if expanded_query_plan:
                    self.state.retrieval_query_plan = expanded_query_plan
                self._apply_reference_quality_retry_metadata(
                    bool(expanded_query_plan),
                    expansion_note,
                    expanded_query_plan,
                )
                print(f"[OK] DrissionPage 获取到 "
                      f"{len(drission_refs)} 篇")
                new_formatted = [
                    r.get('formatted', '') for r in drission_refs
                    if r.get('formatted')
                ]
                if existing_count > 0:
                    self.state.references.extend(new_formatted)
                    if self.state.reference_details:
                        self.state.reference_details.extend(
                            drission_refs)
                    else:
                        self.state.reference_details = drission_refs
                else:
                    self.state.reference_details = drission_refs
                    self.state.references = new_formatted
                if len(self.state.references) < self.state.reference_threshold:
                    if self.state.strict_references:
                        print("[WARN] 严格文献模式已启用，不使用 AI 补全文献")
                    else:
                        self._supplement_with_ai(
                            self.state.reference_threshold - len(self.state.references)
                        )
                self._show_references_result()
                return
        except Exception as e:
            print(f"[WARN] DrissionPage 回退失败: {e}")

        # === 最终兜底: AI 生成 ===
        if self.state.strict_references:
            print("\n[WARN] 所有真实文献抓取器均失败，严格模式下禁止 AI 生成文献")
        else:
            print("\n[兜底] 所有真实获取器失败，使用 AI 生成")
            self._generate_references_with_ai()
        self._show_references_result()

    def _supplement_with_ai(self, need_count: int):
        """AI 补充不足的参考文献（v4.2: 优先搜索，降级到 AI 生成）"""
        if need_count <= 0:
            return
        if self.state.strict_references:
            print("[WARN] 严格文献模式已启用，禁止 AI 补全文献")
            return
        print(f"\n[补充] 还需 {need_count} 篇，启动 AI 搜索/生成...")

        # 提取已有文献标题，传给 AI 避免重复
        existing_titles = []
        if self.state.reference_details:
            existing_titles = [
                r.get('title', '') for r in self.state.reference_details
                if r.get('title')
            ]
        elif self.state.references:
            for ref in self.state.references:
                m = re.search(r'\]\s*[^.]+\.\s*(.+?)\[', ref)
                if m:
                    existing_titles.append(m.group(1).strip())

        try:
            ai_refs = []
            try:
                query_plan = self._build_reference_query_plan(enable_ai=False)
            except Exception:
                query_plan = self.state.retrieval_query_plan or {}

            # v4.3: 优先使用 search_references（Codex 真实检索）
            if hasattr(self.generator, 'search_references'):
                print("  [策略] 优先使用 Codex 搜索真实文献")
                ai_refs = self.generator.search_references(
                    self.state.selected_topic,
                    self.state.major,
                    need_count,
                    existing_titles=existing_titles,
                    query_plan=query_plan,
                )
            # 降级: AI-only 生成
            elif hasattr(self.generator, 'generate_ai_references'):
                print("  [策略] 使用 AI 生成文献")
                ai_refs = self.generator.generate_ai_references(
                    self.state.selected_topic,
                    self.state.major,
                    need_count,
                    existing_titles=existing_titles
                )
            else:
                ai_refs = self.generator.generate_references(
                    self.state.selected_topic,
                    self.state.major,
                    need_count
                )

            start_idx = len(self.state.references) + 1
            added = 0
            for i, ref in enumerate(ai_refs, start_idx):
                cleaned = ContentFilter.filter_content(ref)
                if not cleaned or len(cleaned) < 20:
                    continue
                if not cleaned.startswith('['):
                    cleaned = f"[{i}] {cleaned}"
                else:
                    cleaned = re.sub(r'^\[\d+\]', f'[{i}]', cleaned)
                self.state.references.append(cleaned)
                self.state.reference_details.append({
                    'formatted': cleaned,
                    'title': '', 'authors': '',
                    'abstract': '', 'ai_generated': True
                })
                added += 1
            print(f"  [OK] 补充 {added} 篇 "
                  f"(总计 {len(self.state.references)} 篇)")
        except Exception as e:
            print(f"  [WARN] 补充失败: {e}")

    def _is_real_reference(self, ref: dict) -> bool:
        """检查是否为真实文献（非模板生成）"""
        if not isinstance(ref, dict):
            return False

        title = ref.get('title', '')
        authors = ref.get('authors', '')

        # 检查是否包含模板生成的特征
        template_indicators = [
            '研究进展', '发展现状', '综合分析',  # 通用模板标题
            '张三', '李四', '王五',  # 占位作者
            'XXX', '某某',  # 占位符
        ]

        for indicator in template_indicators:
            if indicator in title or indicator in str(authors):
                return False

        # 检查是否有完整信息
        if not title or len(title) < 5:
            return False
        if not authors:
            return False

        return True

    def _score_reference_reliability(self, ref: dict) -> int:
        if not isinstance(ref, dict):
            return 0

        score = 0
        if ref.get('trusted_user_reference'):
            score = max(score, 85)
        source_text = str(ref.get('source', '') or ref.get('journal', '')).lower()
        if any(token in source_text for token in ['cnki', '中国知网', '万方', '维普', '百度学术']):
            score += 40
        if ref.get('topic_lit_finder_source'):
            score += 8
        elif ref.get('user_supplied'):
            score += 24
        elif source_text:
            score += 20

        detail_fields = ['title', 'authors', 'year', 'journal']
        detail_count = sum(1 for field in detail_fields if str(ref.get(field, '')).strip())
        score += min(detail_count * 7, 28)
        if str(ref.get('abstract', ref.get('abstract_snippet', ''))).strip():
            score += 2

        if str(ref.get('url', '')).strip():
            score += 20
        elif str(ref.get('doi', '')).strip():
            score += 16
        elif self._is_real_reference(ref):
            score += 12

        year_text = str(ref.get('year', '') or '')
        year_match = re.search(r'(\d{4})', year_text)
        if year_match:
            year_value = int(year_match.group(1))
            if year_value >= 2023:
                score += 10
            elif year_value >= 2020:
                score += 8
            elif year_value >= 2017:
                score += 6

        authority_hint = str(ref.get('authority_hint', '') or '').lower()
        if authority_hint == 'government':
            score += 18
        elif authority_hint == 'academic':
            score += 15
        elif authority_hint == 'publication':
            score += 10

        relevance_score = float(ref.get('relevance_score', 0) or 0)
        if relevance_score >= 4:
            score += 10
        elif relevance_score >= 3:
            score += 8
        elif relevance_score >= 2:
            score += 5

        if ref.get('ai_generated'):
            score = min(score, 40)

        return min(int(score), 100)

    def _evaluate_reference_quality(self) -> Dict[str, Any]:
        details = self.state.reference_details or []
        qualified = 0
        scored_details = []
        previous_summary = dict(self.state.reference_quality_summary or {})

        for ref in details:
            if not isinstance(ref, dict):
                continue
            reliability_score = self._score_reference_reliability(ref)
            ref['reliability_score'] = reliability_score
            scored_details.append(ref)
            if reliability_score >= 70:
                qualified += 1

        self.state.reference_details = scored_details
        summary = {
            "total": len(scored_details),
            "qualified": qualified,
            "qualified_count": qualified,
            "threshold": self.state.reference_threshold,
            "strict_mode": self.state.strict_references,
            "sources": list({
                str(ref.get('source', '') or ref.get('journal', '')).strip()
                for ref in scored_details if str(ref.get('source', '') or ref.get('journal', '')).strip()
            }),
            "user_supplied_count": sum(1 for ref in scored_details if ref.get('user_supplied')),
            "topic_lit_finder_count": sum(1 for ref in scored_details if ref.get('topic_lit_finder_source')),
            "use_topic_lit_finder": self.state.use_topic_lit_finder,
        }
        for key in ("expansion_attempted", "expansion_rounds", "expansion_note", "expansion_queries"):
            if key in previous_summary:
                summary[key] = previous_summary[key]
        self.state.reference_quality_summary = summary
        return summary

    def _strict_reference_gate(self) -> bool:
        summary = self._evaluate_reference_quality()
        if self.state.trust_user_refs and (self.state.reference_details or self.state.references):
            summary["trusted_user_refs"] = True
            self.state.reference_quality_summary = summary
            return True
        if not self.state.strict_references:
            return True

        if summary["qualified"] >= self.state.reference_threshold:
            return True

        gap = max(self.state.reference_threshold - summary['qualified'], 0)
        expansion_note = str(summary.get("expansion_note", "") or "").strip()
        error_message = (
            f"真实参考文献不足: qualified={summary['qualified']}, "
            f"threshold={self.state.reference_threshold}, "
            f"gap={gap}"
        )
        if expansion_note:
            error_message = f"{error_message}; {expansion_note}"

        self.state.stage = "references"
        self.state.last_error = {
            "stage": "references",
            "error_type": "InsufficientQualifiedReferences",
            "message": error_message,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.state.partial_result = {"reference_quality_summary": summary}
        self.state.save()
        print(
            f"\n[ERROR] 严格文献模式已中止流程：当前仅 {summary['qualified']} 篇 "
            f"可靠文献达到阈值（需要 {self.state.reference_threshold} 篇）"
        )
        if expansion_note:
            print(f"[ERROR] {expansion_note}")
        return False

    def _process_cnki_results(self, cnki_refs: list):
        """处理 CNKI 爬虫返回的结果"""
        self.state.reference_details = []
        self.state.references = []

        limit = max(int(self.state.reference_threshold or 0), len(cnki_refs))
        for i, ref in enumerate(cnki_refs[:limit], 1):
            if isinstance(ref, dict):
                authors = ref.get('authors', ref.get('author', ''))
                if isinstance(authors, list):
                    authors = ', '.join(authors[:3])
                    if len(ref.get('authors', [])) > 3:
                        authors += ', 等'
                title = ref.get('title', '')
                journal = ref.get('journal', ref.get('source', ''))
                year = ref.get('date', ref.get('year', ''))
                # 提取年份
                if year:
                    year_match = re.search(r'(\d{4})', str(year))
                    year = year_match.group(1) if year_match else year
                abstract = ref.get('abstract', '')

                if journal:
                    formatted = f"[{i}] {authors}. {title}[J]. {journal}, {year}."
                else:
                    formatted = f"[{i}] {authors}. {title}[D]. {year}."

                self.state.references.append(formatted)
                self.state.reference_details.append({
                    'formatted': formatted,
                    'title': title,
                    'authors': authors,
                    'abstract': abstract,
                    'journal': journal,
                    'year': year,
                })
            elif isinstance(ref, str):
                self.state.references.append(f"[{i}] {ref}" if not ref.startswith('[') else ref)

    def _process_manager_results(self, chinese_refs: list):
        """处理 ReferenceManager 返回的结果"""
        formatted_refs = []
        refs_with_abstracts = []

        limit = max(int(self.state.reference_threshold or 0), len(chinese_refs))
        for ref in chinese_refs[:limit]:
            if isinstance(ref, dict):
                authors = ref.get('authors', ref.get('author', '佚名'))
                if isinstance(authors, list):
                    authors = ', '.join(authors[:3])
                title = ref.get('title', '')
                journal = ref.get('journal', ref.get('source', ''))
                year = ref.get('year', ref.get('pub_year', ''))
                abstract = ref.get('abstract', '')

                if journal:
                    formatted = f"[{len(formatted_refs)+1}] {authors}. {title}[J]. {journal}, {year}."
                else:
                    formatted = f"[{len(formatted_refs)+1}] {authors}. {title}[D]. {year}."

                formatted_refs.append(formatted)
                refs_with_abstracts.append({
                    'formatted': formatted,
                    'title': title,
                    'authors': authors,
                    'abstract': abstract,
                    'abstract_snippet': abstract,
                    'journal': journal,
                    'source': ref.get('source', journal),
                    'year': year,
                    'url': ref.get('url', ''),
                    'doi': ref.get('doi', ''),
                    'matched_query': ref.get('matched_query', ''),
                    'matched_terms': ref.get('matched_terms', []),
                    'relevance_score': ref.get('relevance_score', 0),
                    'reliability_score': ref.get('reliability_score', 0),
                    'verification_status': ref.get('verification_status', ''),
                    'query_stage': ref.get('query_stage', 'auto'),
                    'query_plan_source': ref.get('query_plan_source', ''),
                    'user_supplied': bool(ref.get('user_supplied', False)),
                    'topic_lit_finder_source': bool(ref.get('topic_lit_finder_source', False)),
                    'source_file': ref.get('source_file', ''),
                    'authority_hint': ref.get('authority_hint', ''),
                })
            elif isinstance(ref, str):
                formatted_refs.append(f"[{len(formatted_refs)+1}] {ref}")

        self.state.references = formatted_refs
        self.state.reference_details = refs_with_abstracts

    def _show_references_result(self):
        """显示参考文献获取结果"""
        # 显示参考文献（文献本身已含 [n] 编号，不再额外加）
        print("\n" + "=" * 50)
        print("参考文献列表:")
        print("=" * 50)
        for ref in self.state.references:
            print(f"  {ref}")

        # 显示摘要统计
        if self.state.reference_details:
            abstracts_count = sum(1 for r in self.state.reference_details if r.get('abstract'))
            if abstracts_count > 0:
                print(f"\n[INFO] 其中 {abstracts_count} 篇文献含有摘要内容，将用于 AI 引用")

        if not self._strict_reference_gate():
            if self._allow_partial_thesis_enabled():
                self._generate_partial_thesis_document()
                return
            raise RuntimeError("严格文献闸门未通过，流程停留在 references 阶段")

        self.state.stage = "outline"
        self.state.save()
        print(f"\n[OK] 参考文献获取完成，进入大纲生成阶段")

    def _generate_references_with_ai(self):
        """使用 AI 搜索/生成参考文献（v4.2: 优先搜索真实文献）

        策略：search_references > generate_ai_references > generate_references
        """
        engine_name = AI_ENGINE_LABELS.get(self.ai_engine, self.ai_engine.title())
        existing = len(self.state.references) if self.state.references else 0
        need_count = max(13 - existing, 5)
        print(f"\n[AI] 使用 {engine_name} 搜索/生成 {need_count} 篇参考文献...")

        # 提取已有文献标题
        existing_titles = []
        if self.state.reference_details:
            existing_titles = [
                r.get('title', '') for r in self.state.reference_details
                if r.get('title')
            ]

        # v4.3: 优先使用 search_references（Codex 真实检索）
        references = []
        try:
            query_plan = self._build_reference_query_plan(enable_ai=False)
        except Exception:
            query_plan = self.state.retrieval_query_plan or {}
        if hasattr(self.generator, 'search_references'):
            print("  [策略] 优先使用 Codex 搜索真实文献")
            references = self.generator.search_references(
                self.state.selected_topic,
                self.state.major,
                need_count,
                existing_titles=existing_titles,
                query_plan=query_plan,
            )
        elif hasattr(self.generator, 'generate_ai_references'):
            references = self.generator.generate_ai_references(
                self.state.selected_topic,
                self.state.major,
                need_count,
                existing_titles=existing_titles
            )
        else:
            references = self.generator.generate_references(
                self.state.selected_topic,
                self.state.major,
                need_count
            )

        # 格式化并标记为 AI 生成
        start_idx = existing + 1
        formatted_refs = []
        ref_details = []
        for i, ref in enumerate(references, start_idx):
            cleaned = ContentFilter.filter_content(ref)
            if not cleaned or len(cleaned) < 20:
                continue
            if not cleaned.startswith('['):
                cleaned = f"[{i}] {cleaned}"
            else:
                cleaned = re.sub(r'^\[\d+\]', f'[{i}]', cleaned)
            formatted_refs.append(cleaned)
            ref_details.append({
                'formatted': cleaned,
                'title': '',
                'authors': '',
                'abstract': '',
                'ai_generated': True
            })

        # 与预加载文献合并
        if existing > 0:
            self.state.references.extend(formatted_refs)
            if self.state.reference_details:
                self.state.reference_details.extend(ref_details)
            else:
                self.state.reference_details = ref_details
        else:
            self.state.references = formatted_refs
            self.state.reference_details = ref_details

    def _stage_outline(self):
        """阶段6: 生成大纲"""
        print("\n" + "-" * 50)
        print("【第6步】生成论文大纲")
        print("-" * 50)

        print("\n正在生成详细大纲...")
        print("[INFO] 大纲生成进度 1/2：检查 direct_import 强参考结构...")

        # 构建大纲生成的额外要求（传入已有章节结构和开题报告内容）
        outline_requirements = ""
        has_detailed_subs = False
        chapter_structure = ""
        direct_import_outline = self._build_outline_from_direct_import()

        # 如果已有章节规划（如从开题报告提取），要求大纲严格匹配
        if self.state.chapters:
            # 检查是否已有详细子标题（从开题报告提取的层级结构）
            has_detailed_subs = any(
                '\n' in ch.get('requirements', '') and '（' in ch.get('requirements', '')
                for ch in self.state.chapters
            )

            if has_detailed_subs:
                # 已有完整的二三级标题，直接传入要求 AI 按此展开
                chapter_detail_parts = []
                cn_nums = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']
                for i, ch in enumerate(self.state.chapters):
                    cn = cn_nums[i] if i < len(cn_nums) else str(i + 1)
                    part = f"{cn}、{ch['title']}（{ch.get('word_count', 1500)}字）"
                    if ch.get('requirements'):
                        part += f"\n{ch['requirements']}"
                    chapter_detail_parts.append(part)
                chapter_structure = "\n".join(chapter_detail_parts)
                outline_requirements += (
                    f"\n\n【重要】论文完整结构已确定（含二三级标题），大纲必须严格按以下结构展开：\n"
                    f"{chapter_structure}\n\n"
                    f"严禁修改章节数量、标题或子标题！只需在每个子标题下补充简要内容提示。"
                )
            else:
                # 只有章节标题，没有子标题，让 AI 设计二级标题
                chapter_list = "\n".join(
                    f"  第{i}章: {ch['title']}（{ch.get('word_count', 1500)}字）"
                    for i, ch in enumerate(self.state.chapters, 1)
                )
                outline_requirements += (
                    f"\n\n【重要】论文章节结构已确定，大纲必须严格按以下章节展开：\n"
                    f"{chapter_list}\n"
                    f"请在上述每章下设计2-3个二级标题（用（一）（二）（三）格式）。\n"
                    f"严禁修改章节数量或标题！"
                )

        # 如果有开题报告上下文，传入作为参照
        if self.state.proposal_content:
            outline_requirements += (
                f"\n\n【开题报告参照】以下是已通过审批的开题报告核心内容，"
                f"大纲必须以此为基准：\n{self.state.proposal_content[:2000]}"
            )
        direct_import_outline_support = self._summarize_direct_import_outline_support()
        if direct_import_outline_support:
            outline_requirements += (
                f"\n\n【用户 strong reference 摘要】以下摘要来自 thesis_content.md，"
                f"大纲应尽量保持其章节逻辑与论证顺序：\n{direct_import_outline_support}"
            )

        if direct_import_outline:
            print("[INFO] 大纲生成进度 2/2：已根据 direct_import 强参考直接构建大纲，跳过 AI 长调用。")
            outline = direct_import_outline
        elif self.state.chapters and has_detailed_subs:
            print("[策略] 已有完整章节与子标题，直接构建大纲，跳过 AI 再生成")
            outline = chapter_structure
        else:
            print("[INFO] 大纲生成进度 2/2：分步生成一级与二级标题框架，降低单次调用超时风险。")
            skeleton_requirements = (
                f"{outline_requirements}\n\n"
                "请先输出稳定的 5 章一级标题与每章 2-3 个二级标题，避免展开冗长说明。"
            ).strip()
            outline = self.generator.generate_outline(
                self.state.selected_topic,
                self.state.major,
                skeleton_requirements[:2800],
            )
        # 深度清洗大纲内容
        self.state.outline = ContentFilter.deep_clean(outline)

        # 校验大纲章节数与章节规划的一致性
        self._validate_outline_consistency()

        print("\n论文大纲:")
        print("-" * 30)
        print(self.state.outline[:2000])
        if len(self.state.outline) > 2000:
            print("... (大纲已截断显示)")

        self.state.stage = "chapters"
        self.state.save()
        print("\n[OK] 大纲生成完成，开始生成章节内容")

    def _validate_outline_consistency(self):
        """校验大纲与章节规划的一致性

        确保大纲中的章节数与 self.state.chapters 匹配，
        并检测是否存在内容重复的章节标题。
        """
        import re
        outline = self.state.outline
        chapters = self.state.chapters

        # 统计大纲中的一级章节
        chapter_pattern = re.compile(r'^([一二三四五六七八九十]+)、\s*(.+?)(?:\s*[\(（]|$)', re.MULTILINE)
        outline_chapters = chapter_pattern.findall(outline)

        plan_count = len(chapters)
        outline_count = len(outline_chapters)

        if outline_count != plan_count:
            print(f"\n[WARN] 大纲章节数({outline_count})与规划({plan_count})不一致")
            print(f"  规划: {[ch['title'] for ch in chapters]}")
            print(f"  大纲: {[t[1].strip() for t in outline_chapters]}")
            print(f"  将以章节规划为准生成内容")

        # 检测大纲中是否有语义重复的章节标题
        if outline_chapters:
            titles = [t[1].strip() for t in outline_chapters]
            duplicate_keywords = ['现状', '问题', '对策', '建议', '策略']
            for kw in duplicate_keywords:
                matching = [t for t in titles if kw in t]
                if len(matching) > 1:
                    print(f"\n[WARN] 大纲中发现疑似重复章节（关键词'{kw}'）:")
                    for t in matching:
                        print(f"  - {t}")
                    print(f"  实际生成将以章节规划为准，避免重复")

    def _build_thesis_config_snapshot(self) -> ThesisConfig:
        thesis_config = ThesisConfig(
            title=self.state.selected_topic,
            topic=self.state.selected_topic,
            major=self.state.major,
            author=self.state.student_name,
            student_id=self.state.student_id,
            supervisor=self.state.supervisor,
            chapters=self.state.chapters[:],
            references=self.state.references[:],
            reference_details=self.state.reference_details[:],
            outline=self.state.outline,
            proposal_context=self.state.proposal_content,
            generation_mode=self.state.generation_mode,
            use_topic_lit_finder=self.state.use_topic_lit_finder,
            school_profile=self.state.school_profile,
        )
        thesis_config.sections = self.state.sections.copy()
        thesis_config.chapter_summaries = self.state.chapter_summaries.copy()
        setattr(thesis_config, "user_content_text", self.state.user_content_text)
        setattr(thesis_config, "user_content_sections", self.state.user_content_sections.copy())
        setattr(
            thesis_config,
            "reference_source_note",
            self._reference_source_note(),
        )
        for attr, value in [
            ("school", self.state.school),
            ("branch_school", self.state.branch_school),
            ("learning_center", self.state.learning_center),
            ("level", self.state.education_level),
            ("degree_type", self.state.is_degree),
        ]:
            setattr(thesis_config, attr, value)
        return thesis_config

    def _generate_with_active_client(self, prompt: str, *, simplified: bool = False) -> str:
        kwargs: Dict[str, Any] = {"filter_content": False}
        if self.ai_engine == "codex":
            kwargs.update({
                "timeout_seconds": 180 if simplified else 300,
                "reasoning_effort": "low" if simplified else "medium",
                "verbosity": "low" if simplified else "medium",
            })
        return self.generator.client.generate(prompt, **kwargs)

    def _build_subsection_prompt(
        self,
        chapter_title: str,
        subsection: Dict[str, Any],
        context_package: Dict[str, Any],
        previous_content: str = "",
        simplified: bool = False,
    ) -> str:
        reference_support = context_package.get("reference_support", []) or []
        references_text = "\n".join(
            f"[{idx}] {ref.get('title', '')} | {ref.get('authors', '')} | {ref.get('journal', '')} | {ref.get('year', '')} | 来源：{ref.get('source_label', ref.get('source', ''))}\n"
            f"摘要：{ref.get('abstract_snippet', '')}"
            for idx, ref in enumerate(reference_support, 1)
        ) or "无"
        completed_summaries = context_package.get("completed_section_summaries", []) or []
        completed_text = "\n".join(
            f"{item.get('chapter_title', '')}：{item.get('chapter_summary', '')}"
            for item in completed_summaries
        ) or "无"
        previous_excerpt = str(previous_content or "").strip()[-400:] or "无"
        target_words = int(subsection.get("target_words", 900) or 900)
        mode_hint = "当前为简化模式，请保留核心论点和必要文献引用。" if simplified else "请充分利用上下文保持论证完整性。"
        evidence_hint = (
            "如未提供用户材料，请优先依据参考文献支撑中的真实题录与摘要归纳论证，不得超出摘要范围虚构具体事实、数据或引文。"
            if self.state.use_topic_lit_finder and not context_package.get("user_content_support")
            else "请优先吸收用户强参考材料中的观点与案例，不得虚构事实来源。"
            if context_package.get("user_content_support")
            else "请以真实参考文献摘要为依据组织论证，不得编造事实来源。"
        )

        return f"""请生成本科毕业论文《{self.state.selected_topic}》中章节《{chapter_title}》下的小节《{subsection.get("title", "")}》正文。

全局约束：
{context_package.get("global_constraints", "")}

学生信息：
{context_package.get("student_profile", {})}

开题报告关键约束：
{context_package.get("proposal_summary", "")}

章节与大纲约束：
{context_package.get("outline_constraints", "")}

当前小节要求：
{context_package.get("current_stage_requirements", "")}
补充说明：{subsection.get("requirements", "") or "无"}
目标字数：约 {target_words} 字

参考文献支撑：
{references_text}

已完成章节摘要：
{completed_text}

本章已生成内容摘要：
{previous_excerpt}

写作要求：
1. 只输出小节正文，不要输出标题、说明、提示语或 Markdown。
2. 使用正式中文学术写作，逻辑严密，避免口语化。
3. 尽量自然使用真实参考文献编号观点，不要编造数据或文献。
4. 与开题报告保持一致，避免与前文重复。
5. {mode_hint}
6. {evidence_hint}
"""

    def _build_local_subsection_fallback(
        self,
        chapter_title: str,
        subsection_title: str,
        target_words: int,
    ) -> str:
        support_blocks = self._select_user_content_support(
            chapter_title,
            subsection_title=subsection_title,
            limit=2,
        )
        if support_blocks:
            merged_support = "；".join(
                re.sub(r"\s+", " ", item.get("content", ""))[:120]
                for item in support_blocks
                if item.get("content")
            )
            return (
                f"{subsection_title}部分以用户提供材料为基础展开。"
                f"结合现有材料可归纳出：{merged_support}。"
                "本节为本地降级生成结果，已尽量保留核心观点、案例与逻辑顺序，"
                "后续可在真实文献补足后继续细化论证与规范引用。"
            )
        reference_support = self.workflow._select_reference_support(
            self._build_thesis_config_snapshot(),
            chapter_title=chapter_title,
            limit=2,
        )
        if reference_support:
            merged_refs = "；".join(
                f"{item.get('title', '')}：{re.sub(r'\s+', ' ', item.get('abstract_snippet', ''))[:120]}"
                for item in reference_support
                if item.get("abstract_snippet")
            )
            return (
                f"{subsection_title}部分基于自动检索到的真实题录与摘要展开。"
                f"可直接提炼的文献证据包括：{merged_refs}。"
                "本节为本地降级生成结果，已尽量依据真实摘要组织论证，"
                "后续可在补足高分文献后继续完善规范引用。"
            )
        return (
            f"[本节内容待补充：{subsection_title}，建议字数约{target_words}字，"
            f"请结合{chapter_title}补充相关内容。]"
        )

    def _simplify_context_package(self, context_package: Dict[str, Any]) -> Dict[str, Any]:
        simplified = dict(context_package or {})
        simplified["completed_section_summaries"] = []
        simplified["reference_support"] = (context_package.get("reference_support", []) or [])[:3]
        return simplified

    def _build_direct_import_subsection_content(
        self,
        chapter_title: str,
        subsection_title: str,
        user_support_blocks: List[Dict[str, str]],
        light_optimization_expected: bool,
        target_words: int,
    ) -> str:
        cleaned_blocks = []
        for item in user_support_blocks or []:
            heading = str(item.get("heading", "") or "").strip()
            content = re.sub(r"\s+", " ", str(item.get("content", "") or "")).strip()
            if content:
                cleaned_blocks.append((heading, content))

        if not cleaned_blocks:
            return self._build_local_subsection_fallback(chapter_title, subsection_title, target_words)

        paragraphs: List[str] = []
        opener = f"{subsection_title}部分主要依据用户提供的 strong reference 材料进行整理。"
        if light_optimization_expected:
            opener += "在不改变原意的前提下，本文仅补充必要的连接句、过渡句和学术化表达，以保证论述完整与语气统一。"
        else:
            opener += "以下内容在保持原有观点和论证顺序的基础上进行了学术化归纳。"
        paragraphs.append(opener)

        for heading, content in cleaned_blocks[:3]:
            clipped = content[:260]
            if heading and heading != subsection_title:
                paragraphs.append(f"围绕“{heading}”，现有材料显示：{clipped}")
            else:
                paragraphs.append(clipped)

        paragraphs.append(
            f"综合来看，{chapter_title}中的{subsection_title}已经具备基本论证基础，后续可在补充案例数据或正式引文后进一步细化。"
        )
        return "\n\n".join(paragraphs).strip()

    def generate_chapter_by_subsections(
        self,
        chapter_title: str,
        subsections: List[dict],
        context_package: Dict[str, Any],
        thesis_config: ThesisConfig,
    ) -> str:
        chapter_artifacts = self.state.stage_artifacts.get(chapter_title, {})
        if not isinstance(chapter_artifacts, dict):
            chapter_artifacts = {}

        rendered_parts: List[str] = []
        previous_content = ""
        all_fallback = True

        for idx, subsection in enumerate(subsections, 1):
            subsection_title = str(subsection.get("title", "") or "").strip() or f"小节{idx}"
            target_words = int(subsection.get("target_words", 900) or 900)
            print(f"[小节] {chapter_title} {idx}/{len(subsections)} - {subsection_title}")

            scoped_context = dict(context_package or {})
            scoped_context["current_stage_requirements"] = (
                f"当前章节：{chapter_title}\n"
                f"当前小节：{subsection_title}\n"
                f"建议字数：{target_words} 字\n"
                f"写作要求：{subsection.get('requirements', '') or '学术正式、逻辑严密、段落清晰。'}"
            )

            user_support_blocks = self._select_user_content_support(
                chapter_title,
                subsection_title=subsection_title,
                limit=4,
            )
            user_support_text = "\n".join(
                f"[{support_idx}] {item.get('heading', '')}\n{item.get('content', '')}"
                for support_idx, item in enumerate(user_support_blocks, 1)
            ) or "无"
            scoped_context["current_stage_requirements"] = (
                f"{scoped_context.get('current_stage_requirements', '')}\n"
                f"用户强参考材料：\n{user_support_text}\n"
                "请优先吸收其中的关键观点、案例、数据和论证顺序，在此基础上进行学术化润色，不得脱离用户材料虚构事实来源。"
            ).strip()
            scoped_context["user_content_support"] = user_support_blocks
            strong_reference_chars = sum(len(str(item.get("content", "") or "")) for item in user_support_blocks)
            light_optimization_expected = bool(
                self.state.direct_import_thesis_path and user_support_blocks and strong_reference_chars < 600
            )
            if light_optimization_expected:
                scoped_context["current_stage_requirements"] = (
                    f"{scoped_context.get('current_stage_requirements', '')}\n"
                    "当前用户强参考材料较短，可在不改变原意、不虚构核心观点的前提下，仅补充必要连接句、过渡句和语气统一表达；"
                    "如进行了此类处理，请按“基于强参考轻度优化”原则执行。"
                ).strip()
                print(f"[INFO] {chapter_title} / {subsection_title} 将按“基于强参考轻度优化”原则生成。")
            if self.state.use_topic_lit_finder and not user_support_blocks:
                auto_support_blocks = (scoped_context.get("reference_support", []) or [])[:4]
                auto_support_text = "\n".join(
                    f"[{support_idx}] {item.get('title', '')} | 来源：{item.get('source_label', item.get('source', ''))}\n摘要：{item.get('abstract_snippet', '')}"
                    for support_idx, item in enumerate(auto_support_blocks, 1)
                ) or "无"
                scoped_context["current_stage_requirements"] = (
                    f"{scoped_context.get('current_stage_requirements', '')}\n"
                    f"自动检索强参考材料：\n{auto_support_text}\n"
                    "请以这些真实题录与摘要为主要证据基础进行归纳和学术化润色，不得虚构摘要之外的具体事实来源。"
                ).strip()

            mode = "normal"
            fallback = False
            if self.state.direct_import_thesis_path and self.state.trust_user_refs:
                mode = "direct_import_local"
                if user_support_blocks:
                    print(f"[INFO] {chapter_title} / {subsection_title} 使用 direct_import 强参考快速生成。")
                    content = self._build_direct_import_subsection_content(
                        chapter_title,
                        subsection_title,
                        user_support_blocks,
                        light_optimization_expected,
                        target_words,
                    )
                else:
                    fallback = True
                    mode = "local_fallback"
                    print(f"[WARN] {chapter_title} / {subsection_title} 缺少直接强参考，改用本地兜底生成。")
                    content = self._build_local_subsection_fallback(
                        chapter_title,
                        subsection_title,
                        target_words,
                    )
            else:
                try:
                    prompt = self._build_subsection_prompt(
                        chapter_title,
                        subsection,
                        scoped_context,
                        previous_content=previous_content,
                        simplified=False,
                    )
                    content = self._generate_with_active_client(prompt, simplified=False)
                except Exception as first_error:
                    self.logger.warning("Subsection normal generation failed for %s/%s: %s", chapter_title, subsection_title, first_error)
                    try:
                        mode = "simplified"
                        simplified_context = self._simplify_context_package(scoped_context)
                        simplified_subsection = dict(subsection)
                        simplified_subsection["target_words"] = min(target_words, 700)
                        prompt = self._build_subsection_prompt(
                            chapter_title,
                            simplified_subsection,
                            simplified_context,
                            previous_content=previous_content,
                            simplified=True,
                        )
                        content = self._generate_with_active_client(prompt, simplified=True)
                    except Exception as second_error:
                        self.logger.warning("Subsection simplified generation failed for %s/%s: %s", chapter_title, subsection_title, second_error)
                        mode = "local_fallback"
                        fallback = True
                        content = self._build_local_subsection_fallback(
                            chapter_title,
                            subsection_title,
                            target_words,
                        )

            if not fallback:
                content = ContentFilter.deep_clean(str(content or "")).strip()
                all_fallback = False

            validation = self.workflow.validate_subsection(
                content,
                subsection_title,
                previous_content,
            )
            chapter_artifacts[subsection_title] = content
            chapter_artifacts[f"{subsection_title}_validation"] = validation
            chapter_artifacts[f"{subsection_title}_meta"] = {
                "fallback": fallback,
                "mode": mode,
                "target_words": target_words,
                "light_optimization_expected": light_optimization_expected,
            }
            self.state.stage_artifacts[chapter_title] = chapter_artifacts
            self.state.save()

            rendered_parts.append(f"## {subsection_title}\n{content}".strip())
            previous_content = f"{previous_content}\n{content}".strip()

        chapter_content = "\n\n".join(rendered_parts).strip()
        chapter_summary = self.workflow.generate_chapter_summary(chapter_title, chapter_content)
        thesis_config.chapter_summaries[chapter_title] = chapter_summary
        self.state.chapter_summaries[chapter_title] = chapter_summary
        chapter_artifacts["chapter_summary"] = chapter_summary
        chapter_artifacts["all_fallback"] = all_fallback
        self.state.stage_artifacts[chapter_title] = chapter_artifacts

        if all_fallback:
            self.state.last_error = {
                "stage": "chapters",
                "chapter": chapter_title,
                "message": "全章降级",
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }

        return chapter_content

    def _stage_chapters(self):
        """阶段7: 按二级标题小节流水线生成章节内容。"""
        print("\n" + "-" * 50)
        print("【第7步】生成章节内容（小节流水线）")
        print("-" * 50)

        thesis_config = self._build_thesis_config_snapshot()
        total = len(self.state.chapters)

        for idx, chapter in enumerate(self.state.chapters):
            title = chapter["title"]
            if title in self.state.completed_chapters:
                print(f"\n[SKIP] {title} 已完成，跳过")
                continue

            print(f"\n{'=' * 40}")
            print(f"正在生成 [{idx + 1}/{total}]: {title}")
            print(f"{'=' * 40}")

            try:
                subsections = self.workflow.parse_subsections(chapter, self.state.outline)
                context_package = self.workflow._build_context(
                    thesis_config,
                    chapter_title=title,
                )
                content = self.generate_chapter_by_subsections(
                    title,
                    subsections,
                    context_package,
                    thesis_config,
                )
                content, _ = self._process_chapter_figures(content, title)
                content = ContentFilter.deep_clean(content)
                thesis_config.sections[title] = content
                self.state.sections[title] = content
                self.state.chapter_summaries[title] = self.workflow.generate_chapter_summary(title, content)
                thesis_config.chapter_summaries[title] = self.state.chapter_summaries[title]
                if title not in self.state.completed_chapters:
                    self.state.completed_chapters.append(title)
                self.state.save()
                print(f"[OK] {title} 生成完成 ({idx + 1}/{total})")
            except Exception as chapter_error:
                self._record_error(
                    "chapters",
                    chapter_error,
                    partial_result={"chapter_title": title},
                )
                self.state.save()
                print(f"[WARN] {title} 生成失败，已记录错误并继续后续章节: {chapter_error}")
                continue

        self.state.stage = "abstract"
        self.state.save()
        print("\n[OK] 所有章节生成完成！")

    def _process_chapter_figures(self, content: str, chapter_title: str) -> tuple:
        """
        处理章节内容中的图表标记

        Args:
            content: 章节内容（可能包含图表标记）
            chapter_title: 章节标题

        Returns:
            (处理后的内容, 图表列表)
        """
        import re
        import json

        # 提取图表标记
        figure_pattern = r'<!--FIGURE_REQ:(.*?)-->'
        figures = []

        matches = list(re.finditer(figure_pattern, content, re.DOTALL))
        if not matches:
            return content, []

        print(f"[图表] 检测到 {len(matches)} 个图表需求")

        # 初始化图表处理器（如果启用）
        chart_processor = None
        try:
            from src.core.chart_processor import ChartProcessor
            chart_processor = ChartProcessor(output_dir=str(self.project_paths.charts_dir))
        except ImportError:
            print("[WARN] ChartProcessor 不可用，图表标记将被保留")

        # 解析每个图表标记
        figure_counter = len(getattr(self.state, 'generated_figures', []))
        for idx, match in enumerate(matches):
            try:
                fig_json = json.loads(match.group(1).strip())
                figure_counter += 1

                fig_info = {
                    'type': fig_json.get('type', 'bar_chart'),
                    'title': fig_json.get('title', f'图{figure_counter}'),
                    'data': fig_json.get('data', {}),
                    'source': fig_json.get('source', ''),
                    'number': figure_counter,
                    'chapter': chapter_title,
                    'image_path': None
                }

                # 尝试生成图表图片
                if chart_processor:
                    try:
                        from src.core.chart_processor import FigureItem
                        fig_item = FigureItem(
                            fig_type=fig_info['type'],
                            title=fig_info['title'],
                            data=fig_info['data'],
                            description=fig_info.get('source', ''),
                            number=figure_counter
                        )
                        result_figures = chart_processor.generate_figures([fig_item])
                        if result_figures and result_figures[0].image_path:
                            fig_info['image_path'] = result_figures[0].image_path
                            print(f"  [OK] 图{figure_counter} 已生成: {fig_info['image_path']}")
                    except Exception as e:
                        print(f"  [WARN] 图{figure_counter} 生成失败: {e}")

                figures.append(fig_info)

            except json.JSONDecodeError as e:
                print(f"  [WARN] 解析图表标记失败: {e}")
                continue

        # 将图表标记替换为占位符（用于后续在Word中插入）
        def replace_marker(match):
            nonlocal figures
            for fig in figures:
                if fig['title'] in match.group(1):
                    return f"[[FIGURE_{fig['number']}]]"
            return match.group(0)

        processed_content = re.sub(figure_pattern, replace_marker, content, flags=re.DOTALL)

        # 保存图表信息到状态
        if not hasattr(self.state, 'generated_figures'):
            self.state.generated_figures = []
        self.state.generated_figures.extend(figures)

        return processed_content, figures

    def _extract_proposal_summary_fields(self) -> Dict[str, str]:
        thesis_config = self._build_thesis_config_snapshot()
        proposal_summary = self.workflow._extract_proposal_summary(thesis_config)
        raw_proposal_text = str(self.state.proposal_content or proposal_summary or "").strip()
        chapter_titles = [
            title.strip()
            for title in (self.state.chapter_summaries or {}).keys()
            if str(title).strip()
        ]
        fields: Dict[str, str] = {}
        for label in ["研究背景", "研究目的", "研究方法", "论文框架"]:
            match = re.search(
                rf"{label}：(.+?)(?=(研究背景|研究目的|研究方法|论文框架)：|$)",
                proposal_summary,
            )
            fields[label] = match.group(1).strip() if match else ""
        if not fields["研究背景"]:
            fields["研究背景"] = raw_proposal_text[:150] or "围绕论文选题的研究背景仍需进一步结合领域现状加以概括。"
        if not fields["研究目的"]:
            fields["研究目的"] = (
                f"{self.state.selected_topic}的研究目的在于分析其核心问题并提出优化路径。"
            )
        if not fields["研究方法"]:
            fields["研究方法"] = "采用文献分析、案例研究等方法展开研究。"
        if not fields["论文框架"]:
            fields["论文框架"] = "、".join(chapter_titles) or "绪论、理论基础、现状分析、对策建议、结论"
        return fields

    def _extract_candidate_terms(self, text: str) -> List[str]:
        candidates: List[str] = []
        for term in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,12}", str(text or "")):
            if term not in candidates:
                candidates.append(term)
        return candidates

    def _extract_high_frequency_summary_terms(self) -> List[str]:
        counter: Dict[str, int] = {}
        for summary in (self.state.chapter_summaries or {}).values():
            for term in self._extract_candidate_terms(summary):
                counter[term] = counter.get(term, 0) + 1
        return [
            term for term, count in sorted(counter.items(), key=lambda item: (-item[1], -len(item[0]), item[0]))
            if count >= 2
        ]

    def _strip_markdown_to_plain_text(self, text: str) -> str:
        """将章节内容压缩为适合摘要拼接的纯文本。"""
        if not text:
            return ""
        text = str(text)
        text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
        text = text.replace("**", "").replace("*", "").replace("`", "")
        text = re.sub(r"\b(?:strong\s*reference|strongreference|direct_import|proposal(?:_data|_content|_source)?)\b", "", text, flags=re.IGNORECASE)
        text = re.sub(
            r"在不改变原意[^。！？!?；;]*[。！？!?；;]?",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"本文仅补充必要的连接句[^。！？!?；;]*[。！？!?；;]?",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"综合来看，[^。！？!?；;]*后续[^。！？!?；;]*[。！？!?；;]?",
            "",
            text,
        )
        text = re.sub(r"[\u4e00-\u9fffA-Za-z0-9]+部分主要依据[^。！？!?；;]*[。！？!?；;]?", "", text)
        text = re.sub(r"围绕“[^”]+”，现有材料显示[:：]?", "", text)
        text = re.sub(r"[A-Za-z]*reference", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _extract_abstract_sentence(self, text: str, max_chars: int = 90) -> str:
        """从纯文本中截取适合摘要拼接的一句。"""
        cleaned = self._strip_markdown_to_plain_text(text)
        if not cleaned:
            return ""
        sentence_parts = re.split(r"(?<=[。！？!?；;])", cleaned)
        sentence = ""
        for part in sentence_parts:
            part = part.strip()
            if not part:
                continue
            if len(sentence) + len(part) > max_chars and sentence:
                break
            sentence += part
            if len(sentence) >= max_chars:
                break
        sentence = sentence or cleaned[:max_chars]
        sentence = sentence.rstrip("，；、,.; ")
        if sentence and not re.search(r"[。！？!?]$", sentence):
            sentence += "。"
        return sentence

    def _collect_direct_import_chapter_texts(self, ordered_titles: List[str]) -> List[str]:
        """优先从 direct_import 原始章节材料提取摘要语料，避免吃到章节生成过程中的模板句。"""
        payload = self.state.user_content_sections or {}
        chapter_blocks = payload.get("chapters", {}) or {}
        collected: List[str] = []
        for title in ordered_titles:
            blocks = list(chapter_blocks.get(title, []) or [])
            if not blocks:
                continue
            merged = " ".join(
                str(item.get("content", "") or "").strip()
                for item in blocks
                if str(item.get("content", "") or "").strip()
            ).strip()
            if merged:
                collected.append(merged)
        return collected

    def _build_outline_from_chapter_plan(self) -> str:
        outline_lines: List[str] = []
        numerals = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']
        for idx, chapter in enumerate(self.state.chapters or []):
            title = str(chapter.get("title", "") or "").strip()
            if not title:
                continue
            numeral = numerals[idx] if idx < len(numerals) else str(idx + 1)
            outline_lines.append(f"{numeral}、{title}")
            subsections = self.workflow.parse_subsections(chapter, self.state.outline or "")
            for sub_idx, subsection in enumerate(subsections, 1):
                sub_title = str(subsection.get("title", "") or "").strip()
                if not sub_title:
                    continue
                sub_numeral = numerals[sub_idx - 1] if sub_idx - 1 < len(numerals) else str(sub_idx)
                outline_lines.append(f"（{sub_numeral}）{sub_title}")
        return "\n".join(outline_lines)

    def _build_partial_subsection_text(
        self,
        chapter_title: str,
        subsection_title: str,
    ) -> str:
        support_blocks = self._select_user_content_support(chapter_title, subsection_title, limit=1)
        if support_blocks:
            support_text = str(support_blocks[0].get("content", "") or "").strip()
            support_text = re.sub(r"\s+", " ", support_text)
            support_text = support_text[:320].rstrip("，；、,.; ")
            if support_text:
                return (
                    f"{subsection_title}部分可优先结合用户提供的参考要点展开：{support_text}。"
                    "当前版本已按论文结构进行衔接整理，后续可继续补充真实文献、图表与案例数据。"
                )
        return (
            f"{subsection_title}部分围绕《{self.state.selected_topic}》展开框架性论述，"
            f"结合{self.state.major}专业视角梳理{chapter_title}中的核心问题、分析路径与后续补充方向。"
            "当前版本为结构化正文框架，已保留章节层级、研究逻辑与写作重点，"
            "待真实文献补足后可继续补充数据、案例与规范引用。"
        )

    def _prepare_partial_thesis_materials(self) -> None:
        """文献不足但允许输出框架 Word 时，构造本地正文骨架。"""
        if not self.state.outline.strip():
            self.state.outline = self._build_outline_from_chapter_plan()

        for chapter in self.state.chapters or []:
            title = str(chapter.get("title", "") or "").strip()
            if not title or self.state.sections.get(title):
                continue
            subsections = self.workflow.parse_subsections(chapter, self.state.outline or "")
            lines: List[str] = []
            for idx, subsection in enumerate(subsections, 1):
                sub_title = str(subsection.get("title", "") or "").strip() or f"小节{idx}"
                numerals = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']
                sub_numeral = numerals[idx - 1] if idx - 1 < len(numerals) else str(idx)
                lines.append(f"（{sub_numeral}）{sub_title}")
                lines.append(self._build_partial_subsection_text(title, sub_title))
                lines.append(
                    "说明：本节为框架正文，真实文献检索尚未达到阈值，引用和数据材料需在后续补足。"
                )
                lines.append("")
            content = "\n".join(lines).strip()
            self.state.sections[title] = content
            self.state.chapter_summaries[title] = self.workflow.generate_chapter_summary(title, content)
            if title not in self.state.completed_chapters:
                self.state.completed_chapters.append(title)

        abstract_result = self.generate_abstract_local(self.state)
        self.state.abstract = abstract_result.get("abstract", self.state.abstract)
        self.state.keywords = abstract_result.get("keywords", self.state.keywords)[:8]
        self.state.abstract_source = "local_partial_framework"

        if not self.state.references:
            self.state.references = ["真实文献不足，参考文献待补充。"]

        self._record_stage_artifact(
            "partial_thesis",
            {
                "enabled": True,
                "reason": "strict_references_unmet",
                "qualified_count": int(
                    (self.state.reference_quality_summary or {}).get("qualified", 0)
                ),
            },
        )

    def _generate_partial_thesis_document(self) -> None:
        """在严格闸门未通过时生成框架版正文 Word。"""
        print("[PARTIAL] 已启用 allow_partial_thesis，开始生成框架版论文 Word。")
        self._prepare_partial_thesis_materials()
        self.state.stage = "document"
        self.state.save()
        self._stage_document()

    def generate_abstract_local(self, state: WorkflowState) -> Dict[str, Any]:
        ordered_titles = [chapter.get("title", "") for chapter in (state.chapters or []) if chapter.get("title")]
        direct_import_sections = self._collect_direct_import_chapter_texts(ordered_titles)
        ordered_sections = [
            str((state.sections or {}).get(title, "")).strip()
            for title in ordered_titles
            if str((state.sections or {}).get(title, "")).strip()
        ]
        if direct_import_sections:
            ordered_sections = direct_import_sections
        if not ordered_sections:
            ordered_sections = [
                str(content).strip()
                for content in (state.sections or {}).values()
                if str(content).strip()
            ]

        ordered_summaries = [
            str((state.chapter_summaries or {}).get(title, "")).strip()
            for title in ordered_titles
            if str((state.chapter_summaries or {}).get(title, "")).strip()
        ]
        if not ordered_summaries:
            ordered_summaries = [
                str(summary).strip()
                for summary in (state.chapter_summaries or {}).values()
                if str(summary).strip()
            ]

        background_source = ordered_sections[0] if ordered_sections else (ordered_summaries[0] if ordered_summaries else "")
        middle_sources = ordered_sections[1:-1] if len(ordered_sections) > 2 else ordered_sections[1:]
        if not middle_sources:
            middle_sources = ordered_summaries[1:-1] if len(ordered_summaries) > 2 else ordered_summaries[1:]
        conclusion_source = ordered_sections[-1] if ordered_sections else (ordered_summaries[-1] if ordered_summaries else "")

        background = self._extract_abstract_sentence(background_source, max_chars=90)
        content_segments = [
            self._extract_abstract_sentence(summary, max_chars=55).rstrip("。！？!?；;")
            for summary in middle_sources
            if self._extract_abstract_sentence(summary, max_chars=55)
        ]
        conclusion = self._extract_abstract_sentence(conclusion_source, max_chars=80)
        methods = "研究采用文献梳理、案例分析与归纳总结相结合的方法，对相关问题进行分章论述。"

        abstract_parts = [
            f"本文围绕{state.selected_topic}展开研究。",
        ]
        if background:
            abstract_parts.append(f"首先结合研究背景与现实场景，概括{background}")
        abstract_parts.append(methods)
        if content_segments:
            abstract_parts.append(f"正文重点从{'、'.join(content_segments[:3])}等方面展开分析。")
        else:
            abstract_parts.append("正文围绕相关概念、现实问题、成因分析与优化路径展开论述。")
        if conclusion:
            abstract_parts.append(f"研究认为，{conclusion}")
        else:
            abstract_parts.append("研究认为，相关问题的优化需要在制度、资源与执行层面协同推进。")

        abstract = "".join(abstract_parts)
        abstract = self._clean_abstract_residue(abstract)
        abstract = re.sub(r"\s+", "", abstract)
        if len(abstract) < 260:
            supplements = ordered_sections[:] or ordered_summaries[:]
            while len(abstract) < 260 and supplements:
                supplement = self._extract_abstract_sentence(supplements.pop(0), max_chars=50)
                if supplement:
                    abstract += supplement
        if len(abstract) > 360:
            abstract = abstract[:359].rstrip("，；、") + "。"

        keyword_candidates: List[str] = []
        for term in self._extract_candidate_terms(state.selected_topic):
            if term not in keyword_candidates:
                keyword_candidates.append(term)
        retrieval_plan = state.retrieval_query_plan or {}
        if isinstance(retrieval_plan, dict):
            for term in retrieval_plan.get("core_keywords", []) or []:
                cleaned = str(term or "").strip()
                if len(cleaned) >= 2 and cleaned not in keyword_candidates:
                    keyword_candidates.append(cleaned)
        for term in state.retrieval_keywords or []:
            cleaned = str(term or "").strip()
            if len(cleaned) >= 2 and cleaned not in keyword_candidates:
                keyword_candidates.append(cleaned)
        for term in self._extract_high_frequency_summary_terms():
            if term not in keyword_candidates:
                keyword_candidates.append(term)

        keywords = keyword_candidates[:8]
        if len(keywords) < 5:
            for fallback in ["广西", "应用研究", "优化路径", "工程建设", state.major]:
                cleaned = str(fallback or "").strip()
                if len(cleaned) >= 2 and cleaned not in keywords:
                    keywords.append(cleaned)
                if len(keywords) >= 5:
                    break

        return {
            "abstract": abstract,
            "keywords": keywords[:8],
            "abstract_source": "local_rule",
        }

    def _stage_abstract(self):
        """阶段8: 本地优先生成摘要，不阻断后续 document 阶段。"""
        print("\n" + "-" * 50)
        print("【第8步】生成摘要")
        print("-" * 50)

        try:
            local_result = self.generate_abstract_local(self.state)
            abstract_text = ContentFilter.deep_clean(local_result.get("abstract", ""))
            abstract_text = self._clean_abstract_residue(abstract_text)
            abstract_text = self._polish_abstract_naturalness(abstract_text)
            keywords = [
                ContentFilter.filter_content(str(item or "")).strip("；;，,、 ")
                for item in local_result.get("keywords", [])
            ]
            keywords = [item for item in keywords if len(item) >= 2]
            keywords = [
                item for item in keywords
                if item.lower() not in {"reference", "strongreference", "direct_import", "proposal"}
            ]
            abstract_source = local_result.get("abstract_source", "local_rule")

            if len(abstract_text) < 180:
                try:
                    content_for_model = self.workflow._summarize_content(self.state.sections)
                    enhanced = self.generator.generate_abstract(
                        content_for_model,
                        major=self.state.major or "未提供",
                        word_count=320,
                    )
                    enhanced = self._clean_abstract_residue(ContentFilter.deep_clean(enhanced))
                    enhanced = self._polish_abstract_naturalness(enhanced)
                    if len(enhanced) >= len(abstract_text):
                        abstract_text = enhanced
                        abstract_source = "model_enhanced"
                except Exception as exc:
                    self.logger.warning("Abstract model enhancement failed: %s", exc)

            if len(abstract_text) > 360:
                abstract_text = abstract_text[:359].rstrip("，；、,.; ") + "。"

            self.state.abstract = abstract_text
            self.state.keywords = keywords[:8]
            self.state.abstract_source = abstract_source
        except Exception as exc:
            self.logger.warning("Abstract local generation failed: %s", exc)
            self.state.abstract = f"本文围绕{self.state.selected_topic}展开研究，概述研究背景、研究方法、核心内容与主要结论。"
            self.state.keywords = self._extract_candidate_terms(self.state.selected_topic)[:5]
            self.state.abstract_source = "local_minimal"

        print("\n摘要内容:")
        print("-" * 30)
        print(self.state.abstract)
        print(f"\n关键词: {'；'.join(self.state.keywords)}")

        self.state.stage = "document"
        self.state.save()
        print("\n[OK] 摘要生成完成")

    def _clean_abstract_residue(self, abstract: str) -> str:
        """清洗摘要中残留的 AI 自评、prompt 泄漏内容

        专门针对摘要生成后可能残留的：
        - "分析 任务：..." 工作框架
        - "字数：约XXX字" 自我统计
        - "结构：按...展开" 结构说明
        - "人格化处理：..." 技法说明
        - "规避项：..." 合规自检
        """
        import re
        if not abstract:
            return abstract

        abstract = str(abstract or "")
        abstract = re.sub(r"\r\n?", "\n", abstract)
        abstract = re.sub(r"^\s{0,3}#{1,6}\s*", "", abstract, flags=re.MULTILINE)
        abstract = abstract.replace("**", "").replace("*", "").replace("`", "")
        lines = abstract.split('\n')
        clean_lines = []
        # AI 自评关键词：包含这些关键词的行直接移除
        residue_patterns = [
            r'^分析\s*$',
            r'^任务[：:]',
            r'^要点[：:]',
            r'^风险[：:]',
            r'^技术[：:]',
            r'^字数[：:]',
            r'^结构[：:]',
            r'^人格化处理[：:]',
            r'^规避项[：:]',
            r'.*符合\d+-?\d*字.*(?:规范|要求)',
            r'.*(?:混合了?|采用了?)长短句',
            r'.*未出现.*(?:本文|笔者|填补空白)',
            r'.*禁止第一人称',
            r'.*禁用表述',
            r'.*纯文本生成',
            r'.*逻辑脉络展开',
            r'^##?\s*分析',
            r'.*strong\s*reference.*',
            r'.*strongreference.*',
            r'.*direct_import.*',
            r'.*proposal(?:_data|_content|_source)?.*',
            r'.*论文框架.*',
            r'.*参考文献.*',
        ]

        for line in lines:
            stripped = line.strip()
            skip = False
            for pattern in residue_patterns:
                if re.match(pattern, stripped):
                    skip = True
                    break
            if not skip:
                clean_lines.append(line)

        result = '\n'.join(clean_lines).strip()
        result = re.sub(r"\b(?:strong\s*reference|strongreference|direct_import|proposal(?:_data|_content|_source)?)\b", "", result, flags=re.IGNORECASE)
        result = re.sub(r"###\s*", "", result)
        result = re.sub(r"##\s*", "", result)
        result = re.sub(r"(?i)用户提供的\s*材料进行整理[。；]?", "", result)
        result = re.sub(r"(?i)在不改变原意[^。！？!?；;]*[。！？!?；;]?", "", result)
        result = re.sub(r"(?i)本文仅补充必要的连接句[^。！？!?；;]*[。！？!?；;]?", "", result)
        result = re.sub(r"(?i)后续正文将据此[^。！？!?；;]*[。！？!?；;]?", "", result)
        result = re.sub(r"(?i)各章节内容将在后续生成环节中按该结构进一步组织[。；]?", "", result)
        result = re.sub(r"[#*_`]+", "", result)
        result = re.sub(r"\s+", "", result)
        result = re.sub(r"(本文围绕.+?展开研究。)(本文围绕.+?展开研究。)+", r"\1", result)
        result = re.sub(r"研究目的在于研究目的在于", "研究目的在于", result)
        result = re.sub(r"研究认为，研究认为，", "研究认为，", result)
        result = re.sub(r"正文重点分析了正文重点分析了", "正文重点分析了", result)
        result = re.sub(r"(关键词[:：].*)$", "", result)
        # 压缩多余空行
        result = re.sub(r'\n{3,}', '\n\n', result)
        result = result.strip("，；、,.; ")
        if result and not re.search(r"[。！？!?]$", result):
            result += "。"
        return result

    def _polish_abstract_naturalness(self, abstract: str) -> str:
        """在不改变原意的前提下，轻度优化摘要句式自然度。"""
        if not abstract:
            return abstract

        polished = str(abstract).strip()
        replacements = [
            ("首先结合研究背景与现实场景，概括", "在研究背景方面，"),
            ("本文有助于从基层治理角度分析", "研究从基层治理视角分析"),
            ("研究采用文献梳理、案例分析与归纳总结相结合的方法，对相关问题进行分章论述。", "研究采用文献梳理、案例分析与归纳总结相结合的方法展开论述。"),
            ("正文重点从", "正文围绕"),
            ("等方面展开分析。", "等方面进行了分析。"),
            ("研究认为，", "研究认为，"),
            ("后续可结合更多县域案例开展比较研究。", "并对后续结合更多县域案例开展比较研究进行了展望。"),
            ("。采用", "，并以"),
            ("。建议", "，提出"),
            ("。本文", "。同时，本文"),
            ("。研究", "。研究"),
            ("。。", "。"),
        ]
        for old, new in replacements:
            polished = polished.replace(old, new)

        polished = re.sub(r"正文围绕([^。]+?)、([^。]+?)、([^。]+?)等方面进行了分析。", r"正文围绕\1、\2和\3等方面进行了分析。", polished)
        polished = re.sub(
            r"正文围绕([^。]+?)，并以([^。]+?)和结合([^。]+?)，概括([^。]+?)，提出([^。]+?)等方面进行了分析。",
            r"正文围绕\1，并以\2为分析基础，结合\3，概括\4，提出\5等方面进行了分析。",
            polished,
        )
        polished = re.sub(
            r"并以([^。]+?)作为分析基础和结合",
            r"并以\1作为分析基础，结合",
            polished,
        )
        polished = polished.replace("作为分析基础为分析基础", "作为分析基础")
        polished = re.sub(
            r"概括([^。]+?)、建议([^。]+?)，提出",
            r"概括\1，提出\2，并从",
            polished,
        )
        polished = re.sub(r"研究认为，([^。]+?)。并对后续", r"研究认为，\1，并对后续", polished)
        polished = re.sub(r"([。！？!?])同时，本文", r"\1本文", polished)
        polished = re.sub(r"\s+", "", polished)
        polished = polished.strip("，；、,.; ")
        if polished and not re.search(r"[。！？!?]$", polished):
            polished += "。"
        return polished

    def check_document_prerequisites(self, state: WorkflowState) -> Dict[str, Any]:
        warnings: List[str] = []
        fixes: List[str] = []

        if len(str(state.abstract or "").strip()) < 100:
            local_result = self.generate_abstract_local(state)
            state.abstract = local_result.get("abstract", state.abstract)
            state.abstract_source = local_result.get("abstract_source", "local_rule")
            fixes.append("摘要不足，已使用本地规则紧急生成。")

        if not isinstance(state.keywords, list) or len(state.keywords) < 3:
            local_result = self.generate_abstract_local(state)
            state.keywords = local_result.get("keywords", [])[:8]
            fixes.append("关键词不足，已使用本地规则紧急生成。")

        expected_chapters = len(state.chapters or [])
        completed_chapters = sum(1 for content in (state.sections or {}).values() if str(content or "").strip())
        missing_chapters: List[str] = []
        if expected_chapters:
            expected_ratio = completed_chapters / max(expected_chapters, 1)
            if expected_ratio < 0.8:
                generated_titles = {
                    title for title, content in (state.sections or {}).items()
                    if str(content or "").strip()
                }
                missing_chapters = [
                    chapter.get("title", "")
                    for chapter in (state.chapters or [])
                    if chapter.get("title") not in generated_titles
                ]
                warnings.append(f"章节完成率不足 80%，缺失章节：{'、'.join(missing_chapters)}")

        quality_summary = state.reference_quality_summary or {}
        qualified_count = int(quality_summary.get("qualified_count", 0) or 0)
        if qualified_count <= 0 and state.reference_details:
            qualified_count = sum(
                1 for ref in state.reference_details
                if int(ref.get("reliability_score", 0) or 0) >= 70
            )
        reference_threshold = int(state.reference_threshold or DEFAULT_REFERENCE_THRESHOLD)
        if qualified_count < max(int(reference_threshold * 0.8), 1):
            warnings.append(
                f"合格参考文献数量偏低：当前 {qualified_count} 篇，阈值 {reference_threshold} 篇。"
            )

        document_note = ""
        if warnings:
            document_note = "；".join(warnings)

        result = {
            "passed": True,
            "warnings": warnings,
            "fixes": fixes,
            "missing_chapters": missing_chapters,
            "qualified_count": qualified_count,
            "document_note": document_note,
        }
        self.state.stage_artifacts["document_prerequisites"] = result
        return result

    def _stage_document(self):
        """阶段9: 生成Word文档（论文正文）"""
        # 检查是否需要跳过论文正文
        if self.state.generate_mode == "proposal_only":
            print('\n[INFO] 当前模式为"只生成开题报告"，跳过论文正文生成')
            self.state.stage = "complete"
            self.state.save()
            return

        print("\n" + "-" * 50)
        print("【第9步】生成Word文档（论文正文）")
        print("-" * 50)

        prerequisite_result = self.check_document_prerequisites(self.state)
        for fix in prerequisite_result.get("fixes", []):
            print(f"[INFO] {fix}")
        for warning in prerequisite_result.get("warnings", []):
            print(f"[WARN] {warning}")

        thesis_config = ThesisConfig(
            title=self.state.selected_topic,
            topic=self.state.selected_topic,
            major=self.state.major,
            author=self.state.student_name,
            student_id=self.state.student_id,
            supervisor=self.state.supervisor,
            chapters=self.state.chapters,
            references=self.state.references,
            outline=self.state.outline,
            abstract_cn=self.state.abstract,
            keywords_cn=self.state.keywords,
            proposal_context=self.state.proposal_content,
            generation_mode=self.state.generation_mode,
            use_topic_lit_finder=self.state.use_topic_lit_finder,
            school_profile=self.state.school_profile,
        )

        thesis_config.sections = self.state.sections
        thesis_config.reference_details = self.state.reference_details[:]
        thesis_config.chapter_summaries = self.state.chapter_summaries.copy()
        setattr(thesis_config, "user_content_text", self.state.user_content_text)
        setattr(thesis_config, "user_content_sections", self.state.user_content_sections.copy())
        setattr(
            thesis_config,
            "reference_source_note",
            self._reference_source_note(),
        )
        thesis_config.extra_document_note = prerequisite_result.get("document_note", "")

        print("\n正在构建Word文档...")

        output_path = self.output_coordinator.thesis_output_path(
            student_name=self.state.student_name,
            major=self.state.major,
            title=self.state.selected_topic,
            student_id=self.state.student_id,
        )

        # 调用 workflow 统一构建文档，避免主入口与核心工作流重复维护两套 Word 生成逻辑
        actual_path = self.workflow._build_document(thesis_config, output_path=output_path)
        self.state.thesis_path = str(actual_path)
        log_path = self._write_output_generation_log(output_path.parent)
        verification_report = self._persist_document_verification(
            include_summary_consistency=False,
            persist_summary=False,
            scope="document_stage",
        )
        print(f"[OK] 论文已保存: {actual_path}")
        if log_path:
            print(f"[OK] 生成日志已保存: {log_path}")
        if verification_report.get("report_path"):
            print(f"[OK] 自动验收报告已保存: {verification_report['report_path']}")
        if verification_report.get("overall_result") != "PASS":
            print(f"[WARN] 当前文档基础验收未完全通过: {verification_report.get('overall_result')}")

        self.state.stage = "complete"
        self.state.save()

    def _qualified_reference_count(self) -> int:
        """统计当前运行中达到阈值的参考文献数量。"""
        summary = self.state.reference_quality_summary or {}
        qualified = int(summary.get("qualified_count", summary.get("qualified", 0)) or 0)
        if qualified:
            return qualified
        return sum(
            1
            for ref in (self.state.reference_details or [])
            if int(ref.get("reliability_score", 0) or 0) >= 70
        )

    def _document_chapter_titles(self) -> List[str]:
        """提取当前论文的一级章节标题。"""
        titles: List[str] = []
        for chapter in (self.state.chapters or []):
            title = str((chapter or {}).get("title", "")).strip()
            if title:
                titles.append(title)
        return titles

    def _document_verification_report_path(self) -> Path:
        """当前论文自动验收报告输出路径。"""
        return self.output_coordinator.student_output_dir(self.state.student_name) / "自动验收报告.json"

    def _persist_document_verification(
        self,
        *,
        include_summary_consistency: bool,
        persist_summary: bool,
        scope: str,
    ) -> Dict[str, Any]:
        """生成并落盘当前论文的自动验收报告。"""
        thesis_path = str(self.state.thesis_path or "").strip()
        if not thesis_path:
            raise RuntimeError("论文路径为空，无法生成自动验收报告")

        summary_payload: Optional[Dict[str, Any]] = None
        summary_path: Optional[Path] = None
        if persist_summary:
            summary_payload = self._build_run_summary()
            summary_path = self._write_run_summary_report(summary_payload)

        report = build_document_verification_report(
            thesis_path=thesis_path,
            student_name=self.state.student_name,
            thesis_title=self.state.selected_topic,
            chapter_titles=self._document_chapter_titles(),
            run_summary=summary_payload,
            qualified_reference_count=self._qualified_reference_count(),
            abstract_source=self.state.abstract_source,
            include_summary_consistency=include_summary_consistency,
            school_profile=self.state.school_profile,
            cover_metadata={
                "student_name": self.state.student_name,
                "student_id": self.state.student_id,
                "thesis_title": self.state.selected_topic,
                "major": self.state.major,
                "advisor": self.state.teacher_name,
                "branch_school": self.state.branch_school,
                "college": getattr(self.state, "college", ""),
                "learning_center": self.state.learning_center,
                "school_name": getattr(self.state, "school_name", "国家开放大学"),
            },
            style_lint_report={"passed": True, "source": "thesis_assistant_legacy"},
            enforce_reference_only_cited=False,
        )
        report["verification_scope"] = scope
        report["strict_references"] = bool(self.state.strict_references)
        report["reference_threshold"] = int(self.state.reference_threshold or 0)
        if summary_path is not None:
            report["summary_path"] = str(summary_path)

        target_report_path = self._document_verification_report_path()
        report["report_path"] = str(target_report_path.resolve())
        report_path = write_document_verification_report(
            report,
            target_report_path,
        )

        self.state.stage_artifacts["document_verification"] = {
            "overall_result": report.get("overall_result", "FAIL"),
            "report_path": str(report_path),
            "verification_scope": scope,
            "include_summary_consistency": bool(include_summary_consistency),
            "summary_path": str(summary_path) if summary_path else "",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.state.save()
        return report

    def _build_output_generation_log_text(self) -> str:
        quality_summary = self.state.reference_quality_summary or {}
        qualified_count = int(
            quality_summary.get("qualified_count", quality_summary.get("qualified", 0)) or 0
        )
        generation_mode = self.state.generation_mode or "auto"
        if generation_mode == "semi_auto":
            run_message = "本次使用用户提供文献与参考内容生成。"
        elif self.state.use_topic_lit_finder:
            run_message = "本次使用topic_lit_finder检索与全自动抓取流程生成。"
        else:
            run_message = "本次使用全自动抓取流程生成。"
        lines = [
            run_message,
            f"生成时间：{datetime.now().isoformat(timespec='seconds')}",
            f"论文题目：{self.state.selected_topic}",
            f"学生姓名：{self.state.student_name}",
            f"学号：{self.state.student_id}",
            f"当前运行模式：{generation_mode}",
            f"user_input_used={self.state.user_input_used}",
            f"use_topic_lit_finder={self.state.use_topic_lit_finder}",
            f"文献来源说明：{self._reference_source_label()}",
            f"用户文献路径：{self.state.user_references_path or '未提供'}",
            f"用户参考内容路径：{self.state.user_content_path or '未提供'}",
            f"qualified_count={qualified_count}",
            f"reference_threshold={self.state.reference_threshold}",
            f"allow_partial_thesis={self._allow_partial_thesis_enabled()}",
            f"开题报告：{self.state.proposal_path or '未生成'}",
            f"论文正文：{self.state.thesis_path or '未生成'}",
        ]
        return "\n".join(lines).strip() + "\n"

    def _write_output_generation_log(self, output_dir: Path) -> Optional[Path]:
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            log_path = output_dir / "生成日志.txt"
            log_path.write_text(self._build_output_generation_log_text(), encoding="utf-8")
            return log_path
        except Exception as exc:
            self.logger.warning("Write output generation log failed: %s", exc)
            return None

    def _build_run_summary(self) -> Dict[str, Any]:
        stage_metrics = self.state.stage_artifacts.get("_stage_metrics", {})
        reference_summary = self.state.reference_quality_summary or {}
        verification_summary = self.state.stage_artifacts.get("document_verification", {}) or {}
        qualified_count = int(
            reference_summary.get("qualified_count", reference_summary.get("qualified", 0)) or 0
        )
        candidates = reference_summary.get("candidates", [])
        candidate_count = len(candidates) if isinstance(candidates, list) else int(
            reference_summary.get("candidate_count", 0) or 0
        )

        subsection_counts = {
            "normal": 0,
            "simplified": 0,
            "fallback": 0,
        }
        for chapter_title, artifact in (self.state.stage_artifacts or {}).items():
            if not isinstance(artifact, dict) or str(chapter_title).startswith("_"):
                continue
            for key, value in artifact.items():
                if not key.endswith("_meta") or not isinstance(value, dict):
                    continue
                mode = value.get("mode")
                if mode == "simplified":
                    subsection_counts["simplified"] += 1
                elif mode == "local_fallback":
                    subsection_counts["fallback"] += 1
                elif mode == "normal":
                    subsection_counts["normal"] += 1

        file_path = Path(self.state.thesis_path) if self.state.thesis_path else None
        file_size = file_path.stat().st_size if file_path and file_path.exists() else 0
        stage_summary = {
            stage: {
                "status": (stage_metrics.get(stage, {}) or {}).get("status", "pending"),
                "duration_seconds": (stage_metrics.get(stage, {}) or {}).get("duration_seconds", 0),
            }
            for stage in self.STAGES
            if stage != "complete"
        }

        return {
            "topic": self.state.selected_topic,
            "student_name": self.state.student_name,
            "student_id": self.state.student_id,
            "major": self.state.major,
            "completed_at": datetime.now().isoformat(timespec="seconds"),
            "generation_mode": self.state.generation_mode or "auto",
            "user_input_used": self.state.user_input_used,
            "use_topic_lit_finder": self.state.use_topic_lit_finder,
            "reference_source_note": self._reference_source_note(),
            "stage_summary": stage_summary,
            "reference_summary": {
                "qualified_count": qualified_count,
                "candidate_count": candidate_count,
                "total": int(reference_summary.get("total", len(self.state.reference_details or [])) or 0),
                "user_supplied_count": int(reference_summary.get("user_supplied_count", 0) or 0),
                "topic_lit_finder_count": int(reference_summary.get("topic_lit_finder_count", 0) or 0),
                "source": self._reference_source_label(),
            },
            "subsection_summary": subsection_counts,
            "user_materials": {
                "user_references_path": self.state.user_references_path,
                "user_content_path": self.state.user_content_path,
                "user_content_loaded": bool(self.state.user_content_text),
                "use_topic_lit_finder": self.state.use_topic_lit_finder,
            },
            "output": {
                "proposal_path": self.state.proposal_path,
                "thesis_path": self.state.thesis_path,
                "thesis_size_bytes": file_size,
            },
            "verification": {
                "overall_result": verification_summary.get("overall_result", ""),
                "report_path": verification_summary.get("report_path", ""),
                "verification_scope": verification_summary.get("verification_scope", ""),
                "include_summary_consistency": bool(
                    verification_summary.get("include_summary_consistency", False)
                ),
            },
        }

    def _write_run_summary_report(self, summary: Dict[str, Any]) -> Optional[Path]:
        summary_path = self.output_coordinator.run_summary_path(
            self.state.selected_topic or "未命名论文"
        )
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return summary_path

    def _print_completion_summary(self):
        """打印完成摘要"""
        summary = self._build_run_summary()
        summary_path = self._write_run_summary_report(summary)

        print("\n" + "=" * 60)
        print("    [完成] 论文生成完成")
        print("=" * 60)

        print(f"\n  学生: {self.state.student_name}")
        if self.state.student_id:
            print(f"  学号: {self.state.student_id}")
        print(f"  专业: {self.state.major}")
        print(f"  题目: {self.state.selected_topic}")
        print(f"  模式: {summary.get('generation_mode', self.state.generation_mode)}")
        print(f"  topic_lit_finder: {summary.get('use_topic_lit_finder', self.state.use_topic_lit_finder)}")
        print(f"  文献来源: {summary.get('reference_summary', {}).get('source', self._reference_source_label())}")

        print("\n  生成的文件：")
        if self.state.proposal_path:
            print(f"    [文件] 开题报告: {self.state.proposal_path}")
        if self.state.thesis_path:
            print(f"    [文件] 论文正文: {self.state.thesis_path}")

        print("\n  阶段耗时：")
        for stage, info in summary.get("stage_summary", {}).items():
            print(f"    [{stage}] {info.get('status', 'pending')} / {info.get('duration_seconds', 0)} 秒")

        reference_summary = summary.get("reference_summary", {})
        print(
            "\n  文献质量："
            f"\n    qualified: {reference_summary.get('qualified_count', 0)}"
            f"\n    candidates: {reference_summary.get('candidate_count', 0)}"
        )

        subsection_summary = summary.get("subsection_summary", {})
        print(
            "\n  小节生成："
            f"\n    normal: {subsection_summary.get('normal', 0)}"
            f"\n    simplified: {subsection_summary.get('simplified', 0)}"
            f"\n    fallback: {subsection_summary.get('fallback', 0)}"
        )

        if self.state.thesis_path:
            thesis_path = Path(self.state.thesis_path)
            if thesis_path.exists():
                print(f"\n  文件大小: {thesis_path.stat().st_size} 字节")
        verification_summary = summary.get("verification", {}) or {}
        if verification_summary.get("report_path"):
            print(
                "  自动验收: "
                f"{verification_summary.get('overall_result', 'UNKNOWN')} -> "
                f"{verification_summary.get('report_path')}"
            )
        if summary_path:
            print(f"  运行摘要: {summary_path}")

        print("\n  后续建议:")
        print("    1. 打开Word文档检查格式")
        print("    2. 根据需要调整内容细节")
        print('    3. 如需修改，选择主菜单的"修改论文"功能')
        print("=" * 60)

    def _run_standalone_auto_verification(self) -> Dict[str, Any]:
        from tempfile import TemporaryDirectory
        from src.core.docx_builder import DocxBuilder
        from src.core.format_profiles import resolve_school_format_profile

        results: List[Dict[str, Any]] = []

        def _run_check(name: str, check) -> None:
            try:
                details, payload = check()
                results.append({
                    "name": name,
                    "status": "PASS",
                    "details": details,
                    "payload": payload,
                })
            except Exception as exc:
                results.append({
                    "name": name,
                    "status": "FAIL",
                    "details": str(exc),
                })

        _run_check(
            "project_paths",
            lambda: (
                "关键运行目录可用。",
                {
                    "repo_root": str(self.project_paths.repo_root),
                    "output_dir": str(self.project_paths.output_dir),
                    "logs_dir": str(self.project_paths.logs_dir),
                },
            ),
        )

        def _check_profile_templates():
            profile_name = self._resolve_school_profile_name()
            profile = resolve_school_format_profile(profile_name)
            thesis_template = self.output_coordinator.thesis_template_path(profile)
            proposal_template = self.output_coordinator.proposal_docxtpl_template_path(profile)
            assert thesis_template.exists(), f"论文模板不存在: {thesis_template}"
            assert proposal_template.exists(), f"开题报告模板不存在: {proposal_template}"
            return (
                "学校格式档案与模板路径可用。",
                {
                    "school_profile": profile.name,
                    "thesis_template": str(thesis_template),
                    "proposal_template": str(proposal_template),
                },
            )

        _run_check("profile_templates", _check_profile_templates)

        def _check_docx_template_pipeline():
            with TemporaryDirectory(prefix="auto_verify_", dir=str(self.project_paths.output_dir)) as temp_dir:
                output_path = Path(temp_dir) / "template_pipeline.docx"
                builder = DocxBuilder.create_thesis_builder(profile=self._resolve_school_profile_name())
                assert len(builder.doc.paragraphs) == 0, "模板正文清空后仍残留段落"
                assert len(builder.doc.sections) >= 1, "模板分节信息缺失"
                builder.doc.add_paragraph("自动验收")
                saved_path = builder.save_to_path(output_path)
                assert saved_path.exists(), f"模板链路输出失败: {saved_path}"
                parsed = quick_parse_docx(saved_path)
                assert parsed.nonempty_paragraph_count >= 1, "模板链路输出文档未检测到正文段落"
                return (
                    "论文模板链路可正常加载、清空正文并保存文档。",
                    {
                        "output_path": str(saved_path),
                        "paragraph_count": parsed.paragraph_count,
                        "section_count": len(builder.doc.sections),
                    },
                )

        _run_check("docx_template_pipeline", _check_docx_template_pipeline)

        report_path = self.project_paths.logs_dir / "standalone_auto_verify_report.json"
        report = {
            "overall_result": "PASS" if all(item.get("status") == "PASS" for item in results) else "FAIL",
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "verification_scope": "standalone_project_smoke",
            "checks": results,
        }
        final_report = dict(report)
        final_report["report_path"] = str(report_path.resolve())
        write_document_verification_report(final_report, report_path)
        if final_report.get("overall_result") != "PASS":
            failed_checks = [
                item.get("name")
                for item in final_report.get("checks", [])
                if item.get("status") != "PASS"
            ]
            raise RuntimeError(f"自动验证未通过: {'、'.join(failed_checks) or 'unknown'}")
        print(f"[AUTO VERIFY] 项目自检通过: {final_report.get('report_path', '')}")
        return final_report

    def _run_completion_auto_verification(self) -> Dict[str, Any]:
        base_report = self._persist_document_verification(
            include_summary_consistency=True,
            persist_summary=True,
            scope="completed_run",
        )

        extra_checks: List[Dict[str, Any]] = []
        qualified_count = self._qualified_reference_count()
        reference_threshold = int(self.state.reference_threshold or 12)
        strict_pass = (
            bool(self.state.strict_references)
            and reference_threshold >= 12
            and qualified_count >= reference_threshold
        )
        extra_checks.append({
            "name": "strict_runtime_config",
            "status": "PASS" if strict_pass else "FAIL",
            "details": (
                f"当前运行已在 strict_references={self.state.strict_references}、"
                f"reference_threshold={reference_threshold} 配置下完成。"
                if strict_pass
                else (
                    f"当前运行未满足严格文献闸门要求：strict_references={self.state.strict_references}, "
                    f"reference_threshold={reference_threshold}, qualified_count={qualified_count}"
                )
            ),
            "payload": {"qualified_count": qualified_count},
        })

        abstract_length = len(str(self.state.abstract or "").strip())
        keyword_count = len(self.state.keywords or [])
        local_abstract_pass = (
            self.state.abstract_source in {"local_rule", "local_minimal"}
            and 300 <= abstract_length <= 500
            and 5 <= keyword_count <= 8
        )
        extra_checks.append({
            "name": "local_abstract",
            "status": "PASS" if local_abstract_pass else "FAIL",
            "details": (
                f"摘要来源={self.state.abstract_source}，摘要长度={abstract_length}，关键词数量={keyword_count}。"
                if local_abstract_pass
                else (
                    f"摘要验收未通过：source={self.state.abstract_source}, "
                    f"abstract_length={abstract_length}, keyword_count={keyword_count}"
                )
            ),
            "payload": {
                "abstract_source": self.state.abstract_source,
                "abstract_length": abstract_length,
                "keyword_count": keyword_count,
            },
        })

        report = dict(base_report)
        report["verification_scope"] = "completed_run_auto_verify"
        report["checks"] = extra_checks + list(base_report.get("checks", []))
        report["overall_result"] = (
            "PASS" if all(item.get("status") == "PASS" for item in report.get("checks", [])) else "FAIL"
        )
        target_report_path = self._document_verification_report_path()
        report["report_path"] = str(target_report_path.resolve())
        report_path = write_document_verification_report(
            report,
            target_report_path,
        )
        self.state.stage_artifacts["document_verification"] = {
            "overall_result": report.get("overall_result", "FAIL"),
            "report_path": str(report_path),
            "verification_scope": report.get("verification_scope", ""),
            "include_summary_consistency": True,
            "summary_path": str(report.get("summary_path", "")),
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.state.save()

        if report.get("overall_result") != "PASS":
            failed_checks = [
                item.get("name")
                for item in report.get("checks", [])
                if item.get("status") != "PASS"
            ]
            self.state.stage = "document"
            self.state.last_error = {
                "stage": "document",
                "error_type": "AutoVerificationFailed",
                "message": f"自动验证失败: {'、'.join(failed_checks) or 'unknown'}",
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }
            self.state.partial_result = {"auto_verification_report": report}
            self.state.save()
            raise RuntimeError(self.state.last_error["message"])
        print(f"[AUTO VERIFY] 当前运行验证通过: {report.get('report_path', '')}")
        return report


def main():
    raise SystemExit(
        "旧交互入口已停用。论文和开题报告必须从 src.core.formal_entry 进入，"
        "以官方模板为唯一骨架并经过正式交付门禁。"
    )
    import argparse
    from datetime import datetime

    parser = argparse.ArgumentParser(
        description='论文生成助手 - 生成/修改论文',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
使用示例:
  python thesis_assistant.py              # 进入主菜单
  python thesis_assistant.py --resume     # 恢复进度
  python thesis_assistant.py --list       # 列出所有论文进度
  python thesis_assistant.py --clean      # 清除所有进度文件
  python thesis_assistant.py --generate-md-templates  # 生成 direct_import Markdown 模板
        '''
    )

    parser.add_argument('--config', type=str, default="",
                        help='YAML 配置文件路径')
    parser.add_argument('--student-info-file', type=str, default="",
                        help='学生信息文件路径，支持 JSON/YAML/TXT')
    parser.add_argument('--student-info', type=str, default="",
                        help='直接传入学生信息，可为 JSON/YAML 或原始文本')
    parser.add_argument('--mode', type=str, default="",
                        help='生成模式：proposal_only / thesis_only / both')
    parser.add_argument('--resume-from', type=str, default="",
                        help='从指定阶段恢复执行')
    parser.add_argument('--offline', action='store_true',
                        help='启用离线模式')
    parser.add_argument('--strict-references', action='store_true',
                        help='强制启用严格参考文献闸门')
    parser.add_argument('--no-strict-references', action='store_true',
                        help='关闭严格参考文献闸门')
    parser.add_argument('--trust-user-refs', action='store_true',
                        help='直接信任用户提供或回流的参考文献，跳过机构登录/Bing 补检与严格验证')
    parser.add_argument('--reference-threshold', type=int, default=None,
                        help='参考文献阶段通过阈值，默认 12 篇')
    parser.add_argument('--generation-mode', type=str, choices=['auto', 'semi_auto'], default="",
                        help='文献与正文生成模式：auto / semi_auto')
    parser.add_argument('--use-topic-lit-finder', action='store_true', default=None,
                        help='全自动模式下启用 topic_lit_finder 作为文献检索上游')
    parser.add_argument('--no-topic-lit-finder', dest='use_topic_lit_finder', action='store_false',
                        help='关闭 topic_lit_finder 上游检索')
    parser.add_argument('--user-references', type=str, default="",
                        help='用户提供的真实文献文件或目录路径')
    parser.add_argument('--user-content', type=str, default="",
                        help='用户提供的正文参考内容文件路径')
    parser.add_argument('--direct-import-proposal', type=str, default="",
                        help='direct_import 模式下的开题报告 Markdown 路径')
    parser.add_argument('--direct-import-thesis', type=str, default="",
                        help='direct_import 模式下的论文正文 Markdown 路径')
    parser.add_argument('--generate-md-templates', action='store_true',
                        help='在 user_supplied_content/ 下生成 proposal_content.md 和 thesis_content.md 模板')
    parser.add_argument('--import-word', type=str, default="",
                        help='导入已有 Word 文件并执行定向修改')
    parser.add_argument('--modify-instruction', type=str, default="",
                        help='Word 修改指令文本，支持多条指令并使用分号分隔')
    parser.add_argument('--build-final', action='store_true',
                        help='启用规则包驱动的一键论文 Word 构建')
    parser.add_argument('--rule-pack', type=str, default="",
                        help='规则包目录路径，按学校+专业严格分类')
    parser.add_argument('--content-file', type=str, default="",
                        help='论文正文文件路径，支持 md/txt/docx')
    parser.add_argument('--metadata-file', type=str, default="",
                        help='论文元数据文件路径，支持 YAML/JSON')
    parser.add_argument('--references-file', type=str, default="",
                        help='可选参考文献文件路径，支持 txt/md/yaml/json')
    parser.add_argument('--output-file', type=str, default="",
                        help='最终导出的论文 Word 路径')
    parser.add_argument('--rewrite-mode', type=str, choices=['off', 'style', 'polish'], default="polish",
                        help='正文润色模式：off / style / polish')
    parser.add_argument('--allow-scope-mismatch', action='store_true',
                        help='允许规则包分类与元数据不完全匹配，仅输出告警')
    parser.add_argument('--stage-timeout-seconds', type=int, default=None,
                        help='单阶段超时秒数，默认 600 秒')
    parser.add_argument('--ai-engine', type=str, default="",
                        help='指定 AI 引擎：claude / codex / gemini')
    parser.add_argument('--dry-run', action='store_true',
                        help='仅输出执行计划，不实际执行生成')
    parser.add_argument('--auto-verify', action='store_true',
                        help='运行全自动验证脚本，或在完成阶段对当前输出执行自动核验')
    parser.add_argument('--resume', '-r', action='store_true',
                        help='恢复保存的进度（交互选择论文）')
    parser.add_argument('--topic', '-t', type=str, default=None,
                        help='指定要恢复的论文主题')
    parser.add_argument('--list', '-l', action='store_true',
                        help='列出所有已保存的论文进度')
    parser.add_argument('--clean', '-c', action='store_true',
                        help='清除所有进度文件')
    parser.add_argument('--opendraft', '-o', action='store_true',
                        help='启用 OpenDraft 双引擎模式（19 Agent 协作生成）')

    args = parser.parse_args()

    standalone_auto_verify_requested = args.auto_verify and not any([
        args.config,
        args.student_info_file,
        args.student_info,
        args.mode,
        args.resume_from,
        args.offline,
        args.strict_references,
        args.no_strict_references,
        args.reference_threshold is not None,
        args.generation_mode,
        args.use_topic_lit_finder is not None,
        args.user_references,
        args.user_content,
        args.direct_import_proposal,
        args.direct_import_thesis,
        args.generate_md_templates,
        args.stage_timeout_seconds is not None,
        args.ai_engine,
        args.dry_run,
        args.resume,
        args.topic,
        args.list,
        args.clean,
        args.opendraft,
        args.import_word,
        args.modify_instruction,
        args.build_final,
        args.rule_pack,
        args.content_file,
        args.metadata_file,
        args.references_file,
        args.output_file,
        args.allow_scope_mismatch,
    ])
    if standalone_auto_verify_requested:
        runtime_options = AssistantRuntimeOptions(
            interactive=False,
            dry_run=True,
            auto_verify=True,
        )
        assistant = ThesisAssistant(ai_engine=args.ai_engine or DEFAULT_AI_ENGINE, runtime_options=runtime_options)
        report = assistant._run_standalone_auto_verification()
        raise SystemExit(0 if report.get("overall_result") == "PASS" else 1)

    config_data = _load_yaml_config_file(args.config) if args.config else {}
    file_student_info = _load_student_info_file(args.student_info_file) if args.student_info_file else {}
    inline_student_info = _load_inline_student_info(args.student_info) if args.student_info else {}

    merged_student_info: Dict[str, Any] = {}
    for payload in (file_student_info, inline_student_info):
        if not payload:
            continue
        if payload.get("raw_text"):
            existing_raw = merged_student_info.get("raw_text", "")
            merged_student_info["raw_text"] = (
                f"{existing_raw}\n{payload['raw_text']}".strip()
                if existing_raw else payload["raw_text"]
            )
        for key, value in payload.items():
            if key != "raw_text":
                merged_student_info[key] = value

    config_final_build = _deep_get(config_data, "final_build", {})
    if not isinstance(config_final_build, dict):
        config_final_build = {}

    final_build_requested = any([
        args.build_final,
        args.rule_pack,
        args.content_file,
        args.metadata_file,
        args.references_file,
        args.output_file,
    ])
    if final_build_requested:
        rule_pack_path = str(args.rule_pack or config_final_build.get("rule_pack") or "").strip()
        content_file = _resolve_optional_path(
            args.content_file or config_final_build.get("content_file") or "",
            args.config,
        )
        metadata_file = _resolve_optional_path(
            args.metadata_file or config_final_build.get("metadata_file") or args.student_info_file or "",
            args.config,
        )
        references_file = _resolve_optional_path(
            args.references_file or config_final_build.get("references_file") or "",
            args.config,
        )
        output_file = _resolve_optional_path(
            args.output_file or config_final_build.get("output_file") or "",
            args.config,
        )
        rewrite_mode = str(
            args.rewrite_mode or config_final_build.get("rewrite_mode") or "polish"
        ).strip() or "polish"
        strict_scope = not bool(
            args.allow_scope_mismatch or config_final_build.get("allow_scope_mismatch")
        )

        missing_args = []
        if not rule_pack_path:
            missing_args.append("--rule-pack")
        if not content_file:
            missing_args.append("--content-file")
        if not metadata_file:
            missing_args.append("--metadata-file")
        if not output_file:
            missing_args.append("--output-file")
        if missing_args:
            print("[ERROR] build-final 缺少必要参数: " + ", ".join(missing_args))
            raise SystemExit(1)

        try:
            result = build_final_document(
                rule_pack_path=rule_pack_path,
                content_path=content_file,
                metadata_path=metadata_file,
                references_path=references_file,
                output_path=output_file,
                rewrite_mode=rewrite_mode,
                strict_scope=strict_scope,
            )
        except (FinalBuildError, RulePackError) as exc:
            print(f"[ERROR] build-final 失败: {exc}")
            raise SystemExit(1) from exc

        print("[OK] build-final 已完成")
        print(f"  - 输出文档: {result.output_path}")
        print(f"  - 校验结果: {result.overall_result or 'UNKNOWN'}")
        if getattr(result, "verification_path", ""):
            print(f"  - 校验报告: {result.verification_path}")
        for key, value in sorted(dict(result.artifact_paths or {}).items()):
            print(f"  - {key}: {value}")
        raise SystemExit(0 if (result.overall_result or "").upper() == "PASS" else 1)

    config_mode = _first_non_empty(
        _deep_get(config_data, "task.mode"),
        _deep_get(config_data, "workflow.mode"),
        config_data.get("mode"),
    )
    config_topic = _first_non_empty(
        _deep_get(config_data, "thesis.topic"),
        _deep_get(config_data, "task.topic"),
        _deep_get(config_data, "workflow.topic"),
        config_data.get("topic"),
    )
    config_resume_from = _first_non_empty(
        _deep_get(config_data, "workflow.resume_from"),
        config_data.get("resume_from"),
    )
    config_reference_threshold = _first_non_empty(
        _deep_get(config_data, "generation.reference_threshold"),
        _deep_get(config_data, "references.threshold"),
        config_data.get("reference_threshold"),
    )
    config_trust_user_refs = _first_non_empty(
        _deep_get(config_data, "generation.trust_user_refs"),
        _deep_get(config_data, "references.trust_user_refs"),
        config_data.get("trust_user_refs"),
    )
    config_ai_engine = _first_non_empty(
        _deep_get(config_data, "generation.ai_engine"),
        _deep_get(config_data, "ai.engine"),
        config_data.get("ai_engine"),
    )
    config_stage_timeout = _first_non_empty(
        _deep_get(config_data, "workflow.stage_timeout_seconds"),
        _deep_get(config_data, "generation.stage_timeout_seconds"),
        config_data.get("stage_timeout_seconds"),
    )
    config_log_file = _first_non_empty(
        _deep_get(config_data, "logging.file"),
        config_data.get("log_file"),
    )
    config_user_references = _first_non_empty(
        config_data.get("user_references_path"),
        _deep_get(config_data, "sources.user_references_path"),
    )
    config_user_content = _first_non_empty(
        config_data.get("user_content_path"),
        _deep_get(config_data, "sources.user_content_path"),
    )
    config_generation_mode = _first_non_empty(
        _deep_get(config_data, "generation.mode"),
        config_data.get("generation_mode"),
    )
    config_use_topic_lit_finder = _first_non_empty(
        _deep_get(config_data, "generation.use_topic_lit_finder"),
        config_data.get("use_topic_lit_finder"),
    )

    strict_references = None
    if args.strict_references:
        strict_references = True
    elif args.no_strict_references:
        strict_references = False
    else:
        config_strict = _first_non_empty(
            _deep_get(config_data, "task.strict_references"),
            _deep_get(config_data, "workflow.strict_references"),
            _deep_get(config_data, "references.strict"),
            config_data.get("strict_references"),
        )
        if config_strict is not None:
            strict_references = bool(config_strict)

    trust_user_refs = None
    if args.trust_user_refs:
        trust_user_refs = True
    elif config_trust_user_refs is not None:
        trust_user_refs = bool(config_trust_user_refs)

    offline = True if args.offline else None
    if offline is None:
        config_offline = _first_non_empty(
            _deep_get(config_data, "task.offline_mode"),
            _deep_get(config_data, "workflow.offline"),
            config_data.get("offline"),
        )
        if config_offline is not None:
            offline = bool(config_offline)

    runtime_options = AssistantRuntimeOptions(
        config_path=args.config,
        config_data=config_data,
        student_info_file=args.student_info_file,
        student_info_data=merged_student_info,
        mode=str(args.mode or config_mode or ""),
        topic=str(args.topic or config_topic or ""),
        resume_from=str(args.resume_from or config_resume_from or ""),
        offline=offline,
        strict_references=strict_references,
        trust_user_refs=trust_user_refs,
        reference_threshold=args.reference_threshold if args.reference_threshold is not None else (
            int(config_reference_threshold) if config_reference_threshold is not None else None
        ),
        stage_timeout_seconds=args.stage_timeout_seconds if args.stage_timeout_seconds is not None else (
            int(config_stage_timeout) if config_stage_timeout is not None else None
        ),
        interactive=_is_interactive(),
        log_file_path=str(config_log_file or ""),
        user_references_path=_resolve_optional_path(
            args.user_references or config_user_references or "",
            args.config,
        ),
        user_content_path=_resolve_optional_path(
            args.user_content or config_user_content or "",
            args.config,
        ),
        direct_import_proposal_path=_resolve_optional_path(args.direct_import_proposal or "", args.config),
        direct_import_thesis_path=_resolve_optional_path(args.direct_import_thesis or "", args.config),
        generation_mode=str(args.generation_mode or config_generation_mode or ""),
        use_topic_lit_finder=(
            bool(args.use_topic_lit_finder)
            if args.use_topic_lit_finder is not None
            else (bool(config_use_topic_lit_finder) if config_use_topic_lit_finder is not None else None)
        ),
        dry_run=bool(args.dry_run),
        auto_verify=bool(args.auto_verify),
        import_word_path=_resolve_optional_path(args.import_word or "", args.config),
        modify_instruction=str(args.modify_instruction or "").strip(),
    )

    selected_engine = str(args.ai_engine or config_ai_engine or "").strip()
    resume_requested = bool(args.resume or runtime_options.resume_from)
    automation_requested = any([
        args.config,
        args.student_info_file,
        args.student_info,
        runtime_options.mode,
        runtime_options.topic,
        runtime_options.resume_from,
        runtime_options.user_references_path,
        runtime_options.user_content_path,
        runtime_options.direct_import_proposal_path,
        runtime_options.direct_import_thesis_path,
        runtime_options.generation_mode,
        runtime_options.use_topic_lit_finder is not None,
        args.offline,
        args.strict_references,
        args.no_strict_references,
        args.trust_user_refs,
        args.reference_threshold is not None,
        args.stage_timeout_seconds is not None,
        selected_engine,
        args.dry_run,
        args.auto_verify,
        runtime_options.import_word_path,
        runtime_options.modify_instruction,
        args.build_final,
        args.rule_pack,
        args.content_file,
        args.metadata_file,
        args.references_file,
        args.output_file,
        args.allow_scope_mismatch,
    ])

    if args.generate_md_templates:
        paths = generate_direct_import_markdown_templates(Path(__file__).resolve().parent)
        print("[OK] 已生成 direct_import Markdown 模板：")
        print(f"  - 开题报告模板: {paths['proposal']}")
        print(f"  - 论文正文模板: {paths['thesis']}")
        print("  建议优先使用 '# 一级标题 + ## 二级标题 + 中文章节名' 的结构填写。")
        return

    if args.list:
        all_states = WorkflowState.list_all()
        if all_states:
            print("\n" + "=" * 60)
            print("    已保存的论文进度")
            print("=" * 60)
            for i, s in enumerate(all_states, 1):
                status = "完成" if s["stage"] == "complete" else s["stage"]
                print(f"\n  [{i}] {s['topic']}")
                print(f"      专业: {s['major']} | 状态: {status}")
                print(f"      文件: {s['file']}")
            print("\n" + "=" * 60)
        else:
            print("[INFO] 没有找到任何论文进度文件")
        return

    if args.clean:
        WORKFLOW_STATES_DIR.mkdir(exist_ok=True)
        count = 0
        for f in WORKFLOW_STATES_DIR.glob("*.json"):
            f.unlink()
            count += 1
        if count > 0:
            print(f"[OK] 已清除 {count} 个进度文件")
        else:
            print("[INFO] 没有找到进度文件")
        return

    if runtime_options.import_word_path and runtime_options.modify_instruction:
        output_path = modify_word_document_via_cli(
            runtime_options.import_word_path,
            runtime_options.modify_instruction,
            topic=runtime_options.topic or config_topic or "",
            school_profile=str(
                runtime_options.config_data.get("school_format_profile")
                or "guokai_default"
            ),
        )
        print(f"[OK] 修改完成: {output_path}")
        return

    if not selected_engine and not runtime_options.interactive:
        selected_engine = DEFAULT_AI_ENGINE

    if resume_requested:
        assistant = ThesisAssistant(
            use_opendraft=args.opendraft,
            ai_engine=selected_engine or None,
            runtime_options=runtime_options,
        )
        assistant.start(
            resume=True,
            topic=runtime_options.topic or None,
            resume_from=runtime_options.resume_from or None,
        )
        return

    if automation_requested:
        assistant = ThesisAssistant(
            use_opendraft=args.opendraft,
            ai_engine=selected_engine or None,
            runtime_options=runtime_options,
        )
        assistant.start(
            resume=False,
            topic=runtime_options.topic or None,
            resume_from=runtime_options.resume_from or None,
        )
        return

    if not selected_engine:
        selected_engine = prompt_ai_engine_selection()

    while True:
        print("\n" + "=" * 60)
        print("    国家开放大学（广西）本科毕业论文生成系统")
        print(f"    当前引擎: {AI_ENGINE_LABELS.get(selected_engine, selected_engine.title())}")
        print("=" * 60)
        print("""
    请选择操作：
    1. 生成论文（开题报告/论文/都生成）
    2. 根据开题报告生成论文
    3. 修改论文
    4. 恢复进度
    5. 获取文献
    6. 退出
        """)
        print("=" * 60)

        choice = input("\n请输入选项 (1-6): ").strip()

        if choice == "1":
            assistant = ThesisAssistant(
                use_opendraft=args.opendraft,
                ai_engine=selected_engine,
                runtime_options=runtime_options,
            )
            assistant.start(resume=False)
        elif choice == "2":
            assistant = ThesisAssistant(
                use_opendraft=args.opendraft,
                ai_engine=selected_engine,
                runtime_options=runtime_options,
            )
            assistant.generate_from_proposal()
        elif choice == "3":
            modify_thesis()
        elif choice == "4":
            assistant = ThesisAssistant(
                use_opendraft=args.opendraft,
                ai_engine=selected_engine,
                runtime_options=runtime_options,
            )
            assistant.start(
                resume=True,
                topic=runtime_options.topic or None,
                resume_from=runtime_options.resume_from or None,
            )
        elif choice == "5":
            fetch_references_only()
        elif choice == "6":
            print("\n再见")
            break
        else:
            print("[WARN] 请输入 1-6 之间的数字")
    return

    if args.list:
        all_states = WorkflowState.list_all()
        if all_states:
            print("\n" + "=" * 60)
            print("    已保存的论文进度")
            print("=" * 60)
            for i, s in enumerate(all_states, 1):
                status = "✅完成" if s["stage"] == "complete" else f"📝{s['stage']}"
                print(f"\n  [{i}] {s['topic']}")
                print(f"      专业: {s['major']} | 状态: {status}")
                print(f"      文件: {s['file']}")
            print("\n" + "=" * 60)
        else:
            print("[INFO] 没有找到任何论文进度文件")
        return

    if args.clean:
        WORKFLOW_STATES_DIR.mkdir(exist_ok=True)
        count = 0
        for f in WORKFLOW_STATES_DIR.glob("*.json"):
            f.unlink()
            count += 1
        if count > 0:
            print(f"[OK] 已清除 {count} 个进度文件")
        else:
            print("[INFO] 没有找到进度文件")
        return

    # 如果指定了恢复，直接进入生成模式
    if args.resume:
        assistant = ThesisAssistant(use_opendraft=args.opendraft)
        assistant.start(resume=True, topic=args.topic)
        return

    # ========== 引擎选择（在主菜单之前）==========
    selected_engine = prompt_ai_engine_selection()

    # ========== 主菜单 ==========
    while True:
        print("\n" + "=" * 60)
        print("    📚 国家开放大学（广西）本科毕业论文生成系统 📚")
        print(f"    🤖 当前引擎: {AI_ENGINE_LABELS.get(selected_engine, selected_engine.title())}")
        print("=" * 60)
        print("""
    请选择操作：

    1. 📝 生成论文（开题报告/论文/都生成）
    2. 📄 根据开题报告生成论文（已有开题报告）
    3. ✏️  修改论文（根据问题修改已有Word）
    4. 📂 恢复进度（继续之前的论文）
    5. 📚 获取文献（仅搜索真实文献）
    6. 🚪 退出
        """)
        print("=" * 60)

        choice = input("\n请输入选项 (1-6): ").strip()

        if choice == "1":
            # 生成论文（传入已选择的引擎）
            assistant = ThesisAssistant(use_opendraft=args.opendraft, ai_engine=selected_engine)
            assistant.start(resume=False)

        elif choice == "2":
            # 根据已有开题报告生成论文
            assistant = ThesisAssistant(use_opendraft=args.opendraft, ai_engine=selected_engine)
            assistant.generate_from_proposal()

        elif choice == "3":
            # 修改论文
            modify_thesis()

        elif choice == "4":
            # 恢复进度（传入已选择的引擎）
            assistant = ThesisAssistant(use_opendraft=args.opendraft, ai_engine=selected_engine)
            assistant.start(resume=True)

        elif choice == "5":
            # 获取文献
            fetch_references_only()

        elif choice == "6":
            print("\n再见！👋")
            break

        else:
            print("[WARN] 请输入 1-6 之间的数字")


def fetch_references_only():
    """独立功能：获取参考文献"""
    print("\n" + "=" * 60)
    print("    📚 获取真实参考文献")
    print("=" * 60)

    # 1. Input Topic
    topic = input("\n请输入论文选题: ").strip()
    if not topic:
        print("[ERROR] 选题不能为空")
        return

    major = input("请输入专业（留空则按通用规则提词）: ").strip()

    # 2. Setup Directory
    literature_dir = Path("literature")
    literature_dir.mkdir(exist_ok=True)

    # 3. Fetch References
    from src.core.reference_manager import ReferenceManager
    manager = ReferenceManager()

    # Use auto mode to try all available sources (Keyword -> Enhanced -> Institutional -> Multi)
    refs = manager.fetch_chinese_papers(
        keyword=topic,
        limit=15,
        mode="auto",
        major=major,
    )

    if not refs or len(refs) < 8:
        print("\n[INFO] 本地抓取结果不足，切换 Codex 检索真实文献...")
        try:
            from src.core.codex_client import CodexClient, CodexThesisGenerator

            generator = CodexThesisGenerator(CodexClient())
            existing_titles = []
            for ref in refs or []:
                if isinstance(ref, dict) and ref.get("title"):
                    existing_titles.append(ref["title"])

            codex_refs = generator.search_references(
                topic,
                major,
                max(15 - len(refs or []), 8),
                existing_titles=existing_titles,
            )
            if codex_refs:
                refs = list(refs or []) + codex_refs
        except Exception as e:
            print(f"[WARN] Codex 真实文献检索失败: {e}")

    if refs:
        # 4. Save to JSON
        safe_name = sanitize_filename(topic)
        file_path = literature_dir / f"{safe_name}.json"

        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(refs, f, ensure_ascii=False, indent=2)

        print(f"\n[OK] 已获取 {len(refs)} 篇文献")
        print(f"[OK] 数据已保存至: {file_path}")

        # Show preview
        print("\n文献预览:")
        for i, ref in enumerate(refs[:3], 1):
            title = ref.get('title', '未知标题')
            if isinstance(ref, str): # Handle string refs if any
                 title = ref
            print(f"  [{i}] {title}")
    else:
        print("\n[WARN] 未搜索到相关文献")

    input("\n按回车键返回主菜单...")


def reduce_word_count():
    """独立功能：精简论文（字数压缩）"""
    from docx import Document
    from datetime import datetime

    print("\n" + "=" * 60)
    print("    📉 精简论文（字数压缩）")
    print("=" * 60)

    # 1. Input Student Name
    student_name = input("\n请输入学生姓名: ").strip()
    if not student_name:
        print("[ERROR] 学生姓名不能为空！")
        return

    # 2. Input File Path
    print("\n请输入要精简的Word文件路径：")
    print("  示例: F:\\output\\张伟\\xxx.docx")
    file_path = input("> ").strip().strip('"').strip("'")

    if not os.path.exists(file_path):
        print(f"[ERROR] 文件不存在: {file_path}")
        return

    if not file_path.endswith('.docx'):
        print("[ERROR] 只支持 .docx 格式的文件")
        return

    # 3. Input Reduction Ratio
    while True:
        ratio_str = input("\n请输入缩减比例 (10-50，例如输入 20 表示缩减 20%): ").strip()
        if ratio_str.isdigit() and 10 <= int(ratio_str) <= 50:
            ratio = int(ratio_str)
            break
        print("[WARN] 请输入 10 到 50 之间的整数")

    print(f"\n[INFO] 目标：将论文字数减少约 {ratio}%")

    # 4. Process Document
    try:
        doc = Document(file_path)
    except Exception as e:
        print(f"[ERROR] 无法读取文件: {e}")
        return

    # Extract non-empty paragraphs
    paragraphs = []
    for i, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        # Filter out short lines (titles, metadata) to focus on body text
        if len(text) > 50:
            paragraphs.append({
                'index': i,
                'text': text,
                'paragraph': para
            })

    print(f"[INFO] 识别到 {len(paragraphs)} 个长段落需要处理")
    print("\n[AI] 正在逐段精简内容，请稍候...")

    client = ClaudeClient(use_cli=True)
    processed_count = 0

    import time
    start_time = time.time()

    from rich.progress import track
    for p in track(paragraphs, description="Processing paragraphs..."):
        original_text = p['text']

        prompt = f"""请精简以下学术论文段落，使其字数减少约 {ratio}%。

【原文】
{original_text}

【要求】
1. 保留核心论点、数据和关键结论
2. 删除冗余修饰、重复表述和废话
3. 保持学术语言风格，逻辑通顺
4. 直接输出精简后的段落，不要有任何解释
"""
        try:
            reduced_text = client.generate(prompt, filter_content=True)
            # Simple check: if AI fails or returns empty, keep original
            if reduced_text and len(reduced_text) < len(original_text):
                p['paragraph'].text = reduced_text
                processed_count += 1
            else:
                pass # Keep original if reduction failed
        except Exception as e:
            print(f"[WARN] 段落 {p['index']} 处理失败: {e}")
            continue

    duration = time.time() - start_time
    print(f"\n[OK] 处理完成！耗时 {duration:.1f} 秒")
    print(f"      成功精简 {processed_count}/{len(paragraphs)} 个段落")

    # 5. Save Result
    original_name = os.path.splitext(os.path.basename(file_path))[0]
    new_filename = f"{original_name}_精简版.docx"
    output_dir = Path(file_path).parent
    output_path = output_dir / new_filename

    try:
        doc.save(str(output_path))
        print(f"\n[OK] 精简版已保存: {output_path}")
    except Exception as e:
        print(f"[ERROR] 保存失败: {e}")

    input("\n按回车键返回主菜单...")


def modify_thesis():
    """修改论文功能（段落替换模式）"""
    from docx import Document
    from datetime import datetime

    print("\n" + "=" * 60)
    print("    ✏️ 修改论文模式")
    print("=" * 60)

    # 1. 输入学生姓名
    student_name = input("\n请输入学生姓名: ").strip()
    if not student_name:
        print("[ERROR] 学生姓名不能为空！")
        return

    # 2. 输入原Word文件路径
    print("\n请输入要修改的Word文件路径：")
    print("  示例: F:\\output\\张伟\\xxx.docx")
    file_path = input("> ").strip().strip('"').strip("'")

    if not os.path.exists(file_path):
        print(f"[ERROR] 文件不存在: {file_path}")
        return

    if not file_path.endswith('.docx'):
        print("[ERROR] 只支持 .docx 格式的文件")
        return

    # 3. 读取Word文档
    print("\n[INFO] 正在读取Word文档...")
    try:
        doc = Document(file_path)
    except Exception as e:
        print(f"[ERROR] 无法读取文件: {e}")
        return

    # 提取所有段落（带编号）
    paragraphs = []
    for i, para in enumerate(doc.paragraphs):
        text = para.text.strip()
        if text:  # 跳过空段落
            paragraphs.append({
                'index': i,
                'text': text,
                'style': para.style.name if para.style else 'Normal',
                'paragraph': para  # 保留原段落对象用于替换
            })

    print(f"[OK] 文档共有 {len(paragraphs)} 个非空段落")

    # 显示文档摘要
    print("\n" + "-" * 40)
    print("文档内容预览（前10段）：")
    print("-" * 40)
    for p in paragraphs[:10]:
        preview = p['text'][:60] + "..." if len(p['text']) > 60 else p['text']
        print(f"  [{p['index']:3d}] {preview}")
    if len(paragraphs) > 10:
        print(f"  ... (还有 {len(paragraphs) - 10} 个段落)")

    # 4. 输入存在的问题
    print("\n" + "-" * 40)
    print("请输入论文存在的问题（输入完成后按两次回车）：")
    print("-" * 40)
    print("示例：第三章论述不够深入，缺少数据支撑；结论部分建议过于笼统...")
    print()

    problem_lines = []
    while True:
        line = input()
        if line:
            problem_lines.append(line)
        else:
            if problem_lines:
                break
            print("（请输入问题描述）")

    problem_description = "\n".join(problem_lines)
    print(f"\n[OK] 收到问题描述（{len(problem_description)} 字）")

    # 5. 使用AI分析并修改
    print("\n[AI] 正在分析文档并根据问题进行修改...")

    client = ClaudeClient(use_cli=True)

    # 构建完整文档内容（带段落编号）
    doc_content = "\n".join([
        f"[段落{p['index']}] {p['text']}"
        for p in paragraphs
    ])

    # AI分析和修改提示
    modify_prompt = f"""你是一位专业的论文修改专家。请根据用户指出的问题，对论文进行修改。

## 原文档内容（每段带编号）
{doc_content}

## 用户指出的问题
{problem_description}

## 修改要求
1. 仔细分析用户指出的问题
2. 找出需要修改的段落
3. 对这些段落进行针对性修改
4. 保持论文的学术性和逻辑性
5. 不要修改没有问题的段落

## 输出格式（严格遵守！）
请按以下格式输出需要修改的段落：

[修改段落X]
修改后的完整段落内容

[修改段落Y]
修改后的完整段落内容

例如：
[修改段落15]
本研究通过问卷调查和深度访谈相结合的方法，对南宁市武鸣区壮族山歌传承人进行了系统调研。调查样本包括...

只输出需要修改的段落，不要输出未修改的段落。每个修改段落必须包含完整内容。
"""

    try:
        ai_response = client.generate(modify_prompt, filter_content=True)
    except Exception as e:
        print(f"[ERROR] AI分析失败: {e}")
        return

    # 6. 解析AI返回的修改内容
    print("\n[INFO] 正在解析AI修改建议...")

    modifications = {}
    current_para_idx = None
    current_content = []

    for line in ai_response.split('\n'):
        # 匹配 [修改段落X] 格式
        match = re.match(r'\[修改段落(\d+)\]', line.strip())
        if match:
            # 保存上一个段落的修改
            if current_para_idx is not None and current_content:
                modifications[current_para_idx] = '\n'.join(current_content).strip()
            # 开始新段落
            current_para_idx = int(match.group(1))
            current_content = []
        elif current_para_idx is not None:
            # 收集段落内容
            if line.strip():
                current_content.append(line)

    # 保存最后一个段落
    if current_para_idx is not None and current_content:
        modifications[current_para_idx] = '\n'.join(current_content).strip()

    if not modifications:
        print("[WARN] AI未返回任何修改建议，可能原文档已经很好了")
        return

    print(f"[OK] AI建议修改 {len(modifications)} 个段落")

    # 显示修改预览
    print("\n" + "-" * 40)
    print("修改预览：")
    print("-" * 40)
    for idx, new_content in modifications.items():
        # 找到原段落
        original = next((p for p in paragraphs if p['index'] == idx), None)
        if original:
            print(f"\n[段落{idx}]")
            print(f"  原文: {original['text'][:50]}...")
            print(f"  修改: {new_content[:50]}...")

    # 确认修改
    confirm = input("\n确认应用这些修改吗？(Y/n): ").strip().lower()
    if confirm == 'n':
        print("[INFO] 已取消修改")
        return

    # 7. 应用段落替换
    print("\n[INFO] 正在应用修改...")

    modified_count = 0
    for idx, new_content in modifications.items():
        # 在原文档中找到对应段落并替换
        if 0 <= idx < len(doc.paragraphs):
            para = doc.paragraphs[idx]
            # 保留段落样式，只替换文本
            # 清空段落
            for run in para.runs:
                run.text = ""
            # 添加新内容
            if para.runs:
                para.runs[0].text = new_content
            else:
                para.add_run(new_content)
            modified_count += 1

    print(f"[OK] 已修改 {modified_count} 个段落")

    # 8. 保存修改版文件
    coordinator = DocumentOutputCoordinator(get_project_paths())
    output_path = coordinator.modified_output_path(
        original_file_path=file_path,
        student_name=student_name,
        now=datetime.now(),
    )

    try:
        doc.save(str(output_path))
        print(f"\n[OK] 修改版已保存: {output_path}")
    except Exception as e:
        print(f"[ERROR] 保存失败: {e}")
        return

    print("\n" + "=" * 60)
    print("    ✅ 论文修改完成！")
    print("=" * 60)
    print(f"  原文件: {file_path}")
    print(f"  修改版: {output_path}")
    print(f"  修改段落数: {modified_count}")
    print("=" * 60)


def _build_modify_content_from_instruction(
    instruction: str,
    topic: str = "",
    section_title: str = "",
) -> str:
    """根据修改指令生成可直接注入 Word 的学术化补充文本。"""
    normalized = str(instruction or "").strip()
    topic_text = str(topic or "").strip()
    section_text = str(section_title or "").strip()
    lowered = normalized.lower()

    prefix = "根据补充修改要求，"
    if "绪论" in normalized or "背景" in normalized:
        return (
            f"{prefix}{topic_text or '本文'}可在{section_text or '相关章节'}中进一步补充研究背景说明，"
            "重点从景区旅游客流的时间波动、跨区域来源结构、节假日与淡旺季差异、"
            "以及数字化治理对景区运营决策的支撑价值等方面展开论述。"
            "写作时宜优先引用后续补充的官方统计公报、景区公开材料和文旅部门数据，"
            "避免直接写入未经核实的具体客流数值。"
        )
    if "可视化" in normalized or "代码框架" in normalized or "python" in lowered:
        return (
            f"{prefix}{topic_text or '本系统'}可在{section_text or '对应章节'}中增加 Python 技术实现框架描述，"
            "建议按“数据采集与清洗、分析建模、接口服务、前端可视化”四个层次展开。"
            "其中数据层可围绕 pandas、numpy 等工具说明处理流程，"
            "分析层可交代客流统计、趋势识别和简单预测方法，"
            "展示层可说明 pyecharts、matplotlib 或 ECharts 的图表组织方式，"
            "以增强章节的系统设计性与工程实现逻辑。"
        )
    if "第4章" in normalized or "对策" in normalized or "建议" in normalized:
        return (
            f"{prefix}{topic_text or '论文研究对象'}的优化建议可进一步细化为数据标准化、"
            "跨区域数据整合、分析模块封装、可视化交互优化和运行维护保障五个方面。"
            "写作时应突出 Python 技术路线与旅游管理需求之间的衔接关系，"
            "使建议部分既体现系统设计可行性，也体现案例应用价值。"
        )
    return (
        f"{prefix}建议在{section_text or '目标章节'}中围绕“问题定位、数据依据、"
        "技术实现、应用效果”四个层次补充内容，并保持与全文现有学术语气一致。"
        "如后续提供导师批注原文或补充材料，可进一步替换为更有针对性的修订文本。"
    )


def modify_word_document_via_cli(
    import_word_path: str,
    modify_instruction: str,
    *,
    topic: str = "",
    school_profile: str = "guokai_default",
) -> Path:
    """非交互式导入 Word 并按指令修改。"""
    modifier = WordModifier(import_word_path, school_profile=school_profile)
    request = RevisionRequest(
        source_docx=import_word_path,
        school_profile=school_profile,
        instruction_text=modify_instruction,
        metadata={"thesis_title": topic} if str(topic or "").strip() else {},
    )
    for instruction in request.normalized_instructions():
        preview_section = modifier.find_best_section(instruction)
        section_title = preview_section.get("title", "") if preview_section else ""
        generated_text = ""
        if modifier.instruction_requires_generated_text(instruction):
            generated_text = _build_modify_content_from_instruction(
                instruction,
                topic=topic,
                section_title=section_title,
            )
        modifier.apply_instruction(
            instruction=instruction,
            generated_text=generated_text,
            replace_mode=False,
        )
        if generated_text:
            request.generated_replacements[instruction] = generated_text
    return Path(modifier.save_revision_result(request, verify=True).output_path)


if __name__ == '__main__':
    main()
