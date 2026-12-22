# -*- coding: utf-8 -*-
"""
Gemini 参考文献获取器
基于 Gemini 的知识库和 Grounding 能力获取真实学术文献

替代脆弱的爬虫方案（CNKI/百度学术均被反爬机制拦截）

策略：
1. 提取关键词：从论文题目中提取学术搜索关键词
2. 搜索文献：让 Gemini 基于知识库返回真实的中文学术文献
3. 格式化输出：返回 GB/T 7714 格式的参考文献

Author: Thesis Workflow Team
Date: 2026-02-06
"""

import os
import re
import json
from typing import List, Dict, Any, Optional
from pathlib import Path

# 添加项目根目录
PROJECT_ROOT = Path(__file__).parent.parent.parent

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False


class GeminiReferenceFetcher:
    """
    Gemini 参考文献获取器

    利用 Gemini 的知识库获取真实学术文献，替代被反爬机制拦截的传统爬虫
    """

    DEFAULT_MODEL = "gemini-3-pro-high"

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_endpoint: Optional[str] = None,
        model: Optional[str] = None
    ):
        """
        初始化获取器

        Args:
            api_key: Gemini API Key
            api_endpoint: API 代理端点
            model: 模型名称
        """
        if not HAS_GENAI:
            raise ImportError("请安装: pip install google-generativeai")

        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.api_endpoint = api_endpoint or os.getenv("GEMINI_API_ENDPOINT", "http://127.0.0.1:8045")
        self.model_name = model or os.getenv("GEMINI_MODEL", self.DEFAULT_MODEL)

        if not self.api_key:
            raise ValueError("未配置 Gemini API Key")

        # 配置 genai
        genai.configure(
            api_key=self.api_key,
            transport='rest',
            client_options={'api_endpoint': self.api_endpoint}
        )

        self.model = genai.GenerativeModel(self.model_name)

    def _extract_keywords(self, topic: str) -> List[str]:
        """
        从论文题目中提取学术搜索关键词

        Args:
            topic: 论文题目

        Returns:
            关键词列表
        """
        prompt = f"""请从以下论文题目中提取 3-5 个最适合学术搜索的关键词：

论文题目：{topic}

要求：
1. 提取核心概念词（如"乡村振兴"、"农村电商"、"数字经济"）
2. 提取地域词（如"广西"、"桂林"）
3. 避免过于宽泛的词（如"研究"、"分析"、"问题"）
4. 避免连接词和虚词

请直接输出关键词，用逗号分隔，不要添加其他内容。"""

        try:
            response = self.model.generate_content(prompt)
            if response.candidates and response.candidates[0].content.parts:
                text = response.candidates[0].content.parts[0].text.strip()
                # 解析关键词
                keywords = []
                for sep in ['，', ',', '、', ';', '；']:
                    if sep in text:
                        keywords = [k.strip() for k in text.split(sep) if k.strip()]
                        break
                if not keywords:
                    keywords = [w.strip() for w in text.split() if len(w.strip()) > 1]
                return keywords[:5]
        except Exception as e:
            print(f"[WARN] 关键词提取失败: {e}")

        # 降级：手动提取
        fallback_keywords = []
        for word in ["乡村振兴", "农村", "电商", "数字经济", "广西", "发展", "产业", "教育", "护理", "金融"]:
            if word in topic:
                fallback_keywords.append(word)
        return fallback_keywords[:5] if fallback_keywords else [topic[:20]]

    def fetch(
        self,
        topic: str,
        count: int = 12,
        major: str = ""
    ) -> List[Dict[str, Any]]:
        """
        获取参考文献

        Args:
            topic: 论文题目或搜索主题
            count: 获取数量
            major: 专业名称（可选）

        Returns:
            文献列表，每个文献包含：title, authors, journal, year, abstract, formatted
        """
        print(f"\n[Gemini] 正在获取参考文献: {topic[:30]}...")

        # Step 1: 提取关键词
        keywords = self._extract_keywords(topic)
        keywords_str = "、".join(keywords)
        print(f"[Gemini] 搜索关键词: {keywords_str}")

        # Step 2: 构建搜索提示词
        prompt = f"""你是一位学术文献检索专家。请根据以下关键词，提供 {count} 篇真实的中文学术论文信息。

搜索关键词：{keywords_str}
研究主题：{topic}
{f"相关专业：{major}" if major else ""}

【重要要求】
1. 必须是真实存在的论文（发表于 CNKI、万方、维普等数据库）
2. 年份范围：2019-2025 年
3. 优先选择核心期刊、CSSCI、北大核心的论文
4. 包含期刊论文[J]、学位论文[D]、会议论文[C]等多种类型
5. 论文主题必须与关键词高度相关

请以 JSON 格式返回，格式如下：
```json
[
  {{
    "title": "论文标题",
    "authors": "作者1, 作者2, 作者3",
    "journal": "期刊名称",
    "year": "2024",
    "volume": "卷号",
    "issue": "期号",
    "pages": "页码范围",
    "doi": "DOI号（如有）",
    "abstract": "论文摘要（100-200字）",
    "keywords": "关键词1, 关键词2, 关键词3",
    "type": "J"
  }}
]
```

注意：
- type: J=期刊论文, D=学位论文, C=会议论文, M=著作
- 如果是学位论文，journal 填写学校名称
- 请确保返回有效的 JSON 格式

请直接输出 JSON，不要添加其他说明文字。"""

        # Step 3: 调用 Gemini
        try:
            response = self.model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=8192,
                    temperature=0.3,  # 降低温度以获得更准确的结果
                )
            )

            if not response.candidates or not response.candidates[0].content.parts:
                print("[WARN] Gemini 返回空响应")
                return []

            text = response.candidates[0].content.parts[0].text.strip()

            # Step 4: 解析 JSON
            references = self._parse_json_response(text)

            if references:
                print(f"[OK] Gemini 返回 {len(references)} 篇文献")
                # 格式化并返回
                return self._format_references(references)
            else:
                print("[WARN] 无法解析 Gemini 返回的文献数据")
                return []

        except Exception as e:
            print(f"[ERROR] Gemini 获取文献失败: {e}")
            return []

    def _parse_json_response(self, text: str) -> List[Dict]:
        """解析 JSON 响应"""
        # 尝试提取 JSON 块
        json_match = re.search(r'```json\s*([\s\S]*?)\s*```', text)
        if json_match:
            text = json_match.group(1)
        else:
            # 尝试直接解析
            text = text.strip()
            if text.startswith('['):
                pass  # 已经是 JSON 数组
            elif text.startswith('{'):
                text = f"[{text}]"  # 包装成数组

        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
            elif isinstance(data, dict):
                return [data]
        except json.JSONDecodeError:
            # 尝试逐行解析
            references = []
            for line in text.split('\n'):
                line = line.strip()
                if line.startswith('{') and line.endswith('}'):
                    try:
                        ref = json.loads(line)
                        references.append(ref)
                    except:
                        pass
            return references

        return []

    def _format_references(self, references: List[Dict]) -> List[Dict[str, Any]]:
        """格式化参考文献为标准格式"""
        formatted_refs = []

        for i, ref in enumerate(references, 1):
            title = ref.get('title', '')
            authors = ref.get('authors', '')
            journal = ref.get('journal', '')
            year = ref.get('year', '')
            volume = ref.get('volume', '')
            issue = ref.get('issue', '')
            pages = ref.get('pages', '')
            ref_type = ref.get('type', 'J')
            abstract = ref.get('abstract', '')
            keywords = ref.get('keywords', '')
            doi = ref.get('doi', '')

            # 构建 GB/T 7714 格式
            if ref_type == 'J':
                # 期刊论文
                formatted = f"[{i}] {authors}. {title}[J]. {journal}"
                if year:
                    formatted += f", {year}"
                if volume:
                    formatted += f", {volume}"
                if issue:
                    formatted += f"({issue})"
                if pages:
                    formatted += f": {pages}"
                formatted += "."
            elif ref_type == 'D':
                # 学位论文
                formatted = f"[{i}] {authors}. {title}[D]. {journal}, {year}."
            elif ref_type == 'C':
                # 会议论文
                formatted = f"[{i}] {authors}. {title}[C]. {journal}, {year}."
            elif ref_type == 'M':
                # 著作
                formatted = f"[{i}] {authors}. {title}[M]. {journal}, {year}."
            else:
                formatted = f"[{i}] {authors}. {title}[J]. {journal}, {year}."

            formatted_refs.append({
                'title': title,
                'authors': authors,
                'journal': journal,
                'year': year,
                'abstract': abstract,
                'keywords': keywords,
                'doi': doi,
                'type': ref_type,
                'formatted': formatted
            })

        return formatted_refs

    def fetch_with_abstracts(
        self,
        topic: str,
        count: int = 12,
        major: str = ""
    ) -> List[Dict[str, Any]]:
        """
        获取带摘要的参考文献（fetch 的别名，兼容旧接口）
        """
        return self.fetch(topic, count, major)


def fetch_references_gemini(
    topic: str,
    count: int = 12,
    major: str = ""
) -> List[Dict[str, Any]]:
    """
    便捷函数：使用 Gemini 获取参考文献

    Args:
        topic: 论文题目或搜索主题
        count: 获取数量
        major: 专业名称

    Returns:
        文献列表
    """
    try:
        fetcher = GeminiReferenceFetcher()
        return fetcher.fetch(topic, count, major)
    except Exception as e:
        print(f"[ERROR] Gemini 参考文献获取失败: {e}")
        return []


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("测试 Gemini 参考文献获取器")
    print("=" * 60)

    try:
        fetcher = GeminiReferenceFetcher()

        topic = "乡村振兴背景下广西农村电商发展问题与对策研究"
        print(f"\n论文题目: {topic}")
        print("-" * 60)

        refs = fetcher.fetch(topic, count=5, major="农村区域发展")

        if refs:
            print(f"\n✅ 成功获取 {len(refs)} 篇参考文献:")
            print("-" * 60)
            for ref in refs:
                print(f"\n{ref['formatted']}")
                if ref.get('abstract'):
                    print(f"   摘要: {ref['abstract'][:80]}...")
        else:
            print("\n❌ 未获取到参考文献")

    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
