# -*- coding: utf-8 -*-
"""
计算机专业论文图表生成器
使用 Graphviz 和 Matplotlib 生成专业的 UML 图、架构图、E-R 图
"""

from pathlib import Path
from typing import List, Dict, Optional
import subprocess
import tempfile
import os


class CSDiagramGenerator:
    """计算机专业论文图表生成器"""

    def __init__(self, output_dir: str = None):
        """
        初始化图表生成器

        Args:
            output_dir: 图片输出目录，默认为临时目录
        """
        self.output_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp())
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._check_graphviz()

    def _check_graphviz(self) -> bool:
        """检查 Graphviz 是否可用"""
        try:
            result = subprocess.run(['dot', '-V'], capture_output=True, text=True)
            self.graphviz_available = result.returncode == 0
        except FileNotFoundError:
            self.graphviz_available = False
        return self.graphviz_available

    def generate_use_case_diagram(
        self,
        system_name: str,
        actors: List[Dict[str, List[str]]],
        filename: str = "use_case_diagram"
    ) -> Optional[Path]:
        """
        生成 UML 用例图

        Args:
            system_name: 系统名称
            actors: 参与者及其用例，格式: [{"name": "管理员", "use_cases": ["登录", "管理用户"]}]
            filename: 输出文件名（不含扩展名）

        Returns:
            生成的图片路径，失败返回 None
        """
        if not self.graphviz_available:
            return self._generate_use_case_matplotlib(system_name, actors, filename)

        # 构建 DOT 语言描述
        dot_content = self._build_use_case_dot(system_name, actors)
        return self._render_dot(dot_content, filename)

    def _build_use_case_dot(self, system_name: str, actors: List[Dict]) -> str:
        """构建用例图的 DOT 描述"""
        lines = [
            'digraph UseCase {',
            '    rankdir=LR;',
            '    node [fontname="SimHei"];',
            '    edge [fontname="SimHei"];',
            '',
            f'    // 系统边界',
            f'    subgraph cluster_system {{',
            f'        label="{system_name}";',
            f'        style=rounded;',
            f'        bgcolor="#f0f8ff";',
            '',
        ]

        # 添加用例节点
        use_case_id = 0
        use_case_map = {}
        for actor_info in actors:
            for uc in actor_info.get('use_cases', []):
                if uc not in use_case_map:
                    use_case_map[uc] = f'uc{use_case_id}'
                    lines.append(f'        {use_case_map[uc]} [label="{uc}", shape=ellipse];')
                    use_case_id += 1

        lines.append('    }')
        lines.append('')

        # 添加参与者和关联
        for i, actor_info in enumerate(actors):
            actor_name = actor_info.get('name', f'Actor{i}')
            actor_id = f'actor{i}'
            lines.append(f'    {actor_id} [label="{actor_name}", shape=box, style=rounded];')

            for uc in actor_info.get('use_cases', []):
                if uc in use_case_map:
                    lines.append(f'    {actor_id} -> {use_case_map[uc]};')

        lines.append('}')
        return '\n'.join(lines)

    def generate_architecture_diagram(
        self,
        system_name: str,
        layers: List[Dict[str, List[str]]],
        filename: str = "architecture_diagram"
    ) -> Optional[Path]:
        """
        生成系统架构图（B/S三层架构）

        Args:
            system_name: 系统名称
            layers: 架构层次，格式: [{"name": "表示层", "components": ["HTML", "CSS", "JS"]}]
            filename: 输出文件名

        Returns:
            生成的图片路径
        """
        if not self.graphviz_available:
            return self._generate_architecture_matplotlib(system_name, layers, filename)

        dot_content = self._build_architecture_dot(system_name, layers)
        return self._render_dot(dot_content, filename)

    def _build_architecture_dot(self, system_name: str, layers: List[Dict]) -> str:
        """构建架构图的 DOT 描述"""
        lines = [
            'digraph Architecture {',
            '    rankdir=TB;',
            '    node [fontname="SimHei", shape=box, style="rounded,filled"];',
            '    edge [fontname="SimHei"];',
            f'    label="{system_name}架构图";',
            '    labelloc=t;',
            '    fontsize=16;',
            '',
        ]

        colors = ['#e3f2fd', '#fff3e0', '#e8f5e9', '#fce4ec']
        prev_layer_id = None

        for i, layer in enumerate(layers):
            layer_name = layer.get('name', f'Layer{i}')
            components = layer.get('components', [])
            layer_id = f'layer{i}'
            color = colors[i % len(colors)]

            lines.append(f'    subgraph cluster_{layer_id} {{')
            lines.append(f'        label="{layer_name}";')
            lines.append(f'        style="rounded,filled";')
            lines.append(f'        fillcolor="{color}";')
            lines.append('')

            comp_ids = []
            for j, comp in enumerate(components):
                comp_id = f'{layer_id}_c{j}'
                comp_ids.append(comp_id)
                lines.append(f'        {comp_id} [label="{comp}", fillcolor="white"];')

            lines.append('    }')
            lines.append('')

            # 层间连接
            if prev_layer_id and comp_ids:
                lines.append(f'    {prev_layer_id} -> {comp_ids[0]} [style=dashed];')

            if comp_ids:
                prev_layer_id = comp_ids[-1]

        lines.append('}')
        return '\n'.join(lines)

    def generate_er_diagram(
        self,
        system_name: str,
        entities: List[Dict],
        relationships: List[Dict],
        filename: str = "er_diagram"
    ) -> Optional[Path]:
        """
        生成 E-R 图（实体关系图）

        Args:
            system_name: 系统名称
            entities: 实体列表，格式: [{"name": "用户", "attributes": ["ID", "姓名", "密码"]}]
            relationships: 关系列表，格式: [{"from": "用户", "to": "图书", "label": "借阅", "type": "1:N"}]
            filename: 输出文件名

        Returns:
            生成的图片路径
        """
        if not self.graphviz_available:
            return self._generate_er_matplotlib(system_name, entities, relationships, filename)

        dot_content = self._build_er_dot(system_name, entities, relationships)
        return self._render_dot(dot_content, filename)

    def _build_er_dot(self, system_name: str, entities: List[Dict], relationships: List[Dict]) -> str:
        """构建 E-R 图的 DOT 描述"""
        lines = [
            'digraph ER {',
            '    rankdir=LR;',
            '    node [fontname="SimHei"];',
            '    edge [fontname="SimHei"];',
            f'    label="{system_name} E-R图";',
            '    labelloc=t;',
            '    fontsize=16;',
            '',
        ]

        # 添加实体（矩形）
        for entity in entities:
            name = entity.get('name', '')
            attrs = entity.get('attributes', [])
            entity_id = name.replace(' ', '_')

            # 使用 HTML-like 标签创建带属性的实体框
            attr_rows = ''.join(f'<TR><TD>{attr}</TD></TR>' for attr in attrs[:6])
            label = f'<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">'
            label += f'<TR><TD BGCOLOR="#e3f2fd"><B>{name}</B></TD></TR>'
            label += attr_rows
            label += '</TABLE>>'

            lines.append(f'    {entity_id} [label={label}, shape=none];')

        lines.append('')

        # 添加关系（菱形 + 连线）
        for i, rel in enumerate(relationships):
            from_entity = rel.get('from', '').replace(' ', '_')
            to_entity = rel.get('to', '').replace(' ', '_')
            rel_label = rel.get('label', '')
            rel_type = rel.get('type', '1:1')
            rel_id = f'rel{i}'

            # 关系菱形
            lines.append(f'    {rel_id} [label="{rel_label}", shape=diamond, style=filled, fillcolor="#fff3e0"];')
            lines.append(f'    {from_entity} -> {rel_id} [label="{rel_type.split(":")[0]}"];')
            lines.append(f'    {rel_id} -> {to_entity} [label="{rel_type.split(":")[-1]}"];')

        lines.append('}')
        return '\n'.join(lines)

    def _render_dot(self, dot_content: str, filename: str) -> Optional[Path]:
        """使用 Graphviz 渲染 DOT 内容为 PNG 图片"""
        dot_file = self.output_dir / f"{filename}.dot"
        png_file = self.output_dir / f"{filename}.png"

        try:
            # 写入 DOT 文件
            with open(dot_file, 'w', encoding='utf-8') as f:
                f.write(dot_content)

            # 调用 dot 命令渲染
            result = subprocess.run(
                ['dot', '-Tpng', '-Gdpi=150', str(dot_file), '-o', str(png_file)],
                capture_output=True,
                text=True
            )

            if result.returncode == 0 and png_file.exists():
                return png_file
            else:
                print(f"[WARN] Graphviz 渲染失败: {result.stderr}")
                return None
        except Exception as e:
            print(f"[WARN] 图表生成失败: {e}")
            return None

    def _generate_use_case_matplotlib(self, system_name: str, actors: List[Dict], filename: str) -> Optional[Path]:
        """使用 Matplotlib 生成用例图（论文规范版 - 清晰简洁）"""
        try:
            import matplotlib.pyplot as plt
            from matplotlib.patches import FancyBboxPatch, Ellipse

            plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'SimSun']
            plt.rcParams['axes.unicode_minus'] = False

            # 固定画布大小，适合论文插图
            fig, ax = plt.subplots(1, 1, figsize=(12, 9))
            ax.set_xlim(0, 12)
            ax.set_ylim(0, 9)
            ax.axis('off')
            ax.set_title(f'{system_name}用例图', fontsize=16, fontweight='bold', pad=15)

            # 收集所有用例（限制数量）
            all_use_cases = []
            for actor_info in actors[:3]:  # 最多3个参与者
                for uc in actor_info.get('use_cases', [])[:5]:  # 每个参与者最多5个用例
                    if uc not in all_use_cases and len(all_use_cases) < 12:
                        all_use_cases.append(uc)

            # 绘制系统边界
            sys_box = FancyBboxPatch((3.5, 1), 6, 7, boxstyle="round,pad=0.05",
                                     facecolor='#f5f5f5', edgecolor='black', linewidth=2)
            ax.add_patch(sys_box)
            ax.text(6.5, 8.2, system_name, ha='center', fontsize=14, fontweight='bold')

            # 绘制用例（椭圆）- 单列居中
            uc_positions = {}
            num_uc = len(all_use_cases)
            spacing = 6 / max(num_uc, 1)

            for i, uc in enumerate(all_use_cases):
                y = 7.2 - i * spacing
                ellipse = Ellipse((6.5, y), 4, 0.7, facecolor='white', edgecolor='black', linewidth=1.5)
                ax.add_patch(ellipse)
                ax.text(6.5, y, uc, ha='center', va='center', fontsize=11)
                uc_positions[uc] = (6.5, y)

            # 绘制参与者（简化版小人）
            num_actors = min(len(actors), 3)
            actor_spacing = 6 / max(num_actors, 1)

            for i, actor_info in enumerate(actors[:3]):
                actor_name = actor_info.get('name', f'Actor{i}')
                y = 7 - i * actor_spacing
                x = 1.5

                # 简化小人图标
                ax.plot([x], [y + 0.4], 'ko', markersize=12)  # 头
                ax.plot([x, x], [y + 0.25, y - 0.2], 'k-', linewidth=2)  # 身体
                ax.plot([x - 0.3, x + 0.3], [y + 0.1, y + 0.1], 'k-', linewidth=2)  # 手臂
                ax.plot([x - 0.2, x, x + 0.2], [y - 0.5, y - 0.2, y - 0.5], 'k-', linewidth=2)  # 腿
                ax.text(x, y - 0.75, actor_name, ha='center', fontsize=11, fontweight='bold')

                # 连线到该参与者的用例
                for uc in actor_info.get('use_cases', [])[:5]:
                    if uc in uc_positions:
                        uc_x, uc_y = uc_positions[uc]
                        ax.plot([x + 0.4, uc_x - 2], [y, uc_y], 'k-', linewidth=1)

            output_path = self.output_dir / f"{filename}.png"
            plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')
            plt.close()
            return output_path
        except Exception as e:
            print(f"[WARN] Matplotlib 用例图生成失败: {e}")
            return None

    def _generate_architecture_matplotlib(self, system_name: str, layers: List[Dict], filename: str) -> Optional[Path]:
        """使用 Matplotlib 生成架构图（论文规范版 - 清晰简洁）"""
        try:
            import matplotlib.pyplot as plt
            from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

            plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'SimSun']
            plt.rcParams['axes.unicode_minus'] = False

            # 限制层数
            layers = layers[:4]
            num_layers = len(layers)

            # 固定画布大小
            fig, ax = plt.subplots(1, 1, figsize=(12, 10))
            ax.set_xlim(0, 12)
            ax.set_ylim(0, 10)
            ax.axis('off')
            ax.set_title(f'{system_name}系统架构图', fontsize=16, fontweight='bold', pad=15)

            # 层颜色
            colors = ['#E3F2FD', '#FFF3E0', '#E8F5E9', '#FCE4EC']
            border_colors = ['#1976D2', '#F57C00', '#388E3C', '#C2185B']

            layer_height = 1.8
            layer_gap = 0.6
            start_y = 8.5

            for i, layer in enumerate(layers):
                y = start_y - i * (layer_height + layer_gap)
                layer_name = layer.get('name', f'Layer{i}')
                components = layer.get('components', [])[:4]  # 最多4个组件

                # 绘制层背景
                layer_box = FancyBboxPatch((1, y - layer_height), 10, layer_height,
                                           boxstyle="round,pad=0.03",
                                           facecolor=colors[i % 4],
                                           edgecolor=border_colors[i % 4], linewidth=2)
                ax.add_patch(layer_box)

                # 层名称（左侧）
                ax.text(1.3, y - layer_height/2, layer_name, fontsize=12, fontweight='bold',
                        va='center', color=border_colors[i % 4])

                # 绘制组件
                if components:
                    comp_start = 4
                    comp_width = 6.5 / len(components)
                    for j, comp in enumerate(components):
                        cx = comp_start + j * comp_width + comp_width/2
                        comp_box = FancyBboxPatch((comp_start + j * comp_width + 0.1, y - layer_height + 0.3),
                                                  comp_width - 0.2, layer_height - 0.6,
                                                  boxstyle="round,pad=0.02",
                                                  facecolor='white',
                                                  edgecolor=border_colors[i % 4], linewidth=1)
                        ax.add_patch(comp_box)
                        ax.text(cx, y - layer_height/2, comp, ha='center', va='center', fontsize=10)

                # 层间箭头
                if i < num_layers - 1:
                    arrow_y = y - layer_height - layer_gap/2
                    ax.annotate('', xy=(6, arrow_y - 0.15), xytext=(6, arrow_y + 0.15),
                                arrowprops=dict(arrowstyle='->', color='#666666', lw=2))

            output_path = self.output_dir / f"{filename}.png"
            plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')
            plt.close()
            return output_path
        except Exception as e:
            print(f"[WARN] Matplotlib 架构图生成失败: {e}")
            return None

    def _generate_er_matplotlib(self, system_name: str, entities: List[Dict],
                                relationships: List[Dict], filename: str) -> Optional[Path]:
        """使用 Matplotlib 生成 E-R 图（论文规范版 - 清晰简洁）"""
        try:
            import matplotlib.pyplot as plt
            from matplotlib.patches import FancyBboxPatch, Polygon

            plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'SimSun']
            plt.rcParams['axes.unicode_minus'] = False

            # 限制实体数量
            entities = entities[:5]
            num_entities = len(entities)

            # 固定画布大小
            fig, ax = plt.subplots(1, 1, figsize=(14, 10))
            ax.set_xlim(0, 14)
            ax.set_ylim(0, 10)
            ax.axis('off')
            ax.set_title(f'{system_name}E-R图', fontsize=16, fontweight='bold', pad=15)

            # 预设实体位置（手动布局更清晰）
            if num_entities <= 3:
                positions = [(3, 5), (7, 5), (11, 5)]
            elif num_entities == 4:
                positions = [(3, 7), (11, 7), (3, 3), (11, 3)]
            else:
                positions = [(7, 8), (2.5, 5), (11.5, 5), (4, 2), (10, 2)]

            entity_positions = {}
            entity_sizes = {}

            for i, entity in enumerate(entities):
                if i >= len(positions):
                    break
                x, y = positions[i]
                name = entity.get('name', '')
                attrs = entity.get('attributes', [])[:5]  # 最多5个属性

                # 计算实体框大小
                box_width = 2.8
                box_height = 0.5 + len(attrs) * 0.4

                entity_positions[name] = (x, y)
                entity_sizes[name] = (box_width, box_height)

                # 绘制实体框
                entity_box = FancyBboxPatch((x - box_width/2, y - box_height/2),
                                            box_width, box_height, boxstyle="round,pad=0.02",
                                            facecolor='#E3F2FD', edgecolor='#1976D2', linewidth=2)
                ax.add_patch(entity_box)

                # 实体名称（顶部）
                ax.text(x, y + box_height/2 - 0.25, name, ha='center', va='center',
                        fontsize=12, fontweight='bold', color='#1976D2')

                # 分隔线
                ax.plot([x - box_width/2 + 0.1, x + box_width/2 - 0.1],
                        [y + box_height/2 - 0.45, y + box_height/2 - 0.45],
                        color='#1976D2', linewidth=1)

                # 属性列表
                for j, attr in enumerate(attrs):
                    attr_y = y + box_height/2 - 0.65 - j * 0.4
                    # 简化属性显示
                    attr_display = attr.replace('(PK)', '').replace('(FK)', '').strip()
                    if '(PK)' in attr:
                        attr_display = '* ' + attr_display
                    ax.text(x, attr_y, attr_display, ha='center', va='center', fontsize=10)

            # 绘制关系
            for rel in relationships[:4]:  # 最多4个关系
                from_name = rel.get('from', '')
                to_name = rel.get('to', '')
                rel_label = rel.get('label', '')
                rel_type = rel.get('type', '1:N')

                if from_name in entity_positions and to_name in entity_positions:
                    x1, y1 = entity_positions[from_name]
                    x2, y2 = entity_positions[to_name]

                    mid_x, mid_y = (x1 + x2) / 2, (y1 + y2) / 2

                    # 绘制连接线
                    ax.plot([x1, mid_x, x2], [y1, mid_y, y2], 'k-', linewidth=1.5)

                    # 绘制关系菱形
                    size = 0.35
                    diamond = Polygon([
                        [mid_x, mid_y + size],
                        [mid_x + size * 1.3, mid_y],
                        [mid_x, mid_y - size],
                        [mid_x - size * 1.3, mid_y]
                    ], facecolor='#FFF3E0', edgecolor='#F57C00', linewidth=1.5)
                    ax.add_patch(diamond)
                    ax.text(mid_x, mid_y, rel_label, ha='center', va='center',
                            fontsize=10, fontweight='bold')

                    # 基数标签
                    parts = rel_type.split(':')
                    if len(parts) == 2:
                        ax.text(x1 + (mid_x - x1) * 0.3, y1 + (mid_y - y1) * 0.3 + 0.25,
                                parts[0], fontsize=11, fontweight='bold')
                        ax.text(x2 - (x2 - mid_x) * 0.3, y2 - (y2 - mid_y) * 0.3 + 0.25,
                                parts[1], fontsize=11, fontweight='bold')

            output_path = self.output_dir / f"{filename}.png"
            plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')
            plt.close()
            return output_path
        except Exception as e:
            print(f"[WARN] Matplotlib E-R图生成失败: {e}")
            return None
