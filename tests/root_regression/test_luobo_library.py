from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""
测试萝卜图书馆登录并访问知网
"""

import time
from playwright.sync_api import sync_playwright

def test_luobo_library():
    """测试萝卜图书馆"""
    print("=" * 50)
    print("测试萝卜图书馆登录")
    print("=" * 50)

    try:
        with sync_playwright() as p:
            print("\n[1] 连接到 Chrome CDP...")
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("    ✅ 连接成功")

            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()

            # 访问萝卜图书馆
            print("\n[2] 访问萝卜图书馆...")
            page.goto("http://lib.luobolibrary.cn", timeout=30000)
            time.sleep(3)

            print(f"    页面标题: {page.title()}")
            print(f"    当前 URL: {page.url}")

            # 截图保存
            screenshot_path = r"F:\guokai_paper\thesis-workflow-new-2026-1-29\luobo_screenshot.png"
            page.screenshot(path=screenshot_path)
            print(f"\n[3] 已保存截图: {screenshot_path}")

            # 分析页面结构
            print("\n[4] 分析页面结构...")

            # 查找登录相关元素
            login_elements = page.query_selector_all("input")
            print(f"    找到 {len(login_elements)} 个输入框")

            for i, elem in enumerate(login_elements):
                elem_type = elem.get_attribute("type") or "text"
                elem_name = elem.get_attribute("name") or elem.get_attribute("placeholder") or "未知"
                print(f"    [{i+1}] type={elem_type}, name/placeholder={elem_name}")

            # 查找按钮
            buttons = page.query_selector_all("button, input[type='submit'], a.btn, .login-btn")
            print(f"\n    找到 {len(buttons)} 个按钮/链接")

            # 查找知网相关链接
            print("\n[5] 查找知网相关链接...")
            cnki_links = page.query_selector_all("a[href*='cnki'], a[href*='CNKI']")
            print(f"    找到 {len(cnki_links)} 个知网链接")

            all_links = page.query_selector_all("a")
            for link in all_links:
                href = link.get_attribute("href") or ""
                text = link.inner_text().strip()
                if "知网" in text or "cnki" in href.lower() or "中国知网" in text:
                    print(f"    - {text}: {href}")

            print("\n" + "=" * 50)
            print("请查看截图了解页面结构")
            print("=" * 50)

            return True

    except Exception as e:
        print(f"\n[错误] {e}")
        return False

if __name__ == "__main__":
    test_luobo_library()
    input("\n按回车键退出...")

