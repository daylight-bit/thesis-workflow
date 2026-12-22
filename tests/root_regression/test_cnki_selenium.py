from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""
测试 CNKI Selenium 参考文献获取器
"""

import sys
import os

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.fetchers.cnki_selenium_fetcher import CNKISeleniumFetcher, fetch_cnki_references

def main():
    print("=" * 60)
    print("CNKI Selenium 参考文献获取器测试")
    print("=" * 60)

    keyword = "乡村振兴 农村产业"
    print(f"\n搜索关键词: {keyword}")
    print("注意: 会打开 Chrome 浏览器进行搜索")
    print("-" * 60)

    # 创建获取器（显示浏览器便于调试）
    fetcher = CNKISeleniumFetcher(headless=False, delay_range=(2, 4))

    try:
        # 搜索论文
        papers = fetcher.search_papers(keyword, max_results=10, use_cache=False)

        if papers:
            print(f"\n✅ 成功获取 {len(papers)} 篇论文!")
            print("-" * 60)

            for i, paper in enumerate(papers, 1):
                print(f"\n[{i}] {paper.title}")
                print(f"    作者: {', '.join(paper.authors) if paper.authors else '未知'}")
                print(f"    来源: {paper.source or '未知'}")
                print(f"    时间: {paper.publish_date or '未知'}")
                if paper.abstract:
                    abstract_preview = paper.abstract[:80] + "..." if len(paper.abstract) > 80 else paper.abstract
                    print(f"    摘要: {abstract_preview}")

            # 生成参考文献
            print("\n" + "=" * 60)
            print("生成的 GB/T 7714 格式参考文献:")
            print("-" * 60)
            for i, paper in enumerate(papers, 1):
                print(paper.to_reference(i))

            # 保存结果
            output_file = os.path.join(os.path.dirname(__file__), "cnki_test_result.txt")
            with open(output_file, "w", encoding="utf-8") as f:
                f.write("CNKI 搜索结果\n")
                f.write(f"关键词: {keyword}\n")
                f.write("=" * 60 + "\n\n")
                for i, paper in enumerate(papers, 1):
                    f.write(f"[{i}] {paper.title}\n")
                    f.write(f"    作者: {', '.join(paper.authors)}\n")
                    f.write(f"    来源: {paper.source}\n")
                    f.write(f"    时间: {paper.publish_date}\n")
                    f.write(f"    摘要: {paper.abstract}\n\n")
                f.write("\n参考文献格式:\n")
                f.write("-" * 60 + "\n")
                for i, paper in enumerate(papers, 1):
                    f.write(paper.to_reference(i) + "\n")

            print(f"\n结果已保存到: {output_file}")

        else:
            print("\n❌ 未获取到论文")
            print("可能原因:")
            print("  1. 网络连接问题")
            print("  2. 知网页面结构变化")
            print("  3. 被反爬虫机制拦截")

    except Exception as e:
        print(f"\n❌ 测试出错: {e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 60)
    print("测试完成！")
    print("=" * 60)
    input("\n按回车键退出...")


if __name__ == "__main__":
    main()

