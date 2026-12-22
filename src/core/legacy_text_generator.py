# -*- coding: utf-8 -*-
"""旧命令行文本生成兼容层。

ChatGPT/Codex 桌面论文工作流不调用本模块生成正文；当前聊天负责内容，
项目的确定性模块负责 Word 构建和验收。本文件只为历史命令行入口保留
最小接口，不能作为正式论文的生成或交付依据。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .content_filter import ContentFilter
from .topic_region_policy import (
    GUANGXI_CASE_REGION_POOL,
    build_region_balanced_fallback_topics,
    repair_or_rebuild_topics,
)


def _validate_model_name(model: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._:-]+", str(model or "").strip()))


class ClaudeClient:
    """最小可用的 Claude CLI 客户端。"""

    def __init__(
        self,
        use_cli: bool = True,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.use_cli = use_cli
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self.base_url = base_url or os.getenv("ANTHROPIC_BASE_URL", "")
        self.model = model or os.getenv("CLAUDE_MODEL", "")
        self._cli_cmd = shutil.which("claude") or shutil.which("claude.cmd") or "claude"

    def _get_cli_env(self) -> dict:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        filter_content: bool = True,
    ) -> str:
        if not self.use_cli:
            raise RuntimeError("当前仅保留 Claude CLI 方式")

        full_prompt = prompt
        if system_prompt:
            full_prompt = f"系统要求：\n{system_prompt}\n\n用户请求：\n{prompt}"

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as fp:
            fp.write(full_prompt)
            prompt_path = fp.name

        try:
            cmd = f'type "{prompt_path}" | "{self._cli_cmd}" -p'
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=300,
                shell=True,
                env=self._get_cli_env(),
            )
            text = result.stdout.decode("utf-8", errors="ignore").strip()
            if not text:
                text = result.stderr.decode("utf-8", errors="ignore").strip()
            if not text:
                raise RuntimeError("Claude CLI 返回空内容")
            if filter_content:
                text = ContentFilter.filter_content(text)
                text = ContentFilter.fix_title_numbering(text)
            return text
        finally:
            try:
                os.unlink(prompt_path)
            except OSError:
                pass


class ThesisGenerator:
    """项目当前流程所需的最小生成器实现。"""

    GUANGXI_REGIONS = GUANGXI_CASE_REGION_POOL
    POLICY_HOTSPOTS = [
        "乡村振兴", "基层治理", "数字政府", "文旅融合", "产教融合", "共同富裕",
    ]

    def __init__(self, client: Optional[Any] = None) -> None:
        self.client = client or ClaudeClient()

    def generate_topics(
        self,
        major: str,
        direction: str = "",
        count: int = 5,
        exclude_topics: Optional[List[str]] = None,
    ) -> List[str]:
        hint_text = direction or ""
        prompt = (
            f"请为{major}专业生成{count}个适合国家开放大学本科毕业论文的选题。\n"
            f"研究方向：{direction or '未指定'}\n"
            "要求：\n"
            "1. 题目必须采用“具体政策/治理场景 + 明确研究问题——以广西真实县/区/县级市或其具体对象为例”的结构，优先写明地级市+县区，例如“以南宁市隆安县为例”。\n"
            "2. 未指定地区时，应在广西不同地市中轮换，不要默认集中在同一地区。\n"
            "3. 学校、分校、学习中心信息只用于封面学籍，不得作为论文案例地区依据。\n"
            "4. 若用户明确指定某个广西地区，则严格围绕该地区生成。\n"
            "5. 不得使用“桂平市三网合一基层治理效能提升”“贵港市身边政务大厅建设成效与优化”“某区政务服务中心效能提升”等城市范围或泛化机构模板。\n"
            "6. 若专业为护理学/护理/护理专业，必须采用“真实医院或妇幼保健院 + 健康教育、宣教、培训、操作规范、服务流程、随访提醒或出院指导”的小切口；没有用户提供的合法原始资料时，禁止疗效、干预效果、随机对照、满意度、生活质量、影响因素、风险预测、临床路径、并发症和效果评价。\n"
            "7. 每行一个题目；不要解释。"
        )
        try:
            raw = self.client.generate(prompt, filter_content=False)
            topics = self._parse_topics(raw, count)
            if topics:
                return repair_or_rebuild_topics(
                    topics=topics,
                    major=major,
                    count=count,
                    hint_text=hint_text,
                    exclude_topics=exclude_topics,
                )
        except Exception as exc:
            print(f"[WARN] AI 选题失败，使用本地兜底: {exc}")
        return self._generate_topics_fallback(
            major,
            count,
            hint_text=hint_text,
            exclude_topics=exclude_topics,
        )

    def _parse_topics(self, raw: str, count: int) -> List[str]:
        topics: List[str] = []
        for line in (raw or "").splitlines():
            text = re.sub(r"^\s*[-*\d.、\]]+\s*", "", line).strip()
            if len(text) < 8:
                continue
            if text not in topics:
                topics.append(text)
            if len(topics) >= count:
                break
        return topics

    def _generate_topics_fallback(
        self,
        major: str,
        count: int,
        *,
        hint_text: str = "",
        exclude_topics: Optional[Sequence[str]] = None,
    ) -> List[str]:
        return build_region_balanced_fallback_topics(
            major=major,
            count=count,
            hint_text=hint_text,
            exclude_topics=exclude_topics,
        )

    def generate_outline(self, topic: str, major: str, requirements: str = "") -> str:
        if "行政管理" in major:
            structure = (
                "行政管理论文默认使用七章逻辑链：一、绪论；二、制度基础、概念界定与理论框架；"
                "三、案例运行现状；四、案例治理中的主要问题；五、主要问题的成因分析；"
                "六、协同治理的完善路径；七、结论。第二章必须有独立理论二级标题，"
                "第三章只写可核验运行场景，第四章只列问题，第五章只解释成因；"
                "除非附加要求明确说明指导教师已确认合并，否则不得把现状、问题、成因合并在同一一级章节。"
            )
        else:
            structure = "其他专业按材料和学校规则确定章节数量；不得为了凑章数套用行政管理结构。"
        prompt = (
            f"请为论文《{topic}》生成本科论文大纲。\n"
            f"专业：{major}\n"
            f"附加要求：{requirements or '无'}\n"
            f"结构要求：{structure}\n"
            "直接输出大纲，包含一级标题和每章2-4个贴合题目的二级标题。"
        )
        return self.client.generate(prompt)

    def generate_section(
        self,
        section_title: str,
        topic: str,
        major: str,
        outline: str = "",
        chapter_requirements: str = "",
        previous_sections: Optional[List[dict]] = None,
        references: Optional[List[str]] = None,
        reference_details: Optional[List[dict]] = None,
        proposal_context: str = "",
        context_package: Optional[Dict[str, Any]] = None,
        reference_pool: Optional[Sequence[Any]] = None,
        style_anchor: Optional[Dict[str, Any]] = None,
        target_word_count: int = 1500,
    ) -> str:
        reference_pool_lines: List[str] = []
        for item in reference_pool or []:
            cite_id = getattr(item, "cite_id", None) or (item.get("cite_id", "") if isinstance(item, dict) else "")
            title = getattr(item, "title", None) or (item.get("title", "") if isinstance(item, dict) else "")
            authors = getattr(item, "authors", None) or (item.get("authors", "") if isinstance(item, dict) else "")
            year = getattr(item, "year", None) or (item.get("year", "") if isinstance(item, dict) else "")
            journal = getattr(item, "journal", None) or (item.get("journal", "") if isinstance(item, dict) else "")
            snippet = getattr(item, "abstract_snippet", None) or (item.get("abstract_snippet", "") if isinstance(item, dict) else "")
            if cite_id and title:
                reference_pool_lines.append(
                    f"- {cite_id}: {title} | {authors} | {journal} | {year}\n"
                    f"  摘要线索：{str(snippet)[:180]}"
                )

        previous_section_lines = []
        for item in previous_sections or []:
            title = str(item.get("title", "") or "").strip()
            summary = str(item.get("summary", "") or item.get("content", "") or "").strip()
            if title and summary:
                previous_section_lines.append(f"- {title}：{summary[:220]}")

        style_constraints: List[str] = []
        if style_anchor:
            if style_anchor.get("average_paragraph_length"):
                style_constraints.append(
                    f"参考段落平均长度约 {style_anchor['average_paragraph_length']} 字。"
                )
            if style_anchor.get("paragraph_length_p90"):
                style_constraints.append(
                    f"单段尽量控制在 {style_anchor['paragraph_length_p90']} 字以内。"
                )
            banned_phrases = style_anchor.get("banned_phrases", []) or []
            if banned_phrases:
                style_constraints.append(
                    "减少套话：" + "、".join(str(item) for item in banned_phrases[:8])
                )

        context_lines = []
        for label, key in [
            ("全局约束", "global_constraints"),
            ("开题摘要", "proposal_summary"),
            ("大纲约束", "outline_constraints"),
            ("当前阶段要求", "current_stage_requirements"),
        ]:
            value = str((context_package or {}).get(key, "") or "").strip()
            if value:
                context_lines.append(f"{label}：\n{value}")

        prompt = (
            f"请撰写论文《{topic}》中的章节《{section_title}》。\n"
            f"专业：{major}\n"
            f"目标字数：约 {int(target_word_count or 1500)} 字。\n\n"
            f"论文大纲：\n{outline[:2500]}\n\n"
            f"章节要求：\n{chapter_requirements or '无'}\n\n"
            f"写作上下文：\n{chr(10).join(context_lines) or '无'}\n\n"
            f"已完成章节摘要：\n{chr(10).join(previous_section_lines) or '无'}\n\n"
            f"风格约束：\n{chr(10).join(style_constraints) or '保持自然学术写作即可。'}\n\n"
            f"可用真实文献池：\n{chr(10).join(reference_pool_lines[:12]) or chr(10).join((references or [])[:10]) or '无'}\n\n"
            "硬性要求：\n"
            "1. 只能依据给定文献池和上下文写作，不得编造未提供的文献、政策数据或案例细节。\n"
            "2. 需要引用文献处，必须在相关句末使用 {cite_001} 这类标记；不要使用其他编号格式。\n"
            "3. 减少“首先、其次、最后、综上所述、值得注意的是、需要指出的是”等模板连接词堆砌。\n"
            "4. 段落要自然分开，不要整章只写成长段；每段只承载一个主论点。\n"
            "5. 直接输出章节正文，不要额外解释写作思路。"
        )
        return self.client.generate(prompt)

    def polish_section(
        self,
        section_title: str,
        draft_text: str,
        *,
        topic: str,
        major: str,
        issues: Optional[List[str]] = None,
        style_anchor: Optional[Dict[str, Any]] = None,
        reference_pool: Optional[Sequence[Any]] = None,
    ) -> str:
        """按论文风格和引用约束对章节做二次润色。"""
        reference_pool_lines: List[str] = []
        for item in reference_pool or []:
            cite_id = getattr(item, "cite_id", None) or (item.get("cite_id", "") if isinstance(item, dict) else "")
            title = getattr(item, "title", None) or (item.get("title", "") if isinstance(item, dict) else "")
            if cite_id and title:
                reference_pool_lines.append(f"- {cite_id}: {title}")

        style_constraints: List[str] = []
        if style_anchor:
            if style_anchor.get("average_paragraph_length"):
                style_constraints.append(
                    f"尽量贴近样本文风，平均段长约 {style_anchor['average_paragraph_length']} 字。"
                )
            banned_phrases = style_anchor.get("banned_phrases", []) or []
            if banned_phrases:
                style_constraints.append(
                    "避免套话：" + "、".join(str(item) for item in banned_phrases[:8])
                )

        prompt = (
            f"请润色论文《{topic}》章节《{section_title}》的草稿。\n"
            f"专业：{major}\n\n"
            f"草稿内容：\n{draft_text[:6000]}\n\n"
            f"待修问题：\n{chr(10).join(issues or []) or '减少模板化表达、增强自然学术叙述。'}\n\n"
            f"风格约束：\n{chr(10).join(style_constraints) or '保持正式、自然、克制的学术写作。'}\n\n"
            f"可用文献池：\n{chr(10).join(reference_pool_lines[:12]) or '无'}\n\n"
            "硬性要求：\n"
            "1. 保留原有事实边界，不得新增未给出的政策数据或案例细节。\n"
            "2. 保留并纠正文中的 {cite_xxx} 标记，不得删除已有真实引用标记。\n"
            "3. 拆分冗长段落，弱化模板连接词，提升段落起承转合的自然度。\n"
            "4. 直接输出润色后的章节正文。"
        )
        return self.client.generate(prompt)

    def generate_abstract(self, thesis_content: str, major: str = "", word_count: int = 300) -> str:
        prompt = (
            f"请根据以下论文内容生成中文摘要，控制在{word_count}字左右。\n"
            f"专业：{major or '未提供'}\n"
            f"正文：\n{thesis_content[:6000]}\n"
            "只输出摘要正文。"
        )
        return self.client.generate(prompt)

    def generate_keywords(self, thesis_content: str, count: int = 5) -> List[str]:
        prompt = (
            f"请从以下论文内容中提取{count}个中文关键词，用分号分隔。\n"
            f"正文：\n{thesis_content[:4000]}"
        )
        raw = self.client.generate(prompt, filter_content=False)
        parts = re.split(r"[；;，,\s]+", raw)
        keywords = [p.strip() for p in parts if 1 < len(p.strip()) <= 12]
        return keywords[:count]

    def generate_references(
        self,
        topic: str,
        major: str,
        count: int = 13,
        strict_chinese: bool = True,
        min_quality: float = 0.4,
    ) -> List[str]:
        print(f"[信息] 开始获取参考文献: {topic}")
        target = count
        client_name = self.client.__class__.__name__

        if client_name == "CodexClient":
            print("[信息] 优先使用 Codex 真实文献检索...")
            refs = self.search_references(topic, major, target)
            if strict_chinese:
                refs = self._validate_chinese_references(refs)
            return self._renumber_refs(refs[:target])

        try:
            from src.core.reference_manager import ReferenceManager
            print("[信息] 使用 ReferenceManager v4.0 聚合补充模式...")
            manager = ReferenceManager(strict_mode=strict_chinese, headless=True)
            results = manager.fetch_chinese_papers(topic, limit=target, mode="auto", major=major)
            refs: List[str] = []
            existing_titles: List[str] = []
            for item in results or []:
                if isinstance(item, dict):
                    if item.get("formatted"):
                        refs.append(item["formatted"])
                    if item.get("title"):
                        existing_titles.append(item["title"])
                elif isinstance(item, str):
                    refs.append(item)
            if strict_chinese:
                refs = self._validate_chinese_references(refs)
            if len(refs) >= target // 2:
                if len(refs) < target:
                    refs.extend(self.search_references(topic, major, target - len(refs), existing_titles=existing_titles))
                return self._renumber_refs(refs[:target])
        except Exception as exc:
            print(f"[WARN] ReferenceManager 路径失败，切换引擎搜索: {exc}")
        return self._fallback_generate_references(topic, major, target, strict_chinese, min_quality)

    def _fallback_generate_references(
        self,
        topic: str,
        major: str,
        count: int,
        strict_chinese: bool,
        min_quality: float,
    ) -> List[str]:
        refs = self.search_references(topic, major, count)
        if strict_chinese:
            refs = self._validate_chinese_references(refs)
        return self._renumber_refs(refs[:count])

    def generate_ai_references(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: Optional[List[str]] = None,
    ) -> List[str]:
        raise RuntimeError(
            "正式论文主流程已禁用 AI 凭空补参考文献，请改用真实检索链路。"
        )

    def search_references(
        self,
        topic: str,
        major: str,
        count: int = 10,
        existing_titles: Optional[List[str]] = None,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        raise RuntimeError(
            "当前生成器不再提供 AI 兜底参考文献，请使用 ReferenceManager 获取真实文献。"
        )

    def _validate_chinese_references(self, refs: List[str]) -> List[str]:
        pattern = re.compile(r"[\u4e00-\u9fff]")
        valid: List[str] = []
        for ref in refs or []:
            if pattern.search(ref):
                valid.append(ref)
        return valid

    def _renumber_refs(self, refs: List[str]) -> List[str]:
        output: List[str] = []
        for idx, ref in enumerate(refs or [], 1):
            if ref.startswith("["):
                output.append(re.sub(r"^\[\d+\]", f"[{idx}]", ref))
            else:
                output.append(f"[{idx}] {ref}")
        return output

    def _is_valid_reference(self, line: str) -> bool:
        if not re.search(r"[\u4e00-\u9fff]", line):
            return False
        if not re.search(r"\[[JDMCN]\]", line):
            return False
        bad_patterns = [r"真实存在", r"请注意", r"仅供参考", r"示例", r"建议"]
        return not any(re.search(p, line) for p in bad_patterns)
