#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
验证“专业化关键词提炼 + 题目即时生成检索计划”是否满足需求。

验证内容：
1. 关键文件可以成功编译
2. QueryPlanner 对不同专业题目不会只用原题检索
3. QueryPlanner 会注入对应专业的固定方向词/领域词
4. 题目确定后立即同步检索计划的代码触发点存在
5. 独立抓文献入口支持输入专业并传入检索链路
"""

from __future__ import annotations

from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from pathlib import Path
from typing import Dict, List

from src.core.query_planner import QueryPlanner


PROJECT_ROOT = Path(__file__).resolve().parent


def assert_true(condition: bool, message: str) -> None:
    """简洁断言，失败时抛出 AssertionError。"""
    if not condition:
        raise AssertionError(message)


def compile_key_files() -> None:
    """编译关键文件，确保没有语法错误。"""
    targets = [
        PROJECT_ROOT / "src" / "core" / "query_planner.py",
        PROJECT_ROOT / "src" / "core" / "reference_manager.py",
        PROJECT_ROOT / "src" / "core" / "workflow.py",
        PROJECT_ROOT / "src" / "core" / "legacy_text_generator.py",
        PROJECT_ROOT / "thesis_assistant.py",
    ]

    for path in targets:
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec")
        print(f"[PASS] 编译通过: {path.name}")


def validate_query_planner_samples() -> None:
    """验证不同专业题目都能生成专业化检索计划。"""
    planner = QueryPlanner()
    samples: List[Dict[str, object]] = [
        {
            "major": "行政管理",
            "topic": "广西数字政府背景下基层政务服务效能提升路径研究",
            "expect_any": ["公共管理", "数字政府", "公共服务", "基层治理"],
        },
        {
            "major": "计算机科学与技术",
            "topic": "面向智慧校园的学生行为识别系统设计与实现",
            "expect_any": ["计算机", "系统架构", "算法优化", "智能系统"],
        },
        {
            "major": "护理学",
            "topic": "老年糖尿病患者延续性护理干预效果研究",
            "expect_any": ["护理", "护理干预", "临床护理", "循证护理"],
        },
        {
            "major": "法学",
            "topic": "跨境电商消费者权益保护的法律规制研究",
            "expect_any": ["法律", "法律规制", "权利保障", "司法救济"],
        },
        {
            "major": "小学教育",
            "topic": "家校社协同视角下小学生心理危机干预的实践逻辑研究——基于桂林市七星区的个案考察",
            "expect_any": ["家校社协同", "小学生", "心理危机干预", "心理健康"],
        },
    ]

    for sample in samples:
        major = str(sample["major"])
        topic = str(sample["topic"])
        expect_any = [str(item) for item in sample["expect_any"]]

        plan = planner.plan(
            topic=topic,
            major=major,
            mode="precision",
            enable_ai=False,
        )

        queries = plan.flat_queries()
        merged_text = " | ".join(plan.core_keywords + queries)

        assert_true(queries[:1] != [topic], f"{major} 仍然只用原题检索")
        assert_true(len(queries) >= 3, f"{major} 生成的查询数量不足")
        assert_true("学术术语" not in merged_text, f"{major} 仍混入低质量词: 学术术语")
        assert_true(
            any(term in merged_text for term in expect_any),
            f"{major} 没有注入预期的专业方向词",
        )

        print(
            f"[PASS] {major}: 关键词={plan.core_keywords[:6]} | "
            f"首轮查询={queries[:4]}"
        )


def validate_code_wiring() -> None:
    """验证关键代码触发点和传参链路存在。"""
    thesis_assistant = (PROJECT_ROOT / "thesis_assistant.py").read_text(encoding="utf-8")
    reference_manager = (PROJECT_ROOT / "src" / "core" / "reference_manager.py").read_text(
        encoding="utf-8"
    )

    wiring_checks = {
        "题目确定后立即同步关键词规划": "_sync_topic_retrieval_plan(self.state.selected_topic)" in thesis_assistant
        or "_sync_topic_retrieval_plan(title)" in thesis_assistant,
        "同步阶段使用规则模式即时生成": "_build_reference_query_plan(topic, enable_ai=False)" in thesis_assistant,
        "文献检索阶段允许 AI 增强规划": "_build_reference_query_plan(topic, enable_ai=True)" in thesis_assistant,
        "同步阶段会展示研究对象": "[检索规划] 研究对象:" in thesis_assistant,
        "同步阶段会展示首轮查询": "[检索规划] 首轮查询:" in thesis_assistant,
        "独立抓文献入口支持输入专业": "请输入专业（留空则按通用规则提词）" in thesis_assistant,
        "独立抓文献入口传入 major": "major=major" in thesis_assistant,
        "ReferenceManager 支持 major 入参": "major: str = \"\"" in reference_manager,
        "ReferenceManager 用 major 构建 query plan": "_ensure_query_plan(keyword, query_plan, major=major)" in reference_manager,
    }

    for description, passed in wiring_checks.items():
        assert_true(passed, f"缺少关键链路: {description}")
        print(f"[PASS] {description}")


def main() -> None:
    print("=" * 80)
    print("开始验证专业化检索关键词改造")
    print("=" * 80)

    compile_key_files()
    validate_query_planner_samples()
    validate_code_wiring()

    print("=" * 80)
    print("[PASS] 所有核心需求验证通过")
    print("=" * 80)


if __name__ == "__main__":
    main()

