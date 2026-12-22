# -*- coding: utf-8 -*-
"""
日志系统模块
提供统一的日志记录功能
"""

import logging
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional


def setup_logger(
    name: str = "thesis_workflow",
    level: int = logging.INFO,
    log_to_file: bool = True,
    log_dir: Optional[Path] = None
) -> logging.Logger:
    """
    配置并返回日志器

    Args:
        name: 日志器名称
        level: 日志级别
        log_to_file: 是否输出到文件
        log_dir: 日志目录（默认为项目根目录下的 logs/）

    Returns:
        配置好的日志器
    """
    logger = logging.getLogger(name)

    # 避免重复添加处理器
    if logger.handlers:
        return logger

    logger.setLevel(level)

    # 日志格式
    formatter = logging.Formatter(
        fmt='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # 控制台处理器（仅在非 Streamlit 环境下）
    if 'streamlit' not in sys.modules:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    # 文件处理器
    if log_to_file:
        if log_dir is None:
            log_dir = Path(__file__).parent.parent / "logs"

        log_dir.mkdir(parents=True, exist_ok=True)

        # 按日期命名日志文件
        log_file = log_dir / f"{name}_{datetime.now().strftime('%Y%m%d')}.log"

        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


# 全局日志器实例
_logger: Optional[logging.Logger] = None


def get_logger() -> logging.Logger:
    """获取全局日志器实例"""
    global _logger
    if _logger is None:
        _logger = setup_logger()
    return _logger


def log_info(message: str):
    """记录信息日志"""
    get_logger().info(message)


def log_warning(message: str):
    """记录警告日志"""
    get_logger().warning(message)


def log_error(message: str):
    """记录错误日志"""
    get_logger().error(message)


def log_debug(message: str):
    """记录调试日志"""
    get_logger().debug(message)


def log_exception(message: str):
    """记录异常日志（包含堆栈信息）"""
    get_logger().exception(message)
