# -*- coding: utf-8 -*-
"""
萝卜图书馆自动登录并查找知网入口
"""

import time
from playwright.sync_api import sync_playwright

# 登录凭据
CARD_NUMBER = "19865444615649"
PASSWORD = "27449188"

def login_and_find_cnki():
    """登录萝卜图书馆并查找知网入口"""
    print("=" * 50)
    print("萝卜图书馆自动登录")
    print("=" * 50)

    try:
        with sync_playwright() as p:
            print("\n[1] 连接到 Chrome CDP...")
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            print("    ✅ 连接成功")

            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()

            # 访问登录页
            print("\n[2] 访问萝卜图书馆登录页...")
            page.goto("http://lib.luobolibrary.cn/#/login", timeout=30000)
            time.sleep(3)

            print(f"    页面标题: {page.title()}")
            print(f"    当前 URL: {page.url}")

            # 查找输入框
            print("\n[3] 查找登录表单...")

            # 尝试多种选择器找到卡号输入框
            card_input = None
            password_input = None

            # 方法1: 通过 placeholder 查找
            inputs = page.query_selector_all("input")
            for inp in inputs:
                placeholder = inp.get_attribute("placeholder") or ""
                input_type = inp.get_attribute("type") or "text"
                print(f"    发现输入框: type={input_type}, placeholder={placeholder}")

                if "卡号" in placeholder or "账号" in placeholder:
                    card_input = inp
                elif "密码" in placeholder:
                    password_input = inp

            if not card_input or not password_input:
                # 方法2: 按顺序选择（第一个是卡号，第二个是密码）
                text_inputs = [inp for inp in inputs if inp.get_attribute("type") in ["text", None, ""]]
                password_inputs = [inp for inp in inputs if inp.get_attribute("type") == "password"]

                if text_inputs:
                    card_input = text_inputs[0]
                if password_inputs:
                    password_input = password_inputs[0]

            if card_input and password_input:
                print("\n[4] 输入登录信息...")

                # 清空并输入卡号
                card_input.click()
                card_input.fill("")
                card_input.type(CARD_NUMBER, delay=50)
                print(f"    ✅ 已输入卡号: {CARD_NUMBER}")

                time.sleep(0.5)

                # 清空并输入密码
                password_input.click()
                password_input.fill("")
                password_input.type(PASSWORD, delay=50)
                print(f"    ✅ 已输入密码: ****")

                time.sleep(1)

                # 截图确认输入
                page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\luobo_before_login.png")
                print("    已保存登录前截图")

                # 查找登录按钮
                print("\n[5] 查找并点击登录按钮...")
                login_btn = None

                # 尝试多种选择器
                selectors = [
                    "button:has-text('登录')",
                    "button:has-text('登 录')",
                    ".login-btn",
                    "button.el-button--primary",
                    "button[type='submit']",
                    ".btn-login",
                ]

                for sel in selectors:
                    try:
                        btn = page.query_selector(sel)
                        if btn:
                            login_btn = btn
                            print(f"    找到按钮: {sel}")
                            break
                    except:
                        pass

                if not login_btn:
                    # 遍历所有按钮
                    buttons = page.query_selector_all("button")
                    for btn in buttons:
                        text = btn.inner_text().strip()
                        print(f"    发现按钮: {text}")
                        if "登" in text:
                            login_btn = btn
                            break

                if login_btn:
                    print("    点击登录按钮...")
                    login_btn.click()

                    # 等待登录完成
                    print("\n[6] 等待登录完成...")
                    time.sleep(5)

                    # 检查是否登录成功
                    current_url = page.url
                    print(f"    当前 URL: {current_url}")

                    # 截图
                    page.screenshot(path=r"F:\guokai_paper\thesis-workflow-new-2026-1-29\luobo_after_login.png")
                    print("    已保存登录后截图")

                    # 检查是否还在登录页
                    if "login" not in current_url.lower():
                        print("\n    ✅ 登录成功！")

                        # 查找知网入口
                        print("\n[7] 查找知网入口...")
                        find_cnki_links(page)
                    else:
                        print("\n    ⚠️ 可能登录失败，请检查截图")
                        # 检查是否有错误提示
                        error_msgs = page.query_selector_all(".el-message, .error, .alert")
                        for msg in error_msgs:
                            print(f"    错误信息: {msg.inner_text()}")
                else:
                    print("    ❌ 未找到登录按钮")
            else:
                print("    ❌ 未找到登录表单")

            return True

    except Exception as e:
        print(f"\n[错误] {e}")
        import traceback
        traceback.print_exc()
        return False


def find_cnki_links(page):
    """在页面中查找知网相关链接"""
    print("    扫描页面中的知网链接...")

    # 获取页面所有链接
    all_links = page.query_selector_all("a")
    cnki_links = []

    for link in all_links:
        try:
            href = link.get_attribute("href") or ""
            text = link.inner_text().strip()

            # 检查是否与知网相关
            if any(keyword in text.lower() or keyword in href.lower()
                   for keyword in ["知网", "cnki", "中国知网", "学术", "期刊", "论文"]):
                cnki_links.append((text, href))
                print(f"    ✅ 发现: {text} -> {href[:50]}...")
        except:
            pass

    if not cnki_links:
        print("    未在当前页面找到知网链接")
        print("\n    正在查找数据库/资源入口...")

        # 查找可能的数据库入口
        nav_items = page.query_selector_all("nav a, .nav a, .menu a, .sidebar a, [class*='nav'] a")
        for item in nav_items:
            try:
                text = item.inner_text().strip()
                href = item.get_attribute("href") or ""
                if text and len(text) < 20:
                    print(f"    导航项: {text} -> {href}")
            except:
                pass

        # 查找卡片/按钮形式的入口
        cards = page.query_selector_all(".card, .resource, .database, [class*='item']")
        for card in cards[:10]:  # 只显示前10个
            try:
                text = card.inner_text().strip()[:50]
                if text:
                    print(f"    资源项: {text}...")
            except:
                pass

    return cnki_links


if __name__ == "__main__":
    login_and_find_cnki()
    input("\n按回车键退出...")
