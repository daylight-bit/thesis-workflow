# -*- coding: utf-8 -*-
"""
广西真实数据加载器

从预构建的JSON数据库加载真实数据，为论文生成提供可靠的数据支撑。
所有数据均来自官方统计年鉴、政府工作报告等权威来源。

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import json
import os
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class DataContext:
    """数据上下文，用于传递给AI生成内容"""
    statistics: List[Dict[str, Any]] = field(default_factory=list)
    policies: List[Dict[str, Any]] = field(default_factory=list)
    cases: List[Dict[str, Any]] = field(default_factory=list)
    industry_data: Dict[str, Any] = field(default_factory=dict)

    def to_prompt_context(self) -> str:
        """转换为AI提示词上下文"""
        sections = []
        sections.append("=" * 60)
        sections.append("【广西真实数据素材库】")
        sections.append("⚠️ 重要提示：以下数据均来自官方统计和政府文件！")
        sections.append("⚠️ 写作要求：必须基于这些真实数据，禁止编造！")
        sections.append("=" * 60)

        # 统计数据
        if self.statistics:
            sections.append("\n## 📊 统计数据")
            for item in self.statistics:
                sections.append(f"\n【{item.get('name', '数据')}】")
                sections.append(f"  数值：{item.get('value')} {item.get('unit', '')}")
                if item.get('year'):
                    sections.append(f"  年份：{item.get('year')}")
                if item.get('growth'):
                    sections.append(f"  增长：{item.get('growth')}")
                sections.append(f"  来源：{item.get('source', '广西统计年鉴')}")

        # 政策文件
        if self.policies:
            sections.append("\n## 📜 政策文件")
            for i, policy in enumerate(self.policies, 1):
                sections.append(f"\n【政策{i}】{policy.get('title', '')}")
                sections.append(f"  发布年份：{policy.get('year', '')}")
                sections.append(f"  发布机构：{policy.get('issuer', '')}")
                if policy.get('key_points'):
                    sections.append("  主要内容：")
                    for point in policy.get('key_points', []):
                        sections.append(f"    - {point}")
                sections.append(f"  来源：{policy.get('source', '')}")

        # 行业数据
        if self.industry_data:
            sections.append("\n## 📈 行业专项数据")
            for category, data in self.industry_data.items():
                sections.append(f"\n### {category}")
                self._format_nested_data(data, sections, indent=2)

        sections.append("\n" + "=" * 60)
        sections.append("【写作规范】")
        sections.append("1. 引用数据时必须标注来源")
        sections.append("2. 不得编造上述素材中没有的数据")
        sections.append("3. 可以对数据进行分析、对比和解读")
        sections.append("4. 数据引用格式：根据XX统计，2024年广西XX达到XX")
        sections.append("=" * 60)

        return "\n".join(sections)

    def _format_nested_data(
        self,
        data: Any,
        sections: List[str],
        indent: int = 0
    ) -> None:
        """递归格式化嵌套数据"""
        prefix = "  " * indent
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, dict):
                    if 'value' in value:
                        # 这是一个数据项
                        line = f"{prefix}{key}: {value.get('value')} {value.get('unit', '')}"
                        if value.get('growth'):
                            line += f" (增长{value.get('growth')})"
                        if value.get('source'):
                            line += f" [{value.get('source')}]"
                        sections.append(line)
                    else:
                        sections.append(f"{prefix}{key}:")
                        self._format_nested_data(value, sections, indent + 1)
                else:
                    sections.append(f"{prefix}{key}: {value}")


class GuangxiDataLoader:
    """广西真实数据加载器"""

    # 专业与数据类别的映射
    MAJOR_DATA_MAPPING = {
        "工商管理": ["finance_data", "digital_economy"],
        "行政管理": ["social_work_data", "finance_data"],
        "会计学": ["finance_data", "digital_economy"],
        "金融学": ["finance_data", "digital_economy"],
        "法学": ["social_work_data"],
        "汉语言文学": ["tourism_data", "social_work_data"],
        "学前教育": ["education_data"],
        "小学教育": ["education_data"],
        "计算机科学与技术": ["digital_economy"],
        "土木工程": ["construction_data"],
        "护理学": ["healthcare_data"],
        "药学": ["healthcare_data"],
        "农村区域发展": ["rural_data", "tourism_data"],
        "社会工作": ["social_work_data"],
    }

    # 专业与政策类别的映射
    MAJOR_POLICY_MAPPING = {
        "工商管理": ["finance_policies", "digital_policies"],
        "行政管理": ["social_work_policies"],
        "会计学": ["finance_policies"],
        "金融学": ["finance_policies"],
        "学前教育": ["education_policies"],
        "小学教育": ["education_policies"],
        "计算机科学与技术": ["digital_policies"],
        "土木工程": [],
        "护理学": ["healthcare_policies"],
        "药学": ["healthcare_policies"],
        "农村区域发展": ["rural_policies", "tourism_policies"],
        "社会工作": ["social_work_policies"],
    }

    def __init__(self, data_dir: Optional[str] = None):
        """初始化数据加载器"""
        if data_dir is None:
            # 默认数据目录
            current_dir = Path(__file__).parent.parent.parent
            data_dir = current_dir / "data"
        self.data_dir = Path(data_dir)

        # 加载所有数据
        self.real_data = self._load_json("guangxi_real_data.json")
        self.industry_data = self._load_json("guangxi_industry_data.json")
        self.policies = self._load_json("guangxi_policies.json")

    def _load_json(self, filename: str) -> Dict[str, Any]:
        """加载JSON文件"""
        filepath = self.data_dir / filename
        if filepath.exists():
            with open(filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}

    def get_data_for_major(self, major: str) -> DataContext:
        """根据专业获取相关数据"""
        context = DataContext()

        # 获取统计数据
        context.statistics = self._get_statistics_for_major(major)

        # 获取政策文件
        context.policies = self._get_policies_for_major(major)

        # 获取行业数据
        context.industry_data = self._get_industry_data_for_major(major)

        return context

    def _get_statistics_for_major(self, major: str) -> List[Dict[str, Any]]:
        """获取专业相关的统计数据"""
        stats = []

        # 基础经济数据（所有专业通用）
        economic = self.real_data.get("economic_data", {})
        if economic:
            # GDP数据
            gdp = economic.get("gdp", {})
            for year, data in gdp.items():
                if isinstance(data, dict):
                    stats.append({
                        "name": f"广西GDP({year}年)",
                        "value": data.get("value"),
                        "unit": data.get("unit", "亿元"),
                        "year": year,
                        "growth": data.get("growth"),
                        "source": data.get("source", "广西统计年鉴")
                    })

        # 根据专业获取特定数据
        data_categories = self.MAJOR_DATA_MAPPING.get(major, [])

        # 农村数据
        if "rural_data" in data_categories or major == "农村区域发展":
            rural = self.real_data.get("rural_data", {})
            self._extract_category_stats(rural, stats, "农村")

        # 教育数据
        if "education_data" in data_categories or "教育" in major:
            edu = self.real_data.get("education_data", {})
            self._extract_education_stats(edu, stats)

        return stats

    def _extract_category_stats(
        self,
        data: Dict,
        stats: List,
        prefix: str
    ) -> None:
        """提取分类统计数据"""
        # 字段名称中英文映射
        field_names = {
            "rural_population": "农村人口",
            "rural_per_capita_income": "农村居民人均可支配收入",
            "agricultural_output": "农业总产值",
            "grain_production": "粮食产量",
            "rural_ecommerce": "农村电商",
            "poverty_alleviation": "脱贫攻坚",
            "lifted_population": "脱贫人口",
            "lifted_counties": "脱贫县",
        }
        for key, value in data.items():
            if isinstance(value, dict):
                display_name = field_names.get(key, key)
                for year, year_data in value.items():
                    if isinstance(year_data, dict) and 'value' in year_data:
                        stats.append({
                            "name": f"广西{display_name}({year}年)",
                            "value": year_data.get("value"),
                            "unit": year_data.get("unit", ""),
                            "year": year,
                            "growth": year_data.get("growth"),
                            "source": year_data.get("source", "广西统计年鉴")
                        })

    def _extract_education_stats(
        self,
        edu_data: Dict,
        stats: List
    ) -> None:
        """提取教育统计数据"""
        for level, level_data in edu_data.items():
            if isinstance(level_data, dict):
                for metric, metric_data in level_data.items():
                    if isinstance(metric_data, dict):
                        for year, year_data in metric_data.items():
                            if isinstance(year_data, dict) and 'value' in year_data:
                                stats.append({
                                    "name": f"广西{level}{metric}({year}年)",
                                    "value": year_data.get("value"),
                                    "unit": year_data.get("unit", ""),
                                    "year": year,
                                    "source": year_data.get("source", "广西教育厅")
                                })

    def _get_policies_for_major(self, major: str) -> List[Dict[str, Any]]:
        """获取专业相关的政策文件"""
        policies = []
        policy_categories = self.MAJOR_POLICY_MAPPING.get(major, [])

        for category in policy_categories:
            category_policies = self.policies.get(category, [])
            policies.extend(category_policies)

        return policies

    def _get_industry_data_for_major(self, major: str) -> Dict[str, Any]:
        """获取专业相关的行业数据"""
        industry = {}
        data_categories = self.MAJOR_DATA_MAPPING.get(major, [])

        for category in data_categories:
            if category in self.industry_data:
                industry[category] = self.industry_data[category]

        return industry

    def get_data_for_topic(
        self,
        topic: str,
        major: str,
        chapter_title: Optional[str] = None
    ) -> DataContext:
        """根据论文主题和章节获取相关数据"""
        # 首先获取专业相关数据
        context = self.get_data_for_major(major)

        # 根据主题关键词筛选更相关的数据
        topic_keywords = self._extract_keywords(topic)
        if chapter_title:
            topic_keywords.extend(self._extract_keywords(chapter_title))

        # 添加主题相关的额外数据
        self._enrich_with_topic_data(context, topic_keywords)

        return context

    def _extract_keywords(self, text: str) -> List[str]:
        """从文本中提取关键词"""
        keywords = []
        # 常见主题关键词
        topic_patterns = [
            "乡村振兴", "农村", "电商", "旅游", "教育", "医疗", "护理",
            "金融", "普惠", "数字", "养老", "社会工作", "学前", "幼儿园",
            "企业", "管理", "会计", "财务", "法律", "文化", "建筑"
        ]
        for pattern in topic_patterns:
            if pattern in text:
                keywords.append(pattern)
        return keywords

    def _enrich_with_topic_data(
        self,
        context: DataContext,
        keywords: List[str]
    ) -> None:
        """根据关键词丰富数据上下文"""
        # 旅游相关
        if any(k in ["旅游", "文化", "乡村振兴"] for k in keywords):
            tourism = self.industry_data.get("tourism_data", {})
            if tourism and "tourism_data" not in context.industry_data:
                context.industry_data["旅游数据"] = tourism

        # 医疗护理相关
        if any(k in ["医疗", "护理", "健康"] for k in keywords):
            healthcare = self.industry_data.get("healthcare_data", {})
            if healthcare and "healthcare_data" not in context.industry_data:
                context.industry_data["医疗卫生数据"] = healthcare

        # 数字经济相关
        if any(k in ["数字", "电商", "互联网"] for k in keywords):
            digital = self.industry_data.get("digital_economy", {})
            if digital and "digital_economy" not in context.industry_data:
                context.industry_data["数字经济数据"] = digital

        # 社会工作相关
        if any(k in ["社会工作", "养老", "社区"] for k in keywords):
            social = self.industry_data.get("social_work_data", {})
            if social and "social_work_data" not in context.industry_data:
                context.industry_data["社会工作数据"] = social


def get_real_data_context(
    major: str,
    topic: str,
    chapter_title: Optional[str] = None
) -> str:
    """
    便捷函数：获取真实数据上下文字符串

    Args:
        major: 专业名称
        topic: 论文主题
        chapter_title: 章节标题（可选）

    Returns:
        格式化的数据上下文字符串，可直接用于AI提示词
    """
    loader = GuangxiDataLoader()
    context = loader.get_data_for_topic(topic, major, chapter_title)
    return context.to_prompt_context()


# 测试代码
if __name__ == "__main__":
    # 测试数据加载
    loader = GuangxiDataLoader()

    # 测试农村区域发展专业
    print("=" * 60)
    print("测试：农村区域发展专业")
    print("=" * 60)
    context = loader.get_data_for_topic(
        topic="广西农村电商发展研究",
        major="农村区域发展",
        chapter_title="广西农村电商发展现状"
    )
    print(context.to_prompt_context()[:2000])

    print("\n" + "=" * 60)
    print("测试：护理学专业")
    print("=" * 60)
    context2 = loader.get_data_for_topic(
        topic="广西基层医疗护理服务研究",
        major="护理学",
        chapter_title="广西护理人才队伍建设"
    )
    print(context2.to_prompt_context()[:2000])
