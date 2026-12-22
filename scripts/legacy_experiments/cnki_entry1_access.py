# -*- coding: utf-8 -*-
"""
通过萝卜图书馆的知网入口1访问知网并搜索/下载论文
"""

import time
from playwright.sync_api import sync_playwright

def access_cnki_via_luobo(keyword: str = "乡村振兴"):
    """通过萝卜图书馆入口1访问知网"""
    print("=" * 60)
    print(f"通过萝卜图书馆【知网】入口1搜索论文: {keyword}")
    print("=" * 60)

    try:
        with sync_playwright() as p:
            print("\n[1] 连接到 Chrome CDP...")
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("    ✅ 连接成功")

            context = browser.contexts[0]
            pages = context.pages
            print(f"    当前有 {len(pages)} 个标签页")

            # 找到萝卜图书馆页面
            page = None
            for p in pages:
                if "luobolibrary" in p.url:
                    page = p
                    break

            if not page:
                page = pages[-1]

            # 确保在主页
            print(f"\n[2] 当前页面: {page.url}")
            if "login" in page.url or page.url.endswith("#/"):
                print("    导航到主页...")
                page.goto("http://lib.luobolibrary.cn/#/", timeout=30000)
                time.sleep(3)

            # 点击"中文数据库"标签确保显示知网入口
            print("\n[3] 确保显示中文数据库...")
            try:
                cn_db_tab = page.query_selector("text=中文数据库")
                if cn_db_tab:
                    cn_db_tab.click()
                    time.sleep(1)
                    print("    ✅ 已点击中文数据库")
            except:
                pass

            # 查找知网入口1
            print("\n[4] 查找【知网】入口1...")

            # 方法1: 通过文字"入口1"或"pdf首选"
            cnki_entry = None
            entry_selectors = [
                "text=入口1",
                "text=pdf首选",
                "text=【知网】入口1",
                ":has-text('入口1')",
                "img[src*='cnki']",
            ]

            for sel in entry_selectors:
                try:
                    elem = page.query_selector(sel)
                    if elem:
                        print(f"    找到元素: {sel}")
                        cnki_entry = elem
                        break
                except:
                    pass

            # 方法2: 遍历所有元素查找包含"入口1"的
            if not cnki_entry:
                print("    使用备选方法...")
                all_elements = page.query_selector_all("div, a, span, p")
                for elem in all_elements:
                    try:
                        text = elem.inner_text().strip()
                        if "入口1" in text or "pdf首选" in text:
                            print(f"    找到: {text[:30]}")
                            # 尝试找到可点击的父元素
                            parent = elem
                            for _ in range(5):
                                try:
                                    parent_tag = parent.evaluate("el => el.tagName")
                                    if parent_tag.lower() == 'a':
                                        cnki_entry = parent
                                        break
                                    parent = parent.evaluate_handle("el => el.parentElement")
                                except:
                                    break
                            if not cnki_entry:
                                cnki_entry = elem
                            break
                    except:
                        pass

            # 方法3: 直接通过图片点击
            if not cnki_entry:
                print("    尝试通过知网logo图片点击...")
                imgs = page.query_selector_all("img")
                for img in imgs:
                    try:
                        src = img.get_attribute("src") or ""
                        alt = img.get_attribute("alt") or ""
                        if "cnki" in src.lower() or "知网" in alt:
                            print(f"    找到知网图片: {src[:50]}...")
                            cnki_entry = img
                            break
                    except:
                        pass

            if cnki_entry:
                print("\n[5] 点击知网入口...")

                # 记录当前标签页数量
                current_page_count = len(context.pages)

                # 点击
                try:
                    cnki_entry.click()
                except:
                    # 如果直接点击失败，尝试JavaScript点击
                    page.evaluate("el => el.click()", cnki_entry)

                print("    ✅ 已点击")

                # 等待新标签页
                print("\n[6] 等待知网页面加载...")
                time.sleep(5)

                # 检查是否有新标签页
                new_pages = context.pages
                print(f"    现在有 {len(new_pages)} 个标签页")

                cnki_page = None
                for np in new_pages:
                    url = np.url
                    print(f"    - {url}")
                    if "cnki" in url.lower() or "kns" in url.lower():
                        cnki_page = np
                        print(f"    ✅ 找到知网页面!")
                        break

                if not cnki_page and len(new_pages) > current_page_count:
                    cnki_page = new_pages[-1]
                    print(f"    使用新打开的标签页: {cnki_page.url}")

                if cnki_page:
                    # 切换到知网页面
                    cnki_page.bring_to_front()
                    time.sleep(3)

                    # 截图
                    cnki_page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_real_page.png")
                    print(f"\n[7] 知网页面截图已保存: cnki_real_page.png")
                    print(f"    URL: {cnki_page.url}")

                    # 搜索论文
                    if keyword:
                        search_cnki(cnki_page, keyword)
                else:
                    print("    ⚠️ 未检测到新的知网页面")
                    print("    可能需要手动在浏览器中点击知网入口1")

                    # 截图当前页面状态
                    page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\current_state.png")
            else:
                print("    ❌ 未找到知网入口")
                print("\n    请手动在浏览器中点击【知网】入口1")

            return True

    except Exception as e:
        print(f"\n[错误] {e}")
        import traceback
        traceback.print_exc()
        return False


def search_cnki(page, keyword: str):
    """在知网中搜索论文"""
    print(f"\n[8] 在知网搜索: {keyword}")

    try:
        time.sleep(2)

        # 知网搜索框的常见选择器
        search_selectors = [
            "#txt_SearchText",
            "input[name='txt_SearchText']",
            ".search-input input",
            "input[placeholder*='请输入']",
            "input[placeholder*='搜索']",
            "input[placeholder*='检索']",
            "#keyword",
            ".input-box input",
        ]

        search_input = None
        for sel in search_selectors:
            try:
                inp = page.query_selector(sel)
                if inp and inp.is_visible():
                    search_input = inp
                    print(f"    找到搜索框: {sel}")
                    break
            except:
                pass

        if search_input:
            # 清空并输入
            search_input.click()
            search_input.fill("")
            time.sleep(0.3)
            search_input.type(keyword, delay=30)
            print(f"    ✅ 已输入: {keyword}")

            time.sleep(1)

            # 查找搜索按钮
            search_btn_selectors = [
                ".search-btn",
                "input[type='submit']",
                "button:has-text('检索')",
                "button:has-text('搜索')",
                ".btn-search",
                "input.btn",
                "[class*='search'] button",
            ]

            for sel in search_btn_selectors:
                try:
                    btn = page.query_selector(sel)
                    if btn and btn.is_visible():
                        btn.click()
                        print(f"    ✅ 已点击搜索按钮")
                        break
                except:
                    pass
            else:
                # 按回车
                search_input.press("Enter")
                print("    ✅ 已按回车搜索")

            # 等待搜索结果
            print("\n[9] 等待搜索结果...")
            time.sleep(5)

            # 截图
            page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_search_results.png")
            print("    已保存搜索结果截图: cnki_search_results.png")

            # 分析结果
            analyze_results(page)

        else:
            print("    ⚠️ 未找到搜索框")
            print("    当前页面可能需要先登录或页面结构不同")
            page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_current.png")

    except Exception as e:
        print(f"    搜索出错: {e}")


def analyze_results(page):
    """分析搜索结果"""
    print("\n[10] 分析搜索结果...")

    try:
        # 常见的结果选择器
        result_selectors = [
            "table.result-table-list tbody tr",
            ".result-table-list tr",
            ".s-main .s-item",
            ".result-list li",
            "#gridTable tr",
        ]

        results = []
        for sel in result_selectors:
            items = page.query_selector_all(sel)
            if items and len(items) > 1:  # 通常第一行是表头
                results = items[1:] if "tr" in sel else items
                print(f"    使用选择器: {sel}")
                break

        if results:
            print(f"\n    🎉 找到 {len(results)} 条结果！")
            print("\n    前5条论文：")
            print("    " + "-" * 60)

            papers = []
            for i, item in enumerate(results[:5], 1):
                try:
                    # 获取标题
                    title_elem = item.query_selector("a.fz14, td.name a, .title a, a[href*='detail']")
                    if title_elem:
                        title = title_elem.inner_text().strip()
                        href = title_elem.get_attribute("href") or ""

                        # 获取作者
                        author_elem = item.query_selector("td.author, .author, td:nth-child(2)")
                        author = author_elem.inner_text().strip() if author_elem else "未知"

                        # 获取来源
                        source_elem = item.query_selector("td.source, .source, td:nth-child(3)")
                        source = source_elem.inner_text().strip() if source_elem else "未知"

                        papers.append({
                            "title": title,
                            "author": author,
                            "source": source,
                            "url": href
                        })

                        print(f"    [{i}] {title[:50]}...")
                        print(f"        作者: {author[:20]}  来源: {source[:20]}")
                except Exception as e:
                    pass

            if papers:
                print("\n    ✅ 知网论文获取成功！可以进一步下载PDF")
                return papers
        else:
            print("    未能解析结果列表")
            # 尝试获取页面文本
            body_text = page.inner_text("body")[:500]
            print(f"    页面内容预览: {body_text[:200]}...")

    except Exception as e:
        print(f"    分析出错: {e}")

    return []


if __name__ == "__main__":
    keyword = "乡村振兴"
    access_cnki_via_luobo(keyword)
    input("\n按回车键退出...")
