"""
论文写作风格锚点与风格 lint。

目标：
1. 把“像 AI 写的”问题转成可检验规则。
2. 用通过范文抽取锚点，约束段落长度、连接词密度和标题结构。
3. 允许先做确定性修正，再给模型二次润色。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Any, Dict, Iterable, List, Set, Tuple
import math
import re
import subprocess

from .docx_parser import quick_parse_docx
from .content_filter import ContentFilter
from .optional_features import detect_optional_features
from .academic_content_polisher import polish_thesis_content


TRANSITION_WORDS = [
    "首先",
    "其次",
    "再次",
    "最后",
    "综上所述",
    "值得注意的是",
    "需要指出的是",
    "另外",
    "此外",
    "与此同时",
    "总体而言",
    "总体来看",
]

AI_REDLINE_PHRASES = [
    "以下内容围绕",
    "本节概括本文的主要研究内容，说明全文的分析重点。",
    "本章对全文的主要研究结论进行归纳总结。",
    "围绕数字政府建设背景下县域政务服务效能提升这一主题，本文先交代选题背景、研究意义与研究思路，再说明全文的分析路径。",
    "为便于后文分析，本章先界定数字政府、政务服务效能和县域政务服务等概念，再说明文章所依据的理论基础和分析框架。",
    "本章把富川瑶族自治县政务服务体系放在数字政府建设进程中观察，先说明区域背景，再梳理当前运行状态及其阶段性变化。",
    "在现状梳理之后，本文进一步把富川瑶族自治县政务服务效能提升中的突出矛盾拆开分析，分别讨论问题表现及其形成原因。",
]

AI_REDLINE_PATTERNS: List[Tuple[str, str]] = [
    (
        r"^(以下内容围绕|本节概括本文的主要研究内容|本章对全文的主要研究结论进行归纳总结)",
        "检测到标题下自动生成的占位导语，必须替换为针对研究对象的实质论述。",
    ),
    (
        r"围绕.+?(本文|本章|本节).{0,12}(先|再).{0,24}(交代|说明|梳理|分析路径|展开)",
        "检测到“围绕……本文先……”式模板导语。",
    ),
    (
        r"为便于后文分析",
        "检测到“为便于后文分析”式桥接句。",
    ),
    (
        r"本章把.+?放在.+?观察",
        "检测到“本章把……放在……观察”式模板导语。",
    ),
    (
        r"在现状梳理之后",
        "检测到“在现状梳理之后”式桥接句。",
    ),
    (
        r"^(本文|本章|本节)按照.+?(逻辑|思路).{0,12}(推进|展开)",
        "检测到章节开头直接解释写作流程，正文进入过慢。",
    ),
]

META_NARRATION_OPENING_PATTERNS: List[Tuple[str, str]] = [
    (
        r"^(本文|本章|本节).{0,18}(交代|说明|梳理|介绍|分析路径|研究思路|展开分析|展开讨论)",
        "章首或节首使用元说明句，缺少直接入题。",
    ),
    (
        r"^(本文|本章|本节).{0,18}(先|再).{0,24}(界定|说明|梳理|交代)",
        "章首或节首先解释写法，未直接落到研究对象。",
    ),
    (
        r"^(本文|本章|本节)按照.+?(逻辑|思路).{0,12}(推进|展开)",
        "章首直接说明写作流程，缺少具体论述对象。",
    ),
]

PARAGRAPH_BREAK_CUES = (
    "从研究背景看",
    "进一步看",
    "从实践层面看",
    "在此之外",
    "首先",
    "其次",
    "再次",
    "最后",
    "第一",
    "第二",
    "第三",
    "第四",
    "一是",
    "二是",
    "三是",
    "四是",
)

FILLER_PHRASES = [
    "值得注意的是",
    "需要指出的是",
    "总的来说",
    "总体而言",
    "总体来看",
    "在此基础上",
    "从某种意义上说",
]

EMPTY_CLAIMS = [
    "具有重要意义",
    "具有现实意义",
    "具有理论意义",
    "具有实践意义",
    "提供参考",
    "提供借鉴",
    "有助于提升",
]

PROBE_DRAFT_PHRASES = [
    "用于验证",
    "文档校验",
    "规则包",
    "为了满足文档校验",
    "样本内容",
    "排版验证",
    "格式探针",
    "structured English abstract sample",
    "final document verification",
    "formatting requirements",
    "format probe",
    "rule pack",
    "sample content",
]

PROTECTED_PHRASE_STRIP_TOKENS = [
    "——",
    "以",
    "为例",
    "背景下",
    "实证研究",
    "应用研究",
    "实践逻辑研究",
    "个案考察",
    "理论基础",
    "现状与存在的问题",
    "对策建议",
    "结论与展望",
    "产品",
    "研究",
    "的",
]

TERM_LIKE_BLOCKLIST = [
    "本文",
    "本研究",
    "研究表明",
    "研究认为",
    "研究发现",
    "有助于",
    "具有",
    "首先",
    "其次",
    "再次",
    "最后",
    "综上所述",
]

TERM_LIKE_PARTICLES = set("的了和及与在对将把从由为以其而所就但且又于")

REPETITION_EDGE_PARTICLES = "的了和及与在对将把从由为以其而所就但且又于"

TECHNICAL_REPETITION_MARKERS = {
    "冷水机组",
    "风冷",
    "水冷",
    "逐时冷",
    "冷负荷",
    "热负荷",
    "风机盘管",
    "新风",
    "风管",
    "水管",
    "水力",
    "气流组织",
    "软件制作",
    "功能房间",
    "计算时",
    "风量",
    "表达式",
    "潮州智",
}


@dataclass
class StyleAnchor:
    """从范文中抽取的写作锚点。"""

    source_path: str = ""
    average_paragraph_length: float = 0.0
    paragraph_length_p90: float = 0.0
    average_sentence_count: float = 0.0
    heading_level_counts: Dict[int, int] = field(default_factory=dict)
    transition_frequency: Dict[str, int] = field(default_factory=dict)
    banned_phrases: List[str] = field(default_factory=list)


@dataclass
class StyleLintIssue:
    """风格 lint 问题。"""

    issue_type: str
    severity: str
    message: str
    evidence: str = ""


@dataclass
class StyleLintReport:
    """风格 lint 报告。"""

    passed: bool
    issue_count: int
    issues: List[StyleLintIssue] = field(default_factory=list)
    metrics: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "passed": self.passed,
            "issue_count": self.issue_count,
            "issues": [
                {
                    "issue_type": item.issue_type,
                    "severity": item.severity,
                    "message": item.message,
                    "evidence": item.evidence,
                }
                for item in self.issues
            ],
            "metrics": self.metrics,
        }


def _split_paragraphs(text: str) -> List[str]:
    blocks = re.split(r"\n\s*\n", str(text or "").strip())
    return [block.strip() for block in blocks if block.strip()]


def _sentence_count(text: str) -> int:
    segments = [item for item in re.split(r"[。！？；!?;]+", str(text or "")) if item.strip()]
    return max(len(segments), 1)


def _extract_ngrams(text: str, size: int = 4) -> List[str]:
    compact = re.sub(r"\s+", "", str(text or ""))
    if len(compact) < size:
        return []
    return [compact[index:index + size] for index in range(0, len(compact) - size + 1)]


def _normalize_phrase(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).strip()


def _normalize_repetition_candidate(text: str) -> str:
    candidate = _normalize_phrase(text)
    candidate = re.sub(r"^[^A-Za-z0-9\u4e00-\u9fff]+", "", candidate)
    candidate = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+$", "", candidate)
    candidate = candidate.strip(REPETITION_EDGE_PARTICLES)
    return candidate


def _build_protected_phrases(phrases: Iterable[str] | None) -> Set[str]:
    protected: Set[str] = set()
    for phrase in phrases or []:
        normalized = _normalize_phrase(phrase)
        if len(normalized) < 4:
            continue
        protected.add(normalized)
        dense_variant = normalized
        for token in PROTECTED_PHRASE_STRIP_TOKENS:
            dense_variant = dense_variant.replace(token, "")
        for candidate in {normalized, dense_variant}:
            if len(candidate) < 4:
                continue
            protected.add(candidate)
            max_size = min(len(candidate), 12)
            for size in range(6, max_size + 1):
                for index in range(0, len(candidate) - size + 1):
                    protected.add(candidate[index:index + size])
    return protected


def _is_protected_repetition(phrase: str, protected_phrases: Set[str]) -> bool:
    normalized_phrase = _normalize_repetition_candidate(phrase)
    if not normalized_phrase or not protected_phrases:
        return False
    for protected in protected_phrases:
        if normalized_phrase in protected or protected in normalized_phrase:
            return True
    return False


def _is_term_like_phrase(phrase: str) -> bool:
    candidate = _normalize_repetition_candidate(phrase)
    if len(candidate) < 4 or len(candidate) > 12:
        return False
    if not re.fullmatch(r"[A-Za-z0-9\u4e00-\u9fff]+", candidate):
        return False
    if any(marker in candidate for marker in TERM_LIKE_BLOCKLIST):
        return False
    # 学术标题或案例表述中的“……制度基础”“……而言”属于必要术语或语境，
    # 不能仅因在标题、目录和正文中同时出现就误判为模板化重复。
    if candidate.endswith(("制度基础", "而言")) or "管护的制度" in candidate or "经营主体" in candidate:
        return True
    if any(char in TERM_LIKE_PARTICLES for char in candidate):
        return False
    return True


def _should_skip_repetition_phrase(phrase: str, protected_phrases: Set[str]) -> bool:
    candidate = _normalize_repetition_candidate(phrase)
    if not candidate:
        return True
    raw_phrase = str(phrase or "")
    if re.search(r"[∂ρτξφΔδ℃=+\-*/()（）]", raw_phrase):
        return True
    if re.search(r"[^A-Za-z0-9\u4e00-\u9fff]", candidate):
        return True
    if re.search(r"\d", candidate) and re.search(r"[A-Za-z]", candidate):
        return True
    if re.search(r"[∂ρτξφΔδ℃]", candidate) or re.search(r"\d", candidate):
        return True
    if any(marker in candidate for marker in TECHNICAL_REPETITION_MARKERS):
        return True
    return _is_protected_repetition(phrase, protected_phrases) or _is_term_like_phrase(phrase)


def _split_sentences(text: str) -> List[str]:
    sentences = [
        item.strip()
        for item in re.split(r"(?<=[。！？；!?;])", str(text or ""))
        if item.strip()
    ]
    return sentences


def _normalize_sentence_key(sentence: str) -> str:
    value = re.sub(r"[，,。；;：:\s]", "", str(sentence or ""))
    return value.strip()


def _strip_rich_content_markers(text: str) -> str:
    """移除图表占位与引用编号，避免污染论文风格 lint。"""
    result = str(text or "")
    # 标题会在目录、正文以及构建前的内容模型中重复出现；它们不是正文段落，
    # 不应参与段落长度和短语重复计算。
    result = re.sub(r"(?m)^\s*#{1,6}\s*.*$", "", result)
    result = re.sub(r"<!--TABLE_REQ:.*?-->", "\n", result, flags=re.DOTALL)
    result = re.sub(r"<!--FIGURE_REQ:.*?-->", "\n", result, flags=re.DOTALL)
    result = re.sub(r"\[\[(?:FIGURE|TABLE)_\d+\]\]", "\n", result)
    result = re.sub(r"\[(?:\d+(?:[-,，]\d+)*)\]", "", result)
    return result


def _estimate_percentile(values: List[int], percentile: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return float(ordered[rank])


def extract_style_anchor_from_docx(docx_path: str | Path) -> StyleAnchor:
    """从通过范文抽取风格锚点。"""
    parsed = quick_parse_docx(docx_path)
    paragraphs = [
        paragraph.strip()
        for paragraph in parsed.paragraphs
        if paragraph and len(re.sub(r"\s+", "", paragraph)) >= 30
    ]
    paragraph_lengths = [len(re.sub(r"\s+", "", paragraph)) for paragraph in paragraphs]
    sentence_counts = [_sentence_count(paragraph) for paragraph in paragraphs]

    transition_frequency = {
        word: sum(paragraph.count(word) for paragraph in paragraphs)
        for word in TRANSITION_WORDS
    }
    heading_level_counts: Dict[int, int] = {}
    for heading in parsed.headings:
        heading_level_counts[heading.level] = heading_level_counts.get(heading.level, 0) + 1

    return StyleAnchor(
        source_path=str(Path(docx_path).expanduser().resolve()),
        average_paragraph_length=round(mean(paragraph_lengths), 2) if paragraph_lengths else 0.0,
        paragraph_length_p90=round(_estimate_percentile(paragraph_lengths, 0.9), 2),
        average_sentence_count=round(mean(sentence_counts), 2) if sentence_counts else 0.0,
        heading_level_counts=heading_level_counts,
        transition_frequency=transition_frequency,
        banned_phrases=FILLER_PHRASES[:],
    )


def _split_dense_paragraphs(text: str) -> str:
    """按句号和过度模板连接词拆大段。"""
    blocks: List[str] = []
    for block in _split_paragraphs(text):
        current = re.sub(r"\s+", " ", block).strip()
        if len(current) <= 240:
            blocks.append(current)
            continue
        current = re.sub(
            r"(?<=[。；！？])(?=(首先|其次|再次|最后|此外|另外|与此同时|总体而言|总体来看|值得注意的是|需要指出的是|一是|二是|三是|四是))",
            "\n\n",
            current,
        )
        parts = [item.strip() for item in current.split("\n\n") if item.strip()]
        if len(parts) > 1:
            blocks.extend(parts)
            continue

        sentences = [item.strip() for item in re.split(r"(?<=[。；！？])", current) if item.strip()]
        group: List[str] = []
        for sentence in sentences:
            candidate = "".join(group + [sentence])
            if group and len(candidate) > 220:
                blocks.append("".join(group).strip())
                group = [sentence]
            else:
                group.append(sentence)
        if group:
            blocks.append("".join(group).strip())
    return "\n\n".join(blocks)


def _looks_like_heading_line(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    patterns = [
        r"^#{1,6}\s+",
        r"^第[一二三四五六七八九十百千万零〇0-9]+章",
        r"^[一二三四五六七八九十]+、",
        r"^[（(][一二三四五六七八九十0-9]+[）)]",
        r"^\d+(?:\.\d+){0,3}[、.]",
        r"^\[\[(?:FIGURE|TABLE)_\d+\]\]$",
        r"^(绪论|引言|前言|结论|结语|参考文献)$",
    ]
    return any(re.match(pattern, value) for pattern in patterns)


def _restore_semantic_paragraph_breaks(text: str) -> str:
    """
    Humanizer 可能把原有空行压成单换行。
    这里按句末标点、标题和常见段首提示词，把语义上应分段的位置恢复成真正段落。
    """
    normalized_text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized_text:
        return ""

    restored_lines: List[str] = []
    for raw_line in normalized_text.split("\n"):
        line = raw_line.strip()
        if not line:
            if restored_lines and restored_lines[-1] != "":
                restored_lines.append("")
            continue

        if not restored_lines:
            restored_lines.append(line)
            continue

        previous = restored_lines[-1]
        if previous == "":
            restored_lines.append(line)
            continue

        should_break = False
        if _looks_like_heading_line(previous) or _looks_like_heading_line(line):
            should_break = True
        elif previous.endswith(("。", "！", "？", "；", ";")):
            should_break = True
        elif line.startswith(PARAGRAPH_BREAK_CUES):
            should_break = True

        if should_break:
            restored_lines.append("")
        restored_lines.append(line)

    result = "\n".join(restored_lines)
    return re.sub(r"\n{3,}", "\n\n", result).strip()


def _reduce_transition_overuse(text: str) -> str:
    """弱化机械连接词堆叠。"""
    result = str(text or "")
    sequential_replacements = {
        "首先": "从研究背景看",
        "其次": "进一步看",
        "再次": "从实践层面看",
        "最后": "在此之外",
    }
    seen_counts = {key: 0 for key in sequential_replacements}
    for word, replacement in sequential_replacements.items():
        pattern = re.compile(rf"(?m)(^|\n)\s*{re.escape(word)}[，,:：]")

        def _replace(match):
            seen_counts[word] += 1
            if seen_counts[word] == 1:
                return match.group(0)
            prefix = match.group(1)
            return f"{prefix}{replacement}，"

        result = pattern.sub(_replace, result)

    for phrase in FILLER_PHRASES:
        result = re.sub(rf"{re.escape(phrase)}[，,:：]?", "", result)
    return result

def _run_zhlint(text: str) -> List[StyleLintIssue]:
    features = detect_optional_features()
    if not features.zhlint:
        return []
    with NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fp:
        fp.write(str(text or ""))
        temp_path = Path(fp.name)
    try:
        completed = subprocess.run(
            ["zhlint", str(temp_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=30,
        )
        output = (completed.stdout or "") + "\n" + (completed.stderr or "")
        issues: List[StyleLintIssue] = []
        for line in output.splitlines():
            content = line.strip()
            if not content:
                continue
            issues.append(
                StyleLintIssue(
                    issue_type="zhlint",
                    severity="warning",
                    message=f"zhlint 提示：{content}",
                    evidence=content[:160],
                )
            )
        return issues
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass

def _run_language_tool(text: str) -> List[StyleLintIssue]:
    features = detect_optional_features()
    if not features.language_tool_python:
        return []
    try:
        import language_tool_python  # type: ignore
    except Exception:
        return []
    tool = None
    try:
        tool = language_tool_python.LanguageTool("zh-CN")
        matches = tool.check(str(text or ""))
    except Exception:
        return []
    finally:
        try:
            tool.close()
        except Exception:
            pass
    issues: List[StyleLintIssue] = []
    for match in matches[:12]:
        issues.append(
            StyleLintIssue(
                issue_type="language_tool",
                severity="warning",
                message=f"LanguageTool 提示：{match.message}",
                evidence=str(getattr(match, "context", "") or "")[:160],
            )
        )
    return issues


def rewrite_thesis_style(text: str, anchor: StyleAnchor | Dict[str, Any] | None = None) -> str:
    """执行确定性论文风格修正。"""
    anchor = _coerce_anchor(anchor)
    result = str(text or "").strip()
    if not result:
        return result
    result = polish_thesis_content(result).text
    result = _split_dense_paragraphs(result)
    result = _reduce_transition_overuse(result)
    result = ContentFilter.humanize_content(result, intensity="light")
    result = polish_thesis_content(result).text
    result = _restore_semantic_paragraph_breaks(result)
    result = _split_dense_paragraphs(result)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


def lint_thesis_style(
    text: str,
    anchor: StyleAnchor | Dict[str, Any] | None = None,
    protected_phrases: Iterable[str] | None = None,
    required_context_terms: Iterable[str] | None = None,
) -> StyleLintReport:
    """对章节或全文执行风格 lint。"""
    anchor = _coerce_anchor(anchor)
    normalized_text = _strip_rich_content_markers(text).strip()
    paragraphs = _split_paragraphs(normalized_text)
    compact_text = re.sub(r"\s+", "", normalized_text)
    sentences = _split_sentences(normalized_text)
    issues: List[StyleLintIssue] = []
    protected_phrase_set = _build_protected_phrases(protected_phrases)

    probe_hits = [phrase for phrase in PROBE_DRAFT_PHRASES if phrase in normalized_text]
    if probe_hits:
        issues.append(
            StyleLintIssue(
                issue_type="probe_draft_content",
                severity="error",
                message="检测到格式探针或测试稿表达，不能作为正式论文正文交付。",
                evidence=", ".join(probe_hits),
            )
        )

    transition_counts = {word: normalized_text.count(word) for word in TRANSITION_WORDS}
    transition_total = sum(transition_counts.values())
    max_allowed_transitions = 4 if not anchor else max(4, int(sum(anchor.transition_frequency.values()) / 6) + 2)
    if transition_total > max_allowed_transitions:
        issues.append(
            StyleLintIssue(
                issue_type="transition_overuse",
                severity="error",
                message=f"连接词堆叠过多，当前 {transition_total} 次，建议不超过 {max_allowed_transitions} 次。",
                evidence=", ".join(f"{key}:{value}" for key, value in transition_counts.items() if value),
            )
        )

    redline_hits: List[str] = []
    for phrase in AI_REDLINE_PHRASES:
        if phrase and phrase in normalized_text:
            redline_hits.append(phrase)
    for pattern, message in AI_REDLINE_PATTERNS:
        match = re.search(pattern, normalized_text)
        if not match:
            continue
        evidence = match.group(0).strip()
        issues.append(
            StyleLintIssue(
                issue_type="ai_redline_phrase",
                severity="error",
                message=message,
                evidence=evidence[:120],
            )
        )
        redline_hits.append(evidence)

    first_paragraph = paragraphs[0] if paragraphs else ""
    if first_paragraph:
        for pattern, message in META_NARRATION_OPENING_PATTERNS:
            match = re.search(pattern, first_paragraph)
            if not match:
                continue
            issues.append(
                StyleLintIssue(
                    issue_type="meta_narration_opening",
                    severity="error",
                    message=message,
                    evidence=match.group(0)[:120],
                )
            )
            redline_hits.append(match.group(0))
            break

    repeated_phrases: Dict[str, int] = {}
    for ngram in _extract_ngrams(compact_text, size=6):
        repeated_phrases[ngram] = repeated_phrases.get(ngram, 0) + 1
    ignored_repeated = sorted(
        [
            (phrase, count)
            for phrase, count in repeated_phrases.items()
            if count >= 3
            and len(set(phrase)) > 2
            and _should_skip_repetition_phrase(phrase, protected_phrase_set)
        ],
        key=lambda item: item[1],
        reverse=True,
    )[:5]
    top_repeated = sorted(
        [
            (phrase, count)
            for phrase, count in repeated_phrases.items()
            if count >= 3
            and len(set(phrase)) > 2
            and not _should_skip_repetition_phrase(phrase, protected_phrase_set)
        ],
        key=lambda item: item[1],
        reverse=True,
    )[:5]
    if top_repeated:
        issues.append(
            StyleLintIssue(
                issue_type="repetition",
                severity="error",
                message="检测到重复短语，说明叙述存在模板化倾向。",
                evidence="; ".join(f"{phrase}:{count}" for phrase, count in top_repeated),
            )
        )

    duplicate_sentences: Dict[str, int] = {}
    sentence_examples: Dict[str, str] = {}
    for sentence in sentences:
        normalized_sentence = _normalize_sentence_key(sentence)
        if len(normalized_sentence) < 14:
            continue
        duplicate_sentences[normalized_sentence] = duplicate_sentences.get(normalized_sentence, 0) + 1
        sentence_examples.setdefault(normalized_sentence, sentence)
    repeated_sentences = [
        (sentence_examples[key], count)
        for key, count in duplicate_sentences.items()
        if count >= 2
    ]
    if repeated_sentences:
        repeated_sentences.sort(key=lambda item: item[1], reverse=True)
        issues.append(
            StyleLintIssue(
                issue_type="duplicate_assertion",
                severity="error",
                message="检测到重复论断或重复句式，容易呈现明显的模板化写作痕迹。",
                evidence="; ".join(
                    f"{sentence[:40]}:{count}"
                    for sentence, count in repeated_sentences[:3]
                ),
            )
        )

    # 连续大量短段会把对策或分析拆成清单式碎片，明显降低论文可读性。
    # 标题块不参与统计；偶尔的短段允许存在，仅在形成连续碎片时阻断。
    short_streak = 0
    fragmented_runs: List[int] = []
    for paragraph in paragraphs + [""]:
        compact_paragraph = re.sub(r"\s+", "", paragraph)
        if compact_paragraph.startswith("#"):
            compact_paragraph = ""
        if compact_paragraph and len(compact_paragraph) <= 90:
            short_streak += 1
            continue
        if short_streak >= 8:
            fragmented_runs.append(short_streak)
        short_streak = 0
    if fragmented_runs:
        issues.append(
            StyleLintIssue(
                issue_type="fragmented_paragraphs",
                severity="error",
                message="检测到连续碎片化短段，请合并为围绕同一论点的完整分析段。",
                evidence="连续短段数量：" + ", ".join(str(item) for item in fragmented_runs[:3]),
            )
        )

    anchor_limit = int(anchor.paragraph_length_p90 or 260) if anchor else 260
    overlong_examples = [paragraph[:100] for paragraph in paragraphs if len(re.sub(r"\s+", "", paragraph)) > max(anchor_limit, 260)]
    if overlong_examples:
        issues.append(
            StyleLintIssue(
                issue_type="overlong_paragraph",
                severity="error",
                message=f"存在过长段落，超过锚点建议上限 {max(anchor_limit, 260)} 字。",
                evidence=" | ".join(overlong_examples[:3]),
            )
        )

    for phrase in EMPTY_CLAIMS:
        count = normalized_text.count(phrase)
        if count >= 2:
            issues.append(
                StyleLintIssue(
                    issue_type="empty_claim",
                    severity="warning",
                    message=f"空泛表述“{phrase}”出现 {count} 次，建议补充具体对象、机制或证据。",
                    evidence=phrase,
                )
            )

    consecutive_empty_claims: List[str] = []
    streak: List[str] = []
    for sentence in sentences:
        if any(phrase in sentence for phrase in EMPTY_CLAIMS):
            streak.append(sentence)
            if len(streak) >= 2:
                consecutive_empty_claims = streak[:2]
                break
        else:
            streak = []
    if consecutive_empty_claims:
        issues.append(
            StyleLintIssue(
                issue_type="empty_claim_cluster",
                severity="error",
                message="检测到连续空泛结论句，缺少具体对象、机制或证据支撑。",
                evidence=" | ".join(sentence[:60] for sentence in consecutive_empty_claims),
            )
        )

    required_terms = [str(item or "").strip() for item in (required_context_terms or []) if str(item or "").strip()]
    if required_terms:
        substantive_paragraphs = [
            paragraph
            for paragraph in paragraphs
            if len(re.sub(r"\s+", "", paragraph)) >= 50
        ]
        if substantive_paragraphs and not any(
            any(term in paragraph for term in required_terms)
            for paragraph in substantive_paragraphs
        ):
            issues.append(
                StyleLintIssue(
                    issue_type="case_grounding_missing",
                    severity="error",
                    message="章节内容没有落到指定案例对象，存在泛化写作倾向。",
                    evidence="；".join(required_terms[:5]),
                )
            )

    issues.extend(_run_zhlint(normalized_text))
    issues.extend(_run_language_tool(normalized_text))

    paragraph_lengths = [len(re.sub(r"\s+", "", paragraph)) for paragraph in paragraphs]
    features = detect_optional_features()
    metrics = {
        "paragraph_count": len(paragraphs),
        "average_paragraph_length": round(mean(paragraph_lengths), 2) if paragraph_lengths else 0.0,
        "transition_counts": transition_counts,
        "anchor_source": anchor.source_path if anchor else "",
        "anchor_average_paragraph_length": anchor.average_paragraph_length if anchor else 0.0,
        "protected_phrases": sorted(protected_phrase_set),
        "required_context_terms": required_terms,
        "redline_hits": redline_hits,
        "ignored_term_like_repetitions": [
            {"phrase": phrase, "count": count}
            for phrase, count in ignored_repeated
        ],
        "external_linters": {
            "zhlint": features.zhlint,
            "language_tool_python": features.language_tool_python,
        },
    }
    passed = not any(item.severity == "error" for item in issues)
    return StyleLintReport(
        passed=passed,
        issue_count=len(issues),
        issues=issues,
        metrics=metrics,
    )


def build_style_anchor_from_paths(paths: Iterable[str | Path]) -> StyleAnchor | None:
    """从多个锚点文档综合抽取风格基线。"""
    anchors = [
        extract_style_anchor_from_docx(path)
        for path in paths or []
        if str(path or "").strip() and Path(path).expanduser().exists()
    ]
    if not anchors:
        return None

    merged_transition: Dict[str, int] = {}
    merged_heading_counts: Dict[int, int] = {}
    for anchor in anchors:
        for key, value in anchor.transition_frequency.items():
            merged_transition[key] = merged_transition.get(key, 0) + value
        for key, value in anchor.heading_level_counts.items():
            merged_heading_counts[key] = merged_heading_counts.get(key, 0) + value

    return StyleAnchor(
        source_path=";".join(anchor.source_path for anchor in anchors),
        average_paragraph_length=round(mean([anchor.average_paragraph_length for anchor in anchors]), 2),
        paragraph_length_p90=round(mean([anchor.paragraph_length_p90 for anchor in anchors]), 2),
        average_sentence_count=round(mean([anchor.average_sentence_count for anchor in anchors]), 2),
        heading_level_counts=merged_heading_counts,
        transition_frequency=merged_transition,
        banned_phrases=FILLER_PHRASES[:],
    )

def _coerce_anchor(anchor: StyleAnchor | Dict[str, Any] | None) -> StyleAnchor | None:
    if anchor is None or isinstance(anchor, StyleAnchor):
        return anchor
    if isinstance(anchor, dict):
        return StyleAnchor(
            source_path=str(anchor.get("source_path", "") or anchor.get("source", "")),
            average_paragraph_length=float(anchor.get("average_paragraph_length", 0.0) or 0.0),
            paragraph_length_p90=float(anchor.get("paragraph_length_p90", 0.0) or 0.0),
            average_sentence_count=float(anchor.get("average_sentence_count", 0.0) or 0.0),
            heading_level_counts=dict(anchor.get("heading_level_counts", {}) or {}),
            transition_frequency=dict(anchor.get("transition_frequency", {}) or {}),
            banned_phrases=list(anchor.get("banned_phrases", []) or []),
        )
    return None
