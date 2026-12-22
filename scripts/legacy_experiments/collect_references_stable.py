# -*- coding: utf-8 -*-
"""稳定模式采集真实参考文献。

策略：
1. 每轮只向 Codex 请求 1 篇，降低超时概率。
2. 自动传入已有标题，避免重复。
3. 自动汇总并保存 JSON 结果。
"""

from __future__ import annotations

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
    parser = argparse.ArgumentParser(description="稳定模式采集真实参考文献")
    parser.add_argument("--topic", required=True, help="论文题目")
    parser.add_argument("--major", default="行政管理", help="专业")
    parser.add_argument("--target", type=int, default=4, help="目标文献数量")
    parser.add_argument("--max-rounds", type=int, default=8, help="最多尝试轮数")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    topic = args.topic.strip()
    major = args.major.strip() or "行政管理"
    target = max(1, int(args.target or 4))
    max_rounds = max(target, int(args.max_rounds or target))

    print("=" * 60)
    print("稳定模式采集真实参考文献")
    print("=" * 60)
    print(f"题目: {topic}")
    print(f"专业: {major}")
    print(f"目标数量: {target}")
    print(f"最多轮数: {max_rounds}")

    generator = CodexThesisGenerator(CodexClient())
    collected: list[str] = []
    existing_titles: list[str] = []
    start = time.time()

    for round_no in range(1, max_rounds + 1):
        if len(collected) >= target:
            break

        print(f"\n[Round {round_no}] 开始检索第 {len(collected) + 1} 篇...")
        refs = generator.search_references(
            topic,
            major,
            count=1,
            existing_titles=existing_titles,
        )
        if not refs:
            print("[WARN] 本轮未获取到新文献")
            continue

        ref = refs[0]
        if ref not in collected:
            collected.append(ref)
            title = generator._extract_reference_title(ref)
            if title:
                existing_titles.append(title)
            print(f"[OK] 新增 {len(collected)}/{target}: {ref}")
        else:
            print("[INFO] 本轮结果重复，已跳过")

    elapsed = time.time() - start
    output_path = ROOT / "workflow_states" / "reference_search_stable_last.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output = {
        "topic": topic,
        "major": major,
        "target": target,
        "elapsed_seconds": round(elapsed, 1),
        "references": collected,
    }
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print(f"采集完成，用时: {elapsed:.1f} 秒")
    print(f"实际获取: {len(collected)} 篇")
    print("=" * 60)
    for ref in collected:
        print(ref)
    print(f"\n[OK] 结果已保存: {output_path}")

    return 0 if collected else 1


if __name__ == "__main__":
    raise SystemExit(main())
