# -*- coding: utf-8 -*-
"""独立测试参考文献检索。

用法示例：
    python test_reference_search.py
    python test_reference_search.py --topic "基层社会治理现代化视角下社区网格化管理优化研究：以柳州市城中区为例" --major "行政管理" --count 8
"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

import argparse
import json
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.codex_client import CodexClient, CodexThesisGenerator  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="独立测试 Codex 真实参考文献检索")
    parser.add_argument("--topic", help="论文题目")
    parser.add_argument("--major", default="行政管理", help="专业，默认：行政管理")
    parser.add_argument("--count", type=int, default=4, help="目标文献数量，默认：4")
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="同时输出 JSON 结果文件到 workflow_states/reference_search_last.json",
    )
    return parser.parse_args()


def prompt_if_missing(args: argparse.Namespace) -> tuple[str, str, int]:
    topic = (args.topic or "").strip()
    major = (args.major or "").strip() or "行政管理"
    count = max(1, int(args.count or 4))

    if not topic:
        print("=" * 60)
        print("参考文献检索测试")
        print("=" * 60)
        print("提示：测试时建议先用 4 篇，避免等待过久。")
        topic = input("请输入论文题目: ").strip()
        if not topic:
            raise SystemExit("题目不能为空")

    return topic, major, count


def main() -> int:
    args = parse_args()
    topic, major, count = prompt_if_missing(args)

    print("\n" + "=" * 60)
    print("开始测试 Codex 真实参考文献检索")
    print("=" * 60)
    print(f"题目: {topic}")
    print(f"专业: {major}")
    print(f"目标数量: {count}")

    start = time.time()
    generator = CodexThesisGenerator(CodexClient())
    references = generator.generate_references(topic, major, count)
    elapsed = time.time() - start

    print("\n" + "=" * 60)
    print(f"检索完成，用时: {elapsed:.1f} 秒")
    print(f"实际获取: {len(references)} 篇")
    print("=" * 60)

    for ref in references:
        print(ref)

    if args.json_output:
        output_path = ROOT / "workflow_states" / "reference_search_last.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output = {
            "topic": topic,
            "major": major,
            "count": count,
            "elapsed_seconds": round(elapsed, 1),
            "references": references,
        }
        output_path.write_text(
            json.dumps(output, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n[OK] JSON 结果已保存: {output_path}")

    if not references:
        print("\n[WARN] 未检索到真实文献")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

