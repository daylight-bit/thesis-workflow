"""基于已登记数据的本地确定性图表生成器。"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Any, Mapping

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


@dataclass
class ChartRequest:
    chart_type: str
    title: str
    data: Mapping[str, Any]
    description: str = ""
    number: int = 0
    source: str = ""
    major: str = ""


@dataclass
class ChartResult:
    success: bool
    image_path: str = ""
    error: str = ""


class LocalChartGenerator:
    """只绘制调用方提供的数据，不联网、不补值、不生成案例结论。"""

    def __init__(self, output_dir: str | Path) -> None:
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_filename(request: ChartRequest) -> str:
        normalized = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", request.title).strip("_")
        digest = hashlib.sha256(
            f"{request.chart_type}|{request.title}|{dict(request.data)}|{request.source}".encode("utf-8")
        ).hexdigest()[:10]
        return f"{normalized[:48] or 'chart'}_{digest}.png"

    @staticmethod
    def _labels_and_values(data: Mapping[str, Any]) -> tuple[list[str], list[float]]:
        labels = [str(item or "").strip() for item in list(data.get("labels", []) or [])]
        raw_values = list(data.get("values", []) or [])
        if not labels or len(labels) != len(raw_values):
            raise ValueError("图表 labels 与 values 必须非空且数量一致")
        try:
            values = [float(item) for item in raw_values]
        except (TypeError, ValueError) as exc:
            raise ValueError("图表 values 必须全部为可核验数值") from exc
        return labels, values

    @staticmethod
    def _configure_fonts() -> None:
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

    def generate_chart(self, request: ChartRequest) -> ChartResult:
        if not str(request.title or "").strip():
            return ChartResult(False, error="图表缺少具体标题")
        if not str(request.source or "").strip():
            return ChartResult(False, error="图表缺少可核验数据来源，禁止生成")
        chart_type = str(request.chart_type or "").strip().lower()
        self._configure_fonts()
        figure, axis = plt.subplots(figsize=(8.2, 4.8), dpi=180)
        try:
            if chart_type in {"bar", "bar_chart"}:
                labels, values = self._labels_and_values(request.data)
                bars = axis.bar(labels, values, color="#3B6EA8")
                axis.bar_label(bars, fmt="%g", padding=3, fontsize=8)
                axis.set_ylabel(str(request.data.get("unit") or "数值"))
            elif chart_type in {"line", "line_chart"}:
                labels, values = self._labels_and_values(request.data)
                axis.plot(labels, values, color="#2C7A7B", marker="o", linewidth=2)
                axis.set_ylabel(str(request.data.get("unit") or "数值"))
                axis.grid(axis="y", alpha=0.25)
            elif chart_type in {"pie", "pie_chart"}:
                labels, values = self._labels_and_values(request.data)
                axis.pie(values, labels=labels, autopct="%1.1f%%", startangle=90)
                axis.axis("equal")
            elif chart_type in {"flow", "flow_chart", "structure", "structure_chart"}:
                nodes = [str(item or "").strip() for item in list(request.data.get("nodes", []) or []) if str(item or "").strip()]
                if len(nodes) < 2:
                    raise ValueError("流程图或结构图至少需要两个真实节点")
                axis.set_axis_off()
                positions = [(index / max(1, len(nodes) - 1), 0.5) for index in range(len(nodes))]
                for index, (label, (x, y)) in enumerate(zip(nodes, positions)):
                    axis.text(
                        x, y, label, ha="center", va="center", transform=axis.transAxes,
                        bbox={"boxstyle": "round,pad=0.45", "facecolor": "#EAF2F8", "edgecolor": "#3B6EA8"},
                    )
                    if index:
                        previous_x, previous_y = positions[index - 1]
                        axis.annotate(
                            "", xy=(x - 0.06, y), xytext=(previous_x + 0.06, previous_y),
                            xycoords=axis.transAxes, textcoords=axis.transAxes,
                            arrowprops={"arrowstyle": "->", "color": "#555555"},
                        )
            else:
                raise ValueError(f"不支持的本地图表类型：{chart_type}")

            axis.set_title(str(request.title).strip(), fontsize=12, pad=12)
            figure.text(0.5, 0.01, f"数据来源：{str(request.source).strip()}", ha="center", fontsize=8)
            figure.tight_layout(rect=(0, 0.04, 1, 1))
            output_path = self.output_dir / self._safe_filename(request)
            figure.savefig(output_path, bbox_inches="tight")
            return ChartResult(True, image_path=str(output_path))
        except Exception as exc:
            return ChartResult(False, error=str(exc))
        finally:
            plt.close(figure)

