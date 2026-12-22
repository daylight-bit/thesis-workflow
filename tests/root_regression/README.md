# 根回归测试

这里存放原先散落在项目根目录的 `test_*.py` 回归脚本。

从项目根目录运行示例：

```powershell
py -3 tests\root_regression\test_citation_alignment.py
py -3 tests\root_regression\test_trellis_runtime.py
```

`sitecustomize.py` 会在直接运行测试脚本时把项目根目录加入 `sys.path`，保证 `src` 和同目录测试辅助模块可导入。
