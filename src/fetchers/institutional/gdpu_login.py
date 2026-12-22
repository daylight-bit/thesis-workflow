"""
广东药科大学图书馆 CNKI 机构登录模块
通过大学认证系统访问知网资源

支持两种登录方式：
1. 机构账号直接登录（https://www.cnki.net/）- 推荐
2. 个人账号机构认证（https://fsso.cnki.net/）- 备用

Author: Thesis Workflow Team
Date: 2026-03-04 (v2.1 双模式登录)
"""

from __future__ import annotations

import os
import json
import re
import sys
import time
import random
import difflib
from typing import Optional, Tuple, List, Dict, Set, Any
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv 不是必须的

try:
    from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    print("⚠️ Playwright 未安装，请运行: pip install playwright && playwright install chromium")


def _configure_console_encoding() -> None:
    """避免 Windows 控制台因 emoji / UTF-8 文本导致输出报错。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


_configure_console_encoding()

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SESSION_STATE_PATH = (
    PROJECT_ROOT / "workflow_states" / "cnki_session_state.json"
)
DEBUG_ARTIFACTS_DIR = PROJECT_ROOT / "workflow_states" / "cnki_debug"
LOGIN_REDIRECT_KEYWORDS = (
    "login.cnki.net",
    "fsso.cnki.net",
    "idp.",
    "/login",
)

@dataclass
class CNKISearchResult:
    """CNKI 搜索结果数据类"""
    title: str = ""
    authors: List[str] = field(default_factory=list)
    journal: str = ""
    year: str = ""
    url: str = ""
    abstract: str = ""
    keywords: List[str] = field(default_factory=list)
    doi: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    institution: str = ""
    citation_gb7714: str = ""

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "title": self.title,
            "authors": self.authors,
            "journal": self.journal,
            "year": self.year,
            "url": self.url,
            "abstract": self.abstract,
            "keywords": self.keywords,
            "doi": self.doi,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "institution": self.institution,
            "citation_gb7714": self.citation_gb7714
        }

    def format_citation(self, index: int = 1) -> str:
        """生成 GB/T 7714-2015 引用格式"""
        if self.citation_gb7714:
            return f"[{index}] {self.citation_gb7714}"

        authors_str = ", ".join(self.authors[:3])
        if len(self.authors) > 3:
            authors_str += ", 等"

        # 学位论文格式 [D]
        if self.institution and not self.journal:
            citation = f"{authors_str}. {self.title}[D]. {self.institution}"
            if self.year:
                citation += f", {self.year}"
            citation += "."
        # 期刊论文格式 [J]
        else:
            citation = f"{authors_str}. {self.title}[J]"
            if self.journal:
                citation += f". {self.journal}"
            if self.year:
                citation += f", {self.year}"
            if self.volume:
                citation += f", {self.volume}"
            if self.issue:
                citation += f"({self.issue})"
            if self.pages:
                citation += f": {self.pages}"
            citation += "."

        self.citation_gb7714 = citation
        return f"[{index}] {citation}"


@dataclass
class CNKISearchResponse:
    """CNKI 检索响应，保留状态信息供上层调度。"""

    status: str = "ok"
    results: List[CNKISearchResult] = field(default_factory=list)
    total_count: int = 0
    debug_snapshot: str = ""
    message: str = ""
    keyword: str = ""
    field: str = "SU"
    page_status: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "results": [item.to_dict() for item in self.results],
            "total_count": self.total_count,
            "debug_snapshot": self.debug_snapshot,
            "message": self.message,
            "keyword": self.keyword,
            "field": self.field,
            "page_status": self.page_status,
        }


class GDPUInstitutionalLogin:
    """
    广东药科大学机构登录类 v2.1

    支持两种登录方式：
    1. 机构账号直接登录（推荐）- 使用机构统一账号密码直接登录知网
    2. 个人账号机构认证（备用）- 通过机构认证系统使用个人学号/工号登录

    系统会自动检测配置并选择最优登录方式
    """

    # 机构信息
    INSTITUTION_NAME = "广东药科大学"

    # 登录页面
    CNKI_LOGIN_URL = "https://www.cnki.net/"  # 方式1：直接登录
    FSSO_URL = "https://fsso.cnki.net/"       # 方式2：机构认证
    CNKI_SEARCH_URL = "https://kns.cnki.net/kns8/defaultresult/index"

    # v2.0: 搜索字段轮换 (仿 DrissionPage v3.0)
    SEARCH_FIELDS = ["SU", "KY", "TI"]  # 主题 → 关键词 → 篇名

    # 知网 crossids（数据库范围）
    CNKI_CROSSIDS = (
        "YSTT4HG0,LSTPFY1C,JUP3MUPD,MPMFIG1A,"
        "WQ0UVIAA,BLZOG7CK,EMRPGLPA,PWFIRAGL,"
        "NLBO1Z6R,NN3FJMUV"
    )

    def __init__(
        self,
        username: str = None,
        password: str = None,
        institution_username: str = None,
        institution_password: str = None,
        headless: bool = True,
        allow_manual_login: Optional[bool] = None,
        session_state_path: Optional[str] = None,
        prefer_session: bool = True,
    ):
        """
        初始化登录器（v2.1 双模式）

        Args:
            username: 个人学号/工号（方式2，从环境变量 GDPU_USERNAME 读取）
            password: 个人密码（方式2，从环境变量 GDPU_PASSWORD 读取）
            institution_username: 机构账号（方式1，从环境变量 CNKI_INSTITUTION_USERNAME 读取）
            institution_password: 机构密码（方式1，从环境变量 CNKI_INSTITUTION_PASSWORD 读取）
            headless: 是否无头模式
        """
        # 方式1：机构账号直接登录（优先）
        self.institution_username = institution_username or os.getenv("CNKI_INSTITUTION_USERNAME")
        self.institution_password = institution_password or os.getenv("CNKI_INSTITUTION_PASSWORD")

        # 方式2：个人账号机构认证（备用）
        self.username = username or os.getenv("GDPU_USERNAME")
        self.password = password or os.getenv("GDPU_PASSWORD")

        self.headless = headless
        self.prefer_session = prefer_session
        session_path = (
            session_state_path
            or os.getenv("CNKI_SESSION_STATE_PATH")
            or str(DEFAULT_SESSION_STATE_PATH)
        )
        self.session_state_path = Path(session_path)
        if allow_manual_login is None:
            allow_manual_login = (not headless) and sys.stdin.isatty()
        self.allow_manual_login = allow_manual_login

        # 浏览器实例
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.is_logged_in = False
        self.login_method = None  # 记录使用的登录方式
        self.last_search_response = CNKISearchResponse(status="not_started")
        self.last_fetch_status: Dict[str, Any] = {
            "status": "not_started",
            "results_count": 0,
            "rounds": [],
        }

        # 凭证检查
        has_institution = bool(self.institution_username and self.institution_password)
        has_personal = bool(self.username and self.password)

        if not has_institution and not has_personal:
            print("⚠️ 请配置 CNKI 登录凭证：")
            print("   方式1（推荐）：CNKI_INSTITUTION_USERNAME 和 CNKI_INSTITUTION_PASSWORD")
            print("   方式2（备用）：GDPU_USERNAME 和 GDPU_PASSWORD")
        elif has_institution:
            print(f"✅ 检测到机构账号配置（方式1）")
        elif has_personal:
            print(f"✅ 检测到个人账号配置（方式2）")

    def __enter__(self):
        """上下文管理器入口"""
        self._start_browser()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器退出"""
        self.close()
        return False

    def _start_browser(self):
        """启动浏览器"""
        if not PLAYWRIGHT_AVAILABLE:
            raise RuntimeError("Playwright 未安装")

        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()

        self.browser = self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-dev-shm-usage',
            ]
        )

        context_kwargs = dict(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            locale='zh-CN',
        )
        if self.prefer_session and self.session_state_path.exists():
            context_kwargs["storage_state"] = str(self.session_state_path)

        self.context = self.browser.new_context(**context_kwargs)

        # 反检测脚本
        self.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
            window.chrome = {runtime: {}};
        """)

        self.page = self.context.new_page()

    def _has_saved_session(self) -> bool:
        """判断是否存在可复用的本地会话。"""
        return self.prefer_session and self.session_state_path.exists()

    def _save_session_state(self) -> None:
        """保存当前浏览器会话，供后续无头检索直接复用。"""
        if not self.context:
            return
        self.session_state_path.parent.mkdir(parents=True, exist_ok=True)
        self.context.storage_state(path=str(self.session_state_path))

    def _has_captcha_challenge(self) -> bool:
        """妫€娴嬪綋鍓嶉〉闈㈡槸鍚﹁Е鍙戜簡瀹夊叏楠岃瘉銆?"""
        if not self.page:
            return False

        selectors = [
            "#captcha-element",
            ".tencent-captcha",
            ".tencent-captcha-dy__mask",
            "[class*='tencent-captcha']",
            "iframe[src*='captcha']",
        ]
        for selector in selectors:
            try:
                if self.page.locator(selector).count() > 0:
                    return True
            except Exception:
                continue

        try:
            content = self.page.content()
        except Exception:
            return False

        return any(
            marker in content
            for marker in ("安全验证", "tencent-captcha", "TJCaptcha", "滑块验证")
        )

    def _get_total_count(self) -> Optional[int]:
        """浠庢悳绱㈢粨鏋滈〉璇诲彇鎬绘潯鏁般€?"""
        if not self.page:
            return None

        try:
            total_input = self.page.locator("#totalCnt").first
            raw_value = (total_input.get_attribute("value") or "").replace(",", "").strip()
            if raw_value.isdigit():
                return int(raw_value)
        except Exception:
            pass

        try:
            total_text = self.page.locator("#countPageDiv em").first.inner_text().replace(",", "").strip()
            if total_text.isdigit():
                return int(total_text)
        except Exception:
            pass

        return None

    def _save_debug_snapshot(self, label: str) -> str:
        """淇濆瓨褰撳墠 CNKI 椤甸潰蹇収锛屼究浜庢帓鏌ユ悳绱㈠け璐ャ€?"""
        if not self.page:
            return ""

        safe_label = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", label)[:40] or "snapshot"
        prefix = DEBUG_ARTIFACTS_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{safe_label}"
        DEBUG_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

        try:
            prefix.with_suffix(".html").write_text(self.page.content(), encoding="utf-8")
        except Exception:
            pass

        try:
            self.page.screenshot(path=str(prefix.with_suffix(".png")), full_page=True)
        except Exception:
            pass

        try:
            prefix.with_suffix(".json").write_text(
                json.dumps(
                    {
                        "label": label,
                        "url": self.page.url,
                        "total_count": self._get_total_count(),
                        "has_captcha": self._has_captcha_challenge(),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

        return str(prefix.with_suffix(".json"))

    def _build_search_response(
        self,
        *,
        keyword: str,
        field: str,
        status: str,
        results: Optional[List[CNKISearchResult]] = None,
        total_count: Optional[int] = None,
        debug_snapshot: str = "",
        message: str = "",
        page_status: str = "",
    ) -> CNKISearchResponse:
        response = CNKISearchResponse(
            status=status,
            results=results or [],
            total_count=total_count or 0,
            debug_snapshot=debug_snapshot,
            message=message,
            keyword=keyword,
            field=field,
            page_status=page_status,
        )
        self.last_search_response = response
        return response

    def _wait_for_search_ready(self, timeout_ms: int = 15000) -> str:
        """绛夊緟妫€绱㈢粨鏋滈〉杩涘叆鍙В鏋愮姸鎬併€?"""
        if not self.page:
            return "no-page"

        deadline = time.time() + timeout_ms / 1000
        while time.time() < deadline:
            if self._has_captcha_challenge():
                return "captcha"

            try:
                if self.page.locator(".result-table-list tbody tr").count() > 0:
                    return "rows"
            except Exception:
                pass

            try:
                if self.page.locator("#briefBox .result-table-list").count() > 0:
                    return "table"
            except Exception:
                pass

            if self._get_total_count() is not None:
                return "brief"

            time.sleep(0.5)

        if self._has_captcha_challenge():
            return "captcha"
        return "timeout"

    def _submit_search_from_page(self, keyword: str, field: str) -> str:
        """鍦?CNKI 妫€绱㈤〉鍐呭～鍏ユ潯浠跺悗鎻愪氦妫€绱紝浣滀负 URL 鐩存帴璺宠浆澶辫触鐨勫洖閫€鏂规銆?"""
        if not self.page:
            return "no-page"

        try:
            self.page.goto(
                "https://kns.cnki.net/kns8s/search",
                timeout=30000,
                wait_until="domcontentloaded",
            )
            search_input = self.page.locator("#txt_search, .search-input").first
            search_input.wait_for(state="visible", timeout=15000)

            try:
                self.page.locator(f"li[data-val='{field}']").first.click(timeout=2000)
            except Exception:
                try:
                    self.page.evaluate(
                        """(selectedField) => {
                            const hidden = document.querySelector('#selectfield');
                            if (hidden) {
                                hidden.value = selectedField;
                                hidden.setAttribute('korder', selectedField);
                            }
                            document.querySelectorAll('li[data-val]').forEach((item) => {
                                if (item.getAttribute('data-val') === selectedField) {
                                    item.classList.add('cur');
                                    item.setAttribute('name', 'true');
                                } else {
                                    item.classList.remove('cur');
                                    item.setAttribute('name', 'false');
                                }
                            });
                        }""",
                        field,
                    )
                except Exception:
                    pass

            search_input.click()
            search_input.fill("")
            search_input.fill(keyword)
            time.sleep(random.uniform(0.4, 0.8))

            submit_btn = self.page.locator(".search-btn").first
            if submit_btn.count() > 0:
                submit_btn.click()
            else:
                search_input.press("Enter")

            return self._wait_for_search_ready(timeout_ms=20000)
        except Exception:
            return "error"

    def _find_first_visible(
        self,
        selectors: List[str],
        timeout: int = 3000,
    ):
        """按顺序查找首个可见元素。"""
        for selector in selectors:
            try:
                elem = self.page.locator(selector).first
                if elem.is_visible(timeout=timeout):
                    return elem, selector
            except Exception:
                continue
        return None, ""

    def _ensure_checked(self, selector: str) -> None:
        """勾选协议或自动登录复选框。"""
        try:
            checkbox = self.page.locator(selector).first
            if checkbox.is_visible(timeout=1500) and not checkbox.is_checked():
                checkbox.check(force=True)
                time.sleep(0.3)
        except Exception:
            pass

    def _current_page_looks_authenticated(self) -> bool:
        """根据 URL 和页面元素判断当前页面是否已具备有效登录态。"""
        if not self.page:
            return False

        current_url = self.page.url.lower()
        if any(keyword in current_url for keyword in LOGIN_REDIRECT_KEYWORDS):
            return False

        elem, _ = self._find_first_visible([
            "#txt_SearchText",
            "input.search-input",
            "input[placeholder*='中文文献']",
            "input[placeholder*='外文文献']",
            ".search-btn",
        ], timeout=1500)
        if elem:
            return True

        try:
            page_content = self.page.content()
        except Exception:
            return False

        return any(
            marker in page_content
            for marker in ("个人中心", "我的账户", "退出登录", "我的知网", "机构馆")
        )

    def is_session_valid(self) -> bool:
        """检测当前会话是否能直接进入知网检索页面。"""
        if not self.page:
            return False

        try:
            self.page.goto(
                self.CNKI_SEARCH_URL,
                timeout=30000,
                wait_until='domcontentloaded',
            )
            time.sleep(random.uniform(1, 2))
            return self._current_page_looks_authenticated()
        except Exception:
            return False

    def _try_reuse_session(self) -> bool:
        """优先复用已保存的登录态，避免每次都走认证。"""
        if not self._has_saved_session():
            return False

        print("\n🔄 [会话] 检测到已保存的 CNKI 会话，尝试直接复用...")
        if self.is_session_valid():
            self.is_logged_in = True
            self.login_method = "session"
            return True

        print("⚠️ 已保存会话失效，将回退到自动登录。")
        return False

    def login(self) -> Tuple[bool, str]:
        """
        执行机构登录（v2.1 智能双模式）

        自动选择最优登录方式：
        1. 优先使用机构账号直接登录（更快）
        2. 如果失败或未配置，回退到个人账号机构认证
        3. 如果都失败，提供手动登录选项

        Returns:
            (成功标志, 消息)
        """
        if not PLAYWRIGHT_AVAILABLE:
            return False, "Playwright 未安装"

        # 检查是否有任何可用凭证
        has_institution = bool(self.institution_username and self.institution_password)
        has_personal = bool(self.username and self.password)

        if not has_institution and not has_personal:
            return False, "缺少登录凭证，请配置 CNKI_INSTITUTION_USERNAME/PASSWORD 或 GDPU_USERNAME/PASSWORD"

        try:
            # 如果浏览器未启动，先启动
            if not self.browser:
                self._start_browser()

            if self._try_reuse_session():
                return True, "复用已保存会话成功"

            # 方式1：机构账号直接登录（优先）
            if has_institution:
                print("\n🔐 [登录方式1] 使用机构账号直接登录...")
                success, message = self._do_direct_login()
                if success:
                    self.is_logged_in = True
                    self.login_method = "direct"
                    self._save_session_state()
                    print(f"✅ {message}")
                    return True, message
                else:
                    print(f"⚠️ 方式1失败: {message}")
                    # 如果有方式2凭证，继续尝试
                    if not has_personal:
                        # 提供手动登录选项
                        return self._try_manual_login()

            # 方式2：个人账号机构认证（备用）
            if has_personal:
                print("\n🔐 [登录方式2] 使用个人账号机构认证...")
                success, message = self._do_institutional_login()
                if success:
                    self.is_logged_in = True
                    self.login_method = "institutional"
                    self._save_session_state()
                    print(f"✅ {message}")
                    return True, message
                else:
                    print(f"⚠️ 方式2失败: {message}")
                    # 提供手动登录选项
                    return self._try_manual_login()

            return False, "所有登录方式均失败"

        except Exception as e:
            return False, f"登录异常: {str(e)}"

    def _try_manual_login(self) -> Tuple[bool, str]:
        """
        手动登录备用方案

        当自动登录失败时，提示用户手动登录

        Returns:
            (成功标志, 消息)
        """
        if not self.allow_manual_login:
            return False, "自动登录失败，且当前为非交互模式，已跳过手动登录。"

        print("\n" + "=" * 60)
        print("⚠️ 自动登录失败，请手动登录")
        print("=" * 60)
        print("浏览器窗口已打开，请按以下步骤操作：")
        print("1. 在浏览器中手动登录知网")
        print("2. 登录成功后，在终端输入 'y' 继续")
        print("3. 如果放弃登录，输入 'n' 退出")
        print("=" * 60)

        # 等待用户输入
        try:
            user_input = input("\n是否已完成手动登录？(y/n): ").strip().lower()
            if user_input == 'y':
                # 验证是否真的登录成功
                current_url = self.page.url
                page_content = self.page.content()

                success_indicators = [
                    'cnki.net' in current_url and 'login' not in current_url.lower(),
                    '个人中心' in page_content,
                    '退出' in page_content,
                    '我的账户' in page_content,
                ]

                if any(success_indicators):
                    self.is_logged_in = True
                    self.login_method = "manual"
                    self._save_session_state()
                    return True, "手动登录成功！"
                else:
                    return False, "未检测到登录状态，请确认是否已登录"
            else:
                return False, "用户取消登录"

        except Exception as e:
            return False, f"手动登录确认失败: {str(e)}"

    def _do_direct_login(self) -> Tuple[bool, str]:
        """
        方式1：机构账号直接登录

        直接在 https://www.cnki.net/ 使用机构统一账号密码登录

        Returns:
            (成功标志, 消息)
        """
        try:
            # Step 1: 访问知网登录页面
            print(f"[1/5] 访问知网登录页面...")
            self.page.goto(self.CNKI_LOGIN_URL, timeout=30000, wait_until='networkidle')
            time.sleep(random.uniform(2, 3))
            if self._current_page_looks_authenticated():
                return True, "检测到已有有效登录态"

            # 调试：保存初始页面截图
            try:
                screenshot_path = "debug_cnki_homepage.png"
                self.page.screenshot(path=screenshot_path)
                print(f"   [调试] 已保存页面截图: {screenshot_path}")
            except Exception:
                pass

            # Step 2: 查找并点击登录按钮/链接
            print(f"[2/5] 查找登录入口...")
            try:
                login_selectors = [
                    '.ecp_unit_LoginBox',
                    '.ecp_header_unit_loginbg',
                    '.ecp_header_unit_loginIcon',
                    'a:has-text("机构登录")',
                    'button:has-text("机构登录")',
                    'text=机构登录',
                ]
                login_elem, selector = self._find_first_visible(login_selectors, timeout=2000)
                login_clicked = False
                if login_elem:
                    print(f"   找到登录入口: {selector}")
                    if selector != '.ecp_unit_LoginBox':
                        login_elem.click()
                        self.page.wait_for_timeout(1500)
                    login_clicked = True

                if not login_clicked:
                    print("   提示: 未找到明显的机构登录入口，尝试调用页面脚本展开登录框")
                    try:
                        self.page.evaluate(
                            "typeof showUnitLogin === 'function' && showUnitLogin(new Event('click'))"
                        )
                        self.page.wait_for_timeout(1500)
                    except Exception:
                        pass

                # 调试：保存点击后的页面截图
                try:
                    screenshot_path = "debug_cnki_after_click.png"
                    self.page.screenshot(path=screenshot_path)
                    print(f"   [调试] 已保存点击后截图: {screenshot_path}")
                except Exception:
                    pass

            except Exception as e:
                print(f"   提示: 登录入口查找异常 ({e})")

            # Step 3: 智能查找用户名输入框（增强版）
            print(f"[3/5] 查找用户名输入框...")
            username_selectors = [
                '.ecp_unitName',
                'input.ecp_unitName',
                'input[placeholder*="机构名"]',
                'input[name="username"]',
                'input[name="userName"]',
                'input[name="account"]',
                'input[placeholder*="账号"]',
                'input[placeholder*="用户名"]',
                'input[placeholder*="学号"]',
                'input[placeholder*="工号"]',
                'input[id*="username"]',
                'input[id*="account"]',
                'input[type="text"]:visible',  # 可见的文本输入框
            ]

            username_input, selector = self._find_first_visible(username_selectors, timeout=5000)
            if username_input:
                print(f"   找到用户名输入框: {selector}")

            if not username_input:
                # 调试：保存失败时的页面截图和HTML
                try:
                    self.page.screenshot(path="debug_cnki_no_username.png")
                    with open("debug_cnki_page.html", "w", encoding="utf-8") as f:
                        f.write(self.page.content())
                    print(f"   [调试] 已保存失败截图和HTML")
                except Exception:
                    pass
                return False, "未找到用户名输入框（可能需要手动登录）"

            # Step 4: 填写用户名
            print(f"[4/5] 填写登录信息...")
            try:
                # 确保输入框可见且可编辑
                username_input.wait_for(state='visible', timeout=5000)
                username_input.fill(self.institution_username)
                time.sleep(0.5)
                print(f"   已填写用户名")

            except Exception as e:
                return False, f"填写用户名失败: {str(e)}"

            # Step 5: 查找并填写密码
            password_selectors = [
                '.ecp_unitPassWord',
                'input.ecp_unitPassWord',
                'input[name="password"]',
                'input[name="pwd"]',
                'input[placeholder*="密码"]',
                'input[id*="password"]',
                'input[id*="pwd"]',
                'input[type="password"]:visible',
            ]

            password_input, selector = self._find_first_visible(password_selectors, timeout=5000)
            if password_input:
                print(f"   找到密码输入框: {selector}")

            if not password_input:
                return False, "未找到密码输入框"

            try:
                password_input.wait_for(state='visible', timeout=5000)
                password_input.fill(self.institution_password)
                time.sleep(0.5)
                print(f"   已填写密码")

            except Exception as e:
                return False, f"填写密码失败: {str(e)}"

            # Step 6: 提交登录
            print(f"[5/5] 提交登录...")
            try:
                self._ensure_checked('#agreementUnit')
                submit_selectors = [
                    '.ECP_UnitLOgin',
                    'button.ECP_UnitLOgin',
                    'button[type="submit"]:visible',
                    'input[type="submit"]:visible',
                    'button:has-text("登录"):visible',
                    'button:has-text("登 录"):visible',
                    'a:has-text("登录"):visible',
                ]
                submit_btn, selector = self._find_first_visible(submit_selectors, timeout=3000)
                if submit_btn:
                    print(f"   找到登录按钮: {selector}")

                if not submit_btn:
                    # 尝试按回车键提交
                    print(f"   未找到登录按钮，尝试按回车键提交")
                    password_input.press('Enter')
                else:
                    submit_btn.click()

                self.page.wait_for_load_state('networkidle', timeout=15000)
                time.sleep(3)

            except Exception as e:
                return False, f"提交登录失败: {str(e)}"

            # 验证登录结果
            current_url = self.page.url
            if self._current_page_looks_authenticated():
                return True, f"机构账号登录成功！当前页面: {current_url[:50]}..."
            else:
                try:
                    if "tencent-captcha" in self.page.content():
                        return False, "触发知网安全验证，建议先人工登录一次并复用会话"
                except Exception:
                    pass
                # 保存失败截图
                try:
                    self.page.screenshot(path="debug_cnki_login_failed.png")
                except Exception:
                    pass
                return False, f"登录可能失败，当前页面: {current_url[:50]}..."

        except Exception as e:
            # 保存异常截图
            try:
                self.page.screenshot(path="debug_cnki_exception.png")
            except Exception:
                pass
            return False, f"直接登录过程出错: {str(e)}"

    def _do_institutional_login(self) -> Tuple[bool, str]:
        """
        方式2：个人账号机构认证（原 _do_login）

        通过 https://fsso.cnki.net/ 搜索机构后使用个人账号登录

        Returns:
            (成功标志, 消息)
        """
        try:
            # Step 1: 访问 CNKI 机构选择页面
            print(f"[1/5] 访问 CNKI 机构认证页面...")
            self.page.goto(self.FSSO_URL, timeout=30000, wait_until='networkidle')
            time.sleep(random.uniform(1, 2))

            # Step 2: 搜索并选择机构
            print(f"[2/5] 搜索机构: {self.INSTITUTION_NAME}")
            search_box, _ = self._find_first_visible([
                'input[placeholder*="支持汉字"]',
                'input[placeholder*="首字母"]',
                'input[type="text"]:visible',
            ], timeout=5000)
            if not search_box:
                return False, "未找到机构搜索输入框"
            search_box.fill(self.INSTITUTION_NAME)
            time.sleep(1)

            # Step 3: 点击机构链接
            print(f"[3/5] 选择机构...")
            school_link, _ = self._find_first_visible([
                f'a:has-text("{self.INSTITUTION_NAME}")',
                f'text={self.INSTITUTION_NAME}',
            ], timeout=5000)
            if not school_link:
                return False, "未找到机构入口链接"
            school_link.click()
            self.page.wait_for_load_state('networkidle', timeout=15000)
            time.sleep(2)

            # Step 4: 填写账号密码
            print(f"[4/5] 填写登录信息...")
            username_input, _ = self._find_first_visible([
                'input[placeholder*="请输入您的账号"]',
                'input[placeholder*="账号"]',
                'input[placeholder*="用户名"]',
                'input[name*="user"]',
                'input[type="text"]:visible',
            ], timeout=5000)
            if not username_input:
                return False, "未找到统一认证账号输入框"
            username_input.fill(self.username)
            time.sleep(0.5)
            password_input, _ = self._find_first_visible([
                'input[placeholder*="请输入密码"]',
                'input[placeholder*="密码"]',
                'input[type="password"]:visible',
            ], timeout=5000)
            if not password_input:
                return False, "未找到统一认证密码输入框"
            password_input.fill(self.password)
            time.sleep(0.5)

            # Step 5: 点击登录
            print(f"[5/5] 提交登录...")
            submit_btn, _ = self._find_first_visible([
                'button:has-text("登录")',
                'button:has-text("登 录")',
                'input[type="submit"]',
                'button[type="submit"]',
            ], timeout=5000)
            if submit_btn:
                submit_btn.click()
            else:
                password_input.press('Enter')
            self.page.wait_for_load_state('networkidle', timeout=15000)
            time.sleep(3)

            # 验证登录结果
            current_url = self.page.url
            if self._current_page_looks_authenticated():
                return True, f"登录成功！已跳转到: {current_url[:50]}..."
            else:
                return False, f"登录失败，当前页面: {current_url[:50]}..."

        except Exception as e:
            return False, f"登录过程出错: {str(e)}"

    def search_papers_with_status(
        self, keyword: str, limit: int = 10, field: str = "SU"
    ) -> CNKISearchResponse:
        """搜索 CNKI 文献，并返回明确状态。"""
        if not self.is_logged_in:
            success, msg = self.login()
            if not success:
                print(f"❌ 登录失败: {msg}")
                return self._build_search_response(
                    keyword=keyword,
                    field=field,
                    status="login_failed",
                    message=msg,
                )

        results: List[CNKISearchResult] = []

        try:
            search_url = (
                f"https://kns.cnki.net/kns8s/defaultresult/index"
                f"?crossids={self.CNKI_CROSSIDS}"
                f"&code={field}"
                f"&kw={quote(keyword)}"
                f"&korder=SU"
            )
            print(f"\n[CNKI机构] 搜索: {keyword} (字段: {field})")

            self.page.goto(search_url, timeout=30000, wait_until="domcontentloaded")
            time.sleep(random.uniform(2, 3))

            try:
                self.page.evaluate("window.scrollBy(0, 300)")
                time.sleep(random.uniform(0.3, 0.8))
            except Exception:
                pass

            status = self._wait_for_search_ready(timeout_ms=15000)
            if status in {"timeout", "error"} or (
                status == "brief" and self.page.locator(".result-table-list tbody tr").count() == 0
            ):
                print("   提示: URL 直达搜索未抓到结果，回退到页面内提交检索")
                status = self._submit_search_from_page(keyword, field)

            if status == "captcha":
                print("⚠️ CNKI 触发安全验证，已保存调试快照")
                debug_snapshot = self._save_debug_snapshot(f"captcha_{field}_{keyword[:16]}")
                return self._build_search_response(
                    keyword=keyword,
                    field=field,
                    status="captcha_blocked",
                    total_count=self._get_total_count(),
                    debug_snapshot=debug_snapshot,
                    message="CNKI 触发安全验证，结果页被验证码拦截",
                    page_status=status,
                )

            if status in {"timeout", "error", "no-page"}:
                print("⚠️ 未进入可解析的 CNKI 结果页，已保存调试快照")
                debug_snapshot = self._save_debug_snapshot(f"timeout_{field}_{keyword[:16]}")
                return self._build_search_response(
                    keyword=keyword,
                    field=field,
                    status="page_parse_failed",
                    total_count=self._get_total_count(),
                    debug_snapshot=debug_snapshot,
                    message="未进入可解析的 CNKI 结果页",
                    page_status=status,
                )

            results = self._extract_page_results(limit)
            if not results:
                total_count = self._get_total_count()
                if total_count:
                    print(f"⚠️ 检索页显示共有 {total_count} 条结果，但当前页未抓到表格行")
                    debug_snapshot = self._save_debug_snapshot(f"empty_{field}_{keyword[:16]}")
                    return self._build_search_response(
                        keyword=keyword,
                        field=field,
                        status="page_parse_failed",
                        total_count=total_count,
                        debug_snapshot=debug_snapshot,
                        message="检索页显示有结果，但当前页未抓到结果行",
                        page_status=status,
                    )

                print("⚠️ 当前页未提取到有效结果")
                debug_snapshot = self._save_debug_snapshot(f"empty_{field}_{keyword[:16]}")
                return self._build_search_response(
                    keyword=keyword,
                    field=field,
                    status="empty_result",
                    debug_snapshot=debug_snapshot,
                    message="当前页未提取到有效结果",
                    page_status=status,
                )

            if len(results) >= 5 and len(results) < limit:
                if self._goto_next_page():
                    more = self._extract_page_results(limit - len(results))
                    existing_titles = {r.title for r in results}
                    for row in more:
                        if row.title not in existing_titles:
                            results.append(row)
                            if len(results) >= limit:
                                break

            print(f"✅ 提取到 {len(results)} 条有效文献")
            return self._build_search_response(
                keyword=keyword,
                field=field,
                status="ok",
                results=results,
                total_count=self._get_total_count() or len(results),
                message=f"提取到 {len(results)} 条有效文献",
                page_status=status,
            )
        except Exception as e:
            print(f"❌ 搜索失败: {e}")
            debug_snapshot = self._save_debug_snapshot(f"error_{field}_{keyword[:16]}")
            return self._build_search_response(
                keyword=keyword,
                field=field,
                status="network_failed",
                total_count=self._get_total_count(),
                debug_snapshot=debug_snapshot,
                message=str(e),
                page_status="error",
            )

    def search_papers(
        self, keyword: str, limit: int = 10, field: str = "SU"
    ) -> List[CNKISearchResult]:
        """搜索 CNKI 文献。"""
        response = self.search_papers_with_status(keyword, limit=limit, field=field)
        return response.results

    def _extract_page_results(
        self, limit: int
    ) -> List[CNKISearchResult]:
        """提取当前页面的搜索结果"""
        results = []
        try:
            rows = self.page.query_selector_all(
                ".result-table-list tbody tr"
            )
            for row in rows[:limit * 2]:
                try:
                    result = self._parse_search_row(row)
                    if result and result.title:
                        results.append(result)
                        if len(results) >= limit:
                            break
                except Exception:
                    continue
        except Exception:
            pass
        return results

    def _goto_next_page(self) -> bool:
        """翻到下一页。"""
        try:
            next_btn = (
                self.page.query_selector("#PageNext")
                or self.page.query_selector("#Page_next_top")
                or self.page.query_selector("a.next")
            )
            if next_btn:
                next_btn.click()
                time.sleep(random.uniform(2, 3))
                status = self._wait_for_search_ready(timeout_ms=15000)
                return status in {"rows", "table", "brief"}
        except Exception:
            pass
        return False

    def _parse_search_row(self, row) -> Optional[CNKISearchResult]:
        """解析搜索结果行"""
        try:
            result = CNKISearchResult()

            # 标题和 URL
            title_elem = row.query_selector("td.name a.fz14")
            if title_elem:
                result.title = title_elem.inner_text().strip()
                href = title_elem.get_attribute("href")
                if href:
                    result.url = href if href.startswith("http") else f"https://kns.cnki.net{href}"

            # 作者
            author_elem = row.query_selector("td.author")
            if author_elem:
                author_links = author_elem.query_selector_all("a")
                result.authors = [a.inner_text().strip() for a in author_links if a.inner_text().strip()]

            # 来源（期刊/机构）
            source_elem = row.query_selector("td.source a")
            if source_elem:
                source = source_elem.inner_text().strip()
                if any(kw in source for kw in ["大学", "学院", "研究院", "研究所"]):
                    result.institution = source
                else:
                    result.journal = source

            # 日期
            date_elem = row.query_selector("td.date")
            if date_elem:
                date_text = date_elem.inner_text().strip()
                year_match = re.search(r'(\d{4})', date_text)
                if year_match:
                    result.year = year_match.group(1)

            return result if result.title else None

        except Exception:
            return None

    def fetch_paper_detail(
        self, url: str, return_url: str = None
    ) -> Optional[CNKISearchResult]:
        """
        获取论文详情（摘要、关键词、DOI）

        v2.0: 同页导航，不开新标签（避免 about:blank 挂死）

        Args:
            url: 论文详情页 URL
            return_url: 获取完后返回的 URL（可选）

        Returns:
            包含详细信息的 CNKISearchResult
        """
        if not self.page:
            return None

        result = CNKISearchResult(url=url)

        try:
            print(f"📖 获取详情: {url[:60]}...")

            # v2.0: 同页导航（不开新标签）
            self.page.goto(url, timeout=30000)
            time.sleep(random.uniform(2, 3))

            # 标题
            try:
                title_elem = self.page.query_selector("h1.title")
                if title_elem:
                    result.title = title_elem.inner_text().strip()
            except Exception:
                pass

            # 作者
            try:
                author_elems = self.page.query_selector_all(
                    "h3.author a"
                )
                result.authors = [
                    a.inner_text().strip()
                    for a in author_elems if a.inner_text().strip()
                ]
            except Exception:
                pass

            # 摘要
            try:
                abstract_elem = self.page.query_selector(
                    "span.abstract-text"
                )
                if abstract_elem:
                    result.abstract = abstract_elem.inner_text().strip()
                    print(f"  ✓ 摘要: {result.abstract[:50]}...")
            except Exception:
                pass

            # 关键词
            try:
                keyword_elems = self.page.query_selector_all(
                    "p.keywords a"
                )
                result.keywords = [
                    kw.inner_text().strip().rstrip(';；')
                    for kw in keyword_elems
                    if kw.inner_text().strip()
                ]
                if result.keywords:
                    print(
                        f"  ✓ 关键词: {', '.join(result.keywords[:3])}"
                    )
            except Exception:
                pass

            # DOI
            try:
                page_content = self.page.content()
                doi_match = re.search(
                    r'10\.\d{4,}/[^\s<>"]+', page_content
                )
                if doi_match:
                    result.doi = doi_match.group(0).strip()
                    print(f"  ✓ DOI: {result.doi}")
            except Exception:
                pass

            # 来源信息
            try:
                source_elem = self.page.query_selector(
                    "a.top-tip-name"
                )
                if source_elem:
                    source = source_elem.inner_text().strip()
                    if any(
                        kw in source
                        for kw in ["大学", "学院"]
                    ):
                        result.institution = source
                    else:
                        result.journal = source
            except Exception:
                pass

            # 年份/卷期
            try:
                info_elem = self.page.query_selector(
                    "div.top-tip span:last-child"
                )
                if info_elem:
                    info_text = info_elem.inner_text()
                    year_match = re.search(r'(\d{4})', info_text)
                    if year_match:
                        result.year = year_match.group(1)
                    vol_match = re.search(
                        r'第\s*(\d+)\s*卷', info_text
                    )
                    if vol_match:
                        result.volume = vol_match.group(1)
                    issue_match = re.search(
                        r'第\s*(\d+)\s*期', info_text
                    )
                    if issue_match:
                        result.issue = issue_match.group(1)
                    pages_match = re.search(
                        r'(\d+-\d+)', info_text
                    )
                    if pages_match:
                        result.pages = pages_match.group(1)
            except Exception:
                pass

            # v2.0: 返回搜索页（如果指定了 return_url）
            if return_url:
                try:
                    self.page.goto(return_url, timeout=15000)
                    time.sleep(random.uniform(1, 2))
                except Exception:
                    pass

        except Exception as e:
            print(f"  ❌ 获取详情失败: {e}")

        return result

        return result

    def fetch_references(
        self,
        keyword: str,
        limit: int = 10,
        with_details: bool = False,
        keep_alive: bool = False
    ) -> List[CNKISearchResult]:
        """
        完整的文献获取流程（登录 + 搜索 + 可选详情）

        v2.0: 添加 keep_alive 支持，摘要获取改为同页导航

        Args:
            keyword: 搜索关键词
            limit: 返回数量
            with_details: 是否获取详情（摘要/关键词/DOI）
            keep_alive: 是否保持浏览器打开（供多轮搜索复用）

        Returns:
            CNKISearchResult 列表
        """
        print(f"\n{'='*60}")
        print(f"  📚 CNKI 机构登录文献获取")
        print(f"  关键词: {keyword}")
        print(f"  数量: {limit}")
        print(f"  详情: {'是' if with_details else '否'}")
        print(f"{'='*60}")

        # 搜索
        response = self.search_papers_with_status(keyword, limit)
        results = response.results

        if not results:
            return []

        # 如果需要详情且非 keep_alive 模式，逐个获取
        if with_details and not keep_alive:
            enhanced_results = []
            for idx, result in enumerate(results):
                print(f"\n--- 获取详情 {idx+1}/{len(results)} ---")
                if result.url:
                    detail = self.fetch_paper_detail(result.url)
                    if detail:
                        if detail.abstract:
                            result.abstract = detail.abstract
                        if detail.keywords:
                            result.keywords = detail.keywords
                        if detail.doi:
                            result.doi = detail.doi
                        if detail.volume:
                            result.volume = detail.volume
                        if detail.issue:
                            result.issue = detail.issue
                        if detail.pages:
                            result.pages = detail.pages
                enhanced_results.append(result)
                time.sleep(random.uniform(1, 2))
            results = enhanced_results

        # 生成引用格式
        for idx, result in enumerate(results, 1):
            result.format_citation(idx)

        print(f"\n{'='*60}")
        print(f"  ✅ 获取完成: {len(results)} 篇文献")
        print(f"{'='*60}")

        return results

    def get_formatted_citations(self, keyword: str, limit: int = 10) -> List[str]:
        """
        获取格式化的引用列表（便捷方法）

        Args:
            keyword: 搜索关键词
            limit: 返回数量

        Returns:
            GB/T 7714 格式的引用字符串列表
        """
        results = self.fetch_references(keyword, limit, with_details=False)
        return [result.format_citation(idx + 1) for idx, result in enumerate(results)]

    def fetch_with_expansion(
        self,
        topic: str,
        target_count: int = 12,
        count_per_round: int = 10,
        query_plan: Optional[Any] = None,
    ) -> List[Dict]:
        """
        同心圆扩搜获取文献（仿 DrissionPage v3.0 模式）

        登录一次，多关键词搜索，字段轮换，翻页支持。
        Phase 1: 多轮搜索收集基本信息（不获取摘要）
        Phase 2: 统一获取摘要（同页导航）

        Args:
            topic: 论文题目
            target_count: 目标文献数量
            count_per_round: 每轮搜索数量

        Returns:
            文献字典列表（与 DrissionPage 格式兼容）
        """
        print(f"\n{'=' * 60}")
        print(f"[CNKI机构 v2.0 同心圆扩搜] 目标: {target_count} 篇")
        print(f"{'=' * 60}")

        # 确保已登录
        if not self.is_logged_in:
            success, msg = self.login()
            if not success:
                print(f"❌ 登录失败: {msg}")
                self.last_fetch_status = {
                    "status": "login_failed",
                    "results_count": 0,
                    "rounds": [],
                    "message": msg,
                }
                return []

        # 生成搜索策略（复用 KeywordExpander）
        strategies = self._generate_search_strategies(
            topic,
            query_plan=query_plan,
        )
        anchors = (
            query_plan.anchor_terms
            if query_plan and hasattr(query_plan, 'anchor_terms')
            else self._detect_anchor(topic)
        )

        all_results: List[CNKISearchResult] = []
        seen_titles: Set[str] = set()
        filtered_count = 0
        round_statuses: List[Dict[str, Any]] = []
        captcha_blocked = False

        # === Phase 1: 多轮搜索收集 ===
        for round_num, keyword in enumerate(strategies, 1):
            if len(all_results) >= target_count:
                print(f"\n[OK] 已达目标 {target_count} 篇，停止搜索")
                break
            if captcha_blocked:
                break

            remaining = target_count - len(all_results)
            print(f"\n[第{round_num}轮] 搜索: {keyword} "
                  f"(还需 {remaining} 篇)")

            # 字段轮换：第一个关键词尝试所有字段，后续只用 SU
            fields_to_try = (
                self.SEARCH_FIELDS if round_num == 1
                else self.SEARCH_FIELDS[:1]
            )

            for field in fields_to_try:
                if len(all_results) >= target_count:
                    break

                try:
                    response = self.search_papers_with_status(
                        keyword, limit=count_per_round, field=field
                    )
                    round_entry = {
                        "keyword": keyword,
                        "field": field,
                        "status": response.status,
                        "results_count": len(response.results),
                        "total_count": response.total_count,
                        "debug_snapshot": response.debug_snapshot,
                        "message": response.message,
                    }
                    round_statuses.append(round_entry)

                    if response.status == "ok":
                        new_count = self._collect_relevant(
                            response.results, topic, anchors,
                            all_results, seen_titles,
                            matched_query=keyword,
                            query_stage="precision" if round_num == 1 else "expanded",
                        )
                        filtered_count += len(response.results) - new_count

                        print(f"  -> {field}: 获取 {len(response.results)} 篇，"
                              f"通过 {new_count} 篇"
                              f"（累计 {len(all_results)} 篇）")
                        continue

                    print(f"  -> {field}: {response.status}"
                          f"{f'，{response.message}' if response.message else ''}")
                    if response.debug_snapshot:
                        print(f"     调试快照: {response.debug_snapshot}")

                    if response.status == "captcha_blocked":
                        captcha_blocked = True
                        break

                except Exception as e:
                    print(f"  [WARN] {field} 搜索失败: {e}")
                    round_statuses.append({
                        "keyword": keyword,
                        "field": field,
                        "status": "network_failed",
                        "results_count": 0,
                        "total_count": 0,
                        "debug_snapshot": "",
                        "message": str(e),
                    })
                    continue

        if filtered_count > 0:
            print(f"\n[过滤] 共过滤 {filtered_count} 篇不相关文献")

        # === Phase 2: 统一获取摘要（同页导航）===
        if all_results:
            print(f"\n[摘要] 为 {len(all_results)} 篇文献获取摘要...")
            success_count = 0
            fail_streak = 0
            for idx, result in enumerate(all_results):
                if not result.url:
                    continue
                try:
                    detail = self.fetch_paper_detail(result.url)
                    if detail:
                        if detail.abstract:
                            result.abstract = detail.abstract
                            success_count += 1
                            fail_streak = 0
                        if detail.keywords:
                            result.keywords = detail.keywords
                        if detail.doi:
                            result.doi = detail.doi
                        if detail.volume:
                            result.volume = detail.volume
                        if detail.issue:
                            result.issue = detail.issue
                        if detail.pages:
                            result.pages = detail.pages
                    time.sleep(random.uniform(1, 2))
                except Exception as e:
                    print(f"  [WARN] 摘要获取失败: {e}")
                    fail_streak += 1
                    if fail_streak >= 3:
                        print("  [摘要] 连续失败过多，跳过剩余")
                        break
            print(f"  [摘要] 成功获取 {success_count} 篇")

        # 转换为字典格式（兼容 ReferenceManager）
        dict_results = []
        for idx, r in enumerate(all_results[:target_count], 1):
            r.format_citation(idx)
            dict_results.append({
                'title': r.title,
                'authors': r.authors,
                'journal': r.journal,
                'year': r.year,
                'url': r.url,
                'abstract': r.abstract,
                'keywords': r.keywords,
                'doi': r.doi,
                'institution': r.institution,
                'matched_query': getattr(r, 'matched_query', ''),
                'query_stage': getattr(r, 'query_stage', 'auto'),
                'formatted': r.citation_gb7714 or r.format_citation(idx),
            })

        print(f"\n{'=' * 60}")
        print(f"[结果] 共收集 {len(dict_results)} 篇相关文献")
        print(f"{'=' * 60}")

        status = "ok"
        if captcha_blocked and not dict_results:
            status = "captcha_blocked"
        elif not dict_results:
            status = "empty_result"
        elif len(dict_results) < target_count:
            status = "partial"

        self.last_fetch_status = {
            "status": status,
            "results_count": len(dict_results),
            "target_count": target_count,
            "filtered_count": filtered_count,
            "rounds": round_statuses,
            "message": "CNKI 触发安全验证，已停止继续扩搜" if captcha_blocked else "",
        }

        return dict_results

    def _generate_search_strategies(
        self,
        topic: str,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """
        生成搜索策略 — 优先使用 KeywordExpander

        Args:
            topic: 论文题目

        Returns:
            关键词列表
        """
        if query_plan and hasattr(query_plan, 'flat_queries'):
            strategies = query_plan.flat_queries()
            if strategies:
                print(f"\n[策略] 使用统一 QueryPlanner 生成 "
                      f"{len(strategies)} 轮搜索关键词:")
                for i, s in enumerate(strategies, 1):
                    print(f"  第{i}轮: {s}")
                return strategies

        try:
            from src.core.keyword_expander import KeywordExpander
            expander = KeywordExpander()
            strategies = expander.generate_search_strategies(topic)
            if strategies and len(strategies) >= 3:
                print(f"\n[策略] 使用 KeywordExpander 生成 "
                      f"{len(strategies)} 轮搜索关键词:")
                for i, s in enumerate(strategies, 1):
                    print(f"  第{i}轮: {s}")
                return strategies
        except ImportError:
            pass

        # 回退：简单清洗
        cleaned = re.sub(
            r'[,，、:：;；。.!！?？()（）\[\]【】""\'\'"\s]+',
            '', topic
        )
        return [cleaned[:12]] if cleaned else [topic[:10]]

    def _detect_anchor(self, topic: str) -> List[str]:
        """检测核心锚点词"""
        anchors = []
        protected = [
            "乡村振兴", "农村电商", "地理标志", "知识产权", "边境贸易",
            "互市贸易", "跨境电商", "数字经济", "营商环境", "基层治理",
            "非物质文化遗产", "精准扶贫", "社会治理", "公共服务",
            "文旅融合", "景区管理", "旅游开发", "旅游管理",
            "全域旅游", "生态旅游", "乡村旅游", "红色旅游",
            "经营管理", "融合发展", "高质量发展",
        ]
        for phrase in protected:
            if phrase in topic:
                anchors.append(phrase)

        if not anchors:
            core_2char = [
                "纠纷", "贸易", "法治", "治理", "保护", "发展",
                "电商", "物流", "旅游", "教育", "金融", "医疗",
            ]
            for kw in core_2char:
                if kw in topic:
                    anchors.append(kw)

        if not anchors:
            cleaned = re.sub(r'[^\u4e00-\u9fff]', '', topic)
            if len(cleaned) >= 4:
                anchors.append(cleaned[:4])

        return list(set(anchors))[:2]

    def _is_relevant(
        self, result: CNKISearchResult, topic: str, anchors: List[str]
    ) -> bool:
        """相关性判定"""
        title = result.title
        if not title:
            return False

        # 硬性过滤：标题必须包含至少一个锚点
        if anchors:
            has_anchor = any(anchor in title for anchor in anchors)
            if not has_anchor:
                return False

        # 软性过滤：文本相似度 > 0.2
        try:
            similarity = difflib.SequenceMatcher(
                None, title, topic
            ).ratio()
            if similarity < 0.2:
                return False
        except Exception:
            pass

        return True

    def _collect_relevant(
        self,
        results: List[CNKISearchResult],
        topic: str,
        anchors: List[str],
        all_results: List[CNKISearchResult],
        seen_titles: Set[str],
        matched_query: str = "",
        query_stage: str = "auto",
    ) -> int:
        """收集相关文献到结果集（去重+过滤）"""
        new_count = 0
        for result in results:
            title_norm = result.title.lower().replace(
                ' ', ''
            ).replace('　', '')
            if not title_norm or title_norm in seen_titles:
                continue
            if not self._is_relevant(result, topic, anchors):
                continue
            result.matched_query = matched_query
            result.query_stage = query_stage
            seen_titles.add(title_norm)
            all_results.append(result)
            new_count += 1
        return new_count

    def get_page(self) -> Optional[Page]:
        """获取已登录的页面对象"""
        if self.is_logged_in and self.page:
            return self.page
        return None

    def close(self):
        """关闭浏览器"""
        try:
            if self.is_logged_in:
                self._save_session_state()
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
            print("🔒 浏览器已关闭")
        except:
            pass
        finally:
            self.browser = None
            self.context = None
            self.page = None
            self.playwright = None
            self.is_logged_in = False


def login_to_cnki(
    username: str = None,
    password: str = None,
    headless: bool = True
) -> Tuple[bool, str]:
    """
    便捷函数：登录 CNKI

    Args:
        username: 学号/工号（从环境变量 GDPU_USERNAME 读取）
        password: 密码（从环境变量 GDPU_PASSWORD 读取）
        headless: 是否无头模式

    Returns:
        (成功标志, 消息)

    Usage:
        success, msg = login_to_cnki()
        if success:
            print("登录成功！")
    """
    login_handler = GDPUInstitutionalLogin(
        username=username,
        password=password,
        headless=headless,
    )
    return login_handler.login()


def fetch_cnki_references_institutional(
    keyword: str,
    limit: int = 10,
    with_details: bool = False,
    headless: bool = True
) -> List[Dict]:
    """
    便捷函数：通过机构登录获取 CNKI 文献（单关键词）

    Args:
        keyword: 搜索关键词
        limit: 返回数量
        with_details: 是否获取详情
        headless: 是否无头模式

    Returns:
        文献字典列表
    """
    fetcher = GDPUInstitutionalLogin(headless=headless)
    try:
        results = fetcher.fetch_references(
            keyword, limit, with_details
        )
        return [r.to_dict() for r in results]
    finally:
        fetcher.close()


def fetch_cnki_with_expansion(
    topic: str,
    target_count: int = 12,
    headless: bool = True,
    query_plan: Optional[Any] = None,
) -> List[Dict]:
    """
    便捷函数：通过机构登录 + 同心圆扩搜获取 CNKI 文献

    登录一次，多关键词搜索，字段轮换，翻页支持。

    Args:
        topic: 论文题目
        target_count: 目标文献数量
        headless: 是否无头模式

    Returns:
        文献字典列表（与 DrissionPage 格式兼容）
    """
    fetcher = GDPUInstitutionalLogin(headless=headless)
    try:
        return fetcher.fetch_with_expansion(
            topic,
            target_count=target_count,
            query_plan=query_plan,
        )
    finally:
        fetcher.close()


def fetch_cnki_with_expansion_status(
    topic: str,
    target_count: int = 12,
    headless: bool = True,
    query_plan: Optional[Any] = None,
) -> Dict[str, Any]:
    """便捷函数：返回带状态的 CNKI 机构扩搜结果。"""
    fetcher = GDPUInstitutionalLogin(headless=headless)
    try:
        results = fetcher.fetch_with_expansion(
            topic,
            target_count=target_count,
            query_plan=query_plan,
        )
        return {
            "results": results,
            "status": dict(fetcher.last_fetch_status),
        }
    finally:
        fetcher.close()


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("  广东药科大学 CNKI 机构登录测试")
    print("=" * 60)

    # 检查环境变量
    username = os.getenv("GDPU_USERNAME")
    password = os.getenv("GDPU_PASSWORD")

    if not username or not password:
        print("\n⚠️ 未配置凭证！请在 .env 文件中设置:")
        print("   GDPU_USERNAME=你的学号")
        print("   GDPU_PASSWORD=你的密码")
        print("\n使用示例凭证进行演示测试...")

    # 测试搜索功能
    print("\n" + "=" * 60)
    print("  测试文献搜索功能")
    print("=" * 60)

    fetcher = GDPUInstitutionalLogin(headless=False)
    try:
        # 测试搜索
        keyword = "乡村振兴"
        results = fetcher.fetch_references(keyword, limit=3, with_details=True)

        print(f"\n📝 搜索结果:")
        for idx, ref in enumerate(results, 1):
            print(f"\n[{idx}] {ref.title}")
            print(f"    作者: {', '.join(ref.authors[:3])}")
            print(f"    来源: {ref.journal or ref.institution}")
            print(f"    年份: {ref.year}")
            if ref.abstract:
                print(f"    摘要: {ref.abstract[:80]}...")
            if ref.keywords:
                print(f"    关键词: {', '.join(ref.keywords[:5])}")
            print(f"    引用: {ref.citation_gb7714}")

    except Exception as e:
        print(f"❌ 测试失败: {e}")
    finally:
        fetcher.close()

    print("\n" + "=" * 60)
    print("  测试完成")
    print("=" * 60)

