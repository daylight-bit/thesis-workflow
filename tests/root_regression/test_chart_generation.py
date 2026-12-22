"""本地图表生成链回归：禁止远程补数和通用假图。"""

from __future__ import annotations

from pathlib import Path

from _bootstrap import ensure_repo_root_on_path

ensure_repo_root_on_path()

from src.core.chart_processor import ChartProcessor
from src.core.local_chart_generator import ChartRequest, LocalChartGenerator


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
FIXTURE_SOURCE = "tests/root_regression/fixtures：脱敏确定性回归数据，不用于论文事实"


def _request(*, source: str = FIXTURE_SOURCE) -> ChartRequest:
    return ChartRequest(
        chart_type="bar_chart",
        title="本地图表生成回归样本",
        data={"labels": ["样本A", "样本B"], "values": [1, 2], "unit": "测试值"},
        source=source,
        number=1,
        major="回归测试",
    )


def test_local_chart_generator_creates_real_png(tmp_path: Path) -> None:
    generator = LocalChartGenerator(tmp_path)
    first = generator.generate_chart(_request())
    second = generator.generate_chart(_request())

    assert first.success is True
    assert second.success is True
    assert first.image_path == second.image_path
    image = Path(first.image_path)
    assert image.is_file()
    assert image.read_bytes().startswith(PNG_SIGNATURE)
    assert image.stat().st_size > len(PNG_SIGNATURE)


def test_local_chart_generator_blocks_missing_source(tmp_path: Path) -> None:
    result = LocalChartGenerator(tmp_path).generate_chart(_request(source=""))

    assert result.success is False
    assert "数据来源" in result.error
    assert list(tmp_path.glob("*.png")) == []


def test_local_chart_generator_does_not_invent_mismatched_values(tmp_path: Path) -> None:
    request = _request()
    request.data = {"labels": ["样本A", "样本B"], "values": [1]}
    result = LocalChartGenerator(tmp_path).generate_chart(request)

    assert result.success is False
    assert "数量一致" in result.error


def test_chart_processor_uses_local_source_bound_generator(tmp_path: Path) -> None:
    processor = ChartProcessor(output_dir=str(tmp_path))
    content = (
        '正文先说明图表用途。<!--FIGURE_REQ:{"type":"line_chart",'
        '"title":"本地处理器回归样本","data":{"labels":["甲","乙"],'
        '"values":[3,4]},"source":"脱敏确定性回归数据，不用于论文事实"}-->'
    )
    processed = processor.parse_content(content)
    generated = processor.generate_figures(processed.figures)

    assert len(generated) == 1
    assert generated[0].source == "脱敏确定性回归数据，不用于论文事实"
    assert generated[0].image_path
    assert Path(generated[0].image_path).is_file()


def test_remote_gemini_chart_chain_is_removed() -> None:
    project_root = Path(__file__).resolve().parents[2]
    processor_source = (project_root / "src/core/chart_processor.py").read_text(encoding="utf-8")

    assert "GeminiChartGenerator" not in processor_source
    assert "gemini_chart_generator" not in processor_source
    assert not (project_root / "src/core/gemini_chart_generator.py").exists()
