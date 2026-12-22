# -*- coding: utf-8 -*-
"""
Humanizer - AI 写作去痕工具（学术论文适配版）

基于 Humanizer-zh (https://github.com/op7418/Humanizer-zh) 的核心规则，
专门针对学术论文场景进行优化。

核心功能：
1. 检测 24 种 AI 写作模式
2. 替换 AI 高频词汇
3. 简化夸张表达
4. 保留学术规范表达（白名单机制）

使用方式：
    from src.core.humanizer import Humanizer

    text = "此外，本研究深入探讨了至关重要的问题..."
    result = Humanizer.humanize(text)
    # 输出: "本研究分析了重要的问题..."

Author: Thesis Workflow Team
Date: 2026-02-06
Reference: https://github.com/op7418/Humanizer-zh
"""

import re
import random
from typing import Dict, List, Tuple, Optional


class Humanizer:
    """
    AI 写作去痕工具（学术论文适配版）

    检测并修复 AI 生成文本中的常见模式，使文本更自然、更像人类书写。
    针对学术论文场景进行了保守优化，避免过度改写影响专业性。
    """

    # ========== AI 高频词汇替换表 ==========
    # 格式: "AI词汇": ["替换选项1", "替换选项2", ...]
    # 空字符串 "" 表示可以直接删除该词

    AI_WORD_REPLACEMENTS: Dict[str, List[str]] = {
        # ===== 连接词类（过度使用）=====
        "此外": ["另外", "同时", ""],
        "而且": ["并且", "同时"],
        "另外": ["同时", ""],
        "值得注意的是": ["需要指出的是", ""],
        "需要强调的是": ["应当指出", ""],
        "毫无疑问": ["显然", ""],
        "毋庸置疑": ["显然", ""],
        "不言而喻": ["显然", ""],

        # ===== 夸张形容词类 =====
        "至关重要": ["重要", "关键"],
        "极其重要": ["非常重要", "重要"],
        "尤为重要": ["很重要", "重要"],
        "举足轻重": ["重要", "关键"],
        "不可或缺": ["必要", "重要"],
        "深入探讨": ["探讨", "分析", "研究"],
        "深入分析": ["分析", "研究"],
        "深入研究": ["研究", "分析"],
        "全面分析": ["分析", "研究"],
        "系统分析": ["分析"],
        "充分体现": ["体现", "反映"],
        "深刻体现": ["体现", "反映"],
        "高度重视": ["重视"],
        "全面推进": ["推进", "推动"],
        "大力推进": ["推进", "推动"],
        "积极推进": ["推进"],
        "持续推进": ["推进", "继续推进"],
        "不断加强": ["加强"],
        "进一步加强": ["加强"],
        "切实加强": ["加强"],

        # ===== 宣传语类 =====
        "取得显著成效": ["取得成效", "初见成效"],
        "取得重大突破": ["有所突破", "取得进展"],
        "取得丰硕成果": ["取得成果", "有所收获"],
        "取得长足进步": ["有所进步", "取得进展"],
        "具有重要意义": ["有意义", "具有意义"],
        "具有深远意义": ["有意义", "具有重要意义"],
        "具有重大意义": ["有重要意义", "意义重大"],
        "发挥重要作用": ["发挥作用"],
        "发挥关键作用": ["发挥作用", "起到作用"],
        "发挥积极作用": ["发挥作用"],

        # ===== 学术套话类 =====
        "不断演变的": ["变化的", "发展的"],
        "日益增长的": ["增长的", "增加的"],
        "日益严峻的": ["严峻的"],
        "日益突出的": ["突出的"],
        "与日俱增": ["不断增加", "逐渐增加"],
        "蓬勃发展": ["快速发展", "发展"],
        "欣欣向荣": ["发展良好", "发展"],
        "方兴未艾": ["正在发展", "持续发展"],

        # ===== 空洞修饰类 =====
        "一定程度上": ["在某种程度上", ""],
        "在很大程度上": ["很大程度上", ""],
        "从某种意义上说": [""],
        "从根本上说": ["根本上", ""],
        "从本质上讲": ["本质上", ""],
        "总的来说": ["总体上", ""],
        "一般来说": ["通常", "一般"],
        "严格来说": ["严格地说", ""],
        "客观地说": ["客观上", ""],

        # ===== 过度强调类 =====
        "极大地": ["很大程度地", "显著地"],
        "极为": ["非常", "很"],
        "高度": ["非常", "很"],
        "充分": [""],
        "深刻": [""],
        "有力地": ["有效地", ""],
        "有效地": [""],
        "切实": [""],
        "真正": [""],
    }

    # ========== AI 写作模式检测（24种）==========
    # 基于 Humanizer-zh 的分类，针对学术论文适配

    AI_PATTERNS: Dict[str, Tuple[str, str]] = {
        # ===== 内容模式（6种）=====
        # 格式: "模式名": (正则表达式, 问题描述)

        "symbolic_significance": (
            r"作为.*的证明|体现了.*的决心|展示了.*的精神|彰显了.*的力量",
            "过度强调象征意义"
        ),
        "propaganda_language": (
            r"无缝[、,，]直观[、,，]|充满活力的|开创性的|革命性的|划时代的",
            "宣传广告式语言"
        ),
        "vague_attribution": (
            r"(?<!据)(?<!\[)专家认为(?!\[)|(?<!据)研究表明(?!\[)|有学者指出(?!\[)",
            "模糊归因（缺少具体来源）"
        ),
        "challenge_future_outline": (
            r"面临.*挑战.*展望|挑战与机遇并存|机遇与挑战",
            "提纲式的挑战与展望"
        ),
        "excessive_emphasis": (
            r"不仅仅是.*更是|不只是.*而是|不单是.*还是",
            "过度强调"
        ),
        "media_focus": (
            r"引起.*广泛关注|受到.*高度关注|备受.*瞩目",
            "过度强调知名度"
        ),

        # ===== 语言语法模式（6种）=====
        "triple_adjective": (
            r"[\u4e00-\u9fa5]{2,4}[、,，][\u4e00-\u9fa5]{2,4}[、,，][\u4e00-\u9fa5]{2,4}的",
            "三段式形容词（如：无缝、直观、强大的）"
        ),
        "negation_parallelism": (
            r"不仅仅是.*而是.*革命|不是.*而是.*变革",
            "否定式排比"
        ),
        "ing_analysis": (
            r"正在.*着|持续.*着|不断.*着.*发展",
            "以-ing结尾的肤浅分析"
        ),
        "copula_avoidance": (
            r"作为.*存在|成为.*所在|构成.*基础",
            "系动词回避"
        ),
        "synonym_cycling": (
            r"(提升|增强|改善|优化).*(提升|增强|改善|优化).*(提升|增强|改善|优化)",
            "刻意换词（同义词循环）"
        ),
        "false_range": (
            r"从.*到.*再到|涵盖.*包括.*以及",
            "虚假范围"
        ),

        # ===== 风格模式（6种）=====
        "excessive_dash": (
            r"——.*——.*——",
            "破折号过度使用"
        ),
        "excessive_bold": (
            r"\*\*.*\*\*.*\*\*.*\*\*",
            "粗体过度使用"
        ),
        "inline_heading_list": (
            r"^[一二三四五六七八九十]+[、.．].*[:：]\s*$",
            "内联标题后接冒号"
        ),
        "emoji_usage": (
            r"[😀-🙏🌀-🗿🚀-🛿🤀-🧿]",
            "表情符号使用"
        ),
        "curly_quotes": (
            r"[""].*[""]",
            "弯引号（中文应使用直引号）"
        ),
        "list_overuse": (
            r"(?:^[-•]\s.*\n){5,}",
            "列表过度使用"
        ),

        # ===== 交流模式和填充词（6种）=====
        "collaborative_trace": (
            r"根据您的要求|按照您的指示|如您所述|正如您提到的",
            "协作交流痕迹"
        ),
        "knowledge_cutoff": (
            r"截至.*我的知识|我的训练数据|我无法访问",
            "知识截止日期免责声明"
        ),
        "sycophantic_tone": (
            r"非常好的问题|这是一个很好的|您提出了一个重要的",
            "谄媚语气"
        ),
        "filler_phrases": (
            r"需要指出的是[,，]|值得一提的是[,，]|不可否认的是[,，]",
            "填充短语"
        ),
        "over_qualification": (
            r"可能|也许|或许|某种程度上|在一定意义上",
            "过度限定"
        ),
        "generic_positive_conclusion": (
            r"综上所述.*前景.*广阔|总之.*意义.*重大|因此.*价值.*显著",
            "通用积极结论"
        ),
    }

    # ========== 学术白名单（保留的表达）==========
    # 这些表达在学术论文中是规范的，不应被替换

    ACADEMIC_WHITELIST: List[str] = [
        r"研究表明\s*\[\d+\]",       # 带引用的"研究表明[1]"
        r"研究发现\s*\[\d+\]",       # 带引用的"研究发现[2]"
        r"学者.*\(\d{4}\)",          # 带年份的学者引用
        r"根据.*\(\d{4}\)",          # 带年份的文献引用
        r"如表\s*\d+\s*所示",        # 表格引用
        r"如图\s*\d+\s*所示",        # 图片引用
        r"见表\s*\d+",               # 表格引用
        r"见图\s*\d+",               # 图片引用
        r"参见.*\[\d+\]",            # 参考文献引用
    ]

    # ========== 简化表达映射 ==========
    # 将复杂/夸张的表达简化为朴素表达

    SIMPLIFICATION_RULES: List[Tuple[str, str]] = [
        # (正则模式, 替换文本)
        (r"作为.*的有力证明", "表明"),
        (r"在.*的背景下", "随着...的发展"),
        (r"在.*的大背景下", "在...背景下"),
        (r"在.*的新形势下", "当前"),
        (r"紧密围绕", "围绕"),
        (r"始终坚持", "坚持"),
        (r"牢牢把握", "把握"),
        (r"深入贯彻", "贯彻"),
        (r"全面落实", "落实"),
        (r"扎实推进", "推进"),
        (r"统筹推进", "推进"),
        (r"协调推进", "推进"),
    ]

    @classmethod
    def humanize(
        cls,
        text: str,
        intensity: str = "medium",
        preserve_academic: bool = True
    ) -> str:
        """
        人性化改写文本（主入口）

        Args:
            text: 待处理的文本
            intensity: 处理强度 ("light" / "medium" / "strong")
                - light: 仅替换最明显的 AI 词汇
                - medium: 替换 AI 词汇 + 简化表达（推荐）
                - strong: 全面处理（可能影响学术性）
            preserve_academic: 是否保留学术规范表达

        Returns:
            人性化处理后的文本
        """
        if not text:
            return text

        result = text

        # Step 1: 保护白名单内容（用占位符替换）
        protected_items = []
        if preserve_academic:
            result, protected_items = cls._protect_whitelist(result)

        # Step 2: 替换 AI 高频词汇
        result = cls.replace_ai_words(result, intensity)

        # Step 3: 简化夸张表达（medium 及以上）
        if intensity in ["medium", "strong"]:
            result = cls.simplify_expressions(result)

        # Step 4: 修复三段式形容词（strong 模式）
        if intensity == "strong":
            result = cls._fix_triple_adjectives(result)

        # Step 5: 恢复白名单内容
        if preserve_academic and protected_items:
            result = cls._restore_whitelist(result, protected_items)

        # Step 6: 清理多余空格
        result = re.sub(r'  +', ' ', result)
        result = re.sub(r'\n +', '\n', result)

        return result

    @classmethod
    def replace_ai_words(cls, text: str, intensity: str = "medium") -> str:
        """
        替换 AI 高频词汇

        Args:
            text: 待处理文本
            intensity: 替换强度

        Returns:
            替换后的文本
        """
        if not text:
            return text

        result = text

        # 根据强度选择替换词汇范围
        if intensity == "light":
            # 只替换最明显的 AI 词汇
            target_words = [
                "此外", "深入探讨", "至关重要", "取得显著成效",
                "具有重要意义", "不可或缺", "毫无疑问"
            ]
        elif intensity == "medium":
            # 替换大部分 AI 词汇
            target_words = list(cls.AI_WORD_REPLACEMENTS.keys())
        else:  # strong
            # 替换所有 AI 词汇
            target_words = list(cls.AI_WORD_REPLACEMENTS.keys())

        for word in target_words:
            if word in result and word in cls.AI_WORD_REPLACEMENTS:
                replacements = cls.AI_WORD_REPLACEMENTS[word]
                # 过滤掉空字符串（除非是唯一选项）
                valid_replacements = [r for r in replacements if r] or replacements
                replacement = random.choice(valid_replacements)
                result = result.replace(word, replacement, 1)  # 只替换第一次出现

        return result

    @classmethod
    def simplify_expressions(cls, text: str) -> str:
        """
        简化夸张表达

        Args:
            text: 待处理文本

        Returns:
            简化后的文本
        """
        if not text:
            return text

        result = text

        for pattern, replacement in cls.SIMPLIFICATION_RULES:
            result = re.sub(pattern, replacement, result)

        return result

    @classmethod
    def detect_ai_patterns(cls, text: str) -> List[Dict[str, str]]:
        """
        检测文本中的 AI 写作模式

        Args:
            text: 待检测文本

        Returns:
            检测到的模式列表 [{"name": 模式名, "description": 描述, "match": 匹配内容}]
        """
        if not text:
            return []

        detected = []

        for name, (pattern, description) in cls.AI_PATTERNS.items():
            matches = re.findall(pattern, text)
            if matches:
                detected.append({
                    "name": name,
                    "description": description,
                    "matches": matches[:3]  # 最多显示3个匹配
                })

        return detected

    @classmethod
    def get_ai_score(cls, text: str) -> Tuple[int, List[str]]:
        """
        计算文本的 AI 痕迹分数

        Args:
            text: 待评估文本

        Returns:
            (分数, 问题列表)
            分数范围 0-100，越低越好（越像人类写作）
        """
        if not text:
            return 0, []

        issues = []
        score = 0

        # 检测 AI 词汇使用频率
        word_count = 0
        for word in cls.AI_WORD_REPLACEMENTS.keys():
            count = text.count(word)
            if count > 0:
                word_count += count
                if count >= 2:
                    issues.append(f"'{word}' 出现 {count} 次")

        # 词汇分数（每个 AI 词汇 +5 分，上限 40 分）
        score += min(word_count * 5, 40)

        # 检测 AI 模式
        patterns_found = cls.detect_ai_patterns(text)
        score += len(patterns_found) * 10  # 每个模式 +10 分

        for p in patterns_found:
            issues.append(f"检测到{p['description']}")

        # 上限 100
        score = min(score, 100)

        return score, issues

    @classmethod
    def _protect_whitelist(cls, text: str) -> Tuple[str, List[Tuple[str, str]]]:
        """保护白名单内容"""
        protected = []
        result = text

        for i, pattern in enumerate(cls.ACADEMIC_WHITELIST):
            matches = re.findall(pattern, result)
            for match in matches:
                placeholder = f"__PROTECTED_{i}_{len(protected)}__"
                protected.append((placeholder, match))
                result = result.replace(match, placeholder, 1)

        return result, protected

    @classmethod
    def _restore_whitelist(cls, text: str, protected: List[Tuple[str, str]]) -> str:
        """恢复白名单内容"""
        result = text
        for placeholder, original in protected:
            result = result.replace(placeholder, original)
        return result

    @classmethod
    def _fix_triple_adjectives(cls, text: str) -> str:
        """修复三段式形容词"""
        # 将 "A、B、C的" 简化为 "A和B的" 或单个形容词
        pattern = r'([\u4e00-\u9fa5]{2,4})[、,，]([\u4e00-\u9fa5]{2,4})[、,，]([\u4e00-\u9fa5]{2,4})的'

        def replace_triple(match):
            adj1, adj2, adj3 = match.groups()
            # 随机选择简化方式
            choice = random.choice([
                f"{adj1}和{adj2}的",
                f"{adj1}的",
                f"{adj2}和{adj3}的",
            ])
            return choice

        return re.sub(pattern, replace_triple, text)


# ========== 便捷函数 ==========

def humanize_text(text: str, intensity: str = "medium") -> str:
    """
    便捷函数：人性化处理文本

    Args:
        text: 待处理文本
        intensity: 处理强度 ("light" / "medium" / "strong")

    Returns:
        处理后的文本
    """
    return Humanizer.humanize(text, intensity)


def check_ai_score(text: str) -> Tuple[int, List[str]]:
    """
    便捷函数：检查文本的 AI 痕迹分数

    Args:
        text: 待检测文本

    Returns:
        (分数, 问题列表)
    """
    return Humanizer.get_ai_score(text)


# ========== 测试代码 ==========

if __name__ == "__main__":
    print("=" * 60)
    print("Humanizer 测试")
    print("=" * 60)

    # 测试文本
    test_text = """
    此外，本研究深入探讨了乡村振兴战略的至关重要性。研究表明，
    在新时代的大背景下，农村电商取得了显著成效，具有重要意义。
    不仅仅是经济发展，更是社会变革的有力证明。专家认为，这一
    领域的发展前景广阔，将发挥关键作用。

    值得注意的是，广西地区在推进乡村振兴方面取得了丰硕成果，
    充分体现了地方政府的高度重视。研究发现[1]，无缝、直观、
    高效的服务体系正在形成。
    """

    print("\n【原文】")
    print(test_text)

    # 检测 AI 分数
    score, issues = Humanizer.get_ai_score(test_text)
    print(f"\n【AI 痕迹分数】: {score}/100")
    print("【检测到的问题】:")
    for issue in issues:
        print(f"  - {issue}")

    # 人性化处理
    humanized = Humanizer.humanize(test_text, intensity="medium")
    print("\n【人性化处理后】")
    print(humanized)

    # 再次检测
    new_score, _ = Humanizer.get_ai_score(humanized)
    print(f"\n【处理后 AI 分数】: {new_score}/100")
    print(f"【分数降低】: {score - new_score} 分")
