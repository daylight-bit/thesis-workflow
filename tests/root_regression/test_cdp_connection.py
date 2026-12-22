from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""
测试 Chrome CDP 连接
确保 Chrome 已经以 --remote-debugging-port=9222 启动
"""

import sys

def test_cdp_connection():
    """测试 CDP 连接到 Chrome"""
    print("=" * 50)
    print("测试 Chrome CDP 连接")
    print("=" * 50)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[错误] Playwright 未安装！")
        print("请运行: pip install playwright")
        print("然后运行: playwright install chromium")
        return False

    try:
        with sync_playwright() as p:
            print("\n[1] 尝试连接到 Chrome CDP (http://127.0.0.1:9222)...")

            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("[OK] CDP 连接成功！✅")

            # 获取现有上下文
            contexts = browser.contexts
            print(f"[2] 发现 {len(contexts)} 个浏览器上下文")

            if contexts:
                context = contexts[0]
                pages = context.pages
                print(f"[3] 当前有 {len(pages)} 个标签页")

                for i, page in enumerate(pages):
                    print(f"    页面 {i+1}: {page.url}")

                # 尝试在现有页面上操作，或创建新页面
                if pages and "xueshu.baidu.com" in pages[0].url:
                    page = pages[0]
                    print(f"\n[4] 使用现有百度学术页面")
                else:
                    page = context.new_page()
                    print(f"\n[4] 创建新页面并导航到百度学术...")
                    page.goto("https://xueshu.baidu.com/s?wd=乡村振兴", timeout=30000)

                # 等待页面加载
                import time
                time.sleep(2)

                # 检查是否有验证码
                title = page.title()
                print(f"[5] 页面标题: {title}")

                if "安全验证" in title or "验证" in title:
                    print("[警告] 检测到安全验证页面！")
                    print("请在浏览器中手动完成验证，然后重新运行此脚本")
                    return False

                # 尝试搜索
                print("\n[6] 尝试搜索 '乡村振兴'...")
                page.goto("https://xueshu.baidu.com/s?wd=乡村振兴", timeout=30000)
                time.sleep(3)

                # 检查搜索结果
                results = page.query_selector_all(".result")
                print(f"[7] 找到 {len(results)} 条搜索结果")

                if results:
                    print("\n[成功] CDP 连接正常，可以抓取百度学术！✅✅✅")

                    # 显示前3条结果
                    print("\n前3条搜索结果预览：")
                    print("-" * 40)
                    for i, result in enumerate(results[:3], 1):
                        title_elem = result.query_selector(".t a")
                        if title_elem:
                            title_text = title_elem.inner_text()
                            print(f"  [{i}] {title_text[:60]}...")

                    return True
                else:
                    print("[警告] 未找到搜索结果，可能被拦截")
                    return False
            else:
                print("[警告] 没有可用的浏览器上下文")
                return False

    except Exception as e:
        print(f"\n[错误] CDP 连接失败: {e}")
        print("\n请确保：")
        print("1. 已关闭所有 Chrome 窗口")
        print("2. 运行以下命令启动 Chrome：")
        print('   & "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --remote-debugging-port=9222 --profile-directory="Default" --user-data-dir="C:\\Users\\28127\\AppData\\Local\\Google\\Chrome\\User Data" "https://xueshu.baidu.com"')
        return False

if __name__ == "__main__":
    success = test_cdp_connection()
    print("\n" + "=" * 50)
    if success:
        print("测试通过！参考文献获取功能可以正常使用 🎉")
    else:
        print("测试失败，请按照上面的提示操作")
    print("=" * 50)

