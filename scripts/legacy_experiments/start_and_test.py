# -*- coding: utf-8 -*-
"""
一键启动 Chrome 调试模式并测试连接
"""

import subprocess
import time
import os
import sys

def main():
    print("=" * 50)
    print("一键启动 Chrome 调试模式")
    print("=" * 50)

    # 1. 强制关闭所有 Chrome
    print("\n[1] 关闭所有 Chrome 进程...")
    subprocess.run("taskkill /F /IM chrome.exe /T", shell=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)

    # 2. 启动 Chrome（使用独立目录避免冲突）
    chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    debug_dir = r"C:\ChromeDebugProfile"

    # 确保目录存在
    os.makedirs(debug_dir, exist_ok=True)

    cmd = [
        chrome_path,
        "--remote-debugging-port=9222",
        f"--user-data-dir={debug_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "https://xueshu.baidu.com/s?wd=乡村振兴"
    ]

    print(f"[2] 启动 Chrome...")
    print(f"    调试端口: 9222")
    print(f"    用户目录: {debug_dir}")

    # 使用 Popen 在后台启动
    process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("[3] 等待 Chrome 启动...")
    time.sleep(5)

    # 3. 检查端口
    print("[4] 检查端口 9222...")
    result = subprocess.run("netstat -ano | findstr :9222", shell=True,
                           capture_output=True, text=True)

    if "LISTENING" in result.stdout or "9222" in result.stdout:
        print("    ✅ 端口 9222 已启用！")
        port_ok = True
    else:
        print("    ❌ 端口 9222 未启用")
        print(f"    输出: {result.stdout}")
        port_ok = False

    # 4. 测试 CDP 连接
    if port_ok:
        print("\n[5] 测试 CDP 连接...")
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
                print("    ✅ CDP 连接成功！")

                contexts = browser.contexts
                if contexts:
                    pages = contexts[0].pages
                    print(f"    当前有 {len(pages)} 个标签页")

                    if pages:
                        page = pages[0]
                        print(f"    当前页面: {page.url}")

                        # 导航到百度学术
                        if "xueshu.baidu.com" not in page.url:
                            print("    导航到百度学术...")
                            page.goto("https://xueshu.baidu.com/s?wd=乡村振兴", timeout=30000)
                            time.sleep(3)

                        # 检查搜索结果
                        results = page.query_selector_all(".result")
                        print(f"\n    🎉 找到 {len(results)} 条搜索结果！")

                        if results:
                            print("\n" + "=" * 50)
                            print("✅✅✅ 测试成功！CDP 连接正常工作！")
                            print("=" * 50)
                            return True

        except Exception as e:
            print(f"    ❌ CDP 连接失败: {e}")

    print("\n" + "=" * 50)
    print("❌ 测试失败")
    print("=" * 50)
    return False

if __name__ == "__main__":
    success = main()
    input("\n按回车键退出...")
