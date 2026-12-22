"""目录视觉门禁：单独一条目录项的页面不得判定为合格。"""
from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import fitz

from src.core.dual_render_validator import inspect_rendered_toc_alignment


def test_toc_page_with_single_entry_is_blocked(tmp_path):
    path = tmp_path / "toc.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((60, 100), "绪论........................................1")
    page = pdf.new_page()
    page.insert_text((60, 100), "（四）孤立目录项.............................9")
    page.insert_text((60, 130), "五、成因分析.................................11")
    pdf.save(path)
    pdf.close()
    result = inspect_rendered_toc_alignment(path)
    assert result["available"]
    assert not result["passed"]
    assert result["isolated_pages"]
