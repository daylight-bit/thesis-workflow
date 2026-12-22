"""
文档导出协调模块。

集中管理论文、开题报告、修改版文档和运行摘要的命名与输出路径，
避免这些规则散落在入口脚本中重复实现。
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional

from .format_profiles import resolve_school_format_profile
from .guokai_template_policy import get_fixed_proposal_template_path, is_guokai_profile
from .output_organization import build_delivery_filename
from .project_paths import ProjectPaths, get_project_paths


def sanitize_filename(name: str, max_length: int = 80) -> str:
    """清理文件名，移除非法字符并提供兜底名称。"""
    clean_name = unicodedata.normalize("NFKC", str(name or ""))
    clean_name = re.sub(r"[\u0000-\u001f]+", "", clean_name)
    clean_name = re.sub(r"\s+", " ", clean_name).strip()
    clean_name = re.sub(r'[\\/:*?"<>|]', "_", clean_name)
    # 中文论文题目中的破折号是题目正文的一部分，应保留在交付文件名中。
    clean_name = clean_name.strip(" ._")
    clean_name = clean_name[:max_length].strip(" ._")
    if not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", clean_name):
        return "未命名"
    return clean_name or "未命名"


class DocumentOutputCoordinator:
    """统一处理导出文件路径与模板路径。"""

    def __init__(self, project_paths: Optional[ProjectPaths] = None):
        self.paths = project_paths or get_project_paths()
        self.paths.ensure_runtime_dirs()

    def student_output_dir(self, student_name: str = "") -> Path:
        """获取按学生分类的输出目录。"""
        output_dir = self.paths.student_output_dir(student_name)
        output_dir.mkdir(parents=True, exist_ok=True)
        return output_dir

    def build_base_filename(
        self,
        student_name: str,
        major: str,
        title: str,
        student_id: str = "",
    ) -> str:
        """生成统一的基础文件名。"""
        parts = []
        if student_id and str(student_id).strip():
            parts.append(str(student_id).strip())
        for value in (student_name, major, title):
            text = str(value or "").strip()
            if text:
                parts.append(text)
        return sanitize_filename("_".join(parts) or "未命名论文")

    def proposal_output_path(
        self,
        student_name: str,
        major: str,
        title: str,
        student_id: str = "",
    ) -> Path:
        """生成开题报告输出路径。"""
        filename = build_delivery_filename(
            student_id=student_id,
            student_name=student_name,
            major=major,
            thesis_title=title,
            document_label="开题报告",
        ).removesuffix(".docx")
        return self.student_output_dir(student_name) / f"{filename}.docx"

    def thesis_output_path(
        self,
        student_name: str,
        major: str,
        title: str,
        student_id: str = "",
    ) -> Path:
        """生成论文正文输出路径。"""
        filename = build_delivery_filename(
            student_id=student_id,
            student_name=student_name,
            major=major,
            thesis_title=title,
            document_label="论文",
        ).removesuffix(".docx")
        return self.student_output_dir(student_name) / f"{filename}.docx"

    def modified_output_path(
        self,
        original_file_path: str | Path,
        student_name: str,
        now: Optional[datetime] = None,
    ) -> Path:
        """生成修改版文档输出路径。"""
        original_name = sanitize_filename(Path(original_file_path).stem or "未命名文档")
        timestamp = now or datetime.now()
        new_filename = f"{original_name}（修改版{timestamp.strftime('%Y-%m-%d')}）.docx"
        return self.student_output_dir(student_name) / new_filename

    def run_summary_path(self, topic_name: str) -> Path:
        """生成运行摘要 JSON 路径。"""
        self.paths.logs_dir.mkdir(parents=True, exist_ok=True)
        safe_topic_name = sanitize_filename(topic_name or "未命名论文")
        return self.paths.logs_dir / f"{safe_topic_name}_summary.json"

    def template_path(self, template_name: str) -> Path:
        """获取模板路径。"""
        return self.paths.template_path(template_name)

    def thesis_template_path(self, profile: Optional[object] = None) -> Path:
        """按学校格式档案获取论文模板路径。"""
        resolved_profile = resolve_school_format_profile(profile)
        return self.template_path(resolved_profile.thesis_template_name)

    def proposal_docxtpl_template_path(self, profile: Optional[object] = None) -> Path:
        """按学校格式档案获取开题报告 docxtpl 模板路径。"""
        resolved_profile = resolve_school_format_profile(profile)
        if is_guokai_profile(resolved_profile):
            return get_fixed_proposal_template_path()
        return self.template_path(resolved_profile.proposal_docxtpl_template_name)
