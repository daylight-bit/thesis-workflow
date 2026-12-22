# -*- coding: utf-8 -*-
"""
文件管理系统 v1.0

统一管理论文生成工作流的所有输出文件：
- 课题文件夹（日期_课题名）
- 参考文献存储（JSON格式）
- 开题报告和论文
- 工作流进度文件
- 总索引文件

Author: Thesis Workflow Team
Date: 2026-01-28
"""

import os
import re
import json
import shutil
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict
from enum import Enum


class ProjectStatus(Enum):
    """课题状态"""
    CREATED = "created"          # 刚创建
    IN_PROGRESS = "in_progress"  # 进行中
    COMPLETED = "completed"      # 已完成
    ARCHIVED = "archived"        # 已归档


class WorkflowStage(Enum):
    """工作流阶段"""
    INIT = "init"
    TOPIC_SELECT = "topic_select"
    PROPOSAL = "proposal"
    CHAPTER_PLAN = "chapter_plan"
    REFERENCES = "references"
    OUTLINE = "outline"
    CHAPTERS = "chapters"
    ABSTRACT = "abstract"
    DOCUMENT = "document"
    COMPLETE = "complete"


@dataclass
class ProjectInfo:
    """课题信息"""
    id: str                           # 课题ID（日期_课题名）
    topic: str                        # 课题名称
    major: str = ""                   # 专业
    direction: str = ""               # 研究方向
    created_at: str = ""              # 创建时间
    updated_at: str = ""              # 更新时间
    status: str = "created"           # 状态
    stage: str = "init"               # 当前阶段
    references_count: int = 0         # 参考文献数量
    has_proposal: bool = False        # 是否有开题报告
    has_thesis: bool = False          # 是否有论文
    folder_path: str = ""             # 文件夹路径

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "ProjectInfo":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ProjectIndex:
    """项目索引"""
    version: str = "1.0"
    last_updated: str = ""
    total_projects: int = 0
    projects: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "version": self.version,
            "last_updated": self.last_updated,
            "total_projects": self.total_projects,
            "projects": self.projects
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ProjectIndex":
        return cls(
            version=data.get("version", "1.0"),
            last_updated=data.get("last_updated", ""),
            total_projects=data.get("total_projects", 0),
            projects=data.get("projects", [])
        )


class FileManager:
    """
    文件管理器

    管理论文工作流的所有输出文件，提供统一的存储接口
    """

    # 子目录名称
    REFERENCES_DIR = "references"

    # 文件名模板
    PROPOSAL_FILENAME = "开题报告_{topic}.docx"
    THESIS_FILENAME = "论文_{topic}.docx"
    WORKFLOW_STATE_FILENAME = "workflow_state.json"
    INDEX_FILENAME = "index.json"

    def __init__(self, output_dir: str = None):
        """
        初始化文件管理器

        Args:
            output_dir: 输出根目录（默认为项目 output/ 目录）
        """
        if output_dir is None:
            # 默认输出目录
            project_root = Path(__file__).parent.parent.parent
            output_dir = project_root / "output"

        self.output_dir = Path(output_dir)
        self._ensure_dir(self.output_dir)

        # 索引文件路径
        self.index_path = self.output_dir / self.INDEX_FILENAME

        # 加载或创建索引
        self.index = self._load_index()

    def _ensure_dir(self, path: Path):
        """确保目录存在"""
        path.mkdir(parents=True, exist_ok=True)

    def _sanitize_filename(self, name: str) -> str:
        """
        清理文件名中的非法字符

        Args:
            name: 原始名称

        Returns:
            安全的文件名
        """
        # Windows 非法字符
        invalid_chars = r'[\\/:*?"<>|]'
        safe_name = re.sub(invalid_chars, '_', name)
        # 限制长度
        return safe_name[:50]

    def _generate_project_id(self, topic: str) -> str:
        """
        生成课题ID

        格式: 日期_课题名

        Args:
            topic: 课题名称

        Returns:
            课题ID
        """
        date_str = datetime.now().strftime("%Y-%m-%d")
        safe_topic = self._sanitize_filename(topic)
        return f"{date_str}_{safe_topic}"

    def _load_index(self) -> ProjectIndex:
        """加载索引文件"""
        if self.index_path.exists():
            try:
                with open(self.index_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                return ProjectIndex.from_dict(data)
            except Exception as e:
                print(f"⚠️ 加载索引文件失败: {e}")

        return ProjectIndex()

    def _save_index(self):
        """保存索引文件"""
        self.index.last_updated = datetime.now().isoformat()
        self.index.total_projects = len(self.index.projects)

        try:
            with open(self.index_path, 'w', encoding='utf-8') as f:
                json.dump(self.index.to_dict(), f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ 保存索引文件失败: {e}")

    # ============================================================
    # 课题管理
    # ============================================================

    def create_project(
        self,
        topic: str,
        major: str = "",
        direction: str = ""
    ) -> ProjectInfo:
        """
        创建新课题

        Args:
            topic: 课题名称
            major: 专业
            direction: 研究方向

        Returns:
            ProjectInfo 对象
        """
        project_id = self._generate_project_id(topic)
        folder_path = self.output_dir / project_id

        # 创建目录结构
        self._ensure_dir(folder_path)
        self._ensure_dir(folder_path / self.REFERENCES_DIR)

        now = datetime.now().isoformat()

        project = ProjectInfo(
            id=project_id,
            topic=topic,
            major=major,
            direction=direction,
            created_at=now,
            updated_at=now,
            status=ProjectStatus.CREATED.value,
            stage=WorkflowStage.INIT.value,
            folder_path=str(folder_path)
        )

        # 添加到索引
        self.index.projects.append(project.to_dict())
        self._save_index()

        print(f"✅ 创建课题: {project_id}")
        print(f"   路径: {folder_path}")

        return project

    def get_project(self, project_id: str) -> Optional[ProjectInfo]:
        """
        获取课题信息

        Args:
            project_id: 课题ID

        Returns:
            ProjectInfo 或 None
        """
        for p in self.index.projects:
            if p.get("id") == project_id:
                return ProjectInfo.from_dict(p)
        return None

    def get_project_by_topic(self, topic: str) -> Optional[ProjectInfo]:
        """
        根据课题名称获取课题（返回最新的）

        Args:
            topic: 课题名称

        Returns:
            ProjectInfo 或 None
        """
        matches = [p for p in self.index.projects if p.get("topic") == topic]
        if matches:
            # 按创建时间倒序，返回最新的
            matches.sort(key=lambda x: x.get("created_at", ""), reverse=True)
            return ProjectInfo.from_dict(matches[0])
        return None

    def update_project(self, project_id: str, **kwargs) -> bool:
        """
        更新课题信息

        Args:
            project_id: 课题ID
            **kwargs: 要更新的字段

        Returns:
            是否成功
        """
        for i, p in enumerate(self.index.projects):
            if p.get("id") == project_id:
                # 更新字段
                for key, value in kwargs.items():
                    if key in ProjectInfo.__dataclass_fields__:
                        p[key] = value
                p["updated_at"] = datetime.now().isoformat()
                self.index.projects[i] = p
                self._save_index()
                return True
        return False

    def list_projects(self, status: str = None) -> List[ProjectInfo]:
        """
        列出所有课题

        Args:
            status: 筛选状态（可选）

        Returns:
            ProjectInfo 列表
        """
        projects = []
        for p in self.index.projects:
            if status is None or p.get("status") == status:
                projects.append(ProjectInfo.from_dict(p))
        return projects

    def get_project_folder(self, project_id: str) -> Optional[Path]:
        """
        获取课题文件夹路径

        Args:
            project_id: 课题ID

        Returns:
            Path 或 None
        """
        project = self.get_project(project_id)
        if project:
            return Path(project.folder_path)
        return None

    # ============================================================
    # 参考文献管理
    # ============================================================

    def save_references(
        self,
        project_id: str,
        references: List[Dict],
        search_keyword: str = ""
    ) -> str:
        """
        保存参考文献到课题文件夹

        Args:
            project_id: 课题ID
            references: 参考文献列表
            search_keyword: 搜索关键词

        Returns:
            保存的文件路径
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            raise ValueError(f"课题不存在: {project_id}")

        refs_dir = folder / self.REFERENCES_DIR
        self._ensure_dir(refs_dir)

        # 生成文件名
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        safe_keyword = self._sanitize_filename(search_keyword) if search_keyword else "search"
        filename = f"{timestamp}_{safe_keyword}.json"
        filepath = refs_dir / filename

        # 保存
        data = {
            "timestamp": datetime.now().isoformat(),
            "keyword": search_keyword,
            "count": len(references),
            "references": references
        }

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        # 更新课题信息
        current_count = self._count_references(project_id)
        self.update_project(project_id, references_count=current_count)

        print(f"✅ 保存 {len(references)} 条参考文献到: {filepath}")

        return str(filepath)

    def _count_references(self, project_id: str) -> int:
        """统计课题的参考文献总数"""
        folder = self.get_project_folder(project_id)
        if not folder:
            return 0

        refs_dir = folder / self.REFERENCES_DIR
        if not refs_dir.exists():
            return 0

        total = 0
        for f in refs_dir.glob("*.json"):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    total += data.get("count", 0)
            except:
                pass

        return total

    def get_all_references(self, project_id: str) -> List[Dict]:
        """
        获取课题的所有参考文献

        Args:
            project_id: 课题ID

        Returns:
            合并后的参考文献列表
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            return []

        refs_dir = folder / self.REFERENCES_DIR
        if not refs_dir.exists():
            return []

        all_refs = []
        for f in sorted(refs_dir.glob("*.json")):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    data = json.load(fp)
                    all_refs.extend(data.get("references", []))
            except:
                pass

        return all_refs

    # ============================================================
    # 文档管理
    # ============================================================

    def get_proposal_path(self, project_id: str) -> Path:
        """
        获取开题报告路径

        Args:
            project_id: 课题ID

        Returns:
            开题报告文件路径
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            raise ValueError(f"课题不存在: {project_id}")

        project = self.get_project(project_id)
        filename = self.PROPOSAL_FILENAME.format(topic=self._sanitize_filename(project.topic))
        return folder / filename

    def get_thesis_path(self, project_id: str) -> Path:
        """
        获取论文路径

        Args:
            project_id: 课题ID

        Returns:
            论文文件路径
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            raise ValueError(f"课题不存在: {project_id}")

        project = self.get_project(project_id)
        filename = self.THESIS_FILENAME.format(topic=self._sanitize_filename(project.topic))
        return folder / filename

    def mark_proposal_created(self, project_id: str):
        """标记开题报告已创建"""
        self.update_project(project_id, has_proposal=True)

    def mark_thesis_created(self, project_id: str):
        """标记论文已创建"""
        self.update_project(project_id, has_thesis=True)

    # ============================================================
    # 工作流状态管理
    # ============================================================

    def save_workflow_state(self, project_id: str, state: Dict) -> str:
        """
        保存工作流状态到课题文件夹

        Args:
            project_id: 课题ID
            state: 工作流状态

        Returns:
            保存的文件路径
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            raise ValueError(f"课题不存在: {project_id}")

        filepath = folder / self.WORKFLOW_STATE_FILENAME

        # 添加时间戳
        state["saved_at"] = datetime.now().isoformat()

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

        # 更新课题阶段
        if "stage" in state:
            self.update_project(project_id, stage=state["stage"])

        print(f"✅ 保存工作流状态到: {filepath}")

        return str(filepath)

    def load_workflow_state(self, project_id: str) -> Optional[Dict]:
        """
        加载工作流状态

        Args:
            project_id: 课题ID

        Returns:
            工作流状态字典或 None
        """
        folder = self.get_project_folder(project_id)
        if not folder:
            return None

        filepath = folder / self.WORKFLOW_STATE_FILENAME

        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass

        return None

    # ============================================================
    # 迁移工具
    # ============================================================

    def migrate_from_old_structure(self, old_workflow_states_dir: str = None):
        """
        从旧的目录结构迁移

        将 workflow_states/*.json 迁移到新的课题文件夹结构

        Args:
            old_workflow_states_dir: 旧的 workflow_states 目录路径
        """
        if old_workflow_states_dir is None:
            project_root = Path(__file__).parent.parent.parent
            old_workflow_states_dir = project_root / "workflow_states"

        old_dir = Path(old_workflow_states_dir)

        if not old_dir.exists():
            print("⚠️ 旧的 workflow_states 目录不存在，无需迁移")
            return

        print("\n" + "=" * 60)
        print("  📦 开始迁移旧文件结构")
        print("=" * 60)

        migrated = 0

        for state_file in old_dir.glob("*.json"):
            try:
                with open(state_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)

                topic = state.get("selected_topic") or state.get("topic", "")
                if not topic:
                    print(f"⚠️ 跳过（无课题名）: {state_file.name}")
                    continue

                # 创建新课题
                project = self.create_project(
                    topic=topic,
                    major=state.get("major", ""),
                    direction=state.get("direction", "")
                )

                # 保存工作流状态
                self.save_workflow_state(project.id, state)

                # 更新状态
                self.update_project(
                    project.id,
                    stage=state.get("stage", "init"),
                    status=ProjectStatus.IN_PROGRESS.value
                )

                print(f"  ✅ 迁移: {state_file.name} -> {project.id}")
                migrated += 1

            except Exception as e:
                print(f"  ❌ 迁移失败: {state_file.name} - {e}")

        print("=" * 60)
        print(f"  迁移完成: {migrated} 个课题")
        print("=" * 60 + "\n")

    # ============================================================
    # 统计和报告
    # ============================================================

    def get_statistics(self) -> Dict:
        """获取统计信息"""
        stats = {
            "total_projects": len(self.index.projects),
            "by_status": {},
            "by_stage": {},
            "total_references": 0,
            "completed_proposals": 0,
            "completed_theses": 0
        }

        for p in self.index.projects:
            # 按状态统计
            status = p.get("status", "unknown")
            stats["by_status"][status] = stats["by_status"].get(status, 0) + 1

            # 按阶段统计
            stage = p.get("stage", "unknown")
            stats["by_stage"][stage] = stats["by_stage"].get(stage, 0) + 1

            # 参考文献总数
            stats["total_references"] += p.get("references_count", 0)

            # 完成的文档
            if p.get("has_proposal"):
                stats["completed_proposals"] += 1
            if p.get("has_thesis"):
                stats["completed_theses"] += 1

        return stats

    def print_status(self):
        """打印状态报告"""
        stats = self.get_statistics()

        print("\n" + "=" * 60)
        print("  📊 文件管理系统状态")
        print("=" * 60)
        print(f"  输出目录: {self.output_dir}")
        print(f"  总课题数: {stats['total_projects']}")
        print(f"  总参考文献: {stats['total_references']}")
        print(f"  已完成开题报告: {stats['completed_proposals']}")
        print(f"  已完成论文: {stats['completed_theses']}")
        print("\n  按状态:")
        for status, count in stats['by_status'].items():
            print(f"    - {status}: {count}")
        print("\n  按阶段:")
        for stage, count in stats['by_stage'].items():
            print(f"    - {stage}: {count}")
        print("=" * 60 + "\n")


# ============================================================
# 便捷函数
# ============================================================

_file_manager_instance = None


def get_file_manager(output_dir: str = None) -> FileManager:
    """
    获取文件管理器单例

    Args:
        output_dir: 输出目录（可选）

    Returns:
        FileManager 实例
    """
    global _file_manager_instance
    if _file_manager_instance is None:
        _file_manager_instance = FileManager(output_dir)
    return _file_manager_instance


def create_project(topic: str, major: str = "", direction: str = "") -> ProjectInfo:
    """便捷函数：创建新课题"""
    return get_file_manager().create_project(topic, major, direction)


def save_references(project_id: str, references: List[Dict], keyword: str = "") -> str:
    """便捷函数：保存参考文献"""
    return get_file_manager().save_references(project_id, references, keyword)


# ============================================================
# 测试代码
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  文件管理系统测试")
    print("=" * 60)

    # 创建文件管理器
    fm = FileManager()
    fm.print_status()

    # 测试创建课题
    project = fm.create_project(
        topic="乡村振兴战略研究",
        major="行政管理",
        direction="公共政策"
    )

    print(f"\n创建的课题:")
    print(f"  ID: {project.id}")
    print(f"  路径: {project.folder_path}")

    # 测试保存参考文献
    test_refs = [
        {"title": "乡村振兴战略实施路径研究", "authors": ["张三", "李四"], "year": "2023"},
        {"title": "农村基层治理创新研究", "authors": ["王五"], "year": "2022"}
    ]

    fm.save_references(project.id, test_refs, "乡村振兴")

    # 测试保存工作流状态
    test_state = {
        "stage": "references",
        "selected_topic": project.topic,
        "major": project.major
    }

    fm.save_workflow_state(project.id, test_state)

    # 打印最终状态
    fm.print_status()

    print("=" * 60)
    print("  测试完成")
    print("=" * 60)
