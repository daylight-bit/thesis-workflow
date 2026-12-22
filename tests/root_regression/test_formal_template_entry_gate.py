"""正式终稿不能绕过官方模板回填入口。"""
from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import json
import pytest

from src.tools.run_safe_revision import run_safe_revision


def test_formal_revision_requires_template_rebuild(tmp_path):
    metadata = tmp_path / "metadata.json"
    spec = tmp_path / "spec.json"
    metadata.write_text(json.dumps({"student_name": "测试", "student_id": "1", "major": "会计学", "thesis_title": "测试"}), encoding="utf-8")
    spec.write_text(json.dumps({"formal_requested": True, "revision_type": "auto"}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="官方模板回填入口"):
        run_safe_revision(source_docx=tmp_path / "missing.docx", metadata_file=metadata, revision_spec=spec)
