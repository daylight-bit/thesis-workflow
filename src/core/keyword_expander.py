# -*- coding: utf-8 -*-
"""
关键词扩展引擎 v1.0

从论文题目智能提取、清洗、扩展搜索关键词，生成多轮同心圆搜索策略。
供所有参考文献获取器共享使用。

核心能力：
1. 智能清洗：长题目 → 短关键词
2. 多维提取：地域词 + 核心概念词 + 领域词
3. 同心圆策略：精准组合 → 宽泛组合 → 兜底组合
4. 空格分隔：利用知网 AND 逻辑提高召回率

Author: Thesis Workflow Team
Date: 2026-02-06
"""

import re
from typing import List, Set


class KeywordExpander:
    """关键词扩展引擎"""

    # 干扰词（从题目中移除）
    NOISE_WORDS = [
        "研究", "分析", "探讨", "探究", "浅析", "浅谈", "试论", "论",
        "关于", "基于", "视角下", "背景下", "视域下", "视野下",
        "以", "为例", "——", "—", "的", "与", "及", "和",
        "问题", "对策", "建议", "思考", "路径", "策略",
        "困境", "挑战", "机遇", "现状", "发展",
    ]

    # 地域关键词（含县级重要地名）
    REGIONS = [
        "广西", "南宁", "柳州", "桂林", "梧州", "北海",
        "防城港", "钦州", "贵港", "玉林", "百色", "贺州",
        "河池", "来宾", "崇左", "凭祥", "东兴", "靖西",
        "武鸣", "横州", "宾阳", "桂平", "北流", "岑溪",
        # 县级重要旅游/经济地名
        "阳朔", "龙胜", "兴安", "恭城", "荔浦", "平乐",
        "融水", "三江", "金秀", "大新", "德天", "涠洲岛",
        "巴马", "上林", "马山", "隆安", "容县", "博白",
    ]

    # 核心概念词（4字优先）
    CORE_PHRASES_4 = [
        "边民互市", "互市贸易", "边境贸易", "跨境电商", "农村电商",
        "基层治理", "社会治理", "乡村振兴", "精准扶贫", "法治建设",
        "地理标志", "知识产权", "品牌保护", "文化遗产", "生态保护",
        "数字经济", "营商环境", "公共服务", "行政执法", "民族文化",
        "纠纷解决", "多元化解", "法律保护", "权益保障", "产业发展",
        "食品安全", "质量监管", "市场监管", "消费维权", "劳动保障",
        "社区矫正", "法律援助", "人民调解", "行政复议", "行政诉讼",
        "土地流转", "集体经济", "合作经济", "家庭农场", "农业产业",
        "文化旅游", "全域旅游", "红色旅游", "生态旅游", "乡村旅游",
        "学前教育", "职业教育", "继续教育", "远程教育", "素质教育",
        "家校社协同", "协同育人", "危机干预", "心理健康", "心理危机",
        "心理干预", "健康教育", "心理辅导", "家校协同", "学校心理",
        "养老服务", "医疗保障", "社会保险", "住房保障", "社会救助",
        "金融科技", "普惠金融", "绿色金融", "供应链金融", "农村金融",
        # 旅游管理类核心词
        "文旅融合", "景区管理", "景区经营", "旅游开发", "旅游管理",
        "旅游经济", "旅游规划", "旅游营销", "智慧旅游", "研学旅游",
        "康养旅游", "夜间经济", "文旅产业", "旅游扶贫", "全域旅游",
        "遗产保护", "非遗传承", "文化传承", "民俗旅游", "体育旅游",
        # 经营管理类核心词
        "经营管理", "品牌建设", "服务质量", "游客满意", "运营模式",
        "商业模式", "创新驱动", "高质量发展", "转型升级", "融合发展",
    ]

    # 领域词（2字）
    DOMAIN_WORDS = [
        "法律", "法治", "司法", "行政", "管理", "经济", "贸易",
        "农业", "农村", "电商", "文化", "教育", "旅游", "金融",
        "护理", "医疗", "健康", "养老", "社区", "环境", "生态",
        "心理", "危机", "干预", "协同", "学生", "儿童", "学校",
        "财务", "会计", "审计", "税务", "保险", "投资", "信贷",
        "物流", "营销", "人力", "档案", "信息", "网络", "安全",
    ]

    # 领域兜底映射
    FALLBACK_MAP = {
        "边民互市": ["边境贸易", "互市 贸易", "边民 贸易"],
        "互市贸易": ["边境 贸易", "跨境 贸易"],
        "地理标志": ["地理标志 保护", "农产品 品牌"],
        "基层治理": ["社会治理", "基层 法治"],
        "乡村振兴": ["农村 发展", "乡村 建设"],
        "跨境电商": ["跨境 贸易", "电子商务"],
        "纠纷解决": ["纠纷 化解", "纠纷 调解"],
        "多元化解": ["纠纷 化解 机制", "矛盾 化解"],
        "食品安全": ["食品 监管", "食品 质量"],
        "行政执法": ["执法 规范", "行政 监管"],
        "法治建设": ["依法治理", "法治 保障"],
        "数字经济": ["数字化 转型", "信息化 建设"],
        "营商环境": ["营商 优化", "政务 服务"],
        "公共服务": ["公共 管理", "政府 服务"],
        # 旅游管理类兜底映射
        "文旅融合": ["文化 旅游 融合", "文旅 产业", "文化旅游"],
        "景区管理": ["景区 经营", "旅游景区 管理", "景区 服务"],
        "景区经营": ["景区 管理 创新", "景区 运营", "旅游景区"],
        "旅游开发": ["旅游资源 开发", "旅游 规划"],
        "旅游管理": ["旅游 经营", "旅游业 管理"],
        "全域旅游": ["全域旅游 示范", "旅游 发展"],
        "生态旅游": ["生态 旅游 发展", "绿色 旅游"],
        "乡村旅游": ["乡村 旅游 发展", "农旅 融合"],
        "经营管理": ["经营 创新", "管理 模式", "运营 管理"],
        "融合发展": ["产业 融合", "协同 发展"],
    }

    def __init__(self):
        self._seen: Set[str] = set()

    def clean_keyword(self, keyword: str) -> str:
        """
        智能清洗关键词：长题目 → 短搜索词（10-15字）

        v2.0: 从副标题中提取案例关键词，不再简单丢弃
        """
        if not keyword:
            return keyword
        original = keyword
        result = keyword

        # 处理副标题：提取主标题，但保留副标题中的案例关键词
        subtitle_keywords = []
        for sep in ["——", "—", "："]:
            if sep in result:
                parts = result.split(sep)
                result = parts[0]
                # 从副标题提取地名和核心词
                subtitle = sep.join(parts[1:])
                for r in self.REGIONS:
                    if r in subtitle and r not in result:
                        subtitle_keywords.append(r)
                for phrase in self.CORE_PHRASES_4:
                    if phrase in subtitle and phrase not in result:
                        subtitle_keywords.append(phrase)
                break

        # 移除干扰词
        for noise in self.NOISE_WORDS:
            result = result.replace(noise, "")

        # 清理标点和空白
        result = re.sub(
            r'[,，、:：;；。.!！?？()（）\[\]【】""\'\'"\s]+', '', result
        )

        # 长度控制：优先保留核心词组
        if len(result) > 15:
            for phrase in self.CORE_PHRASES_4:
                if phrase in result:
                    idx = result.find(phrase)
                    start = max(0, idx - 5)
                    end = min(len(result), idx + len(phrase) + 5)
                    result = result[start:end]
                    break
            else:
                result = result[:12]

        if len(result) > 15:
            result = result[:12]

        # 太短则回退
        if len(result) < 4:
            result = re.sub(r'[^\u4e00-\u9fff]', '', original)[:12]

        # 保存副标题关键词供 extract_keywords 使用
        self._subtitle_keywords = subtitle_keywords

        return result

    def extract_keywords(self, topic: str) -> List[str]:
        """
        从论文题目中提取多维关键词（v2.0 含副标题解析）

        Returns:
            关键词列表（地域词 + 核心概念词 + 领域词），最多8个
        """
        keywords = []
        self._subtitle_keywords = []

        # 先调用 clean_keyword 触发副标题解析
        self.clean_keyword(topic)

        # 1. 地域词（含副标题中的地名，最多2个）
        all_regions_found = []
        for r in self.REGIONS:
            if r in topic:
                all_regions_found.append(r)
        # 优先短地名（更精准，如"阳朔"优于"桂林"）
        all_regions_found.sort(key=lambda x: len(x))
        for r in all_regions_found:
            if r not in keywords:
                keywords.append(r)
                if len(keywords) >= 2:
                    break

        # 2. 核心概念词（4字优先，含副标题）
        for kw in self.CORE_PHRASES_4:
            if kw in topic and kw not in keywords:
                keywords.append(kw)

        # 3. 领域词补充
        for kw in self.DOMAIN_WORDS:
            if kw in topic and kw not in keywords:
                keywords.append(kw)
                if len(keywords) >= 8:
                    break

        # 4. 如果提取太少，从清洗后的题目中补充
        if len(keywords) < 3:
            cleaned = self.clean_keyword(topic)
            if cleaned and cleaned not in keywords:
                keywords.insert(0, cleaned)

        return keywords[:8]

    def generate_search_strategies(self, topic: str) -> List[str]:
        """
        生成同心圆搜索策略 v2.0（核心方法）

        改进：
        - 确保核心概念词出现在多轮搜索中
        - 兜底策略根据实际领域动态生成
        - 副标题案例关键词参与组合
        """
        keywords = self.extract_keywords(topic)
        if not keywords:
            cleaned = self.clean_keyword(topic)
            return [cleaned] if cleaned else [topic[:10]]

        strategies = []
        self._seen.clear()

        # 分离地域词和概念词
        regions = [k for k in keywords if k in self.REGIONS]
        concepts = [k for k in keywords if k not in self.REGIONS]
        region = regions[0] if regions else ""
        sub_region = regions[1] if len(regions) > 1 else ""

        # 策略A: 精准组合（地域+核心概念1+核心概念2）
        if region and len(concepts) >= 2:
            self._add(strategies, f"{region} {concepts[0]} {concepts[1]}")

        # 策略B: 地域+核心概念1
        if region and concepts:
            self._add(strategies, f"{region} {concepts[0]}")

        # 策略C: 子地域+核心概念（如"阳朔 文旅融合"）
        if sub_region and concepts:
            self._add(strategies, f"{sub_region} {concepts[0]}")

        # 策略D: 核心概念组合（去地域）
        if len(concepts) >= 2:
            self._add(strategies, f"{concepts[0]} {concepts[1]}")

        # 策略E: 单核心概念词
        for c in concepts:
            if len(c) >= 4:
                self._add(strategies, c)
                break

        # 策略F: 同义替换/兜底映射
        for kw in concepts[:3]:
            if kw in self.FALLBACK_MAP:
                for fb in self.FALLBACK_MAP[kw]:
                    self._add(strategies, fb)

        # 策略G: 清洗后的原始题目
        cleaned = self.clean_keyword(topic)
        if cleaned:
            self._add(strategies, cleaned)

        # 策略H: 领域感知兜底（非硬编码）
        if len(strategies) < 6:
            # 从已提取的领域词推断兜底方向
            domain_fallbacks = self._generate_domain_fallbacks(
                region, concepts, keywords
            )
            for fb in domain_fallbacks:
                self._add(strategies, fb)
                if len(strategies) >= 10:
                    break

        return strategies

    def _generate_domain_fallbacks(
        self, region: str, concepts: List[str], all_kws: List[str]
    ) -> List[str]:
        """根据实际领域动态生成兜底策略"""
        fallbacks = []
        # 检测领域词
        domain_words = [k for k in all_kws if k in self.DOMAIN_WORDS]
        primary_domain = domain_words[0] if domain_words else ""

        if primary_domain:
            if region:
                fallbacks.append(f"{region} {primary_domain}")
            fallbacks.append(f"{primary_domain} 发展")
            fallbacks.append(f"{primary_domain} 创新")
        else:
            # 从概念词推断领域
            if any("旅游" in c or "文旅" in c or "景区" in c
                   for c in concepts):
                fallbacks.extend([
                    f"{region} 旅游" if region else "旅游 发展",
                    f"{region} 旅游 发展" if region else "文化旅游",
                ])
            elif any("法" in c or "治理" in c for c in concepts):
                fallbacks.extend([
                    f"{region} 法治" if region else "法治 建设",
                    f"{region} 治理" if region else "社会 治理",
                ])
            else:
                fallbacks.extend([
                    f"{region} 发展" if region else "经济 发展",
                    f"{region} 创新" if region else "管理 创新",
                ])
        return fallbacks

    def _add(self, strategies: List[str], kw: str):
        """去重添加策略"""
        normalized = kw.strip()
        if normalized and normalized not in self._seen:
            self._seen.add(normalized)
            strategies.append(normalized)
