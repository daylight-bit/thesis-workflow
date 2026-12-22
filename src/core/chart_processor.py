# -*- coding: utf-8 -*-
"""
图表处理器

负责：
1. 解析章节内容中的图表/表格需求标记
2. 使用当前任务已核验的数据在本地生成图表图片
3. 生成 Word 原生表格
4. 管理图表编号

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import re
import json
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field

from .project_paths import get_project_paths


def _normalize_source_refs(value: Any) -> List[str]:
    """兼容单个来源编号和来源编号列表，避免把 S01 拆成三个字符。"""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item or "").strip() for item in value if str(item or "").strip()]


@dataclass
class FigureItem:
    """图表项"""
    fig_type: str  # bar_chart, line_chart, pie_chart, flow_chart, structure_chart
    title: str
    data: Dict[str, Any]
    description: str = ""
    source: str = ""
    source_refs: List[str] = field(default_factory=list)
    image_path: Optional[str] = None
    number: int = 0  # 图表编号


@dataclass
class TableItem:
    """表格项"""
    title: str
    headers: List[str]
    rows: List[List[str]]
    source: str = ""
    source_refs: List[str] = field(default_factory=list)
    number: int = 0  # 表格编号


@dataclass
class ProcessedContent:
    """处理后的内容"""
    text: str  # 清理标记后的文本
    figures: List[FigureItem] = field(default_factory=list)
    tables: List[TableItem] = field(default_factory=list)


class ChartProcessor:
    """图表处理器"""

    # 图表需求标记正则
    FIGURE_PATTERN = r'<!--FIGURE_REQ:(.*?)-->'
    TABLE_PATTERN = r'<!--TABLE_REQ:(.*?)-->'

    def __init__(self, output_dir: str = None):
        """初始化"""
        project_paths = get_project_paths()
        if output_dir:
            resolved_output_dir = Path(output_dir)
            if not resolved_output_dir.is_absolute():
                resolved_output_dir = project_paths.repo_root / resolved_output_dir
            self.output_dir = resolved_output_dir
        else:
            self.output_dir = project_paths.charts_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # 全局编号计数器
        self.figure_counter = 0
        self.table_counter = 0

        # 本地图表生成器（延迟初始化）
        self._local_generator = None

    @property
    def local_generator(self):
        """延迟初始化不联网的确定性图表生成器。"""
        if self._local_generator is None:
            try:
                from .local_chart_generator import LocalChartGenerator
                self._local_generator = LocalChartGenerator(
                    output_dir=str(self.output_dir)
                )
            except Exception as e:
                print(f"[WARN] 本地图表生成器初始化失败: {e}")
                self._local_generator = None
        return self._local_generator

    def parse_content(self, content: str) -> ProcessedContent:
        """
        解析章节内容，提取图表和表格需求

        Args:
            content: 章节原始内容（含标记）

        Returns:
            ProcessedContent: 处理后的内容
        """
        figures = []
        tables = []

        # 提取图表需求
        for match in re.finditer(self.FIGURE_PATTERN, content, re.DOTALL):
            try:
                fig_json = json.loads(match.group(1).strip())
                self.figure_counter += 1
                figures.append(FigureItem(
                    fig_type=fig_json.get("type", "bar_chart"),
                    title=fig_json.get("title", ""),
                    data=fig_json.get("data", {}),
                    description=fig_json.get("description", ""),
                    source=fig_json.get("source", ""),
                    source_refs=_normalize_source_refs(fig_json.get("source_refs") or fig_json.get("data_source_refs")),
                    number=self.figure_counter
                ))
            except json.JSONDecodeError:
                continue

        # 提取表格需求
        for match in re.finditer(self.TABLE_PATTERN, content, re.DOTALL):
            try:
                table_json = json.loads(match.group(1).strip())
                self.table_counter += 1
                tables.append(TableItem(
                    title=table_json.get("title", ""),
                    headers=table_json.get("headers", []),
                    rows=table_json.get("rows", []),
                    source=table_json.get("source", ""),
                    source_refs=_normalize_source_refs(table_json.get("source_refs") or table_json.get("data_source_refs")),
                    number=self.table_counter
                ))
            except json.JSONDecodeError:
                continue

        # 清理标记，保留占位符
        cleaned_text = self._clean_markers(content, figures, tables)

        return ProcessedContent(
            text=cleaned_text,
            figures=figures,
            tables=tables
        )

    def _clean_markers(
        self,
        content: str,
        figures: List[FigureItem],
        tables: List[TableItem]
    ) -> str:
        """清理标记，替换为占位符"""
        result = content

        # 替换图表标记为占位符
        fig_idx = 0
        def replace_figure(match):
            nonlocal fig_idx
            if fig_idx < len(figures):
                placeholder = f"[[FIGURE_{figures[fig_idx].number}]]"
                fig_idx += 1
                return placeholder
            return ""
        result = re.sub(self.FIGURE_PATTERN, replace_figure, result, flags=re.DOTALL)

        # 替换表格标记为占位符
        table_idx = 0
        def replace_table(match):
            nonlocal table_idx
            if table_idx < len(tables):
                placeholder = f"[[TABLE_{tables[table_idx].number}]]"
                table_idx += 1
                return placeholder
            return ""
        result = re.sub(self.TABLE_PATTERN, replace_table, result, flags=re.DOTALL)

        return result

    def generate_figures(self, figures: List[FigureItem]) -> List[FigureItem]:
        """
        使用已登记数据在本地生成图表图片

        Args:
            figures: 图表列表

        Returns:
            更新了 image_path 的图表列表
        """
        if not self.local_generator:
            print("[WARN] 本地图表生成器不可用，跳过图表生成")
            return figures

        for fig in figures:
            print(f"[生成图表] 图{fig.number}  {fig.title}")

            from .local_chart_generator import ChartRequest
            request = ChartRequest(
                chart_type=fig.fig_type,
                title=fig.title,
                data=fig.data,
                description=fig.description,
                number=fig.number,
                source=fig.source,
            )

            result = self.local_generator.generate_chart(request)
            if result.success:
                fig.image_path = result.image_path
                print(f"  [OK] 已保存: {result.image_path}")
            else:
                print(f"  [ERROR] 生成失败: {result.error}")

        return figures

    def reset_counters(self):
        """重置编号计数器（新论文时调用）"""
        self.figure_counter = 0
        self.table_counter = 0


def process_chapter_content(
    content: str,
    processor: ChartProcessor = None,
    generate_images: bool = True
) -> ProcessedContent:
    """
    便捷函数：处理章节内容

    Args:
        content: 章节原始内容
        processor: 图表处理器（可选，会自动创建）
        generate_images: 是否生成图表图片

    Returns:
        ProcessedContent: 处理后的内容
    """
    if processor is None:
        processor = ChartProcessor()

    # 解析内容
    processed = processor.parse_content(content)

    # 生成图表图片
    if generate_images and processed.figures:
        processed.figures = processor.generate_figures(processed.figures)

    return processed


# 测试代码
if __name__ == "__main__":
    print("测试图表处理器...")

    # 模拟章节内容
    test_content = '''
## 发展现状分析

根据广西统计年鉴2025数据，2024年广西农村电商交易额达到892亿元。

<!--FIGURE_REQ:{"type":"bar_chart","title":"2022-2024年广西农村电商交易额","data":{"labels":["2022年","2023年","2024年"],"values":[650,780,892],"unit":"亿元"},"description":"展示增长趋势"}-->

如图1所示，交易额呈现稳步增长态势。

各地市发展情况如下：

<!--TABLE_REQ:{"title":"广西主要地市农村电商发展情况","headers":["地市","交易额(亿元)","增长率(%)"],"rows":[["南宁市","156","12.5"],["柳州市","98","15.2"]]}-->

如表1所示，南宁市位居首位。
'''

    processor = ChartProcessor()
    result = processor.parse_content(test_content)

    print(f"\n提取到 {len(result.figures)} 个图表需求:")
    for fig in result.figures:
        print(f"  图{fig.number}: {fig.title} ({fig.fig_type})")

    print(f"\n提取到 {len(result.tables)} 个表格需求:")
    for table in result.tables:
        print(f"  表{table.number}: {table.title}")

    print(f"\n清理后的文本（前500字）:")
    print(result.text[:500])
