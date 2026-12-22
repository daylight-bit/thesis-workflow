# -*- coding: utf-8 -*-
"""
OpenDraft 适配器
将 OpenDraft 19 Agent 协作引擎集成到主工作流中
"""

import os
import sys
import json
import types
import subprocess
from pathlib import Path
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass, field
import re


@dataclass
class OpenDraftResult:
    """OpenDraft 生成结果"""
    success: bool = False
    topic: str = ""
    # 文件路径
    pdf_path: Optional[Path] = None
    docx_path: Optional[Path] = None
    cache_dir: Optional[Path] = None
    # 提取的内容
    research_content: str = ""
    chapters: Dict[str, str] = field(default_factory=dict)
    references: List[str] = field(default_factory=list)
    bibliography_data: List[Dict] = field(default_factory=list)
    # 错误信息
    error: str = ""


class UniversalCLIAdapter:
    """
    通用 CLI 适配器
    将 OpenDraft 的 Google Gemini API 调用重定向到本地 Claude CLI
    """

    def __init__(self, model_name: str = None):
        self.model_name = model_name

    def generate_content(self, prompt, **kwargs):
        """生成内容（通过本地 Claude CLI）"""
        # 处理 Prompt
        if isinstance(prompt, list):
            prompt_text = " ".join([str(p) for p in prompt])
        else:
            prompt_text = str(prompt)

        print(f"\n[Claude] 正在思考... (Prompt 长度: {len(prompt_text)})")

        try:
            process = subprocess.Popen(
                ["claude", "-p", prompt_text],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace'
            )
            stdout, stderr = process.communicate()

            if process.returncode != 0:
                print(f"[Error] 本地调用失败: {stderr}")
                return MockResponse(f"Error: {stderr}")

            return MockResponse(stdout.strip())

        except Exception as e:
            print(f"[Error] 系统错误: {e}")
            return MockResponse(f"Error: {str(e)}")


class MockResponse:
    """模拟 Google API 响应"""

    def __init__(self, text: str):
        self.text = text

    @property
    def parts(self):
        return [type('obj', (object,), {'text': self.text})]


class OpenDraftAdapter:
    """
    OpenDraft 适配器
    封装对 src/tools/opendraft 的调用，提供统一接口
    """

    def __init__(self, project_root: Path = None):
        """
        初始化适配器

        Args:
            project_root: 项目根目录，默认自动检测
        """
        if project_root is None:
            # 自动检测项目根目录
            self.project_root = Path(__file__).resolve().parent.parent.parent
        else:
            self.project_root = Path(project_root)

        self.opendraft_root = self.project_root / "src" / "tools" / "opendraft"
        self.engine_path = self.opendraft_root / "engine"
        self.output_base = self.project_root / "output" / "opendraft_cache"

        # 确保输出目录存在
        self.output_base.mkdir(parents=True, exist_ok=True)

        # 状态标记
        self._patched = False
        self._original_cwd = None
        self._original_path = None

    def _patch_google_library(self) -> None:
        """Monkey Patch：伪造 google.generativeai 库"""
        if self._patched:
            return

        # 伪造 google.generativeai 库
        mock_genai = types.ModuleType("google.generativeai")
        mock_genai.GenerativeModel = lambda model_name, **kwargs: UniversalCLIAdapter(model_name)
        mock_genai.configure = lambda api_key: None

        # 补全 types 结构
        mock_types = types.ModuleType("google.generativeai.types")
        mock_types.GenerationConfig = lambda **kwargs: kwargs
        mock_genai.types = mock_types

        # 注入系统
        sys.modules["google.generativeai"] = mock_genai
        self._patched = True

    def _setup_environment(self) -> bool:
        """设置运行环境（路径、模块）"""
        if not self.engine_path.exists():
            print(f"[Error] OpenDraft 引擎路径不存在: {self.engine_path}")
            return False

        # 保存原始状态
        self._original_cwd = Path.cwd()
        self._original_path = sys.path.copy()

        # 切换工作目录
        os.chdir(self.engine_path)

        # 清理 sys.path（解决 config.py 冲突）
        root_dir = str(self.project_root)
        if root_dir in sys.path:
            sys.path.remove(root_dir)

        opendraft_root_str = str(self.opendraft_root)
        if opendraft_root_str in sys.path:
            sys.path.remove(opendraft_root_str)

        # 移除所有包含 "opendraft" 但不是 "engine" 的路径
        sys.path = [p for p in sys.path if "opendraft" not in p or "engine" in p]

        # 确保 engine 目录在最前面
        engine_str = str(self.engine_path)
        if engine_str in sys.path:
            sys.path.remove(engine_str)
        sys.path.insert(0, engine_str)

        # 删除已错误导入的 config 模块
        if 'config' in sys.modules:
            del sys.modules['config']

        return True

    def _restore_environment(self) -> None:
        """恢复原始环境"""
        if self._original_cwd:
            os.chdir(self._original_cwd)
        if self._original_path:
            sys.path = self._original_path

    def _get_cache_path(self, topic: str) -> Path:
        """获取缓存目录路径"""
        # 清理文件名
        safe_topic = re.sub(r'[\\/:*?"<>|]', '_', topic)[:50]
        return self.output_base / safe_topic

    def check_cache(self, topic: str) -> Optional[OpenDraftResult]:
        """
        检查是否有缓存的生成结果

        Args:
            topic: 论文题目

        Returns:
            如果有缓存返回 OpenDraftResult，否则返回 None
        """
        cache_dir = self._get_cache_path(topic)
        cache_file = cache_dir / "opendraft_result.json"

        if not cache_file.exists():
            return None

        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            result = OpenDraftResult(
                success=data.get('success', False),
                topic=data.get('topic', topic),
                cache_dir=cache_dir,
                research_content=data.get('research_content', ''),
                chapters=data.get('chapters', {}),
                references=data.get('references', []),
                bibliography_data=data.get('bibliography_data', [])
            )

            # 检查文件路径
            if data.get('pdf_path'):
                pdf_path = Path(data['pdf_path'])
                if pdf_path.exists():
                    result.pdf_path = pdf_path
            if data.get('docx_path'):
                docx_path = Path(data['docx_path'])
                if docx_path.exists():
                    result.docx_path = docx_path

            print(f"[Cache] 找到缓存: {cache_dir}")
            return result

        except Exception as e:
            print(f"[Warning] 读取缓存失败: {e}")
            return None

    def _save_cache(self, result: OpenDraftResult) -> None:
        """保存生成结果到缓存"""
        if not result.cache_dir:
            return

        cache_file = result.cache_dir / "opendraft_result.json"
        data = {
            'success': result.success,
            'topic': result.topic,
            'pdf_path': str(result.pdf_path) if result.pdf_path else None,
            'docx_path': str(result.docx_path) if result.docx_path else None,
            'research_content': result.research_content,
            'chapters': result.chapters,
            'references': result.references,
            'bibliography_data': result.bibliography_data
        }

        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"[Cache] 结果已缓存: {cache_file}")
        except Exception as e:
            print(f"[Warning] 保存缓存失败: {e}")

    def generate_full_draft(
        self,
        topic: str,
        language: str = "zh",
        academic_level: str = "bachelor",
        use_cache: bool = True,
        author_name: str = None,
        student_id: str = None,
        advisor: str = None,
        major: str = None
    ) -> OpenDraftResult:
        """
        调用 OpenDraft 生成完整论文

        Args:
            topic: 论文题目
            language: 语言（zh/en）
            academic_level: 学术级别（bachelor/master/phd）
            use_cache: 是否使用缓存
            author_name: 作者姓名
            student_id: 学号
            advisor: 指导老师
            major: 专业

        Returns:
            OpenDraftResult 包含生成的内容和文件路径
        """
        # 检查缓存
        if use_cache:
            cached = self.check_cache(topic)
            if cached and cached.success:
                print(f"[OpenDraft] 使用缓存结果")
                return cached

        result = OpenDraftResult(topic=topic)
        cache_dir = self._get_cache_path(topic)
        cache_dir.mkdir(parents=True, exist_ok=True)
        result.cache_dir = cache_dir

        print(f"\n{'='*60}")
        print(f"  OpenDraft 19 Agent 协作引擎启动")
        print(f"  论文题目: {topic}")
        print(f"{'='*60}\n")

        try:
            # 1. Patch Google 库
            self._patch_google_library()

            # 2. 设置环境
            if not self._setup_environment():
                result.error = "环境设置失败"
                return result

            # 3. Patch setup_model（在导入 draft_generator 之前）
            import utils.agent_runner as agent_runner
            agent_runner.setup_model = self._create_fake_setup_model()

            # 4. 导入并调用 generate_draft
            from draft_generator import generate_draft

            print("[OpenDraft] 正在启动 19 个 Agent 协作流程...")
            print("[!] 提示：请耐心等待，这可能需要 10-30 分钟...\n")

            pdf_path, docx_path = generate_draft(
                topic=topic,
                language=language,
                academic_level=academic_level,
                output_dir=cache_dir,
                skip_validation=True,
                verbose=True,
                author_name=author_name,
                student_id=student_id,
                advisor=advisor,
                institution="国家开放大学" if major else None,
                department=major
            )

            result.pdf_path = Path(pdf_path) if pdf_path else None
            result.docx_path = Path(docx_path) if docx_path else None
            result.success = True

            # 5. 提取内容
            self._extract_content(result, cache_dir)

            # 6. 保存缓存
            self._save_cache(result)

            print(f"\n[OpenDraft] 生成完成！")
            if result.pdf_path:
                print(f"  PDF: {result.pdf_path}")
            if result.docx_path:
                print(f"  DOCX: {result.docx_path}")

        except ImportError as e:
            result.error = f"导入错误: {e}"
            print(f"[Error] {result.error}")
        except Exception as e:
            result.error = f"运行时错误: {e}"
            print(f"[Error] {result.error}")
            import traceback
            traceback.print_exc()
        finally:
            self._restore_environment()

        return result

    def _create_fake_setup_model(self):
        """创建假的 setup_model 函数"""
        def fake_setup_model(model_override=None):
            print("[*] 使用本地 Claude 代理（已绕过 API Key 检查）")
            return UniversalCLIAdapter(model_override or "claude-local")
        return fake_setup_model

    def _extract_content(self, result: OpenDraftResult, cache_dir: Path) -> None:
        """
        从 OpenDraft 输出目录提取内容

        Args:
            result: 结果对象（会被修改）
            cache_dir: 缓存目录
        """
        research_dir = cache_dir / "research"
        drafts_dir = cache_dir / "drafts"

        # 1. 提取研究内容
        combined_research = research_dir / "combined_research.md"
        if combined_research.exists():
            try:
                result.research_content = combined_research.read_text(encoding='utf-8')
            except Exception as e:
                print(f"[Warning] 读取研究内容失败: {e}")

        # 2. 提取参考文献
        bibliography_file = research_dir / "bibliography.json"
        if bibliography_file.exists():
            try:
                with open(bibliography_file, 'r', encoding='utf-8') as f:
                    bib_data = json.load(f)
                result.bibliography_data = bib_data if isinstance(bib_data, list) else []
                # 转换为 GB/T 7714 格式
                result.references = self._convert_bibliography(result.bibliography_data)
            except Exception as e:
                print(f"[Warning] 读取参考文献失败: {e}")

        # 3. 提取章节内容
        if drafts_dir.exists():
            for draft_file in drafts_dir.glob("*.md"):
                try:
                    chapter_name = draft_file.stem
                    content = draft_file.read_text(encoding='utf-8')
                    result.chapters[chapter_name] = content
                except Exception as e:
                    print(f"[Warning] 读取章节 {draft_file.name} 失败: {e}")

    def _convert_bibliography(self, bib_data: List[Dict]) -> List[str]:
        """
        将参考文献数据转换为 GB/T 7714 格式

        Args:
            bib_data: 参考文献数据列表

        Returns:
            GB/T 7714 格式的参考文献列表
        """
        references = []
        for i, item in enumerate(bib_data, 1):
            try:
                # 提取字段
                authors = item.get('authors', item.get('author', ''))
                if isinstance(authors, list):
                    authors = ', '.join(authors[:3])
                    if len(item.get('authors', [])) > 3:
                        authors += ', 等'

                title = item.get('title', '')
                year = item.get('year', item.get('date', ''))[:4] if item.get('year') or item.get('date') else ''
                journal = item.get('journal', item.get('venue', ''))
                volume = item.get('volume', '')
                issue = item.get('issue', item.get('number', ''))
                pages = item.get('pages', '')
                doi = item.get('doi', '')

                # 构建引用格式
                if journal:
                    # 期刊论文
                    ref = f"[{i}]{authors}. {title}[J]. {journal}"
                    if year:
                        ref += f", {year}"
                    if volume:
                        ref += f", {volume}"
                    if issue:
                        ref += f"({issue})"
                    if pages:
                        ref += f": {pages}"
                    ref += "."
                else:
                    # 其他类型
                    ref = f"[{i}]{authors}. {title}[M]. {year}."

                references.append(ref)

            except Exception as e:
                print(f"[Warning] 转换参考文献失败: {e}")
                continue

        return references

    def extract_proposal_content(self, result: OpenDraftResult) -> Dict[str, str]:
        """
        从 OpenDraft 结果中提取开题报告所需内容

        Args:
            result: OpenDraft 生成结果

        Returns:
            包含开题报告各部分内容的字典
        """
        proposal = {
            'research_background': '',
            'research_purpose': '',
            'research_significance': '',
            'research_content': '',
            'research_methods': '',
            'outline': '',
            'references': result.references
        }

        # 从研究内容中提取
        if result.research_content:
            content = result.research_content

            # 尝试提取各部分
            sections = self._split_markdown_sections(content)

            for title, text in sections.items():
                title_lower = title.lower()
                if '背景' in title or 'background' in title_lower:
                    proposal['research_background'] = text
                elif '目的' in title or 'purpose' in title_lower or 'objective' in title_lower:
                    proposal['research_purpose'] = text
                elif '意义' in title or 'significance' in title_lower:
                    proposal['research_significance'] = text
                elif '方法' in title or 'method' in title_lower:
                    proposal['research_methods'] = text
                elif '内容' in title or 'content' in title_lower:
                    proposal['research_content'] = text

        # 从章节中提取大纲
        if result.chapters:
            outline_parts = []
            for chapter_name, content in result.chapters.items():
                # 提取章节标题
                lines = content.split('\n')
                for line in lines[:5]:
                    if line.startswith('#'):
                        outline_parts.append(line.lstrip('#').strip())
                        break
            proposal['outline'] = '\n'.join(outline_parts)

        return proposal

    def extract_chapter_content(
        self,
        result: OpenDraftResult,
        chapter_title: str,
        min_words: int = 1000
    ) -> Optional[str]:
        """
        从 OpenDraft 结果中提取指定章节内容

        Args:
            result: OpenDraft 生成结果
            chapter_title: 章节标题
            min_words: 最小字数要求

        Returns:
            章节内容，如果不存在或字数不足返回 None
        """
        # 尝试精确匹配
        for name, content in result.chapters.items():
            if chapter_title in name or name in chapter_title:
                if len(content) >= min_words:
                    return content

        # 尝试模糊匹配
        chapter_keywords = {
            '绪论': ['introduction', 'intro', '绪论', '引言'],
            '文献综述': ['literature', 'review', '文献', '综述'],
            '研究方法': ['method', 'methodology', '方法', '研究设计'],
            '结果': ['result', 'finding', '结果', '分析'],
            '讨论': ['discussion', '讨论'],
            '结论': ['conclusion', '结论', '总结']
        }

        for key, keywords in chapter_keywords.items():
            if any(kw in chapter_title.lower() for kw in keywords):
                for name, content in result.chapters.items():
                    if any(kw in name.lower() for kw in keywords):
                        if len(content) >= min_words:
                            return content

        return None

    def _split_markdown_sections(self, content: str) -> Dict[str, str]:
        """将 Markdown 内容按标题分割"""
        sections = {}
        current_title = ""
        current_content = []

        for line in content.split('\n'):
            if line.startswith('#'):
                # 保存上一个部分
                if current_title:
                    sections[current_title] = '\n'.join(current_content).strip()
                # 开始新部分
                current_title = line.lstrip('#').strip()
                current_content = []
            else:
                current_content.append(line)

        # 保存最后一个部分
        if current_title:
            sections[current_title] = '\n'.join(current_content).strip()

        return sections


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("  OpenDraft 适配器测试")
    print("=" * 60)

    adapter = OpenDraftAdapter()
    print(f"项目根目录: {adapter.project_root}")
    print(f"OpenDraft 路径: {adapter.opendraft_root}")
    print(f"引擎路径: {adapter.engine_path}")
    print(f"缓存目录: {adapter.output_base}")

    # 检查路径是否存在
    print(f"\n引擎路径存在: {adapter.engine_path.exists()}")

    print("\n[OK] 适配器初始化成功！")
