# -*- coding: utf-8 -*-
"""
CNKI 爬虫测试脚本
"""

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import json
import os
import re
from datetime import datetime

print('='*60)
print('  CNKI 增强版爬虫 - 完整测试')
print('='*60)

# 初始化浏览器
options = Options()
options.add_argument('--disable-blink-features=AutomationControlled')
options.add_argument('--no-sandbox')
options.add_argument('--disable-dev-shm-usage')
options.add_argument('--disable-gpu')
options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
options.add_experimental_option('excludeSwitches', ['enable-automation'])

driver = webdriver.Chrome(options=options)
driver.set_page_load_timeout(60)

topic = '汉语国际教育'
results = []

try:
    # 1. 访问 CNKI 首页
    print(f'\n[步骤1] 访问 CNKI 首页...')
    driver.get('https://www.cnki.net/')
    time.sleep(3)
    print(f'  成功! 页面: {driver.title}')

    # 2. 搜索
    print(f'\n[步骤2] 搜索: {topic}')
    search_box = driver.find_element(By.ID, 'txt_SearchText')
    search_box.send_keys(topic)
    time.sleep(1)
    search_btn = driver.find_element(By.CSS_SELECTOR, '.search-btn')
    search_btn.click()
    time.sleep(5)
    print(f'  成功! 已跳转到搜索结果页')

    # 3. 等待结果加载
    print(f'\n[步骤3] 等待搜索结果加载...')
    wait = WebDriverWait(driver, 15)

    # 查找标题链接
    time.sleep(3)
    links = driver.find_elements(By.CSS_SELECTOR, 'a.fz14')
    print(f'  找到 {len(links)} 个标题链接')

    # 4. 提取搜索结果
    print(f'\n[步骤4] 提取搜索结果 (最多3条)...')

    for idx, link in enumerate(links[:3]):
        try:
            title = link.text.strip()
            url = link.get_attribute('href')

            if not title:
                continue

            print(f'\n  [{idx+1}] {title[:50]}...')
            print(f'      URL: {url[:80]}...')

            results.append({
                'index': idx + 1,
                'title': title,
                'url': url,
                'authors': [],
                'abstract': '',
                'keywords': [],
                'doi': '',
                'citation': ''
            })

        except Exception as e:
            print(f'  提取第 {idx+1} 条失败: {e}')
            continue

    # 5. 获取详情页信息
    print(f'\n[步骤5] 获取详情页信息...')

    for ref in results:
        try:
            print(f'\n  正在获取: {ref["title"][:30]}...')

            # 打开新标签页
            driver.execute_script("window.open('');")
            driver.switch_to.window(driver.window_handles[-1])
            driver.get(ref['url'])
            time.sleep(3)

            # 提取摘要
            try:
                abstract_elem = driver.find_element(By.CSS_SELECTOR, 'span.abstract-text')
                ref['abstract'] = abstract_elem.text.strip()
                print(f'    摘要: {ref["abstract"][:50]}...')
            except:
                print('    摘要: (未找到)')

            # 提取关键词
            try:
                kw_elems = driver.find_elements(By.CSS_SELECTOR, 'p.keywords a')
                ref['keywords'] = [kw.text.strip().rstrip(';') for kw in kw_elems if kw.text.strip()]
                print(f'    关键词: {ref["keywords"]}')
            except:
                print('    关键词: (未找到)')

            # 提取作者
            try:
                author_elems = driver.find_elements(By.CSS_SELECTOR, 'h3.author a')
                ref['authors'] = [a.text.strip() for a in author_elems if a.text.strip()]
                print(f'    作者: {ref["authors"]}')
            except:
                print('    作者: (未找到)')

            # 提取 DOI
            try:
                page_text = driver.page_source
                doi_match = re.search(r'10\.\d{4,}/[^\s<>"]+', page_text)
                if doi_match:
                    ref['doi'] = doi_match.group(0)
                    print(f'    DOI: {ref["doi"]}')
            except:
                pass

            # 生成引用
            authors_str = ', '.join(ref['authors'][:3]) if ref['authors'] else '佚名'
            ref['citation'] = f'{authors_str}. {ref["title"]}[J/OL]. CNKI.'

            # 关闭标签页
            driver.close()
            driver.switch_to.window(driver.window_handles[0])
            time.sleep(1)

        except Exception as e:
            print(f'    获取详情失败: {e}')
            try:
                if len(driver.window_handles) > 1:
                    driver.close()
                    driver.switch_to.window(driver.window_handles[0])
            except:
                pass

    # 6. 保存结果
    print(f'\n[步骤6] 保存结果...')

    # 创建目录
    base_dir = 'cnki_references'
    os.makedirs(f'{base_dir}/json', exist_ok=True)
    os.makedirs(f'{base_dir}/markdown', exist_ok=True)
    os.makedirs(f'{base_dir}/citations', exist_ok=True)

    timestamp = datetime.now().strftime('%Y-%m-%d_%H%M%S')
    filename = f'{timestamp}_{topic}'

    # 保存 JSON
    json_data = {
        'meta': {
            'topic': topic,
            'crawl_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'count': len(results)
        },
        'references': results
    }

    json_path = f'{base_dir}/json/{filename}.json'
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)
    print(f'  JSON: {json_path}')

    # 保存 Markdown
    md_lines = [
        f'# CNKI 参考文献 - {topic}',
        '',
        f'> 爬取时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'> 文献数量: {len(results)} 篇',
        '',
        '---',
        ''
    ]

    for ref in results:
        md_lines.append(f'## {ref["index"]}. {ref["title"]}')
        md_lines.append('')
        if ref['authors']:
            md_lines.append(f'- **作者:** {", ".join(ref["authors"])}')
        if ref['doi']:
            md_lines.append(f'- **DOI:** {ref["doi"]}')
        md_lines.append(f'- **URL:** [点击访问]({ref["url"]})')
        md_lines.append('')
        if ref['abstract']:
            md_lines.append('### 摘要')
            md_lines.append(ref['abstract'])
            md_lines.append('')
        if ref['keywords']:
            md_lines.append('### 关键词')
            md_lines.append(', '.join(ref['keywords']))
            md_lines.append('')
        md_lines.append('---')
        md_lines.append('')

    md_path = f'{base_dir}/markdown/{filename}.md'
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md_lines))
    print(f'  Markdown: {md_path}')

    # 保存引用
    citations_lines = [f'[{ref["index"]}] {ref["citation"]}' for ref in results]
    citations_path = f'{base_dir}/citations/{filename}.txt'
    with open(citations_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(citations_lines))
    print(f'  Citations: {citations_path}')

    print(f'\n' + '='*60)
    print(f'  完成! 共获取 {len(results)} 条文献')
    print('='*60)

    # 打印摘要
    print(f'\n文献摘要:')
    for ref in results:
        print(f'\n[{ref["index"]}] {ref["title"]}')
        print(f'    作者: {", ".join(ref["authors"]) if ref["authors"] else "(未知)"}')
        print(f'    摘要: {ref["abstract"][:100]}...' if ref['abstract'] else '    摘要: (无)')
        print(f'    关键词: {", ".join(ref["keywords"]) if ref["keywords"] else "(无)"}')

except Exception as e:
    print(f'\n[错误] {e}')
    import traceback
    traceback.print_exc()

finally:
    driver.quit()
    print('\n[完成] 浏览器已关闭')
