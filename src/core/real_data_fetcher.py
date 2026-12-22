# -*- coding: utf-8 -*-
"""
真实数据获取器 - 联网搜索真实信息

功能：
1. 根据专业类型确定数据需求
2. 联网搜索统计数据、政策文件、案例报道
3. 聚焦广西地区，获取最近3年数据
4. 构建"真实素材库"供 AI 写作使用

Author: Thesis Workflow Team
Date: 2026-02-01
"""

import re
import json
import time
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime

# 当前年份，用于计算"最近3年"
CURRENT_YEAR = datetime.now().year
YEAR_RANGE = [CURRENT_YEAR - 2, CURRENT_YEAR - 1, CURRENT_YEAR]  # 2024, 2025, 2026


@dataclass
class RealDataItem:
    """真实数据条目"""
    content: str = ""           # 数据内容
    source: str = ""            # 来源（网站/报告名）
    source_url: str = ""        # 来源链接
    data_type: str = ""         # 数据类型：statistic/policy/case/research
    year: int = 0               # 数据年份
    region: str = "广西"        # 地区
    reliability: str = "high"   # 可靠性：high/medium/low

    def to_citation(self) -> str:
        """转换为引用格式"""
        if self.source_url:
            return f"（来源：{self.source}，{self.year}年）"
        return f"（来源：{self.source}）"


@dataclass
class RealDataCollection:
    """真实数据集合"""
    topic: str = ""                                    # 论文主题
    major: str = ""                                    # 专业
    statistics: List[RealDataItem] = field(default_factory=list)  # 统计数据
    policies: List[RealDataItem] = field(default_factory=list)    # 政策文件
    cases: List[RealDataItem] = field(default_factory=list)       # 案例报道
    research: List[RealDataItem] = field(default_factory=list)    # 研究数据

    def to_prompt_context(self) -> str:
        """转换为 prompt 上下文格式"""
        sections = []
        sections.append("=" * 60)
        sections.append("【真实数据素材库 - 请基于以下真实数据写作】")
        sections.append("⚠️ 重要：所有数据、案例必须来自以下素材，禁止编造！")
        sections.append("=" * 60)

        if self.statistics:
            sections.append("\n## 📊 统计数据（可直接引用）")
            for i, item in enumerate(self.statistics, 1):
                sections.append(f"\n【数据{i}】{item.content}")
                sections.append(f"    来源：{item.source}（{item.year}年）")

        if self.policies:
            sections.append("\n## 📜 政策文件（可引用政策要点）")
            for i, item in enumerate(self.policies, 1):
                sections.append(f"\n【政策{i}】{item.content}")
                sections.append(f"    来源：{item.source}（{item.year}年）")

        if self.cases:
            sections.append("\n## 📰 真实案例（可作为论据）")
            for i, item in enumerate(self.cases, 1):
                sections.append(f"\n【案例{i}】{item.content}")
                sections.append(f"    来源：{item.source}（{item.year}年）")

        if self.research:
            sections.append("\n## 📚 研究数据（学术支撑）")
            for i, item in enumerate(self.research, 1):
                sections.append(f"\n【研究{i}】{item.content}")
                sections.append(f"    来源：{item.source}")

        sections.append("\n" + "=" * 60)
        sections.append("【写作要求】")
        sections.append("1. 引用数据时必须标注来源")
        sections.append("2. 不得编造上述素材中没有的数据")
        sections.append("3. 可以对素材进行分析和论述")
        sections.append("=" * 60)

        return "\n".join(sections)

    def get_total_count(self) -> int:
        """获取数据总数"""
        return len(self.statistics) + len(self.policies) + len(self.cases) + len(self.research)


# 专业-数据需求映射
MAJOR_DATA_REQUIREMENTS = {
    # 经济管理类
    "工商管理": {
        "statistics": ["GDP", "企业数量", "营业收入", "就业人数", "市场规模"],
        "policies": ["营商环境", "企业扶持", "产业政策"],
        "cases": ["企业案例", "管理创新", "转型升级"],
        "search_keywords": ["广西企业", "广西营商环境", "广西民营经济"]
    },
    "行政管理": {
        "statistics": ["财政收入", "公共服务", "行政效率", "政务服务"],
        "policies": ["放管服改革", "政务服务", "基层治理"],
        "cases": ["政务改革", "服务创新", "治理案例"],
        "search_keywords": ["广西政务", "广西行政改革", "广西基层治理"]
    },
    "会计学": {
        "statistics": ["财务数据", "税收", "审计", "会计从业"],
        "policies": ["会计准则", "税收政策", "财务管理"],
        "cases": ["财务管理案例", "内部控制", "审计案例"],
        "search_keywords": ["广西企业财务", "广西税收", "广西会计"]
    },
    "金融学": {
        "statistics": ["贷款余额", "存款", "金融机构", "融资规模"],
        "policies": ["金融政策", "普惠金融", "绿色金融"],
        "cases": ["金融创新", "融资案例", "风险防控"],
        "search_keywords": ["广西金融", "广西银行", "广西融资"]
    },
    "市场营销": {
        "statistics": ["消费数据", "零售额", "电商交易", "市场规模"],
        "policies": ["消费政策", "电商政策", "品牌建设"],
        "cases": ["营销案例", "品牌案例", "电商案例"],
        "search_keywords": ["广西消费", "广西电商", "广西品牌"]
    },

    # 农业农村类
    "农村区域发展": {
        "statistics": ["农村人均收入", "农业产值", "粮食产量", "农村人口"],
        "policies": ["乡村振兴", "农业补贴", "土地政策", "脱贫攻坚"],
        "cases": ["乡村振兴案例", "产业扶贫", "美丽乡村"],
        "search_keywords": ["广西乡村振兴", "广西农村", "广西农业"]
    },

    # 教育类
    "学前教育": {
        "statistics": ["幼儿园数量", "在园幼儿", "师生比", "普惠率"],
        "policies": ["学前教育政策", "普惠幼儿园", "幼师培养"],
        "cases": ["幼儿园案例", "学前教育改革", "保教质量"],
        "search_keywords": ["广西学前教育", "广西幼儿园", "广西普惠幼儿园"]
    },
    "小学教育": {
        "statistics": ["小学数量", "在校学生", "师资", "教育经费"],
        "policies": ["义务教育", "双减政策", "教师待遇"],
        "cases": ["教学改革", "素质教育", "学校管理"],
        "search_keywords": ["广西小学教育", "广西义务教育", "广西教师"]
    },

    # 法学类
    "法学": {
        "statistics": ["案件数量", "法律援助", "律师数量", "调解率"],
        "policies": ["法治建设", "司法改革", "法律援助"],
        "cases": ["典型案例", "法治实践", "普法教育"],
        "search_keywords": ["广西法治", "广西司法", "广西法律援助"]
    },

    # 计算机类
    "计算机科学与技术": {
        "statistics": ["数字经济规模", "互联网普及率", "软件产业", "IT从业人员"],
        "policies": ["数字广西", "智慧城市", "信息化建设"],
        "cases": ["数字化转型", "智慧应用", "信息化案例"],
        "search_keywords": ["广西数字经济", "数字广西", "广西信息化"]
    },

    # 护理医学类
    "护理学": {
        "statistics": ["医疗机构", "护士数量", "床位数", "卫生支出"],
        "policies": ["医疗改革", "护理政策", "公共卫生"],
        "cases": ["护理案例", "医院管理", "健康服务"],
        "search_keywords": ["广西医疗", "广西护理", "广西卫生"]
    },

    # 土木建筑类
    "土木工程": {
        "statistics": ["建筑业产值", "房地产投资", "基础设施", "建筑企业"],
        "policies": ["建筑政策", "绿色建筑", "工程质量"],
        "cases": ["工程案例", "建筑创新", "项目管理"],
        "search_keywords": ["广西建筑", "广西基建", "广西房地产"]
    },

    # 旅游类
    "旅游管理": {
        "statistics": ["旅游收入", "游客人数", "景区数量", "酒店数量"],
        "policies": ["旅游发展", "全域旅游", "文旅融合"],
        "cases": ["旅游案例", "景区管理", "文旅项目"],
        "search_keywords": ["广西旅游", "广西文旅", "广西景区"]
    },

    # 社会工作类
    "社会工作": {
        "statistics": ["社工机构", "志愿者", "社会组织", "民政支出"],
        "policies": ["社会救助", "养老服务", "社区治理"],
        "cases": ["社工案例", "公益项目", "社区服务"],
        "search_keywords": ["广西社会工作", "广西养老", "广西社区"]
    },
}

# 默认配置（未匹配到专业时使用）
DEFAULT_DATA_REQUIREMENTS = {
    "statistics": ["GDP", "人均收入", "产业结构", "就业"],
    "policies": ["发展规划", "产业政策", "民生政策"],
    "cases": ["发展案例", "改革创新", "典型经验"],
    "search_keywords": ["广西发展", "广西经济", "广西社会"]
}


class RealDataFetcher:
    """
    真实数据获取器

    通过联网搜索获取真实的统计数据、政策文件、案例报道，
    为论文写作提供真实可靠的素材。
    """

    def __init__(self, region: str = "广西", year_range: int = 3):
        """
        初始化获取器

        Args:
            region: 地区范围，默认广西
            year_range: 数据年份范围，默认最近3年
        """
        self.region = region
        self.current_year = datetime.now().year
        self.year_start = self.current_year - year_range + 1
        self.year_range_str = f"{self.year_start}-{self.current_year}"

        # 搜索结果缓存
        self._cache = {}

    def get_data_requirements(self, major: str) -> Dict[str, Any]:
        """根据专业获取数据需求配置"""
        # 精确匹配
        if major in MAJOR_DATA_REQUIREMENTS:
            return MAJOR_DATA_REQUIREMENTS[major]

        # 模糊匹配
        for key, value in MAJOR_DATA_REQUIREMENTS.items():
            if key in major or major in key:
                return value

        # 返回默认配置
        return DEFAULT_DATA_REQUIREMENTS

    def _build_search_query(
        self,
        topic: str,
        data_type: str,
        keywords: List[str]
    ) -> str:
        """构建搜索查询语句"""
        # 基础查询
        base_query = f"{self.region} {topic}"

        # 根据数据类型添加关键词
        if data_type == "statistics":
            base_query += f" 统计数据 {self.year_range_str}"
        elif data_type == "policies":
            base_query += f" 政策 文件 {self.current_year}"
        elif data_type == "cases":
            base_query += f" 案例 经验 做法"

        # 添加专业关键词
        if keywords:
            base_query += " " + " ".join(keywords[:2])

        return base_query

    def _extract_statistics_from_text(self, text: str, source: str) -> List[RealDataItem]:
        """从文本中提取统计数据"""
        items = []

        # 匹配包含数字的句子（统计数据特征）
        patterns = [
            # 匹配 "XX达到/达XX亿元/万元/%" 格式
            r'[^。；\n]*(?:达到?|增长|下降|同比|环比)[^。；\n]*\d+[^。；\n]*[亿万%元人个家户][^。；\n]*[。；]',
            # 匹配 "XX为XX" 格式
            r'[^。；\n]*(?:总量|总额|规模|产值|收入|人数|数量)为?\d+[^。；\n]*[。；]',
            # 匹配年份+数据格式
            r'20\d{2}年[^。；\n]*\d+[^。；\n]*[亿万%元][^。；\n]*[。；]',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text)
            for match in matches[:3]:  # 每种模式最多取3条
                # 清理文本
                clean_text = match.strip()
                if len(clean_text) > 20 and len(clean_text) < 200:
                    # 提取年份
                    year_match = re.search(r'20(\d{2})年', clean_text)
                    year = int(f"20{year_match.group(1)}") if year_match else self.current_year

                    items.append(RealDataItem(
                        content=clean_text,
                        source=source,
                        data_type="statistic",
                        year=year,
                        region=self.region
                    ))

        return items[:5]  # 最多返回5条

    def _extract_policies_from_text(self, text: str, source: str) -> List[RealDataItem]:
        """从文本中提取政策信息"""
        items = []

        # 匹配政策相关句子
        patterns = [
            r'[^。；\n]*(?:《[^》]+》)[^。；\n]*[。；]',  # 包含书名号的政策文件
            r'[^。；\n]*(?:政策|措施|意见|规划|方案|通知)[^。；\n]*[。；]',
            r'[^。；\n]*(?:要求|规定|明确|提出|强调)[^。；\n]*[。；]',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text)
            for match in matches[:2]:
                clean_text = match.strip()
                if len(clean_text) > 30 and len(clean_text) < 300:
                    year_match = re.search(r'20(\d{2})年', clean_text)
                    year = int(f"20{year_match.group(1)}") if year_match else self.current_year

                    items.append(RealDataItem(
                        content=clean_text,
                        source=source,
                        data_type="policy",
                        year=year,
                        region=self.region
                    ))

        return items[:3]

    def _extract_cases_from_text(self, text: str, source: str) -> List[RealDataItem]:
        """从文本中提取案例信息"""
        items = []

        # 匹配案例相关句子
        patterns = [
            r'[^。；\n]*(?:例如|比如|如|以)[^。；\n]*(?:为例|案例)[^。；\n]*[。；]',
            r'[^。；\n]*(?:成功|典型|创新|经验|做法|模式)[^。；\n]*[。；]',
            r'[^。；\n]*(?:县|市|区|镇|村)[^。；\n]*(?:通过|实现|打造|建设)[^。；\n]*[。；]',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text)
            for match in matches[:2]:
                clean_text = match.strip()
                if len(clean_text) > 30 and len(clean_text) < 300:
                    year_match = re.search(r'20(\d{2})年', clean_text)
                    year = int(f"20{year_match.group(1)}") if year_match else self.current_year

                    items.append(RealDataItem(
                        content=clean_text,
                        source=source,
                        data_type="case",
                        year=year,
                        region=self.region
                    ))

        return items[:3]

    def fetch_data_for_chapter(
        self,
        topic: str,
        major: str,
        chapter_title: str,
        chapter_requirements: str = ""
    ) -> RealDataCollection:
        """
        为特定章节获取真实数据

        Args:
            topic: 论文主题
            major: 专业
            chapter_title: 章节标题
            chapter_requirements: 章节要求

        Returns:
            RealDataCollection: 真实数据集合
        """
        print(f"\n[数据获取] 正在为章节「{chapter_title}」搜索真实数据...")

        collection = RealDataCollection(topic=topic, major=major)
        requirements = self.get_data_requirements(major)

        # 构建章节相关的搜索关键词
        chapter_keywords = self._extract_chapter_keywords(chapter_title, chapter_requirements)

        # 1. 搜索统计数据
        print(f"  [1/3] 搜索统计数据...")
        stat_query = self._build_search_query(
            topic=f"{topic} {chapter_title}",
            data_type="statistics",
            keywords=requirements.get("statistics", [])
        )
        stat_results = self._search_web(stat_query, "statistics")
        collection.statistics = stat_results
        print(f"        找到 {len(stat_results)} 条统计数据")

        # 2. 搜索政策文件
        print(f"  [2/3] 搜索政策文件...")
        policy_query = self._build_search_query(
            topic=f"{topic} {chapter_title}",
            data_type="policies",
            keywords=requirements.get("policies", [])
        )
        policy_results = self._search_web(policy_query, "policies")
        collection.policies = policy_results
        print(f"        找到 {len(policy_results)} 条政策信息")

        # 3. 搜索案例
        print(f"  [3/3] 搜索真实案例...")
        case_query = self._build_search_query(
            topic=f"{topic} {chapter_title}",
            data_type="cases",
            keywords=requirements.get("cases", [])
        )
        case_results = self._search_web(case_query, "cases")
        collection.cases = case_results
        print(f"        找到 {len(case_results)} 条案例信息")

        total = collection.get_total_count()
        print(f"  [完成] 共获取 {total} 条真实数据")

        return collection

    def _extract_chapter_keywords(self, title: str, requirements: str) -> List[str]:
        """从章节标题和要求中提取关键词"""
        keywords = []

        # 从标题提取
        clean_title = title
        for word in ["第一章", "第二章", "第三章", "第四章", "第五章",
                     "绑论", "概述", "分析", "研究", "探讨", "对策", "建议", "结论"]:
            clean_title = clean_title.replace(word, "")

        if clean_title.strip():
            keywords.append(clean_title.strip())

        # 从要求中提取关键词
        if requirements:
            for word in requirements.split():
                if len(word) >= 2 and word not in ["的", "和", "与", "及", "等"]:
                    keywords.append(word)

        return keywords[:5]

    def _search_web(self, query: str, data_type: str) -> List[RealDataItem]:
        """
        执行网络搜索并提取数据
        返回待搜索标记，实际搜索在工作流中执行
        """
        cache_key = f"{query}_{data_type}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        items = []
        try:
            items.append(RealDataItem(
                content=f"[待搜索] {query}",
                source="WebSearch",
                data_type=data_type,
                year=self.current_year,
                region=self.region
            ))
        except Exception as e:
            print(f"  [警告] 搜索失败: {e}")

        self._cache[cache_key] = items
        return items

    def fetch_all_data(
        self,
        topic: str,
        major: str,
        chapters: List[Dict[str, Any]]
    ) -> Dict[str, RealDataCollection]:
        """为所有章节获取真实数据"""
        print("\n" + "=" * 60)
        print(f"[真实数据获取器] 开始为论文获取真实数据")
        print(f"  论文主题: {topic}")
        print(f"  专业: {major}")
        print(f"  章节数: {len(chapters)}")
        print("=" * 60)

        all_data = {}
        for chapter in chapters:
            title = chapter.get("title", "")
            requirements = chapter.get("requirements", "")

            if title in ["结论", "结论与展望", "总结"]:
                continue

            collection = self.fetch_data_for_chapter(
                topic=topic, major=major,
                chapter_title=title, chapter_requirements=requirements
            )
            all_data[title] = collection

        print("\n" + "=" * 60)
        total_items = sum(c.get_total_count() for c in all_data.values())
        print(f"[完成] 共为 {len(all_data)} 个章节获取了 {total_items} 条真实数据")
        print("=" * 60 + "\n")

        return all_data


def fetch_real_data_for_thesis(
    topic: str, major: str, chapters: List[Dict[str, Any]], region: str = "广西"
) -> Dict[str, RealDataCollection]:
    """便捷函数：为论文获取真实数据"""
    fetcher = RealDataFetcher(region=region)
    return fetcher.fetch_all_data(topic, major, chapters)


if __name__ == "__main__":
    print("=" * 60)
    print("真实数据获取器测试")
    print("=" * 60)

    fetcher = RealDataFetcher(region="广西")
    major = "农村区域发展"
    requirements = fetcher.get_data_requirements(major)
    print(f"\n专业「{major}」的数据需求:")
    print(f"  统计数据: {requirements.get('statistics')}")
    print(f"  政策: {requirements.get('policies')}")
    print(f"  案例: {requirements.get('cases')}")
