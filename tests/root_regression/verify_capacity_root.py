from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()


import sys
import os
from unittest.mock import MagicMock, patch
from pathlib import Path

# 添加项目根目录到 python path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.append(current_dir)

# 1. Mock 外部依赖
sys.modules['src.core.config'] = MagicMock()
sys.modules['src.core.legacy_text_generator'] = MagicMock()
sys.modules['src.core.hybrid_data_fetcher'] = MagicMock()
sys.modules['src.core.reference_manager'] = MagicMock()
sys.modules['src.core.cs_thesis_template'] = MagicMock()

# 2. 导入真实模块
from src.core.workflow import ThesisWorkflow, ThesisConfig
from src.core.docx_builder import DocxBuilder
from src.core.content_filter import ContentFilter

# 3. 定义模拟生成器
class MockGenerator:
    def generate_topics(self, *args, **kwargs):
        return ["容量测试主题"]

    def generate_outline(self, *args, **kwargs):
        return "# 大纲\n## 章节1\n## 章节2"

    def generate_references(self, *args, **kwargs):
        return [f"参考文献_{i} [J]. 测试期刊, 2024." for i in range(15)]

    def generate_section(self, title, requirements, context, word_count=1500):
        # 生成带格式的长文本
        content = []
        content.append(f"## （一）{title}的核心议题")
        content.append(f"这是关于{title}的第一部分论述。" + "测试文本" * 50) # 200字

        content.append(f"### 1. {title}的具体表现")
        # 填充主要字数
        body_repeat = max(10, word_count // 10)
        content.append("正文内容填充" * body_repeat)

        content.append(f"#### （1）{title}的细节分析")
        content.append("这是四级标题下的详细分析。" + "细节描述" * 20)

        # 再次强调粗体测试
        content.append("**这是一个粗体测试段落，不应成为二级标题**")

        return "\n\n".join(content)

    def generate_abstract(self, *args, **kwargs):
        return "摘要内容" * 20

    def generate_keywords(self, *args, **kwargs):
        return ["关键词1", "关键词2"]

def verify_capacity():
    print("="*60)
    print("[TEST] Thesis Generation Workflow Capacity Stress Test")
    print("="*60)

    # Configuration targets: typical undergraduate thesis structure
    target_chapters = [
        {"title": "绪论", "word_count": 1000},
        {"title": "理论基础", "word_count": 1500},
        {"title": "现状分析", "word_count": 2000},
        {"title": "问题分析", "word_count": 2000},
        {"title": "对策建议", "word_count": 2500},
        {"title": "结论", "word_count": 1000}
    ]
    target_total = sum(c["word_count"] for c in target_chapters)

    print(f"[Target] {len(target_chapters)} chapters, expected {target_total} words")

    # Manual assembly flow
    generator = MockGenerator()
    builder = DocxBuilder()
    workflow = ThesisWorkflow.__new__(ThesisWorkflow) # Get instance methods only

    # Simulate generation and construction
    total_chars = 0
    print("\n[Running] Simulating generation...")

    output_dir = Path("output_test")
    output_dir.mkdir(exist_ok=True)

    # Add cover etc.
    builder.add_thesis_cover_page("Capacity Test Thesis", student_name="Tester", major="CS")
    builder.add_toc()

    for chapter in target_chapters:
        # 1. Generate content
        content = generator.generate_section(chapter["title"], "", "", chapter["word_count"])

        # 2. Count words (simple estimation)
        # Remove markdown symbols and newlines for rough char count
        char_count = len(content.replace("\n", "").replace("#", "").replace("*", ""))
        total_chars += char_count
        print(f"  [OK] Chapter '{chapter['title']}': Generated {char_count} chars")

        # 3. Add to document (test format parsing)
        builder.add_heading1(chapter["title"])
        workflow._add_chapter_content(builder, content)

    builder.add_references(generator.generate_references())

    output_path = output_dir / "capacity_test.docx"
    builder.doc.save(str(output_path))

    print("-" * 40)
    print(f"[Result] Total Actual Characters: {total_chars}")
    print(f"[Saved] Document saved at: {output_path}")
    if output_path.exists():
         print(f"        File size: {output_path.stat().st_size / 1024:.2f} KB")

    print("="*60)
    if total_chars >= 8000:
        print("[Verdict] S-Class: Capacity Sufficient! Meets undergrad requirements (8000+ words).")
    elif total_chars >= 5000:
        print("[Verdict] A-Class: Capacity Acceptable.")
    else:
        print("[Verdict] C-Class: Capacity Low.")

if __name__ == "__main__":
    verify_capacity()

