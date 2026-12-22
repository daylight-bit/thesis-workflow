# -*- coding: utf-8 -*-
"""
项目路径管理。

统一维护仓库根目录下的关键路径，避免不同模块各自用 `Path(__file__)`
拼接目录，导致输出、日志、模板和配置落点不一致。
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class ProjectPaths:
    """项目关键目录集合。"""

    repo_root: Path
    src_root: Path
    config_dir: Path
    templates_dir: Path
    docs_dir: Path
    output_dir: Path
    data_dir: Path
    logs_dir: Path
    workflow_states_dir: Path
    prompts_dir: Path
    user_content_dir: Path
    user_references_dir: Path

    def ensure_runtime_dirs(self) -> None:
        """确保运行期常用目录存在。"""
        for path in (self.output_dir, self.logs_dir, self.workflow_states_dir):
            path.mkdir(parents=True, exist_ok=True)

    @property
    def charts_dir(self) -> Path:
        """图表默认输出目录。"""
        return self.output_dir / "charts"

    def student_output_dir(self, student_name: str = "") -> Path:
        """返回按学生分类的输出目录。"""
        if student_name:
            return self.output_dir / student_name
        return self.output_dir

    def template_path(self, template_name: str) -> Path:
        """返回模板文件绝对路径。"""
        return self.templates_dir / template_name


@lru_cache(maxsize=1)
def get_project_paths() -> ProjectPaths:
    """获取全局项目路径配置。"""
    repo_root = Path(__file__).resolve().parents[2]
    src_root = repo_root / "src"
    return ProjectPaths(
        repo_root=repo_root,
        src_root=src_root,
        config_dir=repo_root / "config",
        templates_dir=repo_root / "templates",
        docs_dir=repo_root / "docs",
        output_dir=repo_root / "output",
        data_dir=repo_root / "data",
        logs_dir=repo_root / "logs",
        workflow_states_dir=repo_root / "workflow_states",
        prompts_dir=src_root / "prompts",
        user_content_dir=repo_root / "user_supplied_content",
        user_references_dir=repo_root / "user_supplied_references",
    )
