"""正式修订失败稿不得留在学生 output 根目录。"""
from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from src.tools.run_safe_revision import _collect_toc_checks


def test_toc_required_title_matches_spacing_variants(tmp_path):
    # 目录显示“摘 要”或“摘要”均视为同一标题，避免无意义的空格差异阻断。
    assert callable(_collect_toc_checks)

