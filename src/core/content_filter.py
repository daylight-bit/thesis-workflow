# -*- coding: utf-8 -*-
"""
内容过滤器模块 v3.0
过滤AI交互产生的非论文内容，修复标题格式问题，人性化改写

增强版功能：
1. 全面过滤 Claude CLI 对话记录和 AI 交互痕迹
2. 集成 Humanizer-zh 去除 AI 写作痕迹
3. 学术白名单保护机制

Author: Thesis Workflow Team
Date: 2026-02-06
"""

import re
from typing import List, Tuple, Optional

# 导入 Humanizer（延迟导入以避免循环依赖）
_humanizer_module = None

def _get_humanizer():
    """延迟加载 Humanizer 模块"""
    global _humanizer_module
    if _humanizer_module is None:
        try:
            from .humanizer import Humanizer
            _humanizer_module = Humanizer
        except ImportError:
            _humanizer_module = False  # 标记为不可用
    return _humanizer_module if _humanizer_module else None


class ContentFilter:
    """
    论文内容过滤器 v2.0
    用于清理AI生成内容中的非论文元素

    过滤策略：
    1. 行级过滤：完全移除匹配的整行
    2. 内联过滤：移除行内的特定模式
    3. 块级过滤：移除代码块、表格等结构化内容
    4. 语义过滤：移除 AI 自述性内容
    5. 傲娇模式过滤：移除角色扮演相关内容
    """

    # ========== AI 交互标记模式（需要完全移除的行）==========
    AI_MARKERS = [
        # ===== 英文版 Claude Code CLI 分析框架 =====
        r'^##\s*Analysis.*$',           # ## Analysis (*￣︶￣)
        r'^###\s*Task:.*$',             # ### Task: xxx
        r'^###\s*Tech:.*$',             # ### Tech: xxx
        r'^###\s*Risk:.*$',             # ### Risk: xxx
        r'^###\s*Plan:.*$',             # ### Plan: xxx
        r'^###\s*Questions:.*$',        # ### Questions:
        r'^###\s*Context:.*$',          # ### Context: xxx
        r'^###\s*Output:.*$',           # ### Output: xxx
        r'^###\s*Summary:.*$',          # ### Summary: xxx

        # ===== 中文版 Claude Code CLI 分析框架（重要！）=====
        r'^分析\s*$',                    # 分析
        r'^分析\s+[\(（\*].*$',          # 分析 (*￣︶￣) 等带颜文字的
        r'^任务\s+.*$',                  # 任务 xxx
        r'^技术要点\s*.*$',              # 技术要点 - xxx
        r'^风险\s+.*$',                  # 风险 xxx
        r'^计划\s*.*$',                  # 计划 xxx
        r'^问题\s*.*$',                  # 问题 xxx
        r'^上下文\s*.*$',                # 上下文 xxx
        r'^输出\s*.*$',                  # 输出 xxx
        r'^总结\s*$',                    # 总结（单独一行）

        # 带连字符的中文分析框架
        r'^任务\s*[-－]\s*.*$',          # 任务 - xxx
        r'^技术要点\s*[-－]\s*.*$',      # 技术要点 - xxx
        r'^风险\s*[-－]\s*.*$',          # 风险 - xxx

        # ===== 傲娇大小姐角色扮演内容（重要！）=====
        r'^.*本小姐.*$',                 # 包含"本小姐"的行
        r'^.*小笨蛋.*$',                 # 包含"小笨蛋"的行
        r'^.*才不是.*呢.*$',             # 才不是...呢
        r'^.*哼.*$',                     # 包含"哼"的傲娇语气
        r'^呼[，,]?写完了.*$',           # 呼，写完了！
        r'^.*只是不想.*而已.*$',         # 只是不想...而已
        r'^好了[，,].*$',                # 好了，xxx

        # ===== 字数统计和引用说明（重要！）=====
        r'^\*\*字数统计[：:].*$',        # **字数统计：约1480字**
        r'^\*\*引用情况[：:].*$',        # **引用情况：**
        r'^字数统计[：:].*$',            # 字数统计：xxx
        r'^引用情况[：:].*$',            # 引用情况：xxx
        r'^.*约\d+字.*在允许范围.*$',    # 约1480字（在允许范围内）
        r'^\s*[-－]\s*\[\d+\].*$',       # - [5] 基层治理能力提升

        # ===== 步骤和流程标记 =====
        r'^\*\*Step\s*\d+:.*$',         # **Step 1: xxx
        r'^Step\s*\d+[:.：].*$',        # Step 1: xxx
        r'^阶段\s*\d+[:.：].*$',        # 阶段 1: xxx
        r'^Phase\s*\d+[:.：].*$',       # Phase 1: xxx

        # ===== 分隔线和装饰 =====
        r'^---+\s*$',                   # ---
        r'^\*{3,}\s*$',                 # ***
        r'^===+\s*$',                   # ===
        r'^~~~+\s*$',                   # ~~~

        # ===== 提示块和警告 =====
        r'^>\s*\[!.*\].*$',             # > [!NOTE] 等提示块
        r'^>\s*⚠️.*$',                  # > ⚠️ 警告
        r'^>\s*💡.*$',                  # > 💡 提示
        r'^>\s*📝.*$',                  # > 📝 备注

        # ===== 代码块标记 =====
        r'^```.*$',                     # 代码块开始/结束

        # ===== 表格结构 =====
        r'^\|\s*Step\s*\|.*$',          # | Step | Action | 表格头
        r'^\|\s*Action\s*\|.*$',        # | Action | Detail | 表格头
        r'^\|\s*Option\s*\|.*$',        # | Option | Description | 表格头
        r'^[-\s|]+\|$',                 # 表格分隔线
        r'^\|[-:|\s]+\|$',              # 表格对齐行
        r'^\|\s*\d+\s*\|.*$',           # 表格数据行（数字开头）
        r'^\|\s*[A-Z]\s*\|.*$',         # 表格数据行（字母开头）

        # ===== Emoji 标记行 =====
        r'^❓.*$',                       # 问题标记
        r'^⭐.*$',                       # 推荐标记
        r'^⚠️.*$',                      # 警告标记
        r'^✅.*$',                       # 完成标记
        r'^❌.*$',                       # 错误标记
        r'^💡.*$',                       # 提示标记
        r'^📝.*$',                       # 备注标记
        r'^🔍.*$',                       # 搜索标记
        r'^📊.*$',                       # 数据标记
        r'^🎯.*$',                       # 目标标记
        r'^\*\*⚠️.*$',                  # **⚠️ 警告
        r'^\*\*💡.*$',                  # **💡 提示

        # ===== AI 自述性开头 =====
        r'^(好的|当然|没问题|我来|让我|我将|我会)[,，].*$',
        r'^(OK|Sure|Let me|I will|I\'ll).*$',
        r'^(以下是|下面是|这是|请看).*[:：]?\s*$',
        r'^(Here is|Below is|The following).*[:：]?\s*$',

        # ===== AI 自我评价和反思残留（重要！）=====
        r'^字数[：:].*字.*$',               # 字数：约390字，符合...
        r'^结构[：:].*$',                    # 结构：按"研究价值→..."展开
        r'^人格化处理[：:].*$',              # 人格化处理：混合了长短句
        r'^规避项[：:].*$',                  # 规避项：全文未出现...
        r'^要点[：:].*$',                    # 要点：300-400字...
        r'^.*符合\d+-?\d*字的?(?:规范|要求).*$',  # 符合300-400字的规范要求
        r'^.*禁止第一人称.*$',              # 禁止第一人称
        r'^.*禁用表述.*$',                   # 禁用表述
        r'^.*逻辑脉络展开.*$',              # 逻辑脉络展开
        r'^.*(?:混合了?|采用了?)长短句.*$',  # 混合了长短句
        r'^.*未出现.*(?:本文|笔者|填补空白).*$',  # 全文未出现"本文"...

        # ===== Output Style 分析框架泄漏（中文版）=====
        r'^##?\s*分析\s*[\(（].*$',          # ## 分析 (*￣︶￣)
        r'^任务[：:].*生成.*摘要.*$',        # 任务：根据论文全文内容生成...摘要
        r'^任务[：:].*撰写.*$',              # 任务：撰写xxx
        r'^要点[：:].*学术.*$',              # 要点：300-400字，学术严谨...
        r'^风险[：:].*(?:无|纯文本).*$',     # 风险：无（纯文本生成...）
        r'^技术[：:].*$',                    # 技术：xxx

        # ===== AI 大纲复述残留（重要！）=====
        r'^.*论文结构安排如下.*$',          # 论文结构安排如下：
        r'^.*第[一二三四五六七八九十]+章(?:为|是|主要|介绍|分析|探讨|提出|总结).*[。；]$',
        # 第一章为绪论...第五章总结... （连续的章节结构描述）

        # ===== 摘要/论文结构标签残留（重要！）=====
        r'^【论文内容摘要】.*$',            # 【论文内容摘要】
        r'^【摘要】.*$',                    # 【摘要】
        r'^【关键词】.*$',                  # 【关键词】
        r'^【章节标题】.*$',                # 【章节标题】
        r'^【内容要求】.*$',                # 【内容要求】
        r'^【目标字数】.*$',                # 【目标字数】
        r'^【论文背景】.*$',                # 【论文背景】
        r'^【.*?要求.*?】.*$',              # 【xxx要求xxx】通用匹配

        # ===== Claude 特有的元信息 =====
        r'^<thinking>.*$',              # 思考标记开始
        r'^</thinking>.*$',             # 思考标记结束
        r'^<answer>.*$',                # 答案标记开始
        r'^</answer>.*$',               # 答案标记结束
        r'^<result>.*$',                # 结果标记
        r'^</result>.*$',               # 结果标记

        # ===== 调试和日志信息 =====
        r'^\[DEBUG\].*$',               # 调试信息
        r'^\[INFO\].*$',                # 日志信息
        r'^\[WARNING\].*$',             # 警告信息
        r'^\[ERROR\].*$',               # 错误信息
        r'^\[OK\].*$',                  # 成功信息
        r'^\[成功\].*$',                # 成功信息
        r'^\[信息\].*$',                # 信息标记
        r'^\[警告\].*$',                # 警告标记

        # ===== 工具调用痕迹 =====
        r'^Using tool:.*$',             # 工具调用
        r'^Tool result:.*$',            # 工具结果
        r'^Calling.*\.\.\.$',           # 调用中...
        r'^正在.*\.\.\.$',              # 正在...
    ]

    # ========== 需要移除的内联模式 ==========
    INLINE_PATTERNS = [
        # 日式表情符号（傲娇风格）
        r'\(\*￣︶￣\)',                 # (*￣︶￣)
        r'\(\s*\^_\^\s*\)',             # (^_^)
        r'\(\s*\^o\^\s*\)',             # (^o^)
        r'\(￣▽￣\)',                   # (￣▽￣)
        r'\(\*\^▽\^\*\)',               # (*^▽^*)
        r'\(￣へ￣\)',                  # (￣へ￣)
        r'\(,,>᎑<,,\)',                 # (,,>᎑<,,)
        r'\(￣ω￣\)',                   # (￣ω￣)
        r'\(\*￣︶￣\)／',               # (*￣︶￣)／
        r'／\s*$',                       # 行尾的 ／
        r'[oO]\(￣▽￣\)[dｄ]',          # o(￣▽￣)d
        r'\(´；ω；`\)',                 # (´；ω；`)

        # 推荐和标记
        r'⭐\s*Recommended',            # ⭐ Recommended
        r'\[Recommended\]',             # [Recommended]
        r'\(推荐\)',                    # (推荐)
        r'【推荐】',                    # 【推荐】

        # AI 交互痕迹
        r'<thinking>.*?</thinking>',    # 思考块（内联）
        r'<answer>.*?</answer>',        # 答案块（内联）

        # 工具调用残留
        r'\[tool:.*?\]',                # [tool:xxx]
        r'\{result:.*?\}',              # {result:xxx}

        # 傲娇语气词（行内）
        r'才不是.*呢[！!]?',            # 才不是...呢！
        r'哼[，,！!]?',                 # 哼，

        # ===== AI 偷懒省略号模式（重要！）=====
        # "随着...的发展" → 整句删除，包括省略号后面的词
        # "收集包括...等" → 整段删除
        r'(?:随着|通过对|收集包括)\.{2,}(?:的\S{0,4}|等\S{0,4})',  # 随着...的发展 / 收集包括...等数据
        r'\.{3,}',                       # 连续3个以上英文句点（非中文省略号）

        # ===== 非标引用格式清洗（重要！）=====
        # [广西教育厅2025] → 删除（应使用 [1] 格式）
        r'\[[\u4e00-\u9fa5]+(?:教育厅|政府|统计局|民政厅|文旅厅|发改委)\d{4}\]',  # [广西教育厅2025]
        r'\[[\u4e00-\u9fa5]+(?:工作报告|统计年鉴|发展报告|白皮书)\d{4}\]',  # [广西政府工作报告2026]
        r'\[[\u4e00-\u9fa5]{2,}[^\[\]]*(?:古镇|景区|文旅|融合|发展|旅游)[^\[\]]*\]',  # [广西贺州黄姚古镇——文旅融合]
        r'\[[\u4e00-\u9fa5]{4,}[——\-—][^\[\]]+\]',  # [xxx——xxx] 破折号分隔的描述性引用

        # ===== 叠词/重复字修复（重要！）=====
        r'([\u4e00-\u9fa5])\1{2,}',      # 同一汉字连续出现3次以上（如"在在在"→保留1个）
    ]

    # ========== AI 自述性内容模式（整行移除）==========
    AI_SELF_REFERENCE_PATTERNS = [
        # 中文自述
        r'^(我理解|我明白|我知道).*[。！]$',
        r'^(根据您的要求|按照您的指示|如您所述).*$',
        r'^(接下来我会|下面我将|现在我来).*$',
        r'^(希望这个|希望以上|希望对您).*有帮助.*$',
        r'^(如果您需要|如果还有|如有疑问).*$',

        # 傲娇大小姐自述
        r'^.*本小姐.*已经.*$',           # 本小姐已经xxx
        r'^.*小笨蛋.*看看.*$',           # 小笨蛋你看看
        r'^.*本小姐的作品.*$',           # 本小姐的作品
        r'^.*才不是担心.*$',             # 才不是担心你呢

        # 英文自述
        r'^(I understand|I see|Got it).*$',
        r'^(Based on your|According to your|As you requested).*$',
        r'^(Hope this helps|Let me know if).*$',
    ]

    # ========== 整段移除的开始标记（块级过滤）==========
    BLOCK_START_PATTERNS = [
        r'^分析\s*$',                    # 单独的"分析"行，开始一个分析块
        r'^##\s*Analysis',               # ## Analysis 开始分析块
    ]

    # 标题序号修复模式
    TITLE_FIX_PATTERNS = [
        # 修复重复的二级标题序号：（二）（一）xxx -> （一）xxx
        (r'（[一二三四五六七八九十]+）（([一二三四五六七八九十]+)）', r'（\1）'),
        # 修复重复的三级标题序号：1、1、xxx -> 1、xxx
        (r'(\d+)、(\d+)、', r'\2、'),
        # 修复 ## 后跟中文序号的情况：## （一）xxx -> （一）xxx
        (r'^##\s*（([一二三四五六七八九十]+)）', r'（\1）'),
        # 修复 ### 后跟数字序号的情况：### 1、xxx -> 1、xxx
        (r'^###\s*(\d+)[、.]', r'\1、'),
        # 注意：不再删除 ## 和 ### 标记，它们需要被 _add_chapter_content 解析为标题
    ]

    # 中文数字映射
    CHINESE_NUMBERS = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']

    @classmethod
    def clean_markdown_symbols(cls, content: str) -> str:
        """
        暴力清洗 Markdown 符号，用于写入 Word 正文前
        去除 **, *, #, >, ` 等符号，但保留文本
        同时清洗 AI 偷懒省略号模式
        """
        if not content:
            return ""

        result = content
        # 1. 去除加粗/斜体标记 (保留内容)
        result = re.sub(r'\*\*(.+?)\*\*', r'\1', result)  # **text** -> text
        result = re.sub(r'\*(.+?)\*', r'\1', result)      # *text* -> text

        # 2. 去除标题标记 (保留内容)
        result = re.sub(r'^#+\s*', '', result, flags=re.MULTILINE)

        # 3. 去除列表标记 (转为中文顿号或直接去除)
        result = re.sub(r'^\s*[-*]\s+', '', result, flags=re.MULTILINE)

        # 4. 去除引用标记
        result = re.sub(r'^\s*>\s+', '', result, flags=re.MULTILINE)

        # 5. 去除代码反引号
        result = result.replace('`', '')

        # 6. 清洗 AI 偷懒省略号（如"随着...的发展"整体删除）
        result = re.sub(r'(?:随着|通过对|收集包括)\.{2,}(?:的\S{0,4}|等\S{0,4})', '', result)
        result = re.sub(r'\.{3,}', '', result)  # 连续3个以上英文句点

        return result

    @classmethod
    def filter_content(cls, content: str) -> str:
        """
        过滤AI交互内容，返回纯净的论文内容

        Args:
            content: 原始AI生成内容

        Returns:
            过滤后的纯净内容
        """
        if not content:
            return content

        lines = content.split('\n')
        filtered_lines = []
        skip_block = False
        in_table = False
        in_analysis_block = False  # 新增：跟踪是否在分析块中

        for line in lines:
            # 检查是否进入/退出代码块
            if line.strip().startswith('```'):
                skip_block = not skip_block
                continue

            # 跳过代码块内容
            if skip_block:
                continue

            # 检测分析块开始
            for pattern in cls.BLOCK_START_PATTERNS:
                if re.match(pattern, line.strip(), re.IGNORECASE):
                    in_analysis_block = True
                    break

            # 检测分析块结束（遇到正文标题）
            if in_analysis_block:
                # 如果遇到真正的论文内容标题（中文标题），结束分析块
                if re.match(r'^[一二三四五六七八九十]+[、．.]', line.strip()):
                    in_analysis_block = False
                elif re.match(r'^（[一二三四五六七八九十]+）', line.strip()):
                    in_analysis_block = False
                elif re.match(r'^\d+[、．.]', line.strip()):
                    in_analysis_block = False
                # 如果遇到实际的论文正文（长段落），也结束分析块
                elif len(line.strip()) > 50 and not any(
                    kw in line for kw in ['任务', '技术要点', '风险', '本小姐', '小笨蛋']
                ):
                    in_analysis_block = False
                else:
                    continue  # 跳过分析块内容

            # 检测表格开始（至少有两个 | 分隔符）
            if re.match(r'^\|.*\|.*\|', line.strip()):
                in_table = True
                continue

            # 表格结束（遇到空行或非表格行）
            if in_table:
                if not line.strip() or not line.strip().startswith('|'):
                    in_table = False
                else:
                    continue  # 跳过表格内容

            # 检查是否匹配AI标记模式
            should_skip = False
            for pattern in cls.AI_MARKERS:
                if re.match(pattern, line.strip(), re.IGNORECASE):
                    should_skip = True
                    break

            if should_skip:
                continue

            # 检查是否匹配AI自述性内容
            for pattern in cls.AI_SELF_REFERENCE_PATTERNS:
                if re.match(pattern, line.strip(), re.IGNORECASE):
                    should_skip = True
                    break

            if should_skip:
                continue

            # 移除内联模式
            cleaned_line = line
            for pattern in cls.INLINE_PATTERNS:
                cleaned_line = re.sub(pattern, '', cleaned_line)

            # 清理后如果行为空或只有空白，跳过
            if not cleaned_line.strip():
                # 但保留段落间的空行
                if filtered_lines and filtered_lines[-1].strip():
                    filtered_lines.append('')
                continue

            # 添加清理后的行
            filtered_lines.append(cleaned_line)

        # 移除开头和结尾的空行
        while filtered_lines and not filtered_lines[0].strip():
            filtered_lines.pop(0)
        while filtered_lines and not filtered_lines[-1].strip():
            filtered_lines.pop()

        return '\n'.join(filtered_lines)

    @classmethod
    def fix_title_numbering(cls, content: str) -> str:
        """
        修复标题序号问题

        Args:
            content: 内容文本

        Returns:
            修复后的内容
        """
        if not content:
            return content

        result = content
        for pattern, replacement in cls.TITLE_FIX_PATTERNS:
            result = re.sub(pattern, replacement, result, flags=re.MULTILINE)

        return result

    @classmethod
    def strip_markdown(cls, content: str) -> str:
        """
        清除文本中的所有Markdown格式，返回纯文本
        用于开题报告等需要写入Word模板的场景
        """
        if not content:
            return content

        result = content

        # 1. 去除加粗 **text** 或 __text__
        result = re.sub(r'\*\*(.+?)\*\*', r'\1', result)
        result = re.sub(r'__(.+?)__', r'\1', result)

        # 2. 去除斜体 *text* 或 _text_（注意不要误删单独的*）
        result = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'\1', result)

        # 3. 去除转义的星号 \*\*text\*\*
        result = re.sub(r'\\\*\\\*(.+?)\\\*\\\*', r'\1', result)
        result = result.replace('\\*\\*', '')
        result = result.replace('\\*', '')

        # 4. 去除标题标记 # ## ### 等（包括不带空格的情况如 #绪论）
        result = re.sub(r'^#{1,6}\s*', '', result, flags=re.MULTILINE)

        # 5. 去除行内代码 `code`
        result = re.sub(r'`([^`]+)`', r'\1', result)

        # 6. 去除链接 [text](url) → text
        result = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', result)

        # 7. 去除列表标记 - 或 * 开头
        result = re.sub(r'^[\s]*[-*+]\s+', '', result, flags=re.MULTILINE)

        # 8. 去除引用标记 >
        result = re.sub(r'^>\s?', '', result, flags=re.MULTILINE)

        # 9. 去除多余空行
        result = re.sub(r'\n{3,}', '\n\n', result)

        return result.strip()

    @classmethod
    def clean_for_proposal(cls, content: str) -> str:
        """
        专门为开题报告内容做清洗：去除markdown + deep_clean
        """
        if not content:
            return content
        result = cls.strip_markdown(content)
        result = cls.deep_clean(result)
        return result

    @classmethod
    def deep_clean(
        cls,
        content: str,
        humanize: bool = True,
        humanize_intensity: str = "medium"
    ) -> str:
        """
        深度清洗内容，用于最终论文输出

        执行顺序：
        1. 移除分析块（从"分析"到正文开始）
        2. 基础内容过滤
        3. 标题序号修复
        4. 【新增】AI 写作去痕（Humanizer）
        5. 多余空行压缩
        6. 首尾空白清理

        Args:
            content: 原始内容
            humanize: 是否启用 AI 写作去痕（默认 True）
            humanize_intensity: 去痕强度 ("light" / "medium" / "strong")

        Returns:
            深度清洗后的纯净内容
        """
        if not content:
            return content

        # Step 0: 预处理 - 移除明显的分析块
        result = cls._remove_analysis_blocks(content)

        # Step 1: 基础过滤
        result = cls.filter_content(result)

        # Step 2: 修复标题序号
        result = cls.fix_title_numbering(result)

        # Step 3: AI 写作去痕（Humanizer）
        if humanize:
            Humanizer = _get_humanizer()
            if Humanizer:
                result = Humanizer.humanize(
                    result,
                    intensity=humanize_intensity,
                    preserve_academic=True  # 保留学术规范表达
                )

        # Step 4: 压缩多余空行（连续3个以上空行变成2个）
        result = re.sub(r'\n{3,}', '\n\n', result)

        # Step 5: 清理首尾空白
        result = result.strip()

        return result

    @classmethod
    def humanize_content(
        cls,
        content: str,
        intensity: str = "medium"
    ) -> str:
        """
        单独对内容进行 AI 写作去痕处理

        Args:
            content: 待处理内容
            intensity: 处理强度 ("light" / "medium" / "strong")
                - light: 仅替换最明显的 AI 词汇
                - medium: 替换 AI 词汇 + 简化表达（推荐）
                - strong: 全面处理（可能影响学术性）

        Returns:
            人性化处理后的内容
        """
        if not content:
            return content

        Humanizer = _get_humanizer()
        if Humanizer:
            return Humanizer.humanize(
                content,
                intensity=intensity,
                preserve_academic=True
            )
        return content

    @classmethod
    def get_ai_score(cls, content: str) -> tuple:
        """
        检测文本的 AI 痕迹分数

        Args:
            content: 待检测文本

        Returns:
            (分数, 问题列表)
            分数范围 0-100，越低越好（越像人类写作）
        """
        if not content:
            return 0, []

        Humanizer = _get_humanizer()
        if Humanizer:
            return Humanizer.get_ai_score(content)
        return 0, ["Humanizer 模块不可用"]

    @classmethod
    def _remove_analysis_blocks(cls, content: str) -> str:
        """
        移除完整的分析块

        分析块特征：
        - 以"分析"或"## Analysis"开头
        - 包含"任务"、"技术要点"、"风险"等关键词
        - 以正文标题或长段落结束
        """
        if not content:
            return content

        lines = content.split('\n')
        result_lines = []
        in_analysis = False
        analysis_keywords = ['任务', '技术要点', '风险', '本小姐', '小笨蛋',
                            '才不是', '好了，', 'Task', 'Tech', 'Risk',
                            '要点', '字数：', '结构：', '人格化处理',
                            '规避项', '禁止第一人称', '禁用表述',
                            '逻辑脉络', '纯文本生成']

        for i, line in enumerate(lines):
            stripped = line.strip()

            # 检测分析块开始
            if stripped == '分析' or re.match(r'^##\s*Analysis', stripped) or re.match(r'^分析\s+[\(（\*]', stripped):
                in_analysis = True
                continue

            if in_analysis:
                # 检测分析块结束条件
                # 1. 遇到论文正文标题
                if re.match(r'^[一二三四五六七八九十]+[、．.]', stripped):
                    in_analysis = False
                    result_lines.append(line)
                    continue
                elif re.match(r'^（[一二三四五六七八九十]+）', stripped):
                    in_analysis = False
                    result_lines.append(line)
                    continue
                # 2. 遇到长正文段落（不含分析关键词）
                elif len(stripped) > 80 and not any(kw in stripped for kw in analysis_keywords):
                    in_analysis = False
                    result_lines.append(line)
                    continue
                # 3. 跳过分析块内容
                continue

            result_lines.append(line)

        return '\n'.join(result_lines)
