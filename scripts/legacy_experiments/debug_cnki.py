# -*- coding: utf-8 -*-
"""
调试 CNKI 页面结构
保存搜索结果页面的 HTML 以便分析
"""

import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

def debug_cnki():
    print("=" * 60)
    print("CNKI 页面结构调试")
    print("=" * 60)

    # 配置 Chrome
    options = Options()
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1920,1080")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    driver = webdriver.Chrome(options=options)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
    )

    try:
        # 访问知网
        print("\n[1] 访问知网首页...")
        driver.get("https://www.cnki.net/")
        time.sleep(3)

        # 保存首页 HTML
        with open("debug_cnki_home.html", "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print("    首页 HTML 已保存到 debug_cnki_home.html")

        # 查找搜索框
        print("\n[2] 查找搜索框...")
        try:
            search_input = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "txt_SearchText"))
            )
            print("    ✅ 找到搜索框 (ID: txt_SearchText)")
        except:
            # 尝试其他选择器
            try:
                search_input = driver.find_element(By.CSS_SELECTOR, "input[name='txt_SearchText']")
                print("    ✅ 找到搜索框 (CSS: input[name='txt_SearchText'])")
            except:
                try:
                    search_input = driver.find_element(By.CSS_SELECTOR, ".search-input input")
                    print("    ✅ 找到搜索框 (CSS: .search-input input)")
                except:
                    print("    ❌ 未找到搜索框，打印所有 input 元素:")
                    inputs = driver.find_elements(By.TAG_NAME, "input")
                    for inp in inputs[:10]:
                        print(f"       - id={inp.get_attribute('id')}, name={inp.get_attribute('name')}, class={inp.get_attribute('class')}")
                    input("按回车继续...")
                    return

        # 输入关键词
        print("\n[3] 输入搜索关键词...")
        keyword = "乡村振兴"
        search_input.clear()
        search_input.send_keys(keyword)
        time.sleep(1)
        print(f"    已输入: {keyword}")

        # 查找并点击搜索按钮
        print("\n[4] 查找搜索按钮...")
        try:
            search_btn = driver.find_element(By.CSS_SELECTOR, ".search-btn")
            print("    ✅ 找到搜索按钮 (CSS: .search-btn)")
        except:
            try:
                search_btn = driver.find_element(By.CSS_SELECTOR, "input.search-btn")
                print("    ✅ 找到搜索按钮 (CSS: input.search-btn)")
            except:
                try:
                    search_btn = driver.find_element(By.XPATH, "//input[@value='检索']")
                    print("    ✅ 找到搜索按钮 (XPATH: //input[@value='检索'])")
                except:
                    print("    ❌ 未找到搜索按钮，打印所有按钮:")
                    buttons = driver.find_elements(By.CSS_SELECTOR, "input[type='button'], button")
                    for btn in buttons[:10]:
                        print(f"       - {btn.get_attribute('outerHTML')[:100]}")
                    input("按回车继续...")
                    return

        # 点击搜索
        print("\n[5] 点击搜索...")
        search_btn.click()
        time.sleep(5)
        print("    已点击搜索按钮")

        # 保存搜索结果页面
        print("\n[6] 保存搜索结果页面...")
        with open("debug_cnki_search.html", "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print("    搜索结果 HTML 已保存到 debug_cnki_search.html")

        # 打印当前 URL
        print(f"\n[7] 当前 URL: {driver.current_url}")

        # 分析页面结构
        print("\n[8] 分析搜索结果页面结构...")

        # 尝试各种选择器
        selectors_to_try = [
            ".result-table-list tbody tr",
            ".result-table-list tr",
            "table.result-table-list tr",
            ".briefDl_D",
            ".s-single-list",
            "#gridTable tbody tr",
            ".GridTableContent tbody tr",
            "table tbody tr",
            ".list-item",
            ".article-item",
        ]

        for selector in selectors_to_try:
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
                if elements:
                    print(f"    ✅ '{selector}' 找到 {len(elements)} 个元素")
                    # 打印第一个元素的部分 HTML
                    if elements:
                        html_preview = elements[0].get_attribute("outerHTML")[:300]
                        print(f"       预览: {html_preview}...")
            except Exception as e:
                pass

        # 等待用户查看
        print("\n" + "=" * 60)
        print("调试完成！请查看保存的 HTML 文件分析页面结构")
        print("=" * 60)
        input("\n按回车键关闭浏览器...")

    except Exception as e:
        print(f"\n❌ 出错: {e}")
        import traceback
        traceback.print_exc()
        input("\n按回车键关闭浏览器...")

    finally:
        driver.quit()


if __name__ == "__main__":
    debug_cnki()
