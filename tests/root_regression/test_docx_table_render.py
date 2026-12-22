from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

from src.core.chart_processor import ChartProcessor
from src.core.docx_builder import DocxBuilder


def test_chart_processor_parses_table_source():
    processor = ChartProcessor(output_dir="output/test_charts")
    content = """
正文说明。
<!--TABLE_REQ:{"title":"示例数据表","headers":["地区","数量"],"rows":[["南宁","10"],["柳州","8"]],"source":"测试来源"}-->
结尾说明。
"""

    result = processor.parse_content(content)

    assert "[[TABLE_1]]" in result.text
    assert len(result.tables) == 1
    assert result.tables[0].title == "示例数据表"
    assert result.tables[0].headers == ["地区", "数量"]
    assert result.tables[0].rows[0] == ["南宁", "10"]
    assert result.tables[0].source == "测试来源"


def test_chart_processor_preserves_source_refs() -> None:
    processor = ChartProcessor(output_dir="output/test_charts")
    result = processor.parse_content(
        '<!--TABLE_REQ:{"title":"来源绑定表","source":"根据参考文献[1]整理",'
        '"data_source_refs":["S01"],"headers":["字段"],"rows":[["值"]]}-->'
    )
    assert result.tables[0].source_refs == ["S01"]

    single = processor.parse_content(
        '<!--FIGURE_REQ:{"type":"flow_chart","title":"来源绑定流程图",'
        '"source":"根据参考文献[1]整理","source_refs":"S01",'
        '"data":{"nodes":["受理","办结"]}}-->'
    )
    assert single.figures[0].source_refs == ["S01"]


def test_docx_builder_renders_table_placeholder():
    builder = DocxBuilder()
    content = "第一段内容\n[[TABLE_1]]\n第二段内容"
    tables = [
        {
            "number": 1,
            "title": "示例数据表",
            "headers": ["地区", "数量"],
            "rows": [["南宁", "10"], ["柳州", "8"]],
            "source": "测试来源",
        }
    ]

    builder.add_content(content, tables=tables)

    assert len(builder.doc.tables) == 1
    table = builder.doc.tables[0]
    assert table.rows[0].cells[0].text == "地区"
    assert table.rows[0].cells[1].text == "数量"
    assert table.rows[1].cells[0].text == "南宁"
    assert table.rows[1].cells[1].text == "10"
    assert table.rows[2].cells[0].text == "柳州"
    assert table.rows[2].cells[1].text == "8"

    paragraph_texts = [paragraph.text for paragraph in builder.doc.paragraphs]
    assert any("表1  示例数据表" in text for text in paragraph_texts)
    assert any("数据来源：测试来源" in text for text in paragraph_texts)


if __name__ == "__main__":
    test_chart_processor_parses_table_source()
    test_docx_builder_renders_table_placeholder()
    print("test_docx_table_render passed")

