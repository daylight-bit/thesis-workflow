# -*- coding: utf-8 -*-
"""
通过萝卜图书馆访问知网并搜索论文
前提：已经登录萝卜图书馆
"""

import time
from playwright.sync_api import sync_playwright

def search_cnki_papers(keyword: str = "乡村振兴"):
    """通过萝卜图书馆访问知网并搜索论文"""
    print("=" * 60)
    print(f"通过萝卜图书馆搜索知网论文: {keyword}")
    print("=" * 60)

    try:
        with sync_playwright() as p:
            print("\n[1] 连接到 Chrome CDP...")
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("    ✅ 连接成功")

            context = browser.contexts[0]

            # 获取当前所有页面
            pages = context.pages
            print(f"\n[2] 当前有 {len(pages)} 个标签页")

            # 找到萝卜图书馆页面
            luobo_page = None
            for page in pages:
                url = page.url
                print(f"    - {url}")
                if "luobolibrary" in url:
                    luobo_page = page
                    break

            if not luobo_page:
                print("    ⚠️ 未找到萝卜图书馆页面，使用最后一个标签页")
                luobo_page = pages[-1]

            page = luobo_page
            print(f"\n[3] 使用页面: {page.url}")

            # 如果不在主页，先导航到主页
            if "login" in page.url:
                print("    检测到还在登录页，导航到主页...")
                page.goto("http://lib.luobolibrary.cn/#/", timeout=30000)
                time.sleep(3)

            # 查找并点击知网入口
            print("\n[4] 查找知网入口...")

            # 截图当前页面
            page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\luobo_home.png")
            print("    已保存主页截图: luobo_home.png")

            # 尝试多种方式找到知网链接
            cnki_found = False

            # 方法1: 直接点击包含"知网"文字的元素
            selectors = [
                "text=知网",
                "a:has-text('知网')",
                "div:has-text('知网')",
                "[class*='resource']:has-text('知网')",
                "img[alt*='cnki']",
                "a[href*='cnki']",
            ]

            for sel in selectors:
                try:
                    element = page.query_selector(sel)
                    if element:
                        print(f"    找到知网元素: {sel}")
                        # 获取点击目标
                        element.click()
                        cnki_found = True
                        print("    ✅ 已点击知网入口")
                        break
                except Exception as e:
                    pass

            if not cnki_found:
                # 方法2: 遍历所有可点击元素
                print("    使用备选方法查找...")
                all_clickable = page.query_selector_all("a, button, [onclick], [class*='item'], [class*='card']")
                for elem in all_clickable:
                    try:
                        text = elem.inner_text().strip()
                        if "知网" in text and len(text) < 20:
                            print(f"    找到: {text}")
                            elem.click()
                            cnki_found = True
                            print("    ✅ 已点击知网入口")
                            break
                    except:
                        pass

            if cnki_found:
                print("\n[5] 等待知网页面加载...")
                time.sleep(5)

                # 检查是否打开了新标签页
                new_pages = context.pages
                if len(new_pages) > len(pages):
                    print(f"    检测到新标签页，共 {len(new_pages)} 个")
                    cnki_page = new_pages[-1]
                    print(f"    新页面 URL: {cnki_page.url}")
                else:
                    cnki_page = page
                    print(f"    当前页面 URL: {cnki_page.url}")

                # 截图
                cnki_page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_page.png")
                print("    已保存知网页面截图: cnki_page.png")

                # 检查是否成功进入知网
                cnki_url = cnki_page.url
                if "cnki" in cnki_url.lower():
                    print("\n    🎉 成功进入知网！")

                    # 尝试搜索
                    print(f"\n[6] 在知网搜索: {keyword}")
                    search_in_cnki(cnki_page, keyword)
                else:
                    print(f"\n    当前不在知网页面: {cnki_url}")
                    print("    请检查截图 cnki_page.png")
            else:
                print("    ❌ 未找到知网入口")
                print("    请手动在浏览器中点击'知网'")

            return True

    except Exception as e:
        print(f"\n[错误] {e}")
        import traceback
        traceback.print_exc()
        return False


def search_in_cnki(page, keyword: str):
    """在知网页面进行搜索"""
    try:
        # 等待页面加载
        time.sleep(3)

        # 查找搜索框
        search_input = None
        selectors = [
            "input[name='txt_SearchText']",
            "input#txt_SearchText",
            "input[placeholder*='搜索']",
            "input[placeholder*='检索']",
            "input.search-input",
            "input[type='text']",
        ]

        for sel in selectors:
            try:
                inp = page.query_selector(sel)
                if inp:
                    search_input = inp
                    print(f"    找到搜索框: {sel}")
                    break
            except:
                pass

        if search_input:
            # 输入搜索词
            search_input.click()
            search_input.fill("")
            search_input.type(keyword, delay=50)
            print(f"    已输入: {keyword}")

            # 查找搜索按钮
            search_btn = None
            btn_selectors = [
                "input[value='检索']",
                "button:has-text('检索')",
                "button:has-text('搜索')",
                ".search-btn",
                "input[type='submit']",
            ]

            for sel in btn_selectors:
                try:
                    btn = page.query_selector(sel)
                    if btn:
                        search_btn = btn
                        print(f"    找到搜索按钮: {sel}")
                        break
                except:
                    pass

            if search_btn:
                search_btn.click()
                print("    ✅ 已点击搜索")

                time.sleep(5)

                # 截图搜索结果
                page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_search_result.png")
                print("    已保存搜索结果截图: cnki_search_result.png")

                # 分析搜索结果
                analyze_search_results(page)
            else:
                # 尝试按回车
                search_input.press("Enter")
                print("    已按回车搜索")
                time.sleep(5)
                page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\cnki_search_result.png")
                analyze_search_results(page)
        else:
            print("    ❌ 未找到搜索框")
            print("    当前页面可能不是知网首页")

    except Exception as e:
        print(f"    搜索出错: {e}")


def analyze_search_results(page):
    """分析知网搜索结果"""
    print("\n[7] 分析搜索结果...")

    # 常见的结果列表选择器
    result_selectors = [
        ".result-table-list tbody tr",
        ".s-main .result-list li",
        ".list_result_wrap .article-list li",
        "table.result-list tr",
        ".s-list .s-item",
    ]

    results = []
    for sel in result_selectors:
        try:
            items = page.query_selector_all(sel)
            if items and len(items) > 0:
                results = items
                print(f"    使用选择器: {sel}")
                print(f"    找到 {len(items)} 条结果")
                break
        except:
            pass

    if results:
        print("\n    前5条搜索结果：")
        print("    " + "-" * 50)

        for i, item in enumerate(results[:5], 1):
            try:
                # 尝试获取标题
                title_elem = item.query_selector("a.fz14, .title a, td.name a, .s-title a")
                if title_elem:
                    title = title_elem.inner_text().strip()
                    href = title_elem.get_attribute("href") or ""
                    print(f"    [{i}] {title[:60]}...")
                    if href:
                        print(f"        链接: {href[:80]}...")
                else:
                    text = item.inner_text().strip()[:100]
                    print(f"    [{i}] {text}...")
            except Exception as e:
                pass

        print("\n    🎉 成功获取知网搜索结果！")
    else:
        print("    未能解析搜索结果，请查看截图")


if __name__ == "__main__":
    # 可以修改搜索关键词
    keyword = "乡村振兴"
    search_cnki_papers(keyword)
    input("\n按回车键退出...")
