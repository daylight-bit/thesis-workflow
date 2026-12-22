from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
import unittest

from src.tools.fix_priority_theses import _build_yuan_config_from_proposal_docx


class YuanProposalRebuildTests(unittest.TestCase):
    def test_build_yuan_config_from_proposal_docx_matches_proposal_outline(self) -> None:
        proposal_candidates = sorted(Path(r"F:\Data Set").glob("*2445001250583* (1).docx"))
        source_candidates = sorted(Path("output").rglob("*2445001250583*_终稿核验版_v3.docx"))
        if not proposal_candidates or not source_candidates:
            self.skipTest("原达鹏开题报告或 v3 源稿不存在，跳过本地集成回归。")

        config, proposal_path, source_path = _build_yuan_config_from_proposal_docx(proposal_candidates[0])

        self.assertEqual(proposal_path, proposal_candidates[0].resolve())
        self.assertEqual(source_path, source_candidates[0].resolve())
        self.assertEqual(config.title, "广西平陆运河沿线水土保持措施在水利工程建设中的应用研究")
        self.assertEqual(config.author, "原达鹏")
        self.assertEqual(
            [chapter.get("title") for chapter in config.chapters],
            ["绪论", "理论基础与文献综述", "现状与问题分析", "对策建议", "结论"],
        )
        self.assertIn("## （一）研究背景与意义", config.sections["绪论"])
        self.assertIn("## （四）论文结构安排", config.sections["绪论"])
        self.assertIn("## （一）现状描述与数据", config.sections["现状与问题分析"])
        self.assertIn("### 工程区位、建设目标与综合功能", config.sections["现状与问题分析"])
        self.assertIn("## （四）小结", config.sections["对策建议"])
        self.assertIn("## （三）研究局限与展望", config.sections["结论"])


if __name__ == "__main__":
    unittest.main()

