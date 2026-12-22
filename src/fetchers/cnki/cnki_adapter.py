"""
CNKI 爬虫适配器模块
将 cnki-crawler 的 CSV 输出转换为 ReferenceInfo 并格式化为 GB/T 7714 标准
"""
import os
import csv
import sys
from typing import List, Dict
from collections import defaultdict
from datetime import datetime

# 添加 cnki-crawler 到路径
CNKI_CRAWLER_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'cnki-crawler')
sys.path.insert(0, CNKI_CRAWLER_PATH)

from selenium.webdriver import Chrome
from selenium.webdriver.chrome.options import Options

# 导入现有的数据结构
from .reference_fetcher import ReferenceInfo, ReferenceType


def fetch_cnki_references(topic: str, count: int = 15) -> List[str]:
    """
    从 CNKI 获取参考文献

    Args:
        topic: 论文主题
        count: 需要的文献数量

    Returns:
        GB/T 7714 格式的引用字符串列表
    """
    print(f"[CNKI] 开始从知网获取文献: {topic}")

    # 初始化 Selenium
    opt = Options()
    opt.add_experimental_option('excludeSwitches', ['enable-automation'])
    opt.add_argument('--headless')
    opt.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')

    web = None
    csv_path = os.path.join(CNKI_CRAWLER_PATH, 'Data.csv')

    try:
        # 清理旧的 CSV 文件
        if os.path.exists(csv_path):
            os.remove(csv_path)

        web = Chrome(options=opt)
        web.get('https://www.cnki.net/')

        # 导入 cnki_crawler 的 StartSpider 函数
        from cnki_crawler import StartSpider

        # 计算需要爬取的页数（每页约10条）
        pages = max(1, (count + 9) // 10)
        pages = min(pages, 3)  # 最多3页，避免反爬

        print(f"[CNKI] 爬取 {pages} 页数据...")
        StartSpider(web, topic, pages)

        # 解析 CSV
        refs = _parse_csv(csv_path)
        print(f"[CNKI] 成功获取 {len(refs)} 条文献")

        # 格式化为 GB/T 7714
        formatted = _format_references(refs)
        return formatted[:count]

    except Exception as e:
        print(f"[CNKI] 爬取失败: {e}")
        raise
    finally:
        if web:
            web.quit()


def _parse_csv(csv_path: str) -> List[ReferenceInfo]:
    """解析 CSV 并转换为 ReferenceInfo 列表"""
    if not os.path.exists(csv_path):
        return []

    # 读取 CSV
    rows = []
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)

    # 按 URL 分组合并作者
    merged = _merge_authors_by_url(rows)

    # 转换为 ReferenceInfo
    refs = []
    for item in merged:
        ref = ReferenceInfo(
            title=item['title'],
            authors=item['authors'],
            journal="",  # CNKI 数据中没有期刊信息
            year=_extract_year(item['published_date']),
            ref_type=ReferenceType.JOURNAL,
            url=item['url'],
            is_chinese=True
        )
        refs.append(ref)

    return refs


def _merge_authors_by_url(rows: List[Dict]) -> List[Dict]:
    """按 URL 合并多作者记录"""
    grouped = defaultdict(lambda: {
        'title': '',
        'authors': [],
        'departments': [],
        'keywords': '',
        'abstract': '',
        'published_date': '',
        'url': '',
        'retrieve_date': ''
    })

    for row in rows:
        url = row['url']
        if not url:
            continue

        item = grouped[url]
        if not item['title']:
            item['title'] = row['title']
            item['keywords'] = row['keywords']
            item['abstract'] = row['abstract']
            item['published_date'] = row['published_date']
            item['url'] = row['url']
            item['retrieve_date'] = row['retrieve_date']

        # 添加作者
        author = row['author'].strip()
        if author and author not in item['authors']:
            item['authors'].append(author)

    # 转换为列表并格式化作者
    result = []
    for url, item in grouped.items():
        item['authors'] = ', '.join(item['authors'])
        result.append(item)

    return result


def _extract_year(date_str: str) -> str:
    """从日期字符串提取年份"""
    if not date_str:
        return ""

    # 尝试多种格式
    for fmt in ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d', '%Y年%m月%d日']:
        try:
            dt = datetime.strptime(date_str, fmt)
            return str(dt.year)
        except:
            continue

    # 直接提取前4位数字
    import re
    match = re.search(r'\d{4}', date_str)
    return match.group(0) if match else ""


def _format_references(refs: List[ReferenceInfo]) -> List[str]:
    """格式化为 GB/T 7714 标准"""
    formatted = []
    for i, ref in enumerate(refs, 1):
        # 期刊格式：[序号] 作者.题名[J].年份.
        text = f"[{i}] {ref.authors}.{ref.title}[J]"
        if ref.year:
            text += f".{ref.year}"
        text += "."
        formatted.append(text)

    return formatted
