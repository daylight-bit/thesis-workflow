# -*- coding: utf-8 -*-
"""
国开论文选题生成器
输入专业 → 生成广西特色论文题目 → 可选生成开题报告

特点：
- 题目具体到广西某市某县或某具体事件
- 支持学生信息自动填充到开题报告
"""

import sys
import io

# 修复 Windows 控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent))

from src.core.legacy_text_generator import ClaudeClient, ThesisGenerator
from src.core.docx_builder import DocxBuilder
from src.core.format_profiles import DEFAULT_SCHOOL_PROFILE


def print_banner():
    """打印欢迎横幅"""
    print("\n" + "=" * 60)
    print("   国家开放大学（广西）本科毕业论文选题生成器")
    print("   特点：题目具体到广西某市某县或某具体事件")
    print("=" * 60 + "\n")


def get_major_input() -> str:
    """获取专业输入"""
    print("[1/4] 请输入您的专业")
    print("    示例：行政管理、计算机科学与技术、会计学、法学、汉语言文学")
    major = input("\n请输入专业名称: ").strip()
    if not major:
        print("[!] 专业不能为空，请重新运行程序")
        sys.exit(1)
    return major


def get_student_info() -> dict:
    """获取学生信息（可选）"""
    print("\n[2/4] 请输入学生信息（用于开题报告，可直接回车跳过）")

    student_name = input("    学生姓名: ").strip()
    student_id = input("    学    号: ").strip() if student_name else ""
    advisor = input("    指导老师: ").strip() if student_name else ""

    return {
        "student_name": student_name,
        "student_id": student_id,
        "advisor": advisor
    }


def generate_topics(generator: ThesisGenerator, major: str) -> list:
    """生成论文选题"""
    print(f"\n[3/4] 正在为【{major}】专业生成论文选题...")
    print("    (Claude 正在思考，请稍候...)\n")

    topics = generator.generate_topics(major=major, direction="", count=5)

    if not topics:
        print("[!] 选题生成失败，请重试")
        sys.exit(1)

    return topics


def display_topics(topics: list) -> int:
    """显示选题列表并让用户选择"""
    print("\n" + "-" * 60)
    print("生成的论文选题：")
    print("-" * 60)

    for i, topic in enumerate(topics, 1):
        print(f"  [{i}] {topic}")

    print("-" * 60)
    print("\n请选择一个选题（输入编号 1-5），或输入 0 重新生成：")

    while True:
        try:
            choice = input("您的选择: ").strip()
            if not choice:
                continue
            choice = int(choice)
            if choice == 0:
                return 0  # 重新生成
            if 1 <= choice <= len(topics):
                return choice
            print(f"[!] 请输入 0-{len(topics)} 之间的数字")
        except ValueError:
            print("[!] 请输入有效的数字")


def ask_generate_proposal() -> bool:
    """询问是否生成开题报告"""
    print("\n[4/4] 是否生成开题报告？")
    choice = input("    输入 Y 生成，其他跳过: ").strip().upper()
    return choice == 'Y'


def generate_proposal_doc(generator: ThesisGenerator, topic: str, major: str,
                          student_info: dict) -> Path:
    """生成开题报告 Word 文档"""
    print("\n[*] 正在生成开题报告...")
    print("    (这可能需要 1-2 分钟，请耐心等待...)\n")

    # 生成开题报告内容
    proposal_result = generator.generate_proposal(
        title=topic,
        thesis_content=f"论文题目：{topic}\n专业：{major}",
        major=major
    )

    proposal_content = proposal_result.get("content", "")
    if not proposal_content:
        print("[!] 开题报告生成失败")
        return None

    # 创建 Word 文档
    # 旧入口继续固定走当前国开模板，避免多学校扩展影响现有生成结果
    builder = DocxBuilder(profile=DEFAULT_SCHOOL_PROFILE)
    output_path = builder.build_proposal_report(
        content=proposal_content,
        title=topic,
        major=major,
        thesis_title=topic,
        student_name=student_info.get("student_name"),
        student_id=student_info.get("student_id"),
        advisor=student_info.get("advisor")
    )

    return output_path


def main():
    """主函数"""
    print_banner()

    # 初始化 Claude 客户端
    print("[*] 正在初始化 Claude 客户端...")
    client = ClaudeClient(use_cli=True)
    generator = ThesisGenerator(client)

    if not client.use_cli:
        print("[!] Claude CLI 不可用，请确保已安装并登录")
        sys.exit(1)

    # 1. 获取专业
    major = get_major_input()

    # 2. 获取学生信息
    student_info = get_student_info()

    # 3. 生成选题（支持重新生成）
    while True:
        topics = generate_topics(generator, major)
        choice = display_topics(topics)
        if choice > 0:
            selected_topic = topics[choice - 1]
            break
        print("\n[*] 重新生成选题...\n")

    print(f"\n[OK] 您选择的题目：")
    print(f"    {selected_topic}")

    # 4. 询问是否生成开题报告
    if ask_generate_proposal():
        output_path = generate_proposal_doc(
            generator, selected_topic, major, student_info
        )
        if output_path:
            print(f"\n[OK] 开题报告已生成！")
            print(f"    文件位置：{output_path}")
    else:
        print("\n[OK] 选题完成！您可以稍后使用主程序生成完整论文。")

    print("\n" + "=" * 60)
    print("   感谢使用！祝论文顺利！")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
