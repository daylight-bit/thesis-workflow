# -*- coding: utf-8 -*-
"""
通过萝卜图书馆的知网入口搜索和下载论文
知网镜像地址: 81.68.211.20:3344
"""

import time
import os
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

# 下载目录
DOWNLOAD_DIR = Path(r"F:\guokai_paper\thesis-workflow-new-2026-1-29\downloaded_papers")


def search_and_download_papers(keyword: str = "乡村振兴", max_papers: int = 10):
    """搜索并下载知网论文"""
    print("=" * 60)
    print(f"知网论文搜索与下载")
    print(f"关键词: {keyword}")
    print(f"最大下载数: {max_papers}")
    print("=" * 60)

    # 创建下载目录
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\n下载目录: {DOWNLOAD_DIR}")

    try:
        with sync_playwright() as p:
            print("\n[1] 连接到 Chrome CDP...")
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("    ✅ 连接成功")

            context = browser.contexts[0]
            pages = context.pages

            # 找到知网页面
            cnki_page = None
            for page in pages:
                url = page.url
                print(f"    检查: {url[:60]}...")
                if "81.68.211.20" in url or "cnki" in url.lower() or "kns" in url.lower():
                    cnki_page = page
                    print(f"    ✅ 找到知网页面!")
                    break

            if not cnki_page:
                print("    ❌ 未找到知网页面")
                print("    请先手动进入知网（点击萝卜图书馆的【知网】入口1 → 点击进入）")
                return []

            page = cnki_page
            page.bring_to_front()
            print(f"\n[2] 当前知网页面: {page.url}")

            # 搜索论文
            print(f"\n[3] 搜索论文: {keyword}")
            papers = search_papers(page, keyword)

            if papers:
                print(f"\n[4] 找到 {len(papers)} 篇论文")

                # 显示论文列表
                print("\n" + "=" * 60)
                print("搜索结果：")
                print("=" * 60)
                for i, paper in enumerate(papers[:max_papers], 1):
                    print(f"\n[{i}] {paper.get('title', '未知标题')}")
                    print(f"    作者: {paper.get('author', '未知')}")
                    print(f"    来源: {paper.get('source', '未知')}")
                    print(f"    日期: {paper.get('date', '未知')}")

                # 尝试下载
                print(f"\n[5] 开始下载论文...")
                downloaded = download_papers(page, papers[:max_papers])

                return downloaded
            else:
                print("    未找到论文")
                return []

    except Exception as e:
        print(f"\n[错误] {e}")
        import traceback
        traceback.print_exc()
        return []


def search_papers(page, keyword: str):
    """在知网中搜索论文"""
    papers = []

    try:
        # 等待页面加载
        time.sleep(2)

        # 查找搜索框
        search_input = None
        search_selectors = [
            "input[placeholder*='中文文献']",
            "input[placeholder*='检索']",
            "input[placeholder*='搜索']",
            ".input-box input",
            "#txt_SearchText",
            "input.search-input",
            "input[type='text']",
        ]

        for sel in search_selectors:
            try:
                inp = page.query_selector(sel)
                if inp and inp.is_visible():
                    search_input = inp
                    print(f"    找到搜索框: {sel}")
                    break
            except:
                pass

        if not search_input:
            # 备选：获取所有可见的input
            inputs = page.query_selector_all("input[type='text'], input:not([type])")
            for inp in inputs:
                try:
                    if inp.is_visible():
                        placeholder = inp.get_attribute("placeholder") or ""
                        print(f"    发现输入框: {placeholder}")
                        if "文献" in placeholder or not placeholder:
                            search_input = inp
                            break
                except:
                    pass

        if search_input:
            # 清空并输入关键词
            search_input.click()
            time.sleep(0.3)
            search_input.fill("")
            search_input.type(keyword, delay=30)
            print(f"    已输入: {keyword}")

            time.sleep(0.5)

            # 点击搜索按钮或按回车
            search_btn = page.query_selector("button.search-btn, .btn-search, input[type='submit'], button:has-text('检索')")
            if search_btn:
                search_btn.click()
                print("    已点击搜索按钮")
            else:
                # 尝试点击放大镜图标
                icon = page.query_selector(".icon-search, .search-icon, svg[class*='search']")
                if icon:
                    icon.click()
                    print("    已点击搜索图标")
                else:
                    search_input.press("Enter")
                    print("    已按回车搜索")

            # 等待搜索结果
            print("    等待搜索结果...")
            time.sleep(5)

            # 截图
            page.screenshot(path=str(DOWNLOAD_DIR / "search_results.png"))
            print(f"    已保存截图: search_results.png")

            # 解析搜索结果
            papers = parse_search_results(page)

        else:
            print("    ❌ 未找到搜索框")

    except Exception as e:
        print(f"    搜索出错: {e}")

    return papers


def parse_search_results(page):
    """解析知网搜索结果"""
    papers = []

    try:
        # 知网kns8版本的结果列表选择器
        result_selectors = [
            "table.result-table-list tbody tr",
            ".result-table-list tr",
            "#gridTable tbody tr",
            ".s-main .s-item",
        ]

        result_items = []
        for sel in result_selectors:
            items = page.query_selector_all(sel)
            if items and len(items) > 0:
                result_items = items
                print(f"    使用选择器: {sel}, 找到 {len(items)} 条")
                break

        for item in result_items:
            try:
                paper = {}

                # 获取标题和链接
                title_elem = item.query_selector("td.name a, a.fz14, .title a, td:first-child a")
                if title_elem:
                    paper['title'] = title_elem.inner_text().strip()
                    paper['url'] = title_elem.get_attribute("href") or ""

                # 获取作者
                author_elem = item.query_selector("td.author, td:nth-child(2), .author")
                if author_elem:
                    paper['author'] = author_elem.inner_text().strip()

                # 获取来源
                source_elem = item.query_selector("td.source, td:nth-child(3), .source")
                if source_elem:
                    paper['source'] = source_elem.inner_text().strip()

                # 获取日期
                date_elem = item.query_selector("td.date, td:nth-child(4), .date")
                if date_elem:
                    paper['date'] = date_elem.inner_text().strip()

                # 获取下载链接
                download_elem = item.query_selector("a.icon-download, a[href*='download'], .download a")
                if download_elem:
                    paper['download_url'] = download_elem.get_attribute("href") or ""

                if paper.get('title'):
                    papers.append(paper)

            except Exception as e:
                pass

    except Exception as e:
        print(f"    解析结果出错: {e}")

    return papers


def download_papers(page, papers: list):
    """下载论文PDF"""
    downloaded = []

    for i, paper in enumerate(papers, 1):
        try:
            title = paper.get('title', f'论文{i}')
            print(f"\n    [{i}] 尝试下载: {title[:40]}...")

            # 方法1: 直接点击下载链接
            if paper.get('download_url'):
                print(f"        有下载链接: {paper['download_url'][:50]}...")
                # TODO: 实现下载逻辑

            # 方法2: 点击论文标题进入详情页下载
            if paper.get('url'):
                # 这里可以进入详情页获取更多信息
                pass

            # 记录论文信息（即使没下载成功）
            downloaded.append({
                'title': title,
                'author': paper.get('author', ''),
                'source': paper.get('source', ''),
                'date': paper.get('date', ''),
                'status': 'info_collected'
            })

        except Exception as e:
            print(f"        下载失败: {e}")

    return downloaded


def get_paper_details(page, paper_url: str):
    """获取论文详情页信息"""
    details = {}

    try:
        # 打开论文详情页
        page.goto(paper_url, timeout=30000)
        time.sleep(3)

        # 获取摘要
        abstract_elem = page.query_selector(".abstract, #ChDivSummary, .content .brief")
        if abstract_elem:
            details['abstract'] = abstract_elem.inner_text().strip()

        # 获取关键词
        keywords_elem = page.query_selector(".keywords, #ChDivKeyWord")
        if keywords_elem:
            details['keywords'] = keywords_elem.inner_text().strip()

        # 获取PDF下载链接
        pdf_link = page.query_selector("a#pdfDown, a[href*='pdf'], a:has-text('PDF下载')")
        if pdf_link:
            details['pdf_url'] = pdf_link.get_attribute("href")

    except Exception as e:
        print(f"    获取详情失败: {e}")

    return details


def save_papers_info(papers: list, filename: str = "papers_info.txt"):
    """保存论文信息到文件"""
    filepath = DOWNLOAD_DIR / filename

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f"知网论文搜索结果\n")
        f.write(f"=" * 60 + "\n\n")

        for i, paper in enumerate(papers, 1):
            f.write(f"[{i}] {paper.get('title', '未知')}\n")
            f.write(f"    作者: {paper.get('author', '未知')}\n")
            f.write(f"    来源: {paper.get('source', '未知')}\n")
            f.write(f"    日期: {paper.get('date', '未知')}\n")
            f.write(f"\n")

    print(f"\n论文信息已保存到: {filepath}")
    return filepath


if __name__ == "__main__":
    # 搜索关键词
    keyword = "乡村振兴"

    # 搜索并获取论文
    papers = search_and_download_papers(keyword, max_papers=10)

    if papers:
        # 保存论文信息
        save_papers_info(papers)

        print("\n" + "=" * 60)
        print(f"✅ 成功获取 {len(papers)} 篇论文信息！")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("❌ 未能获取论文")
        print("=" * 60)

    input("\n按回车键退出...")
