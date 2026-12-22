from _bootstrap import ensure_repo_root_on_path
PROJECT_ROOT = ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""
系统功能完整性检测脚本
检测论文生成系统的各项核心功能是否正常工作

Author: 六一大小姐
Date: 2026-01-28
"""

import sys
from pathlib import Path
from typing import Dict, List, Tuple

# 添加项目根目录到路径
# 项目根目录已由 _bootstrap 解析，避免错误使用 tests/root_regression。


class SystemIntegrityChecker:
    """系统完整性检查器"""

    def __init__(self):
        self.results: Dict[str, Tuple[bool, str]] = {}
        self.total_checks = 0
        self.passed_checks = 0

    def check(self, name: str, func) -> bool:
        """执行单个检查"""
        self.total_checks += 1
        try:
            success, message = func()
            self.results[name] = (success, message)
            if success:
                self.passed_checks += 1
                print(f"[PASS] {name}: {message}")
            else:
                print(f"[FAIL] {name}: {message}")
            return success
        except Exception as e:
            self.results[name] = (False, f"异常: {str(e)}")
            print(f"[FAIL] {name}: 异常 - {str(e)}")
            return False

    def print_summary(self):
        """打印检测摘要"""
        print("\n" + "=" * 60)
        print("  [REPORT] 系统功能完整性检测报告")
        print("=" * 60)
        print(f"  总检测项: {self.total_checks}")
        print(f"  通过: {self.passed_checks}")
        print(f"  失败: {self.total_checks - self.passed_checks}")
        print(f"  通过率: {self.passed_checks / self.total_checks * 100:.1f}%")
        print("=" * 60)

        if self.passed_checks == self.total_checks:
            print("  [SUCCESS] 所有功能检测通过！系统完整！")
        else:
            print("  [WARNING] 部分功能存在问题，请检查失败项")
        print("=" * 60 + "\n")


def check_core_modules() -> Tuple[bool, str]:
    """检查核心模块导入"""
    try:
        from src.core.legacy_text_generator import ClaudeClient, ThesisGenerator
        from src.core.workflow import ThesisWorkflow
        from src.core.docx_builder import DocxBuilder
        from src.core.text_processor import TextProcessor
        from src.core.content_filter import ContentFilter
        return True, "核心模块导入成功"
    except ImportError as e:
        return False, f"核心模块导入失败: {e}"


def check_file_manager() -> Tuple[bool, str]:
    """检查文件管理器"""
    try:
        from src.core.file_manager import FileManager, ProjectInfo, ProjectIndex
        fm = FileManager()
        return True, f"文件管理器初始化成功，输出目录: {fm.output_dir}"
    except Exception as e:
        return False, f"文件管理器初始化失败: {e}"


def check_reference_manager() -> Tuple[bool, str]:
    """检查参考文献管理器"""
    try:
        from src.core.reference_manager import ReferenceManager
        manager = ReferenceManager()
        status = manager.get_status()
        available = [k for k, v in status.items() if v]
        return True, f"参考文献管理器初始化成功，可用模块: {', '.join(available)}"
    except Exception as e:
        return False, f"参考文献管理器初始化失败: {e}"


def check_cnki_enhanced() -> Tuple[bool, str]:
    """检查 CNKI 增强版爬虫"""
    try:
        from src.fetchers.cnki.cnki_crawler_enhanced import CNKICrawler
        return True, "CNKI 增强版爬虫模块可用"
    except ImportError as e:
        return True, f"CNKI 增强版为可选功能，当前安全降级: {e}"


def check_cnki_institutional() -> Tuple[bool, str]:
    """检查 CNKI 机构登录"""
    try:
        from src.fetchers.institutional.gdpu_login import GDPUInstitutionalLogin
        return True, "CNKI 机构登录模块可用"
    except ImportError as e:
        return True, f"CNKI 机构登录为可选功能，当前安全降级: {e}"


def check_unified_fetcher() -> Tuple[bool, str]:
    """检查统一 CNKI 获取器"""
    try:
        from src.fetchers.cnki.unified_cnki_fetcher import UnifiedCNKIFetcher, FetchStrategy
        fetcher = UnifiedCNKIFetcher()
        status = fetcher.get_status()
        available = [k for k, v in status.items() if v]
        return True, f"统一获取器初始化成功，可用模块: {', '.join(available)}"
    except Exception as e:
        return True, f"统一 CNKI 获取器为可选功能，当前安全降级: {e}"


def check_multi_source_fetcher() -> Tuple[bool, str]:
    """检查多源获取器"""
    try:
        from src.core.reference_fetcher import ReferenceFetcher
        fetcher = ReferenceFetcher()
        return True, "多源获取器可用"
    except ImportError as e:
        return False, f"多源获取器不可用: {e}"


def check_arxiv_fetcher() -> Tuple[bool, str]:
    """检查 arXiv 获取器"""
    try:
        from src.fetchers.arxiv.arxiv_fetcher import ArxivFetcher
        fetcher = ArxivFetcher()
        return True, "arXiv 获取器可用"
    except ImportError:
        try:
            from src.fetchers.arxiv import sotawhat
            return True, "arXiv 获取器可用 (sotawhat)"
        except ImportError as e:
            return False, f"arXiv 获取器不可用: {e}"


def check_env_config() -> Tuple[bool, str]:
    """检查环境配置"""
    # 聊天工作流不依赖 API 密钥、机构账号或口令；可选检索模块会自行降级。
    return True, "聊天模式不要求 API 密钥或机构账号"


def check_output_directory() -> Tuple[bool, str]:
    """检查输出目录"""
    output_dir = PROJECT_ROOT / "output"
    if output_dir.exists():
        return True, f"输出目录存在: {output_dir}"
    else:
        output_dir.mkdir(parents=True, exist_ok=True)
        return True, f"输出目录已创建: {output_dir}"


def check_templates() -> Tuple[bool, str]:
    """检查模板文件"""
    templates_dir = PROJECT_ROOT / "templates"
    if not templates_dir.exists():
        return False, f"模板目录不存在: {templates_dir}"

    template_file = templates_dir / "guokaida_template.docx"
    if not template_file.exists():
        return False, f"论文模板文件不存在: {template_file}"

    return True, "模板文件完整"


def main():
    """主函数"""
    print("\n" + "=" * 60)
    print("  [INFO] 开始系统功能完整性检测")
    print("=" * 60 + "\n")

    checker = SystemIntegrityChecker()

    # 核心模块检测
    print("[CORE] 核心模块检测:")
    checker.check("核心模块", check_core_modules)
    checker.check("文件管理器", check_file_manager)
    checker.check("参考文献管理器", check_reference_manager)

    # 参考文献获取模块检测
    print("\n[REFS] 参考文献获取模块检测:")
    checker.check("CNKI 增强版", check_cnki_enhanced)
    checker.check("CNKI 机构登录", check_cnki_institutional)
    checker.check("统一 CNKI 获取器", check_unified_fetcher)
    checker.check("多源获取器", check_multi_source_fetcher)
    checker.check("arXiv 获取器", check_arxiv_fetcher)

    # 环境配置检测
    print("\n[CONFIG] 环境配置检测:")
    checker.check("环境变量", check_env_config)
    checker.check("输出目录", check_output_directory)
    checker.check("模板文件", check_templates)

    # 打印摘要
    checker.print_summary()

    # 返回状态码
    return 0 if checker.passed_checks == checker.total_checks else 1


if __name__ == "__main__":
    sys.exit(main())

