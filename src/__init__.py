"""项目运行时初始化。"""

# Codex 桌面将完整 Word/PDF 依赖安装在 F 盘工作区，避免 C 盘环境缺包导致
# 渲染验收降级。任何通过 ``src`` 导入的项目入口都会自动获得该依赖路径。
from pathlib import Path
import sys


_RUNTIME_SITE_PACKAGES = Path(r"F:\CodexData\Workspaces\thesis-workflow-runtime\site-packages")
if _RUNTIME_SITE_PACKAGES.exists() and str(_RUNTIME_SITE_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_RUNTIME_SITE_PACKAGES))
