# ChatGPT/Codex 可移植运行版使用说明

1. 解压整个文件夹，不能只发送或打开其中一个脚本。
2. 在 ChatGPT/Codex 中选择解压后的项目文件夹，并直接提供学生信息或 Word 材料；不要求用户使用 CLI。
3. AI 开始任务前必须读取 `AGENTS.md`、`docs/CODEX_START_HERE.md` 与 `docs/quality/CROSS_MAJOR_WRITING_GUIDE.md`，再加载当前专业的规则包；后台Python统一调用 `scripts/run_portable_python.ps1`，pytest统一调用 `scripts/run_project_tests.ps1`。测试依赖缺失时由脚本自动安装到接收者自己的 `private_state/runtime`，不要求用户操作。
   同时检查根目录 `SUPPORTED_MAJORS_REPORT.json` 为 `passed: true`，并用 `config/supported_majors.json` 路由专业。正式支持行政管理、护理学、计算机科学与技术、法学、汉语言文学（师范方向）、水利水电工程、土木工程和工程管理；缺任一正式规则包时不得继续生成正式 Word。
4. 包内包含 Python 运行时、论文依赖和桌面监控程序，但 WPS/LibreOffice 属于本机办公软件。AI 会运行 `scripts/prepare_render_environment.ps1` 检查真实分页环境；缺失时不得发布正式 Word。
   运行版依赖以 `requirements-portable.txt` 为构建真值，必须同时包含论文运行依赖、pytest 与包内 pip 自愈能力；不能只复制一部分依赖后声称运行版完整。
5. `output`、`private_state` 会在使用者本机首次运行后建立。外发包不包含原使用者的学生、账号、口令、教师意见、历史论文或浏览器会话。

正式任务仍须经过题目确认、大纲确认、真实来源、字数、引用、目录页码和渲染验收；运行版只解决环境与依赖缺失，不会绕过质量门禁。
