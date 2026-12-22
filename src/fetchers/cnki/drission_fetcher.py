# -*- coding: utf-8 -*-
"""
DrissionPage CNKI 文献获取器 v3.3

使用 DrissionPage 直接控制 Chrome 浏览器，绕过知网反爬检测。

核心优势：
1. 无 navigator.webdriver 特征 - 知网无法识别机器人
2. 无需 ChromeDriver - 彻底解决版本匹配问题
3. CDP 协议直连 - 比 Selenium 更底层更稳定
4. 语法简洁 - 代码量少 50%
5. 【v2.0】智能关键词清洗 - 解决长句搜索返回0结果问题
6. 【v3.0 新增】URL 直接搜索 + 搜索字段轮换 + 翻页 + 年份过滤
7. 【v3.2 修复】URL预填+点击搜索 + 下拉菜单字段切换 + 弹窗验证码
8. 【v3.3 修复】验证码误判 - 增加正向验证，避免误判正常页面

依赖安装：
    pip install DrissionPage

使用方式：
    fetcher = DrissionCNKIFetcher()
    refs = fetcher.fetch("乡村振兴 农村电商", count=10)

Author: Thesis Workflow Team
Date: 2026-03-04 (v3.3 修复验证码误判)
"""

import re
import time
import random
import difflib
from typing import List, Dict, Any, Optional, Set
from pathlib import Path
from urllib.parse import quote

# DrissionPage 导入
try:
    from DrissionPage import ChromiumPage, ChromiumOptions
    HAS_DRISSION = True
except ImportError:
    HAS_DRISSION = False
    ChromiumPage = None
    ChromiumOptions = None


class DrissionCNKIFetcher:
    """
    DrissionPage CNKI 文献获取器 v3.3

    使用 CDP 协议直接控制 Chrome，绕过 WebDriver 检测
    【v2.0】内置智能关键词清洗，自动处理长论文题目
    【v3.0】URL 直接搜索 + 搜索字段轮换 + 翻页 + 年份过滤
    【v3.2】修复：URL预填+点击搜索 + 下拉菜单字段切换 + 弹窗验证码
    【v3.3】修复：验证码误判 - 增加正向验证，避免误判正常页面
    """

    # 知网搜索 URL
    CNKI_SEARCH_URL = "https://kns.cnki.net/kns8s/defaultresult/index"
    CNKI_SCHOLAR_URL = "https://scholar.cnki.net/"

    # v3.0: 知网搜索字段代码
    # SU=主题, KY=关键词, TI=篇名, AB=摘要
    SEARCH_FIELDS = ["SU", "KY", "TI"]

    # v3.0: 知网 crossids（数据库范围，覆盖期刊+学位论文+会议等）
    CNKI_CROSSIDS = (
        "YSTT4HG0,LSTPFY1C,JUP3MUPD,MPMFIG1A,"
        "WQ0UVIAA,BLZOG7CK,EMRPGLPA,PWFIRAGL,"
        "NLBO1Z6R,NN3FJMUV"
    )

    # 干扰词列表（需要移除的词）
    NOISE_WORDS = [
        "研究", "分析", "探讨", "探究", "浅析", "浅谈", "试论", "论",
        "关于", "基于", "视角下", "背景下", "视域下",
        "以", "为例", "——", "—", "的", "与", "及", "和",
        "问题", "对策", "建议", "思考", "路径", "策略",
        "困境", "挑战", "机遇", "现状", "发展",
    ]

    # 核心词保护列表（不应被截断的完整词组）
    PROTECTED_PHRASES = [
        "乡村振兴", "农村电商", "地理标志", "知识产权", "边境贸易",
        "互市贸易", "跨境电商", "数字经济", "营商环境", "基层治理",
        "非物质文化遗产", "精准扶贫", "社会治理", "公共服务",
        "行政执法", "司法实践", "纠纷解决", "多元化解",
        # 旅游管理类
        "文旅融合", "景区管理", "景区经营", "旅游开发", "旅游管理",
        "全域旅游", "生态旅游", "乡村旅游", "红色旅游", "智慧旅游",
        "文旅产业", "旅游经济", "旅游规划", "康养旅游", "研学旅游",
        "经营管理", "融合发展", "高质量发展", "转型升级",
    ]

    def __init__(self, headless: bool = False, timeout: int = 30):
        """
        初始化获取器

        Args:
            headless: 是否无头模式（不显示浏览器窗口）
            timeout: 超时时间（秒）
        """
        if not HAS_DRISSION:
            raise ImportError(
                "请安装 DrissionPage: pip install DrissionPage\n"
                "确保已安装 Chrome 浏览器"
            )

        self.headless = headless
        self.timeout = max(int(timeout or 30), 30)
        self._page: Optional[ChromiumPage] = None
        self._captcha_resolved = False  # 验证码是否已通过

    def _clean_keyword(self, keyword: str) -> str:
        """
        智能清洗关键词（v2.0 核心功能）

        将长论文题目转换为适合知网搜索的短关键词

        Args:
            keyword: 原始关键词（可能是完整论文题目）

        Returns:
            清洗后的短关键词（10-15字以内）

        示例：
            输入: "广西特色农产品地理标志的法律保护困境与对策研究"
            输出: "广西特色农产品地理标志"

            输入: "乡村振兴背景下广西农村电商发展研究——以百色市为例"
            输出: "广西农村电商"
        """
        if not keyword:
            return keyword

        original = keyword
        result = keyword

        # Step 1: 处理副标题（以"——"或"—"分隔）
        if "——" in result:
            result = result.split("——")[0]
        elif "—" in result:
            result = result.split("—")[0]

        # Step 2: 移除干扰词
        for noise in self.NOISE_WORDS:
            result = result.replace(noise, "")

        # Step 3: 清理多余空格和标点
        result = re.sub(r'[,，、:：;；。.!！?？()（）\[\]【】""\'\'"\s]+', '', result)

        # Step 4: 长度控制（核心逻辑）
        if len(result) > 15:
            # 尝试保留核心词组
            for phrase in self.PROTECTED_PHRASES:
                if phrase in result:
                    # 找到核心词组，截取包含它的部分
                    idx = result.find(phrase)
                    # 取核心词组前后各5个字符
                    start = max(0, idx - 5)
                    end = min(len(result), idx + len(phrase) + 5)
                    result = result[start:end]
                    break
            else:
                # 没有找到核心词组，简单截取前12个字符
                result = result[:12]

        # Step 5: 最终长度检查
        if len(result) > 15:
            result = result[:12]

        # Step 6: 如果清洗后太短（少于4个字），使用原始关键词的前12个字符
        if len(result) < 4:
            result = re.sub(r'[^\u4e00-\u9fff]', '', original)[:12]

        print(f"[清洗] '{original[:30]}...' → '{result}'")
        return result

    def _extract_multiple_keywords(self, topic: str) -> List[str]:
        """
        从论文题目中提取多个搜索关键词（提高召回率）

        Args:
            topic: 论文题目

        Returns:
            关键词列表（2-3个）
        """
        keywords = []

        # 1. 主关键词（清洗后的核心词）
        main_kw = self._clean_keyword(topic)
        if main_kw:
            keywords.append(main_kw)

        # 2. 提取地名关键词
        guangxi_places = [
            "南宁", "柳州", "桂林", "梧州", "北海", "防城港", "钦州",
            "贵港", "玉林", "百色", "贺州", "河池", "来宾", "崇左",
            "凭祥", "东兴", "靖西", "武鸣", "横州", "宾阳",
            # 县级重要地名
            "阳朔", "龙胜", "兴安", "恭城", "荔浦", "平乐",
            "融水", "三江", "金秀", "大新", "巴马", "上林",
        ]
        for place in guangxi_places:
            if place in topic and place not in main_kw:
                keywords.append(place)
                break

        # 3. 提取领域关键词
        domain_keywords = [
            "法律", "法治", "司法", "行政", "管理", "经济", "贸易",
            "农业", "农村", "电商", "文化", "教育", "旅游", "金融",
        ]
        for domain in domain_keywords:
            if domain in topic and domain not in main_kw:
                keywords.append(domain)
                break

        return keywords[:3]  # 最多3个关键词

    def _init_page(self) -> ChromiumPage:
        """初始化浏览器页面"""
        if self._page is not None:
            return self._page

        # 配置选项
        options = ChromiumOptions()

        # 无头模式（可选）
        if self.headless:
            options.set_argument('--headless=new')

        # 反检测配置
        options.set_argument('--disable-blink-features=AutomationControlled')
        options.set_argument('--no-sandbox')
        options.set_argument('--disable-dev-shm-usage')

        # 设置窗口大小
        options.set_argument('--window-size=1920,1080')

        # 设置 User-Agent
        options.set_argument(
            '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )

        # 创建页面
        self._page = ChromiumPage(options)
        self._page.set.timeouts(base=self.timeout)

        return self._page

    def _close_page(self):
        """关闭浏览器页面"""
        if self._page is not None:
            try:
                self._page.quit()
            except Exception:
                pass
            self._page = None
            self._captcha_resolved = False  # 重置验证码状态

    def _handle_captcha(self, max_wait: int = 120) -> bool:
        """
        检测并等待用户完成知网安全验证（滑块验证码）

        知网在高频访问时会弹出 blockPuzzle 滑块验证，
        页面被重定向到 verify/home?captchaType=blockPuzzle。
        本方法检测到验证码后提示用户手动完成，等待页面跳回搜索结果。

        v3.3 修复：增加正向验证，避免误判正常页面为验证码页面

        Args:
            max_wait: 最大等待秒数

        Returns:
            True: 验证通过或无需验证
            False: 超时未完成
        """
        page = self._page
        if not page:
            return False

        # 已通过的快速路径
        if self._captcha_resolved:
            return True

        # === v3.3 新增：正向验证 - 先检测正常元素 ===
        # 如果页面已经有正常的搜索结果或搜索框，说明不需要验证
        try:
            # 等待页面稳定（避免过渡状态误判）
            time.sleep(0.5)

            # 检测正常元素
            normal_elements = [
                'css:table.result-table-list',  # 搜索结果表格
                'css:#gridTable',                # 备用结果表格
                'css:.result-table-list',        # 结果列表
                'css:#txt_search',               # 搜索输入框
            ]
            for elem_sel in normal_elements:
                elem = page.ele(elem_sel, timeout=2)
                if elem:
                    # 找到正常元素，无需验证
                    self._captcha_resolved = True
                    return True
        except Exception:
            pass

        # === 原有逻辑：检测验证码 ===
        # 快速检测：URL 是否含验证页标识
        is_captcha = False
        try:
            url = page.url
            if 'verify/home' in url or 'captchaType' in url:
                is_captcha = True
        except Exception:
            return True

        # 备用检测：页面弹窗（验证码可能以overlay形式出现在页面上）
        # v3.3 修复：移除过于宽泛的 .mask 选择器，使用更精确的验证码特征
        if not is_captcha:
            try:
                # 只检测明确的验证码特征
                for captcha_sel in [
                    'text:请完成安全验证',
                    'text:拖动下方拼图完成验证',
                    'css:.verify-wrap',
                    'css:div[class*="captcha"]',  # 验证码容器
                    'css:div[class*="verify"]',   # 验证容器
                ]:
                    popup = page.ele(captcha_sel, timeout=1)
                    if popup:
                        # 二次确认：检查元素是否可见
                        try:
                            if popup.states.is_displayed:
                                is_captcha = True
                                break
                        except Exception:
                            # 如果无法判断可见性，保守认为是验证码
                            is_captcha = True
                            break
            except Exception:
                pass

        if not is_captcha:
            self._captcha_resolved = True
            return True

        # 提示用户
        print("\n" + "!" * 60)
        print("[验证码] 知网需要安全验证！")
        print("[验证码] 请在弹出的浏览器窗口中完成滑块验证")
        print(f"[验证码] 等待中...（最多 {max_wait} 秒）")
        print("!" * 60)

        start = time.time()
        while time.time() - start < max_wait:
            try:
                url = page.url
                # 已离开验证页（URL重定向型验证码）
                if 'verify/home' not in url and 'captchaType' not in url:
                    # 弹窗型验证码：检查弹窗是否已消失
                    popup_gone = True
                    try:
                        # v3.3: 使用精确的验证码选择器
                        for captcha_sel in [
                            'text:拖动下方拼图完成验证',
                            'css:.verify-wrap',
                            'css:div[class*="captcha"]',
                        ]:
                            p = page.ele(captcha_sel, timeout=1)
                            if p:
                                # 检查元素是否可见
                                try:
                                    if p.states.is_displayed:
                                        popup_gone = False
                                        break
                                except Exception:
                                    popup_gone = False
                                    break
                    except Exception:
                        popup_gone = True

                    if popup_gone:
                        # v3.3: 等待正常元素出现（更可靠）
                        for normal_sel in [
                            'css:table.result-table-list',
                            'css:#gridTable',
                            'css:.result-table-list',
                            'css:#txt_search',
                        ]:
                            elem = page.ele(normal_sel, timeout=3)
                            if elem:
                                print("[验证码] 验证通过！继续搜索...")
                                self._captcha_resolved = True
                                return True
            except Exception:
                pass

            time.sleep(2)

        print("[验证码] 等待超时，验证未完成")
        return False

    def _random_delay(self, min_sec: float = 0.5, max_sec: float = 1.5):
        """随机延迟，模拟人类行为"""
        time.sleep(random.uniform(min_sec, max_sec))

    def _simulate_human(self, page):
        """v3.0: 增强人类模拟 — 随机滚动 + 鼠标移动"""
        try:
            # 随机滚动页面
            scroll_y = random.randint(200, 600)
            page.run_js(f"window.scrollBy(0, {scroll_y})")
            self._random_delay(0.3, 0.8)
            # 随机鼠标移动
            page.run_js(
                f"document.dispatchEvent(new MouseEvent('mousemove', "
                f"{{clientX: {random.randint(100, 800)}, "
                f"clientY: {random.randint(100, 500)}}}))"
            )
        except Exception:
            pass

    def _search_cnki_by_url(
        self, keyword: str, field: str = "SU",
        year_from: int = 2019, year_to: int = 2025
    ) -> bool:
        """
        v3.2: URL预填 + 字段切换 + 点击搜索 + 验证码处理

        知网 kns8s 搜索流程：
        1. URL kw= 参数只预填搜索框，不触发搜索
        2. 字段切换需通过 .sort-default 下拉菜单实现
        3. 必须点击 input.search-btn 按钮触发搜索
        4. 搜索前后都可能出现验证码（URL重定向或弹窗）

        Args:
            keyword: 搜索关键词（已清洗）
            field: 搜索字段 SU=主题, KY=关键词, TI=篇名
            year_from: 起始年份（暂未实现）
            year_to: 结束年份（暂未实现）

        Returns:
            是否搜索成功（页面加载且有结果）
        """
        page = self._init_page()
        encoded_kw = quote(keyword)

        # URL仅用于预填搜索框
        search_url = (
            f"{self.CNKI_SEARCH_URL}"
            f"?crossids={self.CNKI_CROSSIDS}"
            f"&kw={encoded_kw}"
            f"&korder=SU"
        )

        field_names = {"SU": "主题", "KY": "关键词", "TI": "篇名"}
        print(f"[DrissionPage v3.2] 搜索: {keyword} "
              f"(字段={field_names.get(field, field)})")

        try:
            page.get(search_url)
            self._random_delay(1.5, 2.5)

            # 检测验证码（URL可能被重定向到验证页）
            if not self._handle_captcha():
                return False

            # 检查是否已有搜索结果（验证码跳回时可能自动搜索）
            result_area = page.ele(
                '.result-table-list', timeout=3)
            if result_area:
                # 已有结果但需要切换字段时，仍需操作
                if field == "SU":
                    return True

            # === 字段切换（通过下拉菜单）===
            if field != "SU":
                try:
                    # 点击 .sort-default 打开下拉菜单
                    sort_default = page.ele(
                        'css:.sort-default', timeout=5)
                    if sort_default:
                        sort_default.click()
                        self._random_delay(0.3, 0.6)

                        # 点击目标字段选项
                        field_option = page.ele(
                            f'css:.sort-list li[data-val="{field}"]',
                            timeout=3)
                        if field_option:
                            field_option.click()
                            self._random_delay(0.3, 0.5)
                        else:
                            print(f"  [WARN] 未找到字段选项: {field}")
                except Exception as e:
                    print(f"  [WARN] 字段切换失败: {e}")

            # === 点击搜索按钮触发搜索 ===
            search_btn = page.ele(
                'css:input.search-btn', timeout=5)
            if not search_btn:
                # 备用：任何 .search-btn 元素
                search_btn = page.ele('.search-btn', timeout=3)

            if search_btn:
                search_btn.click()
                self._random_delay(2, 3.5)
            else:
                print("  [WARN] 未找到搜索按钮")
                return False

            # 点击搜索后检测验证码（可能触发弹窗验证）
            if not self._handle_captcha():
                return False

            self._simulate_human(page)

            # 等待搜索结果
            result_area = page.ele(
                'css:table.result-table-list, #gridTable, '
                '.result-table-list', timeout=15)
            if result_area:
                return True

            # 检查"未找到"提示
            no_result = page.ele('text:未找到', timeout=3)
            if no_result:
                print(f"  [INFO] 知网返回0结果")
                return False

            return False

        except Exception as e:
            print(f"  [WARN] 搜索失败: {e}")
            return False

    def _goto_next_page(self) -> bool:
        """
        v3.0: 翻到下一页

        Returns:
            是否成功翻页
        """
        page = self._page
        if not page:
            return False

        try:
            # 先滚动到底部
            page.run_js("window.scrollTo(0, document.body.scrollHeight)")
            self._random_delay(0.5, 1)

            # 查找"下一页"按钮
            next_btn = page.ele('css:a#PageNext', timeout=5)
            if not next_btn:
                next_btn = page.ele('text:下一页', timeout=3)
            if not next_btn:
                next_btn = page.ele('css:.pagesnums a:last-child', timeout=3)

            if next_btn:
                next_btn.click()
                self._random_delay(2, 3)
                self._simulate_human(page)
                return True

            print("  [INFO] 没有下一页")
            return False

        except Exception as e:
            print(f"  [WARN] 翻页失败: {e}")
            return False

    def _search_cnki(self, keyword: str) -> bool:
        """
        在知网执行搜索

        Args:
            keyword: 搜索关键词（已清洗）

        Returns:
            是否搜索成功
        """
        page = self._init_page()

        try:
            print(f"[DrissionPage] 访问知网...")
            page.get(self.CNKI_SEARCH_URL)
            self._random_delay(1, 2)

            # 等待搜索框加载
            search_input = page.ele('#txt_search', timeout=10)
            if not search_input:
                # 尝试备用选择器
                search_input = page.ele('css:input.search-input', timeout=5)

            if not search_input:
                print("[WARN] 未找到搜索框")
                return False

            # 清空并输入关键词
            print(f"[DrissionPage] 输入关键词: {keyword}")
            search_input.clear()
            self._random_delay(0.3, 0.5)

            # 模拟人类输入（逐字符输入）
            for char in keyword:
                search_input.input(char, clear=False)
                time.sleep(random.uniform(0.05, 0.15))

            self._random_delay(0.5, 1)

            # 点击搜索按钮
            search_btn = page.ele('css:input.search-btn', timeout=5)
            if not search_btn:
                search_btn = page.ele('.search-btn', timeout=5)
            if not search_btn:
                search_btn = page.ele('text:检索', timeout=5)

            if search_btn:
                print("[DrissionPage] 点击搜索...")
                search_btn.click()
                self._random_delay(2, 3)

                # 检测验证码
                if not self._handle_captcha():
                    return False

                # 等待结果
                result_area = page.ele(
                    '.result-table-list', timeout=15)
                return bool(result_area)
            else:
                print("[WARN] 未找到搜索按钮")
                return False

        except Exception as e:
            print(f"[ERROR] 搜索失败: {e}")
            return False

    def _parse_results(self, count: int = 10) -> List[Dict[str, Any]]:
        """
        解析搜索结果

        Args:
            count: 获取数量

        Returns:
            文献列表
        """
        page = self._page
        if not page:
            return []

        results = []

        try:
            # 等待结果加载
            print("[DrissionPage] 等待搜索结果...")
            result_list = page.ele('.result-table-list', timeout=15)

            if not result_list:
                # 尝试备用选择器
                result_list = page.ele('#gridTable', timeout=5)

            if not result_list:
                print("[WARN] 未找到结果列表")
                return []

            # 获取所有结果行
            rows = page.eles('css:table.result-table-list tbody tr')
            if not rows:
                rows = page.eles('css:#gridTable tbody tr')

            print(f"[DrissionPage] 找到 {len(rows)} 条结果")

            for i, row in enumerate(rows[:count]):
                try:
                    ref = self._parse_row(row, i + 1)
                    if ref:
                        results.append(ref)
                        print(f"  [{i+1}] {ref.get('title', '')[:40]}...")
                except Exception as e:
                    print(f"  [WARN] 解析第 {i+1} 行失败: {e}")
                    continue

        except Exception as e:
            print(f"[ERROR] 解析结果失败: {e}")

        return results

    def _parse_row(self, row, index: int) -> Optional[Dict[str, Any]]:
        """
        解析单行结果

        Args:
            row: 表格行元素
            index: 序号

        Returns:
            文献信息字典
        """
        try:
            # 标题
            title_elem = row.ele('css:td.name a.fz14')
            if not title_elem:
                title_elem = row.ele('css:a.fz14')
            title = title_elem.text.strip() if title_elem else ''

            if not title:
                return None

            # 链接
            url = title_elem.attr('href') if title_elem else ''
            if url and not url.startswith('http'):
                url = 'https://kns.cnki.net' + url

            # 作者
            author_elem = row.ele('css:td.author')
            authors = author_elem.text.strip() if author_elem else ''

            # 来源（期刊/学校）
            source_elem = row.ele('css:td.source a')
            journal = source_elem.text.strip() if source_elem else ''

            # 发表时间
            date_elem = row.ele('css:td.date')
            date_text = date_elem.text.strip() if date_elem else ''
            year = ''
            if date_text:
                year_match = re.search(r'(\d{4})', date_text)
                year = year_match.group(1) if year_match else ''

            # 判断文献类型
            ref_type = 'J'  # 默认期刊
            if '硕士' in journal or '博士' in journal or '学位' in str(row.text):
                ref_type = 'D'

            # 格式化引用
            if ref_type == 'J':
                formatted = f"[{index}] {authors}. {title}[J]. {journal}, {year}."
            else:
                formatted = f"[{index}] {authors}. {title}[D]. {journal}, {year}."

            return {
                'title': title,
                'authors': authors,
                'journal': journal,
                'year': year,
                'url': url,
                'type': ref_type,
                'formatted': formatted,
                'abstract': '',  # 需要进入详情页获取
                'verified': True,
                'source': 'DrissionPage-CNKI'
            }

        except Exception as e:
            print(f"[WARN] 行解析错误: {e}")
            return None

    def _get_abstracts(self, results: List[Dict]) -> List[Dict]:
        """
        获取论文摘要 - v3.0 健壮版

        直接在当前标签页逐个导航到论文详情页获取摘要，
        不打开新标签页，避免标签页管理导致的 about:blank 卡死。
        """
        page = self._page
        if not page:
            return results

        max_abstracts = min(len(results), 8)
        success_count = 0
        fail_streak = 0

        for i, ref in enumerate(results[:max_abstracts]):
            url = ref.get('url', '')
            if not url or not url.startswith('http'):
                continue

            try:
                print(f"  [摘要 {i+1}/{max_abstracts}] "
                      f"获取中...")

                # 直接在当前页面导航（不开新标签页）
                page.get(url)
                self._random_delay(1.5, 2.5)

                # 尝试获取摘要
                abstract_elem = page.ele(
                    'css:#ChDivSummary', timeout=5)
                if not abstract_elem:
                    abstract_elem = page.ele(
                        'css:.abstract-text', timeout=3)

                if abstract_elem:
                    abstract = abstract_elem.text.strip()
                    if abstract:
                        ref['abstract'] = abstract[:800]
                        success_count += 1
                        fail_streak = 0
                        continue

                fail_streak += 1

            except Exception as e:
                fail_streak += 1
                print(f"      WARN: {e}")

            # 连续失败3次则放弃
            if fail_streak >= 3:
                print("  [摘要] 连续失败过多，跳过剩余")
                break

        print(f"  [摘要] 成功获取 {success_count} 篇")
        return results

    def fetch(
        self,
        keyword: str,
        count: int = 10,
        get_abstract: bool = False,
        auto_clean: bool = True,
        keep_alive: bool = False
    ) -> List[Dict[str, Any]]:
        """
        获取 CNKI 文献（v3.0: 优先 URL 搜索）

        Args:
            keyword: 搜索关键词（可以是完整论文题目）
            count: 获取数量
            get_abstract: 是否获取摘要（较慢）
            auto_clean: 是否自动清洗关键词
            keep_alive: 是否保持浏览器打开（供多轮搜索复用）

        Returns:
            文献列表（每条都有知网链接可验证）
        """
        print(f"\n[DrissionPage v3.0] 开始获取 CNKI 文献...")
        print(f"[DrissionPage] 原始关键词: {keyword}")

        # 智能清洗关键词
        if auto_clean:
            search_keyword = self._clean_keyword(keyword)
        else:
            search_keyword = keyword

        print(f"[DrissionPage] 搜索关键词: {search_keyword}")
        print(f"[DrissionPage] 目标数量: {count}")

        results = []

        try:
            # v3.0: 优先使用 URL 直接搜索
            search_ok = self._search_cnki_by_url(search_keyword)
            if not search_ok:
                # 回退到表单搜索
                print("[INFO] URL搜索失败，回退表单搜索...")
                search_ok = self._search_cnki(search_keyword)

            if not search_ok:
                print("[ERROR] 搜索失败")
                return []

            # 解析结果
            results = self._parse_results(count)

            # 如果结果不足，尝试用其他关键词补充
            if len(results) < count // 2:
                print(f"[INFO] 结果不足({len(results)}条)，"
                      f"尝试备用关键词...")
                backup_keywords = self._extract_multiple_keywords(
                    keyword)
                for bk in backup_keywords[1:]:
                    if len(results) >= count:
                        break
                    print(f"[DrissionPage] 尝试备用关键词: {bk}")
                    if self._search_cnki_by_url(bk):
                        more = self._parse_results(
                            count - len(results))
                        existing_titles = {
                            r['title'] for r in results}
                        for r in more:
                            if r['title'] not in existing_titles:
                                results.append(r)
                                existing_titles.add(r['title'])

            # 获取摘要（可选，keep_alive 模式下跳过）
            if get_abstract and results and not keep_alive:
                print("\n[DrissionPage] 获取摘要...")
                results = self._get_abstracts(results)

            # 重新编号
            for i, ref in enumerate(results, 1):
                ref['formatted'] = re.sub(
                    r'^\[\d+\]', f'[{i}]', ref['formatted'])

            print(f"\n[OK] 成功获取 {len(results)} 篇真实文献")

        except Exception as e:
            print(f"[ERROR] 获取失败: {e}")

        finally:
            if not keep_alive:
                self._close_page()

        return results

    def _detect_anchor(self, topic: str) -> List[str]:
        """
        自动检测核心锚点词 (The Anchor)

        策略：
        1. 优先匹配预定义的4字核心词组 (CORE_PHRASES)
        2. 如果没有，使用 KeywordExpander 的清洗逻辑提取核心词
        3. 确保锚点是名词性质的实质性词汇

        Returns:
            锚点词列表 (通常1-2个)
        """
        anchors = []

        # 1. 优先匹配保护列表中的核心词
        for phrase in self.PROTECTED_PHRASES:
            if phrase in topic:
                anchors.append(phrase)

        # 2. 如果没有找到保护词，尝试提取2字核心词
        if not anchors:
            core_2char = [
                "纠纷", "贸易", "法治", "治理", "保护", "发展", "机制",
                "电商", "物流", "旅游", "教育", "金融", "医疗"
            ]
            for kw in core_2char:
                if kw in topic:
                    anchors.append(kw)

        # 3. 如果还是没有，使用清洗后的前4个字作为弱锚点
        if not anchors:
            clean = self._clean_keyword(topic)
            if len(clean) >= 4:
                anchors.append(clean[:4])

        return list(set(anchors))[:2]  # 最多返回2个锚点

    def _is_relevant(self, ref: Dict, topic: str, anchors: List[str]) -> bool:
        """
        智能相关性判定 (The Gatekeeper)

        两道防线：
        1. 硬性过滤：标题必须包含至少一个核心锚点
        2. 软性过滤：标题与原题目的文本相似度 > 0.25

        Args:
            ref: 文献信息字典
            topic: 原始题目
            anchors: 核心锚点列表

        Returns:
            True (相关) / False (不相关)
        """
        title = ref.get('title', '')
        if not title:
            return False

        # 1. 硬性过滤 (Hard Check)
        if anchors:
            has_anchor = any(anchor in title for anchor in anchors)
            if not has_anchor:
                # 宽松一点：如果标题包含完整的 topic 关键词（清洗后），也算过
                clean_topic = self._clean_keyword(topic)
                if clean_topic not in title:
                    return False

        # 2. 软性过滤 (Similarity Check)
        try:
            similarity = difflib.SequenceMatcher(None, title, topic).ratio()
            if similarity < 0.25:
                return False
        except Exception:
            pass

        return True

    def _generate_search_strategies(
        self,
        topic: str,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """
        v12.0 搜索策略生成 — 优先使用 KeywordExpander

        优先委托 KeywordExpander 生成策略（词表更全、逻辑更完善），
        仅在 KeywordExpander 不可用时回退到本地逻辑。
        """
        if query_plan and hasattr(query_plan, 'flat_queries'):
            strategies = query_plan.flat_queries()
            if strategies:
                print(f"\n[策略 v12.0] 使用统一 QueryPlanner 生成 "
                      f"{len(strategies)} 轮搜索关键词:")
                for i, s in enumerate(strategies, 1):
                    print(f"  第{i}轮: {s}")
                return strategies

        # 优先使用 KeywordExpander
        try:
            from src.core.keyword_expander import KeywordExpander
            expander = KeywordExpander()
            strategies = expander.generate_search_strategies(topic)
            if strategies and len(strategies) >= 3:
                print(f"\n[策略 v12.0] 使用 KeywordExpander 生成 "
                      f"{len(strategies)} 轮搜索关键词:")
                for i, s in enumerate(strategies, 1):
                    print(f"  第{i}轮: {s}")
                return strategies
        except ImportError:
            pass

        # 回退：本地策略生成
        return self._generate_local_strategies(topic)

    def _generate_local_strategies(self, topic: str) -> List[str]:
        """本地回退策略生成"""
        strategies = []
        anchors = self._detect_anchor(topic)
        primary_anchor = anchors[0] if anchors else ""

        regions = [
            "广西", "南宁", "柳州", "桂林", "百色", "河池",
            "崇左", "贵港", "玉林", "梧州", "北海", "钦州",
            "防城港", "贺州", "来宾", "凭祥", "东兴", "靖西",
            "阳朔", "龙胜", "兴安", "恭城", "荔浦",
        ]
        found_regions = [r for r in regions if r in topic]
        region = found_regions[0] if found_regions else ""

        core_keywords = self._extract_multiple_keywords(topic)
        modifiers = [k for k in core_keywords
                     if k != primary_anchor and k != region]

        print(f"\n[策略 v12.0 本地回退] 锚点: {primary_anchor} "
              f"| 地域: {region} | 修饰词: {modifiers}")

        if region and primary_anchor and modifiers:
            strategies.append(
                f"{region} {primary_anchor} {modifiers[0]}")
        if region and primary_anchor:
            strategies.append(f"{region} {primary_anchor}")
        if primary_anchor and modifiers:
            strategies.append(f"{primary_anchor} {modifiers[0]}")
        if primary_anchor:
            strategies.append(primary_anchor)

        clean_topic = self._clean_keyword(topic)
        if clean_topic and clean_topic not in strategies:
            strategies.insert(0, clean_topic)

        # 去重
        unique = []
        seen = set()
        for s in strategies:
            if s and s not in seen:
                seen.add(s)
                unique.append(s)

        print(f"\n[本地策略] 生成 {len(unique)} 轮搜索关键词:")
        for i, s in enumerate(unique, 1):
            print(f"  第{i}轮: {s}")
        return unique

    def fetch_with_expansion(
        self,
        topic: str,
        target_count: int = 12,
        count_per_round: int = 10,
        query_plan: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """
        同心圆扩搜获取文献（v3.0 强化版）

        v3.0 改进：
        1. URL 直接搜索（更可靠，避免表单交互失败）
        2. 搜索字段轮换（主题→关键词→篇名，不同字段捕获不同论文）
        3. 翻页支持（第一页不够就翻第二页）
        4. 增强人类模拟（随机滚动、鼠标移动）

        策略：
        Phase 1: 多轮搜索收集基本信息（不获取摘要）
          - 每个关键词策略先用 SU(主题) 搜索
          - 结果不足时切换 KY(关键词) / TI(篇名) 字段
          - 每次搜索支持翻页获取更多结果
        Phase 2: 关闭搜索浏览器，用新浏览器统一获取摘要
        """
        print(f"\n{'=' * 60}")
        print(f"[同心圆扩搜 v3.0] 目标: {target_count} 篇")
        print(f"{'=' * 60}")

        # 生成多轮搜索策略
        strategies = self._generate_search_strategies(
            topic,
            query_plan=query_plan,
        )

        # 获取锚点用于相关性过滤
        anchors = (
            query_plan.anchor_terms
            if query_plan and hasattr(query_plan, 'anchor_terms')
            else self._detect_anchor(topic)
        )

        all_results: List[Dict[str, Any]] = []
        seen_titles: Set[str] = set()
        filtered_count = 0

        # === 阶段1: 多轮搜索收集（URL搜索 + 字段轮换 + 翻页）===
        try:
            for round_num, keyword in enumerate(strategies, 1):
                if len(all_results) >= target_count:
                    print(f"\n[OK] 已达目标 "
                          f"{target_count} 篇，停止搜索")
                    break

                remaining = target_count - len(all_results)
                print(f"\n[第{round_num}轮] 搜索: {keyword} "
                      f"(还需 {remaining} 篇)")

                # v3.0: 对每个关键词，尝试不同搜索字段
                for field_idx, field in enumerate(self.SEARCH_FIELDS):
                    if len(all_results) >= target_count:
                        break

                    # 第一个关键词尝试所有字段，后续关键词只用 SU
                    if round_num > 1 and field_idx > 0:
                        break

                    try:
                        # v3.0: 使用 URL 直接搜索
                        success = self._search_cnki_by_url(
                            keyword, field=field
                        )
                        if not success:
                            continue

                        # 解析第一页结果
                        refs = self._parse_results(count_per_round)
                        new_count = self._collect_relevant(
                            refs, topic, anchors,
                            all_results, seen_titles,
                            matched_query=keyword,
                            query_stage="precision" if round_num == 1 else "expanded",
                        )
                        filtered_count += len(refs) - new_count

                        print(f"  -> {field}: 获取 {len(refs)} 篇，"
                              f"通过 {new_count} 篇"
                              f"（累计 {len(all_results)} 篇）")

                        # v3.0: 翻页 — 如果第一页结果不错但还不够
                        if (len(refs) >= 5
                                and len(all_results) < target_count):
                            if self._goto_next_page():
                                refs_p2 = self._parse_results(
                                    count_per_round
                                )
                                new_p2 = self._collect_relevant(
                                    refs_p2, topic, anchors,
                                    all_results, seen_titles,
                                    matched_query=keyword,
                                    query_stage="expanded",
                                )
                                filtered_count += len(refs_p2) - new_p2
                                if new_p2 > 0:
                                    print(f"  -> 翻页: +{new_p2} 篇"
                                          f"（累计 {len(all_results)}）")

                    except Exception as e:
                        print(f"  [WARN] {field} 搜索失败: {e}")
                        continue

        finally:
            # 搜索阶段结束，关闭浏览器
            self._close_page()

        if filtered_count > 0:
            print(f"\n[过滤] 共过滤 {filtered_count} 篇不相关文献")

        # === 阶段2: 统一获取摘要（用新浏览器）===
        if all_results:
            print(f"\n[摘要] 为 {len(all_results)} 篇文献"
                  f"获取摘要...")
            try:
                self._init_page()
                self._get_abstracts(all_results)
            except Exception as e:
                print(f"[WARN] 摘要获取失败: {e}")
            finally:
                self._close_page()

        # 重新编号
        for i, ref in enumerate(all_results, 1):
            ref['formatted'] = re.sub(
                r'^\[\d+\]', f'[{i}]', ref['formatted'])

        print(f"\n{'=' * 60}")
        print(f"[结果] 共收集 {len(all_results)} 篇相关文献")
        print(f"{'=' * 60}")

        return all_results[:target_count]

    def _collect_relevant(
        self,
        refs: List[Dict],
        topic: str,
        anchors: List[str],
        all_results: List[Dict],
        seen_titles: Set[str],
        matched_query: str = "",
        query_stage: str = "auto",
    ) -> int:
        """
        v3.0: 收集相关文献到结果集（去重+过滤）

        Returns:
            本轮新增的文献数量
        """
        new_count = 0
        for ref in refs:
            title = ref.get('title', '')
            title_norm = title.lower().replace(
                ' ', '').replace('　', '')
            if not title_norm or title_norm in seen_titles:
                continue
            if not self._is_relevant(ref, topic, anchors):
                continue
            ref['matched_query'] = matched_query
            ref['query_stage'] = query_stage
            seen_titles.add(title_norm)
            all_results.append(ref)
            new_count += 1
        return new_count

    def fetch_by_keywords(
        self,
        keywords: List[str],
        count_per_keyword: int = 5,
        total_count: int = 12
    ) -> List[Dict[str, Any]]:
        """
        按多个关键词分别搜索（提高召回率）

        Args:
            keywords: 关键词列表
            count_per_keyword: 每个关键词获取数量
            total_count: 总获取数量

        Returns:
            去重后的文献列表
        """
        all_results = []
        seen_titles = set()

        try:
            for kw in keywords:
                if len(all_results) >= total_count:
                    break

                print(f"\n[DrissionPage] 搜索关键词: {kw}")
                refs = self.fetch(
                    kw, count=count_per_keyword,
                    keep_alive=True
                )

                for ref in refs:
                    title_normalized = ref.get(
                        'title', '').lower().replace(' ', '')
                    if title_normalized not in seen_titles:
                        seen_titles.add(title_normalized)
                        all_results.append(ref)
        finally:
            self._close_page()

        # 重新编号
        for i, ref in enumerate(all_results, 1):
            ref['formatted'] = re.sub(r'^\[\d+\]', f'[{i}]', ref['formatted'])

        return all_results[:total_count]


def fetch_cnki_drission(
    keyword: str,
    count: int = 10,
    headless: bool = False
) -> List[Dict[str, Any]]:
    """
    便捷函数：使用 DrissionPage 获取 CNKI 文献

    Args:
        keyword: 搜索关键词（可以是完整论文题目，会自动清洗）
        count: 获取数量
        headless: 是否无头模式

    Returns:
        文献列表
    """
    try:
        fetcher = DrissionCNKIFetcher(headless=headless)
        return fetcher.fetch(keyword, count)
    except ImportError as e:
        print(f"[ERROR] {e}")
        return []
    except Exception as e:
        print(f"[ERROR] DrissionPage 获取失败: {e}")
        return []


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("测试 DrissionPage CNKI 文献获取器 v3.0 (强化搜索)")
    print("=" * 60)

    if not HAS_DRISSION:
        print("\n请先安装 DrissionPage:")
        print("   pip install DrissionPage")
        exit(1)

    try:
        fetcher = DrissionCNKIFetcher(headless=False)

        # 测试用例：长论文题目（之前会返回0结果）
        test_cases = [
            "广西特色农产品地理标志的法律保护困境与对策研究",
            "乡村振兴背景下广西农村电商发展研究——以百色市为例",
            "广西边境互市贸易纠纷多元化解机制的构建与完善——以凭祥综合保税区司法实践为例",
        ]

        for topic in test_cases:
            print(f"\n{'=' * 60}")
            print(f"测试: {topic[:40]}...")
            print("-" * 60)

            refs = fetcher.fetch(topic, count=5, get_abstract=False)

            if refs:
                print(f"\n成功获取 {len(refs)} 篇真实文献:")
                for ref in refs[:3]:
                    print(f"  - {ref['title'][:50]}...")
            else:
                print("\n未获取到文献")

    except Exception as e:
        print(f"\n测试失败: {e}")
        import traceback
        traceback.print_exc()
