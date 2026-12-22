"""
可选依赖与外部工具探测。

设计目标：
1. 项目优先，不强依赖全局环境。
2. 检测到依赖则增强能力，缺失时显式降级。
3. 把模板渲染、文档解析、语言检查、渲染验收等能力统一收口。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import importlib
from pathlib import Path
import shutil
import os
from typing import Optional

CODEX_LIBREOFFICE_ROOT = Path(r"E:\Codex\tools\LibreOffice")
CODEX_LIBREOFFICE_EXECUTABLE = CODEX_LIBREOFFICE_ROOT / "program" / "soffice.exe"
# 旧版本把用户目录固定到 E:\Codex，换电脑或外发包后会失效。
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
CODEX_LIBREOFFICE_PROFILE_DIR = _PROJECT_ROOT / "_runtime" / "LibreOfficeProfile"


@dataclass(frozen=True)
class OptionalFeatures:
    """当前环境下可用的增强能力。"""

    docxtpl: bool = False
    docxcompose: bool = False
    docx2python: bool = False
    citeproc: bool = False
    language_tool_python: bool = False
    pandoc: bool = False
    zhlint: bool = False
    libreoffice: bool = False
    win32com: bool = False

    @property
    def template_rendering_enabled(self) -> bool:
        """模板渲染能力是否可用。"""
        return self.docxtpl and self.docxcompose

    @property
    def enhanced_docx_parsing_enabled(self) -> bool:
        """增强 DOCX 解析能力是否可用。"""
        return self.docx2python

    @property
    def language_tool_enabled(self) -> bool:
        """LanguageTool 是否可用。"""
        return self.language_tool_python

    @property
    def render_validation_enabled(self) -> bool:
        """渲染级空白页校验是否可用。"""
        return self.libreoffice or self.win32com


def _has_python_module(module_name: str) -> bool:
    try:
        importlib.import_module(module_name)
    except Exception:
        return False
    return True


def _has_command(command_name: str) -> bool:
    return shutil.which(command_name) is not None


def get_libreoffice_executable() -> Optional[str]:
    """返回当前环境可用的 LibreOffice 可执行文件路径。"""
    configured = os.environ.get("THESIS_LIBREOFFICE_EXE", "").strip()
    if configured and Path(configured).exists():
        return str(Path(configured).resolve())
    bundled = _PROJECT_ROOT / "runtime" / "libreoffice" / "program" / "soffice.exe"
    if bundled.exists():
        return str(bundled)
    if CODEX_LIBREOFFICE_EXECUTABLE.exists():
        return str(CODEX_LIBREOFFICE_EXECUTABLE)

    for command_name in ("soffice", "libreoffice"):
        resolved = shutil.which(command_name)
        if resolved:
            return resolved

    common_paths = (
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        Path(os.environ.get("PROGRAMFILES", "")) / "LibreOffice" / "program" / "soffice.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "LibreOffice" / "program" / "soffice.exe",
    )
    for path in common_paths:
        if path.exists():
            return str(path)
    return None


def get_wps_executable() -> Optional[str]:
    """查找 WPS 本地安装路径，兼容用户目录安装。"""
    configured = os.environ.get("THESIS_WPS_EXE", "").strip()
    if configured and Path(configured).exists():
        return str(Path(configured).resolve())
    candidates = []
    for root in (
        Path(os.environ.get("LOCALAPPDATA", "")),
        Path(os.environ.get("PROGRAMFILES", "")),
        Path(os.environ.get("PROGRAMFILES(X86)", "")),
    ):
        if root:
            candidates.extend(root.glob("Kingsoft/WPS Office/*/office6/wps.exe"))
            candidates.extend(root.glob("kingsoft/WPS Office/*/office6/wps.exe"))
    candidates = [path for path in candidates if path.exists()]
    if candidates:
        return str(sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0].resolve())
    return shutil.which("wps.exe")


def get_libreoffice_user_installation_uri() -> str:
    """返回项目约定的 LibreOffice 用户配置目录 URI。"""
    profile = Path(os.environ.get("THESIS_LIBREOFFICE_PROFILE", "")).expanduser() if os.environ.get("THESIS_LIBREOFFICE_PROFILE") else CODEX_LIBREOFFICE_PROFILE_DIR
    profile.mkdir(parents=True, exist_ok=True)
    normalized = profile.resolve().as_posix()
    return f"file:///{normalized}"


@lru_cache(maxsize=1)
def detect_optional_features() -> OptionalFeatures:
    libreoffice_executable = get_libreoffice_executable()
    """探测当前运行环境可用的增强能力。"""
    return OptionalFeatures(
        docxtpl=_has_python_module("docxtpl"),
        docxcompose=_has_python_module("docxcompose"),
        docx2python=_has_python_module("docx2python"),
        citeproc=_has_python_module("citeproc"),
        language_tool_python=_has_python_module("language_tool_python"),
        pandoc=_has_command("pandoc"),
        zhlint=_has_command("zhlint"),
        libreoffice=bool(libreoffice_executable),
        win32com=_has_python_module("win32com.client"),
    )


def optional_feature_summary() -> dict[str, Optional[bool]]:
    """输出简明依赖摘要，便于日志或运行报告使用。"""
    features = detect_optional_features()
    return {
        "docxtpl": features.docxtpl,
        "docxcompose": features.docxcompose,
        "docx2python": features.docx2python,
        "citeproc": features.citeproc,
        "language_tool_python": features.language_tool_python,
        "pandoc": features.pandoc,
        "zhlint": features.zhlint,
        "libreoffice": features.libreoffice,
        "win32com": features.win32com,
    }
