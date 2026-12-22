import sys
import os
import subprocess
import types
import warnings
import io
from pathlib import Path

# 修复 Windows 控制台 GBK 编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 忽略 OpenDraft 内部的一些正则转义警告，保持输出清爽
warnings.filterwarnings("ignore", category=SyntaxWarning)

# ==========================================
# 1. 核心适配器：将 OpenDraft 的请求转发给本地 Claude
# ==========================================

class UniversalCLIAdapter:
    def __init__(self, model_name=None):
        self.model_name = model_name

    def generate_content(self, prompt, **kwargs):
        # 1. 处理 Prompt
        if isinstance(prompt, list):
            prompt_text = " ".join([str(p) for p in prompt])
        else:
            prompt_text = str(prompt)

        print(f"\n[Claude] 正在思考... (Prompt 长度: {len(prompt_text)})")

        try:
            # 2. 调用本地 CLI (claude -p "...")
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
    def __init__(self, text):
        self.text = text

    @property
    def parts(self):
        return [type('obj', (object,), {'text': self.text})]


# ==========================================
# 2. 偷梁换柱 (Monkey Patching)
# ==========================================

def patch_google_library():
    # 伪造 google.generativeai 库，欺骗 OpenDraft
    mock_genai = types.ModuleType("google.generativeai")
    mock_genai.GenerativeModel = lambda model_name, **kwargs: UniversalCLIAdapter(model_name)
    mock_genai.configure = lambda api_key: None  # 忽略 API Key 检查

    # 补全 types 结构
    mock_types = types.ModuleType("google.generativeai.types")
    mock_types.GenerationConfig = lambda **kwargs: kwargs
    mock_genai.types = mock_types

    # 注入系统
    sys.modules["google.generativeai"] = mock_genai


def patch_setup_model():
    """
    返回一个假的 setup_model 函数，绕过 API Key 检查
    """
    def fake_setup_model(model_override=None):
        print("[*] 使用本地 Claude 代理（已绕过 API Key 检查）")
        return UniversalCLIAdapter(model_override or "claude-local")
    return fake_setup_model


# ==========================================
# 3. 主程序
# ==========================================

def main():
    patch_google_library()

    # --- 路径定位 ---
    original_cwd = Path.cwd()
    script_path = Path(__file__).resolve()
    # 你的路径: src/tools/opendraft/engine/
    opendraft_root = script_path.parent / "src" / "tools" / "opendraft"
    engine_path = opendraft_root / "engine"

    if not engine_path.exists():
        print(f"[Error] 找不到路径 {engine_path}")
        return

    # --- 关键步骤：切换战场 ---
    print(f"[*] 切换工作目录至: {engine_path}")
    os.chdir(engine_path)

    # --- 关键步骤：彻底清理 sys.path ---
    # 问题：src/tools/opendraft/config.py 返回 dict，会覆盖 engine/config.py
    # 解决：移除所有可能导致 config 冲突的路径

    # 1. 移除项目根目录
    root_dir = str(original_cwd)
    if root_dir in sys.path:
        sys.path.remove(root_dir)

    # 2. 移除 opendraft 根目录（它有个错误的 config.py！）
    opendraft_root_str = str(opendraft_root)
    if opendraft_root_str in sys.path:
        sys.path.remove(opendraft_root_str)

    # 3. 移除所有包含 "opendraft" 但不是 "engine" 的路径
    sys.path = [p for p in sys.path if "opendraft" not in p or "engine" in p]

    # 4. 确保 engine 目录在最前面
    engine_str = str(engine_path)
    if engine_str in sys.path:
        sys.path.remove(engine_str)
    sys.path.insert(0, engine_str)

    # 5. 如果 config 模块已被错误导入，删除它
    if 'config' in sys.modules:
        del sys.modules['config']

    try:
        # --- 关键：先导入并 patch agent_runner，再导入 draft_generator ---
        # 因为 draft_generator 用 from utils.agent_runner import setup_model
        # 所以必须在它导入之前就 patch 好
        import utils.agent_runner as agent_runner
        agent_runner.setup_model = patch_setup_model()

        # 现在才导入 draft_generator
        from draft_generator import generate_draft

        print("\n" + "="*50)
        print("   OpenDraft x Claude (本地连接版)")
        print("="*50 + "\n")

        topic = input("请输入论文题目: ")
        if not topic:
            return

        print(f"\n[*] 正在启动 19 个 Agent 协作流程 (由本地 Claude 驱动)...")
        print("[!] 提示：请耐心等待，Claude 正在分步生成...\n")

        # 设置输出目录
        output_dir = original_cwd / "output" / "opendraft_local"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 调用 generate_draft 函数
        # 返回值是 (pdf_path, docx_path)
        pdf_path, docx_path = generate_draft(
            topic=topic,
            language="zh",              # 中文
            academic_level="bachelor",  # 本科
            output_dir=output_dir,
            skip_validation=True,       # 跳过严格验证
            verbose=True
        )

        print(f"\n[OK] 成功！")
        print(f"   PDF: {pdf_path}")
        print(f"   DOCX: {docx_path}")

    except ImportError as e:
        print(f"[Error] 导入错误: {e}")
        print("   (提示: 请确保已在 src/tools/opendraft 目录下运行过 pip install -r requirements.txt)")
    except Exception as e:
        print(f"[Error] 运行时错误: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # 恢复目录
        os.chdir(original_cwd)


if __name__ == "__main__":
    main()
