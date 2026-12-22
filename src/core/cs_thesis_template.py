# -*- coding: utf-8 -*-
"""
计算机专业论文模板
基于覃远朗（定稿）.docx模板，专为"XX系统的设计与实现"类论文设计
"""

from pathlib import Path
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from .cs_diagram_generator import CSDiagramGenerator


@dataclass
class CSThesisConfig:
    """计算机专业论文配置"""

    # 基本信息
    title: str                          # 论文题目（如：图书馆管理信息系统的设计与实现）
    system_name: str                    # 系统名称（如：图书馆管理信息系统）
    major: str = "计算机科学与技术"

    # 作者信息
    author: str = ""
    student_id: str = ""
    supervisor: str = ""
    college: str = "广西分部"

    # 技术栈配置
    tech_stack: Dict = field(default_factory=lambda: {
        "dev_env": "Visual Studio Code",
        "language": "Java",
        "database": "MySQL",
        "architecture": "B/S",
        "framework": "Spring Boot"
    })

    # 系统功能模块
    modules: List[Dict] = field(default_factory=list)

    # 参与者和用例（用于生成用例图）
    actors: List[Dict] = field(default_factory=list)

    # 数据库实体（用于生成E-R图）
    entities: List[Dict] = field(default_factory=list)
    relationships: List[Dict] = field(default_factory=list)

    # 生成的内容
    sections: Dict = field(default_factory=dict)
    references: List[str] = field(default_factory=list)
    abstract_cn: str = ""
    keywords_cn: List[str] = field(default_factory=list)

    # 生成的图片路径
    figures: Dict[str, Path] = field(default_factory=dict)


class ComputerScienceTemplate:
    """计算机专业论文模板生成器"""

    # 计算机专业论文标准章节结构（基于模板分析）
    STANDARD_CHAPTERS = [
        {
            "title": "前言",
            "word_count": 1200,
            "subsections": [
                {"title": "研究背景及意义", "word_count": 500},
                {"title": "研究内容及思路", "word_count": 400},
                {"title": "研究方法", "word_count": 300}
            ]
        },
        {
            "title": "系统开发的技术",
            "word_count": 1000,
            "subsections": []  # 根据技术栈动态生成
        },
        {
            "title": "系统需求分析",
            "word_count": 1500,
            "subsections": [
                {"title": "系统可行性分析", "word_count": 400},
                {"title": "系统功能需求分析", "word_count": 600, "has_figure": True, "figure_type": "use_case"},
                {"title": "系统非功能需求", "word_count": 300}
            ]
        },
        {
            "title": "系统框架设计",
            "word_count": 2000,
            "subsections": [
                {"title": "系统设计目标及原则", "word_count": 300},
                {"title": "系统架构设计", "word_count": 400, "has_figure": True, "figure_type": "architecture"},
                {"title": "功能模块设计", "word_count": 800},
                {"title": "数据库设计", "word_count": 500, "has_figure": True, "figure_type": "er"}
            ]
        },
        {
            "title": "系统实现及测试分析",
            "word_count": 2500,
            "subsections": [
                {"title": "系统开发环境搭建", "word_count": 300},
                {"title": "系统登录及管理模块实现", "word_count": 500, "has_code": True},
                {"title": "主要功能模块实现", "word_count": 1200, "has_code": True},
                {"title": "系统测试分析", "word_count": 500}
            ]
        }
    ]

    def __init__(self, output_dir: str = None):
        """初始化模板生成器"""
        self.output_dir = Path(output_dir) if output_dir else Path("output")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.diagram_generator = CSDiagramGenerator(str(self.output_dir / "figures"))

    def get_chapters_for_system(self, config: CSThesisConfig) -> List[Dict]:
        """根据系统配置生成章节结构"""
        chapters = []

        for chapter_template in self.STANDARD_CHAPTERS:
            chapter = {
                "title": chapter_template["title"].replace("系统", config.system_name),
                "word_count": chapter_template["word_count"],
                "requirements": self._get_chapter_requirements(chapter_template["title"], config),
                "subsections": []
            }

            # 处理子章节
            for sub in chapter_template.get("subsections", []):
                subsection = {
                    "title": sub["title"].replace("系统", config.system_name),
                    "word_count": sub.get("word_count", 300),
                    "has_figure": sub.get("has_figure", False),
                    "figure_type": sub.get("figure_type", None),
                    "has_code": sub.get("has_code", False)
                }
                chapter["subsections"].append(subsection)

            # 特殊处理：技术章节根据技术栈动态生成子章节
            if "技术" in chapter_template["title"]:
                chapter["subsections"] = self._generate_tech_subsections(config.tech_stack)

            chapters.append(chapter)

        return chapters

    def _get_chapter_requirements(self, chapter_title: str, config: CSThesisConfig) -> str:
        """获取章节写作要求"""
        tech = config.tech_stack
        system_name = config.system_name

        requirements_map = {
            "前言": f"""
介绍{system_name}的研究背景、研究目的与意义。
说明研究内容和思路，阐述研究方法。
突出系统开发的必要性和实用价值。
""",
            "系统开发的技术": f"""
详细介绍开发环境：{tech.get('dev_env', 'IDE')}
介绍编程语言：{tech.get('language', 'Java')}的特点和优势
介绍数据库：{tech.get('database', 'MySQL')}的功能和特性
介绍{tech.get('architecture', 'B/S')}架构模式的优点
""",
            "系统需求分析": f"""
从技术、经济、操作三个方面分析系统可行性。
详细分析{system_name}的功能需求，包含用例图。
分析系统的非功能需求（性能、安全性、可扩展性）。
""",
            "系统框架设计": f"""
明确系统设计目标和原则（实用性、易用性、可维护性、可扩展性）。
设计系统架构（{tech.get('architecture', 'B/S')}三层架构），包含架构图。
详细设计各功能模块。
设计数据库结构，包含E-R图和数据表设计。
""",
            "系统实现及测试分析": f"""
介绍开发环境搭建过程。
展示核心功能模块的实现代码（{tech.get('language', 'Java')}）。
进行系统测试分析，说明测试方法和结果。
"""
        }

        return requirements_map.get(chapter_title, "")

    def _generate_tech_subsections(self, tech_stack: Dict) -> List[Dict]:
        """根据技术栈生成技术章节的子章节"""
        subsections = []

        if tech_stack.get("dev_env"):
            subsections.append({
                "title": f"{tech_stack['dev_env']} 开发环境",
                "word_count": 250
            })

        if tech_stack.get("language"):
            subsections.append({
                "title": f"{tech_stack['language']} 语言",
                "word_count": 250
            })

        if tech_stack.get("database"):
            subsections.append({
                "title": tech_stack['database'],
                "word_count": 250
            })

        if tech_stack.get("architecture"):
            subsections.append({
                "title": f"{tech_stack['architecture']} 体系结构模式",
                "word_count": 250
            })

        return subsections

    def generate_figures(self, config: CSThesisConfig) -> Dict[str, Path]:
        """生成论文所需的所有图表"""
        figures = {}

        # 1. 生成用例图
        if config.actors:
            use_case_path = self.diagram_generator.generate_use_case_diagram(
                system_name=config.system_name,
                actors=config.actors,
                filename="use_case_diagram"
            )
            if use_case_path:
                figures["use_case"] = use_case_path

        # 2. 生成架构图
        layers = self._get_architecture_layers(config.tech_stack)
        arch_path = self.diagram_generator.generate_architecture_diagram(
            system_name=config.system_name,
            layers=layers,
            filename="architecture_diagram"
        )
        if arch_path:
            figures["architecture"] = arch_path

        # 3. 生成 E-R 图
        if config.entities and config.relationships:
            er_path = self.diagram_generator.generate_er_diagram(
                system_name=config.system_name,
                entities=config.entities,
                relationships=config.relationships,
                filename="er_diagram"
            )
            if er_path:
                figures["er"] = er_path

        config.figures = figures
        return figures

    def _get_architecture_layers(self, tech_stack: Dict) -> List[Dict]:
        """根据技术栈生成架构层次（论文规范版 - 简洁清晰）"""
        arch = tech_stack.get("architecture", "B/S")
        language = tech_stack.get("language", "Java")
        database = tech_stack.get("database", "MySQL")

        if arch == "B/S":
            return [
                {"name": "表示层", "components": ["HTML", "CSS", "JavaScript"]},
                {"name": "业务逻辑层", "components": [language, "Spring Boot", "MyBatis"]},
                {"name": "数据访问层", "components": ["JDBC", "连接池"]},
                {"name": "数据库层", "components": [database]}
            ]
        elif arch == "C/S":
            return [
                {"name": "客户端", "components": ["GUI界面", "业务处理"]},
                {"name": "服务器端", "components": ["业务逻辑", "数据处理"]},
                {"name": "数据库", "components": [database]}
            ]
        else:
            return [
                {"name": "前端层", "components": ["用户界面", "交互设计"]},
                {"name": "后端层", "components": ["API接口", "业务逻辑"]},
                {"name": "数据层", "components": [database, "缓存"]}
            ]

    @staticmethod
    def get_default_actors_for_system(system_type: str) -> List[Dict]:
        """根据系统类型获取默认的参与者和用例（论文规范版 - 简洁清晰）"""
        system_actors = {
            "图书馆管理": [
                {"name": "管理员", "use_cases": ["用户管理", "图书管理", "借阅管理", "系统设置"]},
                {"name": "读者", "use_cases": ["图书查询", "借阅图书", "归还图书", "个人中心"]}
            ],
            "学生信息管理": [
                {"name": "管理员", "use_cases": ["学生管理", "班级管理", "成绩管理", "系统设置"]},
                {"name": "教师", "use_cases": ["成绩录入", "学生查询", "班级查询"]},
                {"name": "学生", "use_cases": ["信息查询", "成绩查询", "个人中心"]}
            ],
            "电商": [
                {"name": "管理员", "use_cases": ["商品管理", "订单管理", "用户管理", "数据统计"]},
                {"name": "用户", "use_cases": ["浏览商品", "购物车", "下单支付", "订单查询"]}
            ],
            "医院": [
                {"name": "管理员", "use_cases": ["科室管理", "医生管理", "患者管理"]},
                {"name": "医生", "use_cases": ["接诊患者", "开具处方", "病历管理"]},
                {"name": "患者", "use_cases": ["预约挂号", "查看报告", "缴费结算"]}
            ],
            "default": [
                {"name": "管理员", "use_cases": ["用户管理", "数据管理", "系统设置", "日志查看"]},
                {"name": "用户", "use_cases": ["数据查询", "数据操作", "个人中心"]}
            ]
        }

        for key in system_actors:
            if key in system_type:
                return system_actors[key]
        return system_actors["default"]

    @staticmethod
    def get_default_entities_for_system(system_type: str) -> tuple:
        """根据系统类型获取默认的数据库实体和关系（论文规范版 - 简洁清晰）"""
        system_entities = {
            "图书馆管理": (
                [
                    {"name": "用户", "attributes": ["用户ID", "用户名", "密码", "角色", "状态"]},
                    {"name": "图书", "attributes": ["图书ID", "书名", "作者", "ISBN", "库存"]},
                    {"name": "读者", "attributes": ["读者ID", "姓名", "电话", "类型"]},
                    {"name": "借阅记录", "attributes": ["记录ID", "借阅时间", "应还时间", "状态"]}
                ],
                [
                    {"from": "读者", "to": "借阅记录", "label": "产生", "type": "1:N"},
                    {"from": "图书", "to": "借阅记录", "label": "被借", "type": "1:N"}
                ]
            ),
            "学生信息管理": (
                [
                    {"name": "学生", "attributes": ["学号", "姓名", "性别", "班级ID", "电话"]},
                    {"name": "班级", "attributes": ["班级ID", "班级名称", "专业", "辅导员"]},
                    {"name": "课程", "attributes": ["课程ID", "课程名", "学分", "课时"]},
                    {"name": "成绩", "attributes": ["成绩ID", "学号", "课程ID", "分数"]}
                ],
                [
                    {"from": "班级", "to": "学生", "label": "包含", "type": "1:N"},
                    {"from": "学生", "to": "成绩", "label": "获得", "type": "1:N"},
                    {"from": "课程", "to": "成绩", "label": "对应", "type": "1:N"}
                ]
            ),
            "电商": (
                [
                    {"name": "用户", "attributes": ["用户ID", "用户名", "密码", "手机号"]},
                    {"name": "商品", "attributes": ["商品ID", "名称", "价格", "库存"]},
                    {"name": "订单", "attributes": ["订单ID", "用户ID", "金额", "状态"]},
                    {"name": "订单明细", "attributes": ["明细ID", "订单ID", "商品ID", "数量"]}
                ],
                [
                    {"from": "用户", "to": "订单", "label": "下单", "type": "1:N"},
                    {"from": "订单", "to": "订单明细", "label": "包含", "type": "1:N"},
                    {"from": "商品", "to": "订单明细", "label": "对应", "type": "1:N"}
                ]
            ),
            "default": (
                [
                    {"name": "用户", "attributes": ["用户ID", "用户名", "密码", "角色"]},
                    {"name": "数据", "attributes": ["数据ID", "名称", "内容", "状态"]},
                    {"name": "日志", "attributes": ["日志ID", "操作", "时间", "用户ID"]}
                ],
                [
                    {"from": "用户", "to": "数据", "label": "管理", "type": "1:N"},
                    {"from": "用户", "to": "日志", "label": "产生", "type": "1:N"}
                ]
            )
        }

        for key in system_entities:
            if key in system_type:
                return system_entities[key]
        return system_entities["default"]
