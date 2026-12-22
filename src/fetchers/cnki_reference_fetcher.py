# -*- coding: utf-8 -*-
"""
知网论文信息抓取器（轻量版）
只获取论文元数据和摘要，不下载PDF
用于生成论文参考文献
"""

import time
import json
from pathlib import Path
from datetime import datetime
from playwright.sync_api import sync_playwright

# 缓存目录
CACHE_DIR = Path(r"F:\guokai_paper\thesis-workflow-new-2026-1-29\reference_cache")


class CNKIReferenceFetcher:
    """知网参考文献获取器"""

    def __init__(self):
        self.cache_dir = CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "references_cache.json"
        self.cache = self._load_cache()

    def _load_cache(self) -> dict:
        """加载缓存"""
        if self.cache_file.exists():
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return {}

    def _save_cache(self):
        """保存缓存"""
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)

    def fetch_references(self, keyword: str, count: int = 15) -> list:
        """
        获取参考文献信息

        Args:
            keyword: 搜索关键词（论文主题）
            count: 需要的参考文献数量

        Returns:
            参考文献列表，每项包含：title, author, source, date, abstract, keywords
        """
        print(f"\n{'='*60}")
        print(f"🔍 知网参考文献获取")
        print(f"   关键词: {keyword}")
        print(f"   数量: {count} 篇")
        print(f"{'='*60}")

        # 检查缓存
        cache_key = f"{keyword}_{count}"
        if cache_key in self.cache:
            cached = self.cache[cache_key]
            cache_time = cached.get('time', '')
            print(f"\n✅ 使用缓存数据 (缓存时间: {cache_time})")
            return cached.get('references', [])

        # 从知网获取
        references = self._fetch_from_cnki(keyword, count)

        # 保存缓存
        if references:
            self.cache[cache_key] = {
                'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
                'references': references
            }
            self._save_cache()
            print(f"\n✅ 已缓存 {len(references)} 篇文献信息")

        return references

    def _fetch_from_cnki(self, keyword: str, count: int) -> list:
        """从知网获取论文信息"""
        references = []

        try:
            with sync_playwright() as p:
                print("\n[1] 连接 Chrome CDP...")
                browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
                context = browser.contexts[0]

                # 找到知网页面
                cnki_page = None
                for page in context.pages:
                    if "81.68.211.20" in page.url or "cnki" in page.url.lower():
                        cnki_page = page
                        break

                if not cnki_page:
                    print("    ❌ 未找到知网页面，请先通过萝卜图书馆进入知网")
                    return []

                page = cnki_page
                page.bring_to_front()
                print(f"    ✅ 找到知网页面")

                # 搜索
                print(f"\n[2] 搜索: {keyword}")
                references = self._search_and_extract(page, keyword, count)

        except Exception as e:
            print(f"\n❌ 错误: {e}")

        return references

    def _search_and_extract(self, page, keyword: str, count: int) -> list:
        """搜索并提取论文信息"""
        references = []

        try:
            # 导航到搜索页（如果需要）
            if "defaultresult" not in page.url:
                page.goto("http://81.68.211.20:3344/kns8/defaultresult/index", timeout=30000)
                time.sleep(2)

            # 找到搜索框并搜索
            search_input = page.query_selector("input[placeholder*='中文文献'], input.search-input, #txt_SearchText")
            if not search_input:
                inputs = page.query_selector_all("input[type='text']")
                for inp in inputs:
                    if inp.is_visible():
                        search_input = inp
                        break

            if search_input:
                search_input.click()
                search_input.fill("")
                search_input.type(keyword, delay=20)
                time.sleep(0.5)

                # 按回车搜索
                search_input.press("Enter")
                print("    ✅ 已发起搜索")

                time.sleep(4)

                # 提取结果
                references = self._extract_results(page, count)

        except Exception as e:
            print(f"    搜索出错: {e}")

        return references

    def _extract_results(self, page, count: int) -> list:
        """提取搜索结果"""
        references = []

        try:
            # 等待结果加载
            time.sleep(2)

            # 知网kns8结果表格
            rows = page.query_selector_all("table.result-table-list tbody tr")
            if not rows:
                rows = page.query_selector_all(".result-table-list tr")

            print(f"\n[3] 找到 {len(rows)} 条搜索结果")

            # 只处理需要的数量
            for i, row in enumerate(rows[:count]):
                try:
                    ref = self._extract_row_info(row, i + 1)
                    if ref and ref.get('title'):
                        references.append(ref)
                        print(f"    [{i+1}] {ref['title'][:40]}...")
                except Exception as e:
                    pass

            # 获取详细信息（摘要）
            if references:
                print(f"\n[4] 获取论文摘要...")
                references = self._fetch_abstracts(page, references)

        except Exception as e:
            print(f"    提取出错: {e}")

        return references

    def _extract_row_info(self, row, index: int) -> dict:
        """从表格行提取论文基本信息"""
        ref = {}

        try:
            # 标题
            title_elem = row.query_selector("td.name a, a.fz14")
            if title_elem:
                ref['title'] = title_elem.inner_text().strip()
                ref['detail_url'] = title_elem.get_attribute("href") or ""

            # 作者
            author_elem = row.query_selector("td.author, td:nth-child(2)")
            if author_elem:
                ref['author'] = author_elem.inner_text().strip()

            # 来源
            source_elem = row.query_selector("td.source, td:nth-child(3)")
            if source_elem:
                ref['source'] = source_elem.inner_text().strip()

            # 日期
            date_elem = row.query_selector("td.date, td:nth-child(4)")
            if date_elem:
                ref['date'] = date_elem.inner_text().strip()

        except:
            pass

        return ref

    def _fetch_abstracts(self, page, references: list) -> list:
        """获取论文摘要（可选，耗时较长）"""
        # 为了速度，这里简化处理，只获取前5篇的摘要
        # 实际使用时可以根据需要调整

        for i, ref in enumerate(references[:5]):
            try:
                detail_url = ref.get('detail_url', '')
                if detail_url and not detail_url.startswith('http'):
                    # 拼接完整URL
                    detail_url = f"http://81.68.211.20:3344{detail_url}"

                if detail_url:
                    # 打开详情页
                    page.goto(detail_url, timeout=15000)
                    time.sleep(2)

                    # 获取摘要
                    abstract_elem = page.query_selector("#ChDivSummary, .abstract-text, .abstract")
                    if abstract_elem:
                        ref['abstract'] = abstract_elem.inner_text().strip()[:500]

                    # 获取关键词
                    keywords_elem = page.query_selector("#ChDivKeyWord, .keywords")
                    if keywords_elem:
                        ref['keywords'] = keywords_elem.inner_text().strip()

                    print(f"    ✅ [{i+1}] 已获取摘要")

            except Exception as e:
                pass

        return references

    def format_as_bibliography(self, references: list) -> list:
        """
        格式化为标准参考文献格式

        格式: [序号] 作者. 标题[J]. 来源, 年份.
        """
        formatted = []

        for i, ref in enumerate(references, 1):
            title = ref.get('title', '未知标题')
            author = ref.get('author', '未知')
            source = ref.get('source', '未知期刊')
            date = ref.get('date', '')

            # 提取年份
            year = ''
            if date:
                import re
                match = re.search(r'(\d{4})', date)
                if match:
                    year = match.group(1)

            # 格式化
            bib = f"[{i}] {author}. {title}[J]. {source}, {year}."
            formatted.append(bib)

        return formatted


def test_fetcher():
    """测试参考文献获取"""
    fetcher = CNKIReferenceFetcher()

    # 测试搜索
    keyword = "乡村振兴"
    references = fetcher.fetch_references(keyword, count=12)

    if references:
        print(f"\n{'='*60}")
        print(f"✅ 成功获取 {len(references)} 篇参考文献")
        print(f"{'='*60}")

        # 格式化输出
        print("\n📚 参考文献列表：\n")
        formatted = fetcher.format_as_bibliography(references)
        for bib in formatted:
            print(bib)

        # 显示部分摘要
        print("\n📝 部分论文摘要：\n")
        for ref in references[:3]:
            if ref.get('abstract'):
                print(f"【{ref['title'][:30]}...】")
                print(f"   {ref['abstract'][:150]}...")
                print()

    else:
        print("\n❌ 未获取到参考文献")


if __name__ == "__main__":
    test_fetcher()
    input("\n按回车键退出...")
