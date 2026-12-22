# -*- coding: utf-8 -*-
"""旧远程文本生成兼容层。

本模块仅兼容历史命令行入口，不属于 ChatGPT/Codex 桌面论文工作流。
当前聊天不得调用它生成正式论文正文，也不得把远程模型输出直接发布为
可提交 Word。保留的第三方接口只用于旧环境迁移和回归测试。
"""

import os
import sys
import re
import json
from pathlib import Path
from typing import Optional, Generator, List, Dict, Any

try:
    import requests as _requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

# 添加项目根目录
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

try:
    import google.generativeai as genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

from .content_filter import ContentFilter
from .topic_region_policy import (
    GUANGXI_CASE_REGION_POOL,
    build_region_balanced_fallback_topics,
    choose_focus_cities,
    repair_or_rebuild_topics,
)


class GeminiClient:
    """
    Gemini 客户端
    使用 Google Generative AI SDK + 代理服务
    """

    DEFAULT_MODEL = "gemini-3-pro-high"

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_endpoint: Optional[str] = None,
        model: Optional[str] = None
    ):
        """
        初始化客户端

        Args:
            api_key: Gemini API Key（优先从环境变量读取）
            api_endpoint: API 代理端点（优先从环境变量读取）
            model: 模型名称（可选）
        """
        if not HAS_GENAI:
            raise ImportError("请安装: pip install google-generativeai")

        # 从环境变量或参数获取配置
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.api_endpoint = api_endpoint or os.getenv("GEMINI_API_ENDPOINT", "http://127.0.0.1:8045")
        self.model_name = model or os.getenv("GEMINI_MODEL", self.DEFAULT_MODEL)

        if not self.api_key:
            raise ValueError("未配置 Gemini API Key，请在 .env 文件中设置 GEMINI_API_KEY")

        # 配置 genai
        genai.configure(
            api_key=self.api_key,
            transport='rest',
            client_options={'api_endpoint': self.api_endpoint}
        )

        self.model = genai.GenerativeModel(self.model_name)
        self._system_prompt = None

        print(f"[OK] Gemini Client 已初始化")
        print(f"  模型: {self.model_name}")
        print(f"  端点: {self.api_endpoint}")

    def _load_system_prompt(self) -> str:
        """加载系统提示词"""
        if self._system_prompt is not None:
            return self._system_prompt

        prompt_path = PROJECT_ROOT / "prompts" / "system.md"
        if prompt_path.exists():
            with open(prompt_path, "r", encoding="utf-8") as f:
                self._system_prompt = f.read()
        else:
            self._system_prompt = self._get_default_system_prompt()

        return self._system_prompt

    def _get_default_system_prompt(self) -> str:
        """获取默认系统提示词"""
        return """你是一位学术写作与材料核验助手，专门为国家开放大学本科毕业论文提供指导。

【核心要求】
1. 学术规范：使用正式、清楚、可核验的学术表达
2. 事实边界：不得编造数据、调查、访谈、案例结论、参考文献或检索记录
3. 广西材料：只使用当前任务已提供或已核验的广西政策、数据和案例
4. 引用约束：关键事实必须绑定来源，来源不足时明确缺口并停止扩写
5. 样稿边界：优秀样稿只学习格式、结构、内容密度和论证方法，不复制原句、数据、案例结论或参考文献

【写作风格】
- 使用主动语态和被动语态交替
- 句式长短结合，避免机械重复
- 适当使用转折、递进等连接词
- 引用具体数据和案例支撑观点

【格式规范】
- 一级标题：一、二、三
- 二级标题：（一）（二）（三）
- 三级标题：1、2、3
- 参考文献：GB/T 7714 格式
"""

    def generate(
        self,
        prompt: str,
        max_tokens: int = 8192,
        temperature: float = 0.7,
        max_retries: int = 3,
        fallback_to_claude: bool = True
    ) -> str:
        """
        生成文本（带重试和 Claude 回退机制）

        Args:
            prompt: 用户提示词
            max_tokens: 最大 token 数
            temperature: 温度参数
            max_retries: 最大重试次数（默认 3 次）
            fallback_to_claude: 失败后是否回退到 Claude（默认 True）

        Returns:
            生成的文本
        """
        import time

        # 构建完整提示词（系统提示 + 用户提示）
        system_prompt = self._load_system_prompt()
        full_prompt = f"{system_prompt}\n\n---\n\n{prompt}"

        # 配置生成参数
        generation_config = genai.types.GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=temperature,
        )

        last_error = None

        # 重试逻辑
        for attempt in range(max_retries):
            try:
                if attempt > 0:
                    wait_time = 2 ** attempt  # 指数退避: 2s, 4s, 8s
                    print(f"[RETRY] 第 {attempt + 1}/{max_retries} 次重试，等待 {wait_time} 秒...")
                    time.sleep(wait_time)

                # 调用 API
                response = self.model.generate_content(
                    full_prompt,
                    generation_config=generation_config
                )

                # 提取文本（兼容 Thinking Model）
                if response.candidates and response.candidates[0].content.parts:
                    parts = response.candidates[0].content.parts
                    # Thinking Model 返回多个 parts:
                    #   parts[0].thought=True  → 思考链（跳过）
                    #   parts[-1].thought=False → 实际回答（取这个）
                    # 普通模型只有 1 个 part，直接取即可
                    actual_text = None
                    for part in reversed(parts):
                        # 跳过 thought 部分（思维模型的思考链）
                        if getattr(part, 'thought', False):
                            continue
                        if hasattr(part, 'text') and part.text:
                            actual_text = part.text
                            break
                    # 回退：如果全部都是 thought，取最后一个 part
                    if not actual_text:
                        actual_text = parts[-1].text
                    if attempt > 0:
                        print(f"[OK] 第 {attempt + 1} 次重试成功！")
                    return actual_text.strip()
                else:
                    raise Exception("Gemini 返回空响应")

            except Exception as e:
                last_error = e
                print(f"[ERROR] Gemini 生成失败 (尝试 {attempt + 1}/{max_retries}): {e}")

        # 所有重试都失败，尝试回退到 Claude
        if fallback_to_claude:
            print(f"[FALLBACK] Gemini 重试 {max_retries} 次均失败，回退到 Claude CLI...")
            try:
                from .legacy_text_generator import ClaudeClient
                claude = ClaudeClient(use_cli=True)
                result = claude.generate(prompt, system_prompt)
                print("[OK] Claude 回退成功！")
                return result
            except Exception as claude_error:
                print(f"[ERROR] Claude 回退也失败: {claude_error}")
                raise last_error

        raise last_error

    def generate_stream(
        self,
        prompt: str,
        max_tokens: int = 8192,
        temperature: float = 0.7
    ) -> Generator[str, None, None]:
        """
        流式生成文本

        Args:
            prompt: 用户提示词
            max_tokens: 最大 token 数
            temperature: 温度参数

        Yields:
            生成的文本片段
        """
        try:
            system_prompt = self._load_system_prompt()
            full_prompt = f"{system_prompt}\n\n---\n\n{prompt}"

            generation_config = genai.types.GenerationConfig(
                max_output_tokens=max_tokens,
                temperature=temperature,
            )

            response = self.model.generate_content(
                full_prompt,
                generation_config=generation_config,
                stream=True
            )

            for chunk in response:
                if chunk.text:
                    yield chunk.text

        except Exception as e:
            print(f"[ERROR] Gemini 流式生成失败: {e}")
            raise


class GeminiThesisGenerator:
    """
    Gemini 论文生成器
    封装论文生成的各种方法，与 ThesisGenerator 接口一致
    """

    # 广西行政区划
    GUANGXI_REGIONS = GUANGXI_CASE_REGION_POOL

    # 广西特色资源
    GUANGXI_FEATURES = {
        "特色产业": ["糖业", "铝业", "汽车制造", "机械装备", "电子信息", "石化", "冶金", "建材", "农产品加工", "林产品加工"],
        "特色农业": ["甘蔗", "桑蚕", "水果（柑橘、芒果、百香果）", "蔬菜", "中药材", "茶叶", "食用菌", "罗汉果", "八角", "肉桂"],
        "文化遗产": ["壮族歌圩", "铜鼓文化", "花山岩画", "刘三姐传说", "壮锦织造", "瑶族盘王节", "侗族大歌", "毛南族肥套"],
        "旅游资源": ["桂林山水", "北海银滩", "德天瀑布", "龙脊梯田", "涠洲岛", "黄姚古镇", "程阳风雨桥", "巴马长寿村"],
        "发展战略": ["西部陆海新通道", "中国—东盟自贸区", "北部湾城市群", "珠江—西江经济带", "左右江革命老区振兴", "边境贸易", "面向东盟开放"],
    }

    # 学科专属研究视角库（熵值注入核心 - 每学科24视角）
    DISCIPLINE_ANGLES = {
        "行政管理": [
            "基层治理创新", "公共服务均等化", "数字政府建设", "营商环境优化",
            "社区治理现代化", "政务服务改革", "应急管理能力", "乡村治理体系",
            "跨境合作机制", "绩效考核改革", "政府购买服务", "社会组织参与",
            "网格化管理", "放管服改革", "民族地区治理", "边境治理",
            "生态补偿机制", "人才引进政策", "老龄化应对", "新型城镇化",
            "河长制落实", "信访制度改革", "村民自治", "协商民主实践",
        ],
        "法学": [
            "知识产权保护", "地理标志法律", "边境贸易纠纷", "环境公益诉讼",
            "非遗法律保护", "农村土地流转", "电商消费维权", "劳动权益保障",
            "民族习惯法", "法律援助实效", "未成年人保护", "反家暴实践",
            "行政执法规范", "司法调解机制", "数据隐私保护", "直播带货监管",
            "农产品质量安全", "征地补偿争议", "物业纠纷化解", "公证制度改革",
            "社区矫正实施", "人民陪审员制度", "跨境司法协助", "生态损害赔偿",
        ],
        "会计学": [
            "内部控制有效性", "成本管理优化", "财务风险防控", "税收筹划合规",
            "审计质量提升", "管理会计应用", "预算绩效管理", "资产评估方法",
            "农业企业会计", "小微企业融资", "政府会计改革", "环境会计信息",
            "数字化财务转型", "供应链金融", "并购财务分析", "股权激励效果",
            "应收账款管理", "存货管理优化", "现金流管理", "财务共享中心",
            "ESG信息披露", "碳会计核算", "乡村振兴资金", "扶贫资金审计",
        ],
        "工商管理": [
            "品牌建设策略", "供应链管理", "市场营销创新", "人力资源开发",
            "企业战略转型", "客户关系管理", "电商运营模式", "直播经济发展",
            "文旅融合发展", "乡村产业振兴", "跨境电商物流", "老字号品牌活化",
            "社交媒体营销", "绿色供应链", "家族企业传承", "创业孵化机制",
            "产业集群升级", "数字化营销", "消费者行为", "服务质量提升",
            "农产品电商", "夜间经济发展", "会展经济", "康养产业发展",
        ],
        "汉语言文学": [
            "方言保护传承", "民间文学采集", "地方戏曲研究", "少数民族文学",
            "非遗叙事研究", "地名文化考察", "碑刻文献整理", "民歌修辞分析",
            "红色文学资源", "地方志文学", "翻译文学传播", "儿童文学创作",
            "网络文学现象", "文学地理空间", "口述史方法", "民俗文化变迁",
            "女性文学书写", "生态文学批评", "比较文学视角", "文化记忆建构",
            "新媒体写作", "方志编纂", "族谱文化", "歌圩文化研究",
        ],
        "小学教育": [
            "课堂教学改革", "学生核心素养", "教师专业发展", "家校协同育人",
            "劳动教育实施", "心理健康教育", "留守儿童关爱", "双语教学实践",
            "信息技术融合", "阅读素养培养", "德育实效提升", "美育课程开发",
            "乡村教师培训", "特殊教育融合", "校本课程开发", "评价方式改革",
            "班级管理创新", "研学旅行设计", "传统文化进课堂", "STEM教育探索",
            "作业设计优化", "课后服务质量", "体育健康促进", "科学素养培养",
        ],
        "学前教育": [
            "游戏化教学", "幼小衔接策略", "园本课程建设", "教师观察能力",
            "家园共育模式", "户外活动设计", "绘本教学应用", "食育课程开发",
            "普惠园质量", "混龄教育实践", "区域活动指导", "幼儿行为观察",
            "民族文化启蒙", "自然教育实践", "幼儿社会性发展", "语言发展支持",
            "安全管理机制", "营养膳食管理", "环境创设策略", "教研活动改进",
            "托幼一体化", "男幼师发展", "特殊需要幼儿", "乡村幼儿园建设",
        ],
    }

    # 时政热点与政策维度
    POLICY_HOTSPOTS = [
        "乡村振兴战略(2024-2025)", "数字经济发展", "双碳目标落实",
        "共同富裕示范", "新质生产力培育", "银发经济发展",
        "平陆运河建设", "RCEP实施效应", "粤港澳大湾区对接",
        "西部陆海新通道提速", "面向东盟开放合作", "县域经济高质量发展",
        "文化自信与非遗传承", "基层治理现代化", "教育数字化转型",
        "生态文明建设", "新型城镇化推进", "健康中国行动",
    ]

    def __init__(self, client: GeminiClient = None):
        """
        初始化生成器

        Args:
            client: Gemini 客户端实例
        """
        self.client = client or GeminiClient()

    def generate_topics(
        self,
        major: str,
        direction: str = "",
        count: int = 5,
        requirements: str = "",
        exclude_topics: List[str] = None
    ) -> List[str]:
        """
        生成论文选题（6维熵值注入，确保每次不同）

        Args:
            major: 专业名称
            direction: 研究方向
            count: 生成数量
            requirements: 额外要求
            exclude_topics: 需要排除的选题列表

        Returns:
            选题列表
        """
        import random
        import time

        hint_text = " ".join(item for item in [direction, requirements] if item)
        is_nursing = str(major or "").strip() in {"护理学", "护理", "护理专业"}
        nursing_topic_rules = ""
        if is_nursing:
            nursing_topic_rules = """
【护理学小切口硬规则】
- 只生成“一个真实医院/妇幼保健院/护理服务单元 + 一个具体护理环节”的题目。
- 具体环节只能优先从：健康教育、宣教、培训、操作规范、服务流程、随访提醒、出院指导中选择。
- 未提供合法原始资料时，绝对禁止：疗效、干预效果、随机对照、满意度、生活质量、影响因素、风险预测、临床路径、并发症、效果评价。
- 医院全称可作为最小真实案例单位；不得为了套用模板虚构县区、科室数据、病例、样本或问卷结论。
"""

        # ========== 熵值注入：6维随机变量 ==========
        random_seed = int(time.time() * 1000) % 99999
        focus_cities = choose_focus_cities(
            count=3,
            hint_text=hint_text,
            exclude_topics=exclude_topics,
            regions=self.GUANGXI_REGIONS,
            rng=random.Random(random_seed),
        )

        all_features = []
        for items in self.GUANGXI_FEATURES.values():
            all_features.extend(items)
        focus_features = random.sample(all_features, min(3, len(all_features)))

        topic_styles = [
            "问题导向型（以某个具体问题为切入点进行深入分析）",
            "案例研究型（以具体案例为研究对象，深入剖析）",
            "公开证据案例型（基于可核验政策、统计资料和公开案例材料）",
            "对策研究型（分析问题并提出针对性解决方案）",
            "比较研究型（对比分析不同地区或不同时期的差异）",
            "机制研究型（探究某一现象背后的运行机制与规律）",
            "评估研究型（对某项政策或项目的实施效果进行评估）",
        ]
        selected_style = random.choice(topic_styles)

        angles = self.DISCIPLINE_ANGLES.get(major, [])
        if not angles:
            angles = [
                "数字化转型", "可持续发展", "治理现代化", "文化传承创新",
                "城乡融合发展", "人才培养机制", "质量提升路径", "制度创新",
                "社会参与机制", "绩效评价体系", "资源优化配置", "风险防控",
            ]
        focus_angles = random.sample(angles, min(3, len(angles)))
        focus_hotspots = random.sample(self.POLICY_HOTSPOTS, 2)

        # 构建地名列表
        regions_str = "\n".join([
            f"- {city}：{', '.join(districts[:5])}等"
            for city, districts in self.GUANGXI_REGIONS.items()
        ])
        features_str = "\n".join([
            f"- {cat}：{', '.join(items[:5])}"
            for cat, items in self.GUANGXI_FEATURES.items()
        ])
        direction_info = f"核心研究方向：{direction}" if direction else ""

        # 历史排除
        exclude_section = ""
        if exclude_topics and len(exclude_topics) > 0:
            recent = exclude_topics[-15:]
            exclude_list = "\n".join([f"  × {t}" for t in recent])
            exclude_section = f"""
══════════════════════════════════════════════════════════════
【禁止重复！以下题目已经生成过，绝对不能再出现！】
══════════════════════════════════════════════════════════════
{exclude_list}

请生成与以上题目在研究对象、地点、视角上完全不同的新选题！
"""

        prompt = f"""为【{major}】专业生成{count}个本科毕业论文选题。
{direction_info}
{f"额外要求：{requirements}" if requirements else ""}

══════════════════════════════════════════════════════════════
【熵值注入 - 6维随机变量，确保每次生成完全不同的选题！】
══════════════════════════════════════════════════════════════
随机种子：{random_seed}
本次重点关注地区：{', '.join(focus_cities)}
本次重点关注特色：{', '.join(focus_features)}
本次选题风格：{selected_style}
本次研究视角：{', '.join(focus_angles)}
本次时政热点：{', '.join(focus_hotspots)}

【核心要求】请严格围绕以上6个随机维度来设计选题：
- 地点必须从"重点关注地区"中选择；未明确指定地区时，请在广西不同地市之间轮换
- 研究对象必须与"重点关注特色"相关
- 采用指定的"选题风格"
- 融入指定的"研究视角"作为切入角度
- 结合"时政热点"体现时代性
- 学校、分校、学习中心信息只用于封面和学籍，不得作为论文案例地区依据
- 除非用户明确指定，否则不要默认优先使用桂平市，也不要让同一批题目大部分落在同一地市
{nursing_topic_rules}
{exclude_section}
广西行政区划（必须从中选择具体地名）：
{regions_str}

广西特色资源（必须选择具体案例）：
{features_str}

══════════════════════════════════════════════════════════════
【最高优先级要求 - 违反任何一条则选题无效！】
══════════════════════════════════════════════════════════════

❌ 绝对禁止的笼统题目（以下类型全部无效）：
- "广西XXX研究" — 没有具体市县，无效！
- "XXX的传承研究" — 没有具体案例，无效！
- "XXX发展现状研究" — 没有具体地点，无效！
- "广西壮族XXX研究" — 仍然太笼统，无效！

✅ 必须满足的具体化要求：
1. 【必须有具体市+县/区】如：南宁市武鸣区、百色市田阳区、柳州市三江县
2. 【必须有具体案例/对象】如：刘三姐歌谣、螺蛳粉产业、龙脊梯田景区
3. 【题目格式】XXX研究——以XX市XX县/区+具体对象为例
4. 【护理学例外】可使用已核验的医院或妇幼保健院全称作为最小案例单位，但仍必须包含一个可公开资料完成的具体护理环节

══════════════════════════════════════════════════════════════
【正确示例 vs 错误示例】
══════════════════════════════════════════════════════════════

【汉语言文学专业】
❌ 错误：广西壮族民歌的传承研究 （太笼统！没有具体地点和案例）
✅ 正确：壮族山歌传承人培养机制研究——以南宁市武鸣区"歌王"谭红文为例

【行政管理专业】
❌ 错误：广西基层治理研究 （太笼统！）
✅ 正确：城市社区网格化管理效能提升研究——以南宁市青秀区"老友议事会"为例

【法学专业】
❌ 错误：广西边境贸易法律问题研究 （太笼统！）
✅ 正确：跨境电商知识产权保护研究——以东兴市边贸市场假冒商品治理为例

【会计学专业】
❌ 错误：广西中小企业财务管理研究 （太笼统！）
✅ 正确：农业龙头企业成本控制研究——以百色市田东县芒果加工企业为例

【工商管理专业】
❌ 错误：广西特色农产品营销研究 （太笼统！）
✅ 正确：地理标志产品品牌建设研究——以横州市茉莉花产业为例

【小学教育专业】
❌ 错误：广西农村小学教育问题研究 （太笼统！）
✅ 正确：农村小学留守儿童心理健康教育现状及对策研究——以百色市右江区龙景街道中心小学为例

【学前教育专业】
❌ 错误：广西农村幼儿园研究 （太笼统！）
✅ 正确：农村普惠性幼儿园保教质量提升研究——以来宾市兴宾区城南幼儿园为例

【护理学专业】
❌ 错误：糖尿病护理干预效果研究——以某医院为例（需要病例、疗效或对照数据）
✅ 正确：慢病门诊健康教育护理研究——以真实医院慢性病管理门诊为例

【⚠️ 重要提醒】
- 选题必须与【{major}】专业直接相关！
- 不要生成其他专业的选题
- 围绕该专业的核心课程、教学实践、行业问题来选题

══════════════════════════════════════════════════════════════
【输出格式】
══════════════════════════════════════════════════════════════
- 每行一个选题，共{count}个
- 不要编号、不要解释、不要任何其他内容
- 除护理学已核验医院全称外，每个选题必须包含：具体市名 + 具体县/区名 + 具体案例/对象

现在直接输出{count}个选题："""

        try:
            # Gemini 支持 temperature，设为 0.9 增加多样性
            response = self.client.generate(prompt, temperature=0.9)
            response = ContentFilter.filter_content(response)

            # 解析选题
            topics = []
            for line in response.strip().split("\n"):
                line = line.strip()
                # 清理编号
                line = re.sub(r'^[\d\.\、\)\]\】]+\s*', '', line)
                if line and len(line) > 10:
                    # 排除已有选题
                    if exclude_topics and line in exclude_topics:
                        continue
                    topics.append(line)

            # 如果解析结果不足，重试一次
            if len(topics) < count:
                print(f"[警告] 首次生成选题不足({len(topics)}个)，正在重试...")
                retry_prompt = f"""请直接输出{count}个【{major}】专业的本科毕业论文选题。

要求：
- 每个选题包含广西真实地名（如南宁市、柳州市、桂林市、贺州市、河池市等）
- 格式：具体政策/治理对象研究——以XX市XX县/区或其具体产业、村镇、社区、场馆、项目、设施为例
- 禁止只写地级市、抽象治理机制或泛化政务服务机构
- 未明确指定地区时，请分散到不同广西地市，不要默认集中在桂平市
- 学校、学习中心信息不能作为案例地区依据
- 护理学只允许真实医院/妇幼保健院 + 健康教育、宣教、培训、操作规范、服务流程、随访提醒或出院指导；没有合法原始资料时禁止疗效、满意度、影响因素、风险预测、临床路径、并发症和效果评价
- 每行一个选题，不要编号，不要解释

直接输出："""
                retry_resp = self.client.generate(retry_prompt, temperature=0.9)
                retry_resp = ContentFilter.filter_content(retry_resp)
                retry_topics = []
                for line in retry_resp.strip().split("\n"):
                    line = line.strip()
                    line = re.sub(r'^[\d\.\、\)\]\】]+\s*', '', line)
                    if line and len(line) > 10:
                        retry_topics.append(line)
                if len(retry_topics) > len(topics):
                    topics = retry_topics

            return repair_or_rebuild_topics(
                topics=topics,
                major=major,
                count=count,
                hint_text=hint_text,
                exclude_topics=exclude_topics,
                rng=random.Random(random_seed + 97),
            )
        except Exception as exc:
            print(f"[警告] Gemini 选题生成失败，改用本地地区均衡兜底: {exc}")
            return build_region_balanced_fallback_topics(
                major=major,
                count=count,
                hint_text=hint_text,
                exclude_topics=exclude_topics,
                rng=random.Random(random_seed + 197),
            )

    def generate_outline(
        self,
        topic: str,
        major: str,
        requirements: str = ""
    ) -> str:
        """
        生成论文大纲（按专业规则确定章节数量，标题个性化，总字数 8000-9000 字）

        Args:
            topic: 论文题目
            major: 专业名称
            requirements: 额外要求

        Returns:
            论文大纲
        """
        is_administration = "行政管理" in major
        if is_administration:
            structure_block = """### 行政管理默认章节逻辑（必须执行）
- 共七章：一、绪论；二、制度基础、概念界定与理论框架；三、案例运行现状；四、案例治理中的主要问题；五、主要问题的成因分析；六、协同治理的完善路径；七、结论。
- 第二章必须设置独立理论二级标题，并说明所用理论如何服务于本文案例分析。
- 第三章只呈现公开资料能够核验的运行场景；第四章单列具体问题；第五章单列问题成因。
- 除非额外要求明确说明指导教师已确认合并，否则不得把“现状—问题”或“问题—成因”合并在同一一级章节。
- 每章通常设置3—4个贴题二级标题；不得用空泛标题凑结构。
"""
            output_block = """### 输出结构
一、绪论
（一）研究背景与意义
（二）国内外研究现状
（三）研究内容与方法
（四）论文结构安排

二、[包含真实研究对象或核心议题的制度基础、概念界定与理论框架]
（一）[核心概念或制度边界]
（二）[独立理论及其在本文中的适用]
（三）[案例分析维度]

三、[包含真实研究对象的运行现状]
（一）[运行场景一]
（二）[运行场景二]
（三）[运行场景三]

四、[包含真实研究对象的主要问题]
（一）[具体问题一]
（二）[具体问题二]
（三）[具体问题三]

五、[包含真实研究对象的主要问题成因]
（一）[成因一]
（二）[成因二]
（三）[成因三]

六、[包含真实研究对象的协同治理完善路径]
（一）[对应措施一]
（二）[对应措施二]
（三）[对应措施三]

七、结论
"""
        else:
            structure_block = """### 通用结构要求
- 章节数量和层级按学校规范、专业规则和用户确认的大纲确定。
- 中间章节必须贴合真实研究对象，不得用空泛标题替代研究内容。
"""
            output_block = """### 输出结构
请按上述规则直接输出与题目对应的完整大纲。
"""

        title_exception = "第一章和第七章" if is_administration else "第一章和最后一章"
        middle_range = "第二至六章" if is_administration else "除第一章和最后一章外的中间章节"
        prompt = f"""请为以下论文题目生成详细的论文大纲：

论文题目：{topic}
专业：{major}
{f"额外要求：{requirements}" if requirements else ""}

## 字数要求
- 正文总字数控制在8000-9000字；各章按材料量和已确认大纲分配，不用重复段落凑字数。

## 标题个性化要求（极其重要！）

### 绝对禁止的模板化标题（出现即不合格！）
× "相关概念与理论基础"
× "理论基础" / "概念界定" / "核心概念界定"
× "现状分析" / "问题分析" / "问题成因分析"
× "对策与建议" / "对策建议" / "分析框架"

### 正确的标题写法
- {title_exception}例外：必须分别为“绪论”和“结论”，不得附加案例副标题
- {middle_range}必须包含论文主题中的具体地名、研究对象或关键概念
- 例如论文《广西农村电商发展研究》：
  × 错误："现状分析"
  ✓ 正确："广西农村电商发展现状与瓶颈"

{structure_block}

{output_block}

请直接输出大纲内容。"""

        response = self.client.generate(prompt)
        return ContentFilter.deep_clean(response)

    def _condense_content(self, content: str, target_count: int) -> str:
        """压缩内容（当生成过长时调用）"""
        current_len = len(content)
        prompt = f"""请精简以下内容，使其字数控制在 {target_count} 字左右。

【原始内容（{current_len}字）】
{content}

【精简要求】
1. 目标字数：{target_count}字（允许±10%）
2. 保留核心观点、数据和逻辑结构
3. 删除冗余修饰和废话
4. 保持学术语言风格
5. 直接输出精简后的内容，不要有任何解释。"""

        try:
            return ContentFilter.deep_clean(self.client.generate(prompt))
        except Exception:
            return content

    def _expand_content(self, content: str, target_count: int) -> str:
        """扩写内容（当生成过短时调用）"""
        current_len = len(content)
        prompt = f"""请扩写以下内容，使其字数达到 {target_count} 字左右。

【原始内容（{current_len}字）】
{content}

【扩写要求】
1. 目标字数：{target_count}字（允许±10%）
2. 深入展开论述，增加细节和论据
3. 补充相关背景或案例
4. 保持学术语言风格
5. 直接输出扩写后的内容，不要有任何解释。"""

        try:
            return ContentFilter.deep_clean(self.client.generate(prompt))
        except Exception:
            return content

    def generate_section(
        self,
        section_title: str,
        section_requirements: str,
        context: str = "",
        word_count: int = 1500,
    ) -> str:
        """
        生成章节内容（接口已对齐 ClaudeClient）

        Args:
            section_title: 章节标题
            section_requirements: 章节要求
            context: 上下文（包含论文题目、专业、大纲、参考文献等信息）
            word_count: 目标字数
        """
        # [Fix] 强制类型转换
        try:
            word_count = int(word_count)
        except (ValueError, TypeError):
            word_count = 1500

        # 从 context 中提取 topic 和 major (用于优化 Prompt，如果提取不到也无所谓)
        # 简单的正则提取，辅助 AI 理解
        topic = "未命名论文"
        major = "未知专业"

        import re
        topic_match = re.search(r'论文主[题題]：(.*?)\n', context)
        if topic_match:
            topic = topic_match.group(1).strip()

        major_match = re.search(r'专业：(.*?)\n', context)
        if major_match:
            major = major_match.group(1).strip()

        # 计算每个小节的字数分配
        subsection_count = 3 if word_count >= 1500 else 2
        per_subsection = word_count // subsection_count

        # 初始 Prompt
        prompt = f"""请为以下论文撰写章节内容：

论文题目：{topic}
专业：{major}
当前章节：{section_title}
总字数：本章严格控制在 {word_count} 字以内

【字数分配方案（必须严格遵守！）】
- 本章包含 {subsection_count} 个二级小节
- 每个小节约 {per_subsection} 字（{per_subsection // 200 + 1} 个段落）
- 每段控制在 200-250 字
- 全章总字数不超过 {word_count} 字，这是硬性要求
- 写作时请按此分配控制节奏，不要在某个小节过度展开

【相关背景与上下文】
{context}

【完整性要求】
- 每个句子必须语法完整，禁止句子写到一半就结束
- 每个括号必须闭合，每个引用必须完整
- 禁止使用省略号"..."代替具体内容
- 每个论点需有论证支撑（2-3句话展开即可，不必过度铺陈）

【写作要求】
1. 内容紧扣主题，逻辑清晰，学术规范
2. 引用参考文献需使用上标格式（如[1]）
3. 结合广西地方实际情况（如果是相关选题）
4. 严禁废话，直接切入重点
5. 段落分明，每段200-250字
6. 具体要求：{section_requirements}

【格式（极其重要！必须严格遵守！）】
- 【强制】每个章节必须包含2-4个二级小节
- 二级小节标题格式：以"## "开头（例如：## 现状分析）
- 三级小节标题格式（可选）：以"### "开头（例如：### 数据来源）
- 四级标题格式（如需要）：以"#### "开头（例如：#### 具体方法）
- **不要**自己生成序号（如（一）、1. 等），程序会自动添加标准格式序号
- 禁止使用"第一"、"第二"、"首先"、"其次"作为小节标题
- 正文段落之间用空行分隔
- 禁止使用**加粗**格式
- 禁止使用 # 一级标题标记（一级标题由系统自动生成）
- 禁止使用Markdown列表（- 或 * 开头）

【再次提醒：字数控制】
- 全章总字数不超过 {word_count} 字
- 每个小节约 {per_subsection} 字

【输出要求】
- 直接输出论文内容，不要有任何额外文字
- 禁止输出AI自述（"好的"、"我来"、"以下是"等）
- 禁止输出字数统计（如"约1500字"）
- 禁止使用省略号"..."代替实际内容

请直接输出章节内容，不要包含章节标题。"""

        # [2026-02-12] 收紧 max_tokens：用字数上限 * 2.5 控制物理输出量
        print(f"  [Gemini] 正在生成章节 '{section_title}' (目标 {word_count} 字)...")

        token_limit = int(word_count * 2.5)

        try:
            raw_content = self.client.generate(prompt, max_tokens=token_limit)
            content = ContentFilter.deep_clean(raw_content)

            # 截断检测：检查最后一个句子是否完整
            content = self._fix_truncated_content(content)

            # 仅打印字数信息（不做后处理压缩，依赖 prompt 控制质量）
            current_len = len(content)
            if current_len > word_count * 1.2:
                print(f"  [提示] 字数偏多 ({current_len}字 > 目标{word_count}字)")
            else:
                print(f"  [完成] 生成了 {current_len} 字 (目标 {word_count})")

            return content
        except Exception as e:
            print(f"  [ERROR] 生成失败: {e}")
            return f"生成失败: {e}"

    def _fix_truncated_content(self, content: str) -> str:
        """
        检测并修复截断的内容：
        - 如果最后一个字符不是句号/感叹号/问号等结束标点，
          则回退到最后一个完整句子
        """
        if not content or len(content) < 10:
            return content

        content = content.rstrip()

        # 正常的句子结束标点
        end_marks = {'。', '！', '!', '？', '?', '）', ')', '」', '"'}

        # 如果最后一个字符已经是结束标点，无需处理
        if content[-1] in end_marks:
            return content

        # 查找最后一个完整句子的位置
        last_end = -1
        for i in range(len(content) - 1, max(0, len(content) - 300), -1):
            if content[i] in end_marks:
                last_end = i
                break

        if last_end > 0 and last_end > len(content) * 0.80:
            # 回退到最后一个完整句子（只要损失不超过20%）
            truncated_part = content[last_end + 1:].strip()
            if truncated_part:
                print(f"  [截断修复] 移除不完整句尾: \"...{truncated_part[-30:]}\"")
            return content[:last_end + 1]

        # 如果找不到合适的回退点，尝试添加句号补完
        if content[-1] in {'，', ',', '、', '；', ';', '：', ':'}:
            # 以逗号等标点结尾，直接截掉这个标点
            return content[:-1] + '。'

        return content + '。'

    def generate_abstract(
        self,
        thesis_content: str,
        topic: str,
        word_count: int = 500
    ) -> str:
        """
        生成论文摘要

        Args:
            thesis_content: 论文内容
            topic: 论文题目
            word_count: 摘要字数

        Returns:
            摘要内容
        """
        # 截取内容摘要
        content_summary = thesis_content[:6000] if len(thesis_content) > 6000 else thesis_content

        prompt = f"""请为以下论文撰写中文摘要：

论文题目：{topic}
目标字数：{word_count}字

【论文内容摘要】
{content_summary}

【摘要要求】
1. 包含研究背景、目的、方法、结论、建议等要素
2. 语言简洁、概括性强
3. 不使用第一人称
4. 不要分段，一段式呈现

请直接输出摘要内容。"""

        response = self.client.generate(prompt)
        return ContentFilter.filter_content(response)

    def generate_keywords(
        self,
        thesis_content: str,
        count: int = 5
    ) -> List[str]:
        """
        生成关键词

        Args:
            thesis_content: 论文内容
            count: 关键词数量

        Returns:
            关键词列表
        """
        content_summary = thesis_content[:4000]

        prompt = f"""请从以下论文内容中提取{count}个关键词：

{content_summary}

【要求】
1. 关键词要能准确反映论文核心内容
2. 包含学科专业术语
3. 优先选择具有检索价值的词汇

请直接输出{count}个关键词，用分号分隔。"""

        response = self.client.generate(prompt)
        response = ContentFilter.filter_content(response)

        # 解析关键词
        keywords = []
        for sep in ['；', ';', '、', ',', '，']:
            if sep in response:
                keywords = [k.strip() for k in response.split(sep) if k.strip()]
                break

        if not keywords:
            keywords = [w.strip() for w in response.split() if len(w.strip()) > 1]

        return keywords[:count]

    # =========================================================================
    # Gemini Search Grounding — 搜索真实参考文献
    # =========================================================================

    def search_references(
        self,
        topic: str,
        major: str,
        count: int = 10,
        existing_titles: List[str] = None,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """
        使用 Gemini + Google Search Grounding 搜索真实中文参考文献

        2 层真实检索策略：
        Tier 1: Gemini SDK + google_search_retrieval（通过代理）
        Tier 2: REST API + GOOGLE_API_KEY（直连 Google）

        两层检索均不足时返回已核验结果，不使用 AI 生成文献兜底。

        Args:
            topic: 论文题目
            major: 专业名称
            count: 需要数量
            existing_titles: 已有文献标题（避免重复）

        Returns:
            参考文献列表（GB/T 7714 格式）
        """
        print(f"\n[搜索] Gemini Search Grounding 搜索真实文献...")
        print(f"  题目: {topic[:40]}...")
        print(f"  目标: {count} 篇")

        # Tier 1: Gemini SDK + google_search_retrieval
        refs = self._search_via_sdk_grounding(
            topic, major, count, existing_titles, query_plan=query_plan
        )
        if refs and len(refs) >= count:
            print(f"  [Tier1] SDK Grounding 成功: {len(refs)} 篇")
            return refs[:count]

        # Tier 2: REST API + GOOGLE_API_KEY
        remaining = count - len(refs) if refs else count
        google_key = os.getenv('GOOGLE_API_KEY', '')
        if google_key and HAS_REQUESTS:
            rest_refs = self._search_via_rest_api(
                topic, major, remaining, existing_titles, google_key,
                query_plan=query_plan,
            )
            if rest_refs:
                refs = (refs or []) + rest_refs
                print(f"  [Tier2] REST API 补充: {len(rest_refs)} 篇")
                if len(refs) >= count:
                    return refs[:count]

        # 检索不足时保留缺口，禁止生成不存在的作者、期刊、卷期或 DOI。
        if not refs or len(refs) < count:
            remaining = count - len(refs) if refs else count
            print(f"  [BLOCKED] 仍缺少 {remaining} 篇可核验文献，保留缺口并停止补写。")

        return refs[:count]

    def _search_via_sdk_grounding(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: List[str] = None,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """Tier 1: 通过 Gemini SDK + google_search_retrieval 搜索"""
        try:
            from google.generativeai import protos

            # 构建搜索 prompt
            prompt = self._build_search_prompt(
                topic, major, count, existing_titles, query_plan=query_plan
            )

            # 创建 google_search_retrieval 工具
            search_tool = protos.Tool(
                google_search_retrieval=protos.GoogleSearchRetrieval()
            )

            # 调用 Gemini（带搜索 grounding）
            response = self.client.model.generate_content(
                prompt,
                tools=[search_tool],
                generation_config={
                    'temperature': 0.1,
                    'max_output_tokens': 4096,
                }
            )

            if not response or not response.candidates:
                print("  [Tier1] 无响应")
                return []

            candidate = response.candidates[0]

            # 提取 grounding 元数据中的真实搜索结果
            grounded_refs = self._extract_grounded_references(candidate)

            # 同时解析文本响应中的参考文献
            text_refs = []
            if candidate.content and candidate.content.parts:
                text = candidate.content.parts[0].text
                text_refs = self._parse_reference_text(text)

            # 合并：grounding 结果优先（真实性更高）
            all_refs = grounded_refs + text_refs

            # 去重
            seen = set()
            unique_refs = []
            for ref in all_refs:
                # 提取标题作为去重 key
                title_match = re.search(r'\]\s*[^.]+\.\s*(.+?)\[', ref)
                key = title_match.group(1).strip()[:20] if title_match else ref[:50]
                if key not in seen:
                    seen.add(key)
                    unique_refs.append(ref)

            # 过滤已有文献
            if existing_titles:
                unique_refs = [
                    r for r in unique_refs
                    if not any(t[:15] in r for t in existing_titles)
                ]

            return unique_refs

        except Exception as e:
            print(f"  [Tier1] SDK Grounding 失败: {e}")
            return []

    def _search_via_rest_api(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: List[str] = None,
        api_key: str = "",
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """Tier 2: 通过 REST API 直连 Google 搜索"""
        if not HAS_REQUESTS or not api_key:
            return []

        try:
            prompt = self._build_search_prompt(
                topic, major, count, existing_titles, query_plan=query_plan
            )

            body = {
                "contents": [
                    {"role": "user", "parts": [{"text": prompt}]}
                ],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 4096,
                },
                "tools": [
                    {"googleSearch": {}},
                ]
            }

            # 使用 gemini-2.5-flash（支持 grounding 的模型）
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models"
                f"/gemini-2.5-flash:generateContent?key={api_key}"
            )

            resp = _requests.post(
                url, json=body,
                headers={"Content-Type": "application/json"},
                timeout=30
            )

            if not resp.ok:
                print(f"  [Tier2] REST API 错误: {resp.status_code}")
                return []

            data = resp.json()
            candidates = data.get('candidates', [])
            if not candidates:
                return []

            # 提取 grounding chunks
            refs = []
            candidate = candidates[0]
            grounding_meta = candidate.get('groundingMetadata', {})
            grounding_chunks = grounding_meta.get('groundingChunks', [])

            # 从 grounding chunks 提取 URL 和标题
            search_results = []
            for chunk in grounding_chunks:
                web = chunk.get('web', {})
                if web.get('uri') and web.get('title'):
                    search_results.append({
                        'url': web['uri'],
                        'title': web['title']
                    })

            # 解析文本响应
            content = candidate.get('content', {})
            parts = content.get('parts', [])
            if parts:
                text = parts[0].get('text', '')
                refs = self._parse_reference_text(text)

            return refs

        except Exception as e:
            print(f"  [Tier2] REST API 失败: {e}")
            return []

    def _build_search_prompt(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: List[str] = None,
        query_plan: Optional[Any] = None,
    ) -> str:
        """构建搜索 prompt"""
        if query_plan and hasattr(query_plan, 'flat_queries'):
            keywords = query_plan.core_keywords or self._extract_search_keywords(topic)
            search_queries = query_plan.flat_queries()[:6]
        else:
            keywords = self._extract_search_keywords(topic)
            search_queries = keywords[:]

        existing_hint = ""
        if existing_titles:
            titles_str = "\n".join(f"  - {t[:30]}" for t in existing_titles[:10])
            existing_hint = f"\n\n【已有文献，不要重复】：\n{titles_str}\n"

        return f"""请在中国知网(CNKI)、万方数据、百度学术等中文学术数据库中搜索以下主题的真实学术论文：

【论文题目】{topic}
【专业】{major}
【搜索关键词】{', '.join(keywords)}
【建议查询组】{' | '.join(search_queries)}

请搜索并列出 {count} 篇真实存在的中文学术论文，要求：

1. 必须是真实存在、可以在知网或万方检索到的论文
2. 必须是中国国内中文文献（中文作者、中文期刊）
3. 年份在 2019-2025 年之间
4. 与论文主题高度相关
5. 使用 GB/T 7714-2015 格式输出

格式示例：
[1] 张三,李四.乡村旅游发展路径研究[J].旅游学刊,2023,38(5):45-56.
[2] 王五.广西民族文化旅游开发研究[D].南宁:广西大学,2022.
{existing_hint}
只输出参考文献列表，每行一条，以[序号]开头。不要输出任何解释或说明。"""

    def _extract_search_keywords(self, topic: str) -> List[str]:
        """从论文题目提取搜索关键词"""
        keywords = []

        # 1. 按标点切分出主要短语
        parts = re.split(r'[——\-—、，,：:（）()\s]+', topic)
        for part in parts:
            part = part.strip()
            if part and len(part) >= 2:
                keywords.append(part)

        # 2. 从最长短语中提取核心名词短语（去掉前后缀修饰词）
        prefix_words = ['基于', '关于', '对于', '新时代', '背景下', '视角下', '视域下']
        suffix_words = ['研究', '分析', '探讨', '探析', '浅析', '浅谈', '对策', '策略', '路径']

        refined = []
        for kw in keywords:
            core = kw
            for pw in prefix_words:
                if core.startswith(pw):
                    core = core[len(pw):]
            for sw in suffix_words:
                if core.endswith(sw) and len(core) > len(sw) + 2:
                    core = core[:-len(sw)]
            core = core.strip('的与及和在中下上')
            if core and len(core) >= 2 and core != kw:
                refined.append(core)

        # 3. 合并：原始短语 + 精炼短语，去重
        all_kw = keywords + refined
        seen = set()
        unique = []
        for kw in all_kw:
            if kw not in seen:
                seen.add(kw)
                unique.append(kw)

        return unique[:5]

    def _extract_grounded_references(self, candidate) -> List[str]:
        """从 Gemini SDK 响应的 grounding 元数据中提取参考文献"""
        refs = []
        try:
            grounding_meta = getattr(candidate, 'grounding_metadata', None)
            if not grounding_meta:
                return refs

            grounding_chunks = getattr(grounding_meta, 'grounding_chunks', [])
            if not grounding_chunks:
                return refs

            # 从 grounding chunks 提取真实搜索结果
            for i, chunk in enumerate(grounding_chunks, 1):
                web = getattr(chunk, 'web', None)
                if not web:
                    continue
                url = getattr(web, 'uri', '')
                title = getattr(web, 'title', '')

                if not title or not url:
                    continue

                # 只保留中文学术相关结果
                if not re.search(r'[\u4e00-\u9fff]', title):
                    continue

                # 跳过非学术域名
                skip_domains = [
                    'baidu.com/s', 'google.com', 'bing.com',
                    'zhihu.com', 'weibo.com', 'bilibili.com'
                ]
                if any(d in url for d in skip_domains):
                    continue

                # 尝试从 URL 判断文献类型
                ref_type = '[J]'  # 默认期刊
                if 'cdmd' in url or '学位' in title or '硕士' in title or '博士' in title:
                    ref_type = '[D]'
                elif 'book' in url or '出版' in title:
                    ref_type = '[M]'

                # 构建基本参考文献格式
                # 注意：grounding 只提供 URL 和标题，作者/期刊等需要从文本中提取
                refs.append(f"[{i}] {title}{ref_type}")

        except Exception as e:
            print(f"  [Grounding] 提取失败: {e}")

        return refs

    def _parse_reference_text(self, text: str) -> List[str]:
        """解析 AI 响应文本中的参考文献"""
        references = []
        for line in text.strip().split('\n'):
            line = line.strip()
            if not line or len(line) < 20:
                continue
            # 必须含文献类型标记
            if not re.search(r'\[[JDMCN]\]', line):
                continue
            # 必须含中文
            if not re.search(r'[\u4e00-\u9fff]', line):
                continue
            # 排除 AI 交互内容
            if re.search(r'以上文献|可能并不|真实存在|建议.*搜索|注意事项|请注意|需要说明', line):
                continue
            # 统一编号格式
            if re.match(r'^\[\d+\]', line):
                references.append(line)
            else:
                m = re.match(r'^(\d+)[.、)\]]\s*(.+)', line)
                if m:
                    references.append(f"[{m.group(1)}] {m.group(2)}")
        return references

    def generate_references(
        self,
        topic: str,
        major: str,
        count: int = 10
    ) -> List[str]:
        """
        检索并返回已核验参考文献；不足时保留缺口

        Args:
            topic: 论文题目
            major: 专业名称
            count: 数量

        Returns:
            参考文献列表（GB/T 7714 格式）
        """
        return self.search_references(topic, major, count)

    def generate_ai_references(
        self,
        topic: str,
        major: str,
        count: int = 10,
        existing_titles: List[str] = None
    ) -> List[str]:
        """遗留兼容入口：禁止用模型生成无法核验的参考文献。"""
        print("  [BLOCKED] 已禁用 AI-only 参考文献生成；请继续真实检索并补充来源卡。")
        return []


# 测试代码
if __name__ == "__main__":
    print("=" * 60)
    print("测试 Gemini Client")
    print("=" * 60)

    try:
        client = GeminiClient()
        print("\n[测试] 生成简单文本...")
        response = client.generate("请用一句话介绍广西的特色产业。")
        print(f"响应: {response[:200]}")

        print("\n[测试] 生成选题...")
        generator = GeminiThesisGenerator(client)
        topics = generator.generate_topics("农村区域发展", "乡村振兴", count=3)
        print("选题列表:")
        for i, topic in enumerate(topics, 1):
            print(f"  {i}. {topic}")

        print("\n[OK] Gemini Client 测试通过！")

    except Exception as e:
        print(f"\n[ERROR] 测试失败: {e}")
        import traceback
        traceback.print_exc()
