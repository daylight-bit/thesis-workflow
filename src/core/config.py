"""
配置管理模块。

统一以仓库根目录为基准加载配置、环境变量和运行时目录，
避免不同模块因相对路径基准不同而把产物写到错误位置。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml
from dotenv import load_dotenv

from .project_paths import get_project_paths


class Config:
    """配置管理器。"""

    def __init__(self, config_path: Optional[str | Path] = None):
        self.paths = get_project_paths()
        self.paths.ensure_runtime_dirs()

        self.env_path = self.paths.repo_root / ".env"
        load_dotenv(self.env_path, override=True)

        resolved_config_path = self._resolve_config_path(config_path)
        self.config_path = resolved_config_path
        self._config: dict[str, Any] = {}
        self._load_config(resolved_config_path)

    def _resolve_config_path(self, config_path: Optional[str | Path]) -> Path:
        """解析配置文件路径。"""
        if config_path is None:
            return self.paths.config_dir / "config.yaml"

        path = Path(config_path).expanduser()
        if path.is_absolute():
            return path
        return self.paths.repo_root / path

    def _load_config(self, config_path: Path) -> None:
        """加载 YAML 配置文件。"""
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as file:
                self._config = yaml.safe_load(file) or {}
            return

        example_path = config_path.parent / "config.example.yaml"
        if example_path.exists():
            with open(example_path, "r", encoding="utf-8") as file:
                self._config = yaml.safe_load(file) or {}

    def _resolve_repo_relative_path(self, path_value: str | Path, default: Path) -> Path:
        """将可能的相对路径统一解析为仓库根目录下的绝对路径。"""
        if not path_value:
            return default

        path = Path(path_value).expanduser()
        if path.is_absolute():
            return path
        return self.paths.repo_root / path

    def get(self, key: str, default: Any = None) -> Any:
        """
        获取配置值，支持点号分隔的嵌套键。

        例如：`config.get("claude.api_key")`
        """
        keys = key.split(".")
        value: Any = self._config

        for item in keys:
            if isinstance(value, dict) and item in value:
                value = value[item]
            else:
                return default

        return value

    @property
    def claude_api_key(self) -> str:
        """获取 Claude API 密钥，优先从环境变量读取。"""
        return os.getenv("ANTHROPIC_API_KEY") or self.get("claude.api_key", "")

    @property
    def claude_base_url(self) -> Optional[str]:
        """获取 Claude API 基础 URL。"""
        return os.getenv("ANTHROPIC_BASE_URL") or self.get("claude.base_url")

    @property
    def claude_model(self) -> str:
        """获取 Claude 模型名称。"""
        return os.getenv("CLAUDE_MODEL") or self.get(
            "claude.model",
            "claude-3-5-sonnet-20241022",
        )

    @property
    def gemini_api_key(self) -> str:
        """获取 Gemini API 密钥。"""
        return os.getenv("GEMINI_API_KEY") or self.get("gemini.api_key", "")

    @property
    def gemini_api_endpoint(self) -> str:
        """获取 Gemini API 代理地址。"""
        return os.getenv("GEMINI_API_ENDPOINT") or self.get(
            "gemini.api_endpoint",
            "http://127.0.0.1:8045",
        )

    @property
    def gemini_model(self) -> str:
        """获取 Gemini 文本模型名称。"""
        return os.getenv("GEMINI_MODEL") or self.get("gemini.model", "gemini-3-pro-high")

    @property
    def gemini_image_model(self) -> str:
        """获取 Gemini 图像模型名称。"""
        return os.getenv("GEMINI_IMAGE_MODEL") or self.get(
            "gemini.image_model",
            "gemini-3-pro-image",
        )

    @property
    def max_tokens(self) -> int:
        """获取最大 token 数。"""
        return self.get("claude.max_tokens", 4096)

    @property
    def project_root(self) -> Path:
        """仓库根目录。"""
        return self.paths.repo_root

    @property
    def logs_dir(self) -> Path:
        """统一日志目录。"""
        return self.paths.logs_dir

    @property
    def templates_dir(self) -> Path:
        """统一模板目录。"""
        return self.paths.templates_dir

    @property
    def output_dir(self) -> Path:
        """输出目录，统一解析为仓库根目录下的绝对路径。"""
        output_path = self.get("output.directory", "./output")
        return self._resolve_repo_relative_path(output_path, self.paths.output_dir)

    @property
    def thesis_config(self) -> dict:
        """获取论文相关配置。"""
        return self.get("thesis", {})


_config: Optional[Config] = None


def get_config() -> Config:
    """获取全局配置实例。"""
    global _config
    if _config is None:
        _config = Config()
    return _config


def reset_config() -> Config:
    """重置并重新加载全局配置实例。"""
    global _config
    _config = None
    return get_config()


def save_env_config(api_key: str = None, base_url: str = None, model: str = None) -> bool:
    """
    保存 API 配置到仓库根目录下的 `.env` 文件。

    Args:
        api_key: API Key
        base_url: API Base URL
        model: 模型名称

    Returns:
        是否保存成功
    """
    try:
        env_path = get_project_paths().repo_root / ".env"

        existing: dict[str, str] = {}
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as file:
                for line in file:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        existing[key.strip()] = value.strip()

        if api_key is not None and api_key.strip():
            existing["ANTHROPIC_API_KEY"] = api_key.strip()
        if base_url is not None and base_url.strip():
            existing["ANTHROPIC_BASE_URL"] = base_url.strip()
        if model is not None and model.strip():
            existing["CLAUDE_MODEL"] = model.strip()

        with open(env_path, "w", encoding="utf-8") as file:
            for key, value in existing.items():
                file.write(f"{key}={value}\n")

        load_dotenv(env_path, override=True)
        reset_config()
        return True
    except Exception as exc:
        print(f"保存配置失败: {exc}")
        return False


MODEL_OPTIONS = {
    "Claude Opus 4.5": "claude-opus-4-5-20251101",
    "Claude Sonnet 4": "claude-sonnet-4-20250514",
    "Claude 3.5 Sonnet": "claude-3-5-sonnet-20241022",
}
DEFAULT_MODEL = "claude-opus-4-5-20251101"


class ProcessingConfig:
    """处理相关配置。"""

    MIN_PARAGRAPH_LENGTH = 50
    API_TIMEOUT_SECONDS = 300
    MAX_INPUT_LENGTH = 50000
    MAX_RETRIES = 3


class ThesisDefaults:
    """论文默认配置。"""

    TOTAL_WORD_COUNT = 10000
    ABSTRACT_MIN_WORDS = 300
    KEYWORDS_COUNT = 5
    REFERENCES_COUNT = 10
    DEFENSE_WORD_COUNT = 2500
