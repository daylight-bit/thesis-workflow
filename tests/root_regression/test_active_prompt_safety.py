"""活跃写作提示和历史兼容生成层的学术诚信回归。"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path

from src.core.legacy_remote_generator import GeminiClient, GeminiThesisGenerator


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ACTIVE_FILES = (
    PROJECT_ROOT / "prompts" / "system.md",
    PROJECT_ROOT / "prompts" / "section.md",
    PROJECT_ROOT / "src" / "prompts" / "system.md",
    PROJECT_ROOT / "src" / "core" / "legacy_remote_generator.py",
    PROJECT_ROOT / "src" / "core" / "text_processor.py",
)
FORBIDDEN_ACTIVE_PHRASES = (
    "反AI检测",
    "核心反AI",
    "通过 ZeroGPT",
    "GPTZero",
    "AIGC检测器",
    "降低AI检测率",
    "根据实地调研情况",
    "从访谈情况来看",
    "AI 生成补充",
    "降级到 AI 生成",
)


def test_active_prompts_do_not_request_detection_evasion_or_fake_research() -> None:
    for path in ACTIVE_FILES:
        text = path.read_text(encoding="utf-8-sig")
        found = [phrase for phrase in FORBIDDEN_ACTIVE_PHRASES if phrase in text]
        assert not found, f"{path} 仍包含已禁用提示：{found}"


def test_gemini_loads_root_writing_contract() -> None:
    client = object.__new__(GeminiClient)
    client._system_prompt = None
    prompt = client._load_system_prompt()
    assert "论文写作契约 v7" in prompt
    assert "不得编造数据、调查、案例结论、参考文献" in prompt


def test_ai_only_reference_generation_is_disabled() -> None:
    generator = object.__new__(GeminiThesisGenerator)
    assert generator.generate_ai_references("测试题目", "行政管理", count=5) == []


def test_provider_named_full_text_modules_are_not_active_project_entries() -> None:
    assert not (PROJECT_ROOT / "src" / "core" / "claude_client.py").exists()
    assert not (PROJECT_ROOT / "src" / "core" / "gemini_client.py").exists()
    assert not (PROJECT_ROOT / "src" / "core" / "claude_client.py.broken_backup").exists()
    for filename in ("legacy_text_generator.py", "legacy_remote_generator.py"):
        text = (PROJECT_ROOT / "src" / "core" / filename).read_text(encoding="utf-8-sig")
        assert "不属于 ChatGPT/Codex 桌面论文工作流" in text or "ChatGPT/Codex 桌面论文工作流不调用" in text


if __name__ == "__main__":
    test_active_prompts_do_not_request_detection_evasion_or_fake_research()
    test_gemini_loads_root_writing_contract()
    test_ai_only_reference_generation_is_disabled()
    test_provider_named_full_text_modules_are_not_active_project_entries()
    print("test_active_prompt_safety: PASS")
