# -*- coding: utf-8 -*-
"""
输入验证模块
提供统一的输入验证功能，防止注入攻击和无效输入
"""

import re
from typing import Optional, Tuple

# 最大输入长度限制
MAX_INPUT_LENGTH = 50000
MAX_API_KEY_LENGTH = 200
MAX_URL_LENGTH = 500
MAX_MODEL_NAME_LENGTH = 100


def validate_text_input(text: str, max_length: int = MAX_INPUT_LENGTH) -> Tuple[bool, str]:
    """
    验证文本输入

    Args:
        text: 输入文本
        max_length: 最大长度限制

    Returns:
        (是否有效, 错误信息或空字符串)
    """
    if not text:
        return True, ""  # 空文本视为有效

    if len(text) > max_length:
        return False, f"输入文本过长，最大允许 {max_length} 字符"

    # 检查危险字符模式（命令注入相关）
    dangerous_patterns = [
        r';\s*rm\s+-rf',  # rm -rf 命令
        r'\|\s*sh\b',     # 管道到 shell
        r'`[^`]+`',       # 反引号命令执行
        r'\$\([^)]+\)',   # $() 命令替换
    ]

    for pattern in dangerous_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return False, "输入包含不安全的字符模式"

    return True, ""


def validate_api_key(api_key: str) -> Tuple[bool, str]:
    """
    验证 API Key 格式

    Args:
        api_key: API Key 字符串

    Returns:
        (是否有效, 错误信息或空字符串)
    """
    if not api_key:
        return True, ""  # 空值视为有效（可能使用默认配置）

    api_key = api_key.strip()

    if len(api_key) > MAX_API_KEY_LENGTH:
        return False, f"API Key 过长，最大允许 {MAX_API_KEY_LENGTH} 字符"

    # API Key 只允许字母、数字、连字符、下划线
    if not re.match(r'^[a-zA-Z0-9_-]+$', api_key):
        return False, "API Key 格式无效，只允许字母、数字、连字符和下划线"

    return True, ""


def validate_url(url: str) -> Tuple[bool, str]:
    """
    验证 URL 格式

    Args:
        url: URL 字符串

    Returns:
        (是否有效, 错误信息或空字符串)
    """
    if not url:
        return True, ""  # 空值视为有效

    url = url.strip()

    if len(url) > MAX_URL_LENGTH:
        return False, f"URL 过长，最大允许 {MAX_URL_LENGTH} 字符"

    # 基本 URL 格式验证
    url_pattern = r'^https?://[a-zA-Z0-9][-a-zA-Z0-9._]*[a-zA-Z0-9](:[0-9]+)?(/[-a-zA-Z0-9._~:/?#\[\]@!$&\'()*+,;=%]*)?$'
    if not re.match(url_pattern, url):
        return False, "URL 格式无效，请输入有效的 HTTP/HTTPS URL"

    return True, ""


def validate_model_name(model: str) -> Tuple[bool, str]:
    """
    验证模型名称（防止命令注入）

    Args:
        model: 模型名称

    Returns:
        (是否有效, 错误信息或空字符串)
    """
    if not model:
        return True, ""  # 空值视为有效（使用默认模型）

    model = model.strip()

    if len(model) > MAX_MODEL_NAME_LENGTH:
        return False, f"模型名称过长，最大允许 {MAX_MODEL_NAME_LENGTH} 字符"

    # 模型名称只允许字母、数字、连字符、下划线、点号
    if not re.match(r'^[a-zA-Z0-9][a-zA-Z0-9._-]*$', model):
        return False, "模型名称格式无效，只允许字母、数字、连字符、下划线和点号"

    return True, ""


def sanitize_filename(filename: str) -> str:
    """
    清理文件名，移除危险字符

    Args:
        filename: 原始文件名

    Returns:
        清理后的安全文件名
    """
    if not filename:
        return "untitled"

    # 移除路径分隔符和危险字符
    dangerous_chars = ['/', '\\', '..', '<', '>', ':', '"', '|', '?', '*', '\x00']
    safe_name = filename

    for char in dangerous_chars:
        safe_name = safe_name.replace(char, '_')

    # 限制长度
    if len(safe_name) > 200:
        safe_name = safe_name[:200]

    # 确保不为空
    safe_name = safe_name.strip()
    if not safe_name:
        safe_name = "untitled"

    return safe_name


def validate_all_inputs(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    text: Optional[str] = None
) -> Tuple[bool, str]:
    """
    批量验证所有输入

    Args:
        api_key: API Key
        base_url: Base URL
        model: 模型名称
        text: 文本内容

    Returns:
        (是否全部有效, 第一个错误信息或空字符串)
    """
    if api_key:
        valid, msg = validate_api_key(api_key)
        if not valid:
            return False, f"API Key 验证失败: {msg}"

    if base_url:
        valid, msg = validate_url(base_url)
        if not valid:
            return False, f"Base URL 验证失败: {msg}"

    if model:
        valid, msg = validate_model_name(model)
        if not valid:
            return False, f"模型名称验证失败: {msg}"

    if text:
        valid, msg = validate_text_input(text)
        if not valid:
            return False, f"文本验证失败: {msg}"

    return True, ""
