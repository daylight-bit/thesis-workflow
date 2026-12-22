# -*- coding: utf-8 -*-
"""
调试详情模式的页面结构
"""

import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup

def debug():
    options = Options()
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1920,1080")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_argument("--disable-blink-features=AutomationControlled")

    driver = webdriver.Chrome(options=options)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
    )

    try:
        print("[1] 访问知网...")
        driver.get("https://www.cnki.net/")
        time.sleep(3)

        print("[2] 搜索...")
        search_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "txt_SearchText"))
        )
        search_input.send_keys("乡村振兴")
        driver.find_element(By.CSS_SELECTOR, ".search-btn").click()
        time.sleep(5)

        print("[3] 切换到详情模式...")
        detail_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "#DivDisplayMode li:first-child"))
        )
        detail_btn.click()
        time.sleep(5)

        print("[4] 保存详情模式 HTML...")
        html = driver.page_source
        with open("debug_detail_mode.html", "w", encoding="utf-8") as f:
            f.write(html)

        soup = BeautifulSoup(html, 'html.parser')

        print("\n[5] 测试选择器...")
        selectors = [
            ".briefDl_D",
            ".s-single-list",
            ".result-table-list tbody tr",
            "table tbody tr",
            ".middle",
            ".result-list-item",
            "dl.briefDl_D",
        ]

        for sel in selectors:
            items = soup.select(sel)
            print(f"    '{sel}' -> {len(items)} 个")

        # 找到包含标题的父元素
        print("\n[6] 查找标题元素的父结构...")
        titles = soup.select('.middle h6 a')
        print(f"    找到 {len(titles)} 个标题")

        if titles:
            # 获取第一个标题的父元素链
            first_title = titles[0]
            parent = first_title.parent
            for i in range(5):
                if parent:
                    tag = parent.name
                    cls = parent.get('class', [])
                    print(f"    父级 {i+1}: <{tag} class='{cls}'>")
                    parent = parent.parent

        print("\n" + "=" * 60)
        print("HTML 已保存到 debug_detail_mode.html")
        input("按回车关闭...")

    finally:
        driver.quit()

if __name__ == "__main__":
    debug()
