# -*- coding: utf-8 -*-
"""
深度调试 CNKI 选择器
"""

import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup

def debug_selectors():
    print("=" * 60)
    print("CNKI 选择器深度调试")
    print("=" * 60)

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

        # 输入关键词并搜索
        print("[2] 输入关键词并搜索...")
        search_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "txt_SearchText"))
        )
        search_input.clear()
        search_input.send_keys("乡村振兴")
        time.sleep(1)

        search_btn = driver.find_element(By.CSS_SELECTOR, ".search-btn")
        search_btn.click()

        print("[3] 等待搜索结果加载...")
        time.sleep(8)  # 等待更长时间

        # 获取页面源码
        html = driver.page_source
        soup = BeautifulSoup(html, 'html.parser')

        # 测试各种选择器
        print("\n[4] 测试选择器...")
        print("-" * 60)

        # 测试 tbody tr
        trs = soup.select('.result-table-list tbody tr')
        print(f"'.result-table-list tbody tr' 找到 {len(trs)} 个")

        if trs:
            print("\n[5] 分析第一个 TR 的结构...")
            first_tr = trs[0]

            # 打印所有 td
            tds = first_tr.select('td')
            print(f"    找到 {len(tds)} 个 TD")
            for i, td in enumerate(tds):
                class_name = td.get('class', ['无'])
                text_preview = td.get_text(strip=True)[:50]
                print(f"    TD[{i}] class={class_name}: {text_preview}...")

            # 测试具体选择器
            print("\n[6] 测试具体选择器...")

            # 标题
            title_elem = first_tr.select_one('td.name a.fz14')
            if title_elem:
                print(f"    ✅ 标题: {title_elem.get_text(strip=True)[:50]}")
            else:
                print("    ❌ 标题选择器失败")
                # 尝试其他选择器
                title_elem2 = first_tr.select_one('td.name a')
                if title_elem2:
                    print(f"    尝试 'td.name a': {title_elem2.get_text(strip=True)[:50]}")
                all_a = first_tr.select('a')
                print(f"    TR 中所有 a 标签: {len(all_a)} 个")
                for a in all_a[:5]:
                    print(f"      - class={a.get('class')}: {a.get_text(strip=True)[:30]}")

            # 作者
            author_elems = first_tr.select('td.author a')
            if author_elems:
                authors = [a.get_text(strip=True) for a in author_elems]
                print(f"    ✅ 作者: {', '.join(authors)}")
            else:
                print("    ❌ 作者选择器失败")

            # 来源
            source_elem = first_tr.select_one('td.source a')
            if source_elem:
                print(f"    ✅ 来源: {source_elem.get_text(strip=True)}")
            else:
                print("    ❌ 来源选择器失败")

            # 时间
            date_elem = first_tr.select_one('td.date')
            if date_elem:
                print(f"    ✅ 时间: {date_elem.get_text(strip=True)}")
            else:
                print("    ❌ 时间选择器失败")

            # 解析所有论文
            print("\n[7] 尝试解析所有论文...")
            papers = []
            for tr in trs[:10]:
                title_elem = tr.select_one('td.name a.fz14') or tr.select_one('td.name a')
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    if title:
                        papers.append(title)
                        print(f"    [+] {title[:50]}...")

            print(f"\n    共解析 {len(papers)} 篇论文")

        else:
            print("\n❌ 未找到任何 TR 元素")
            print("    检查页面是否正确加载...")

            # 打印页面标题
            title = soup.select_one('title')
            if title:
                print(f"    页面标题: {title.get_text()}")

        print("\n" + "=" * 60)
        input("按回车键关闭浏览器...")

    except Exception as e:
        print(f"\n❌ 出错: {e}")
        import traceback
        traceback.print_exc()
        input("按回车键关闭浏览器...")

    finally:
        driver.quit()


if __name__ == "__main__":
    debug_selectors()
