@echo off
chcp 65001 >nul
echo ========================================
echo 启动 Chrome 调试模式
echo ========================================

echo [1] 关闭所有 Chrome 进程...
taskkill /F /IM chrome.exe >nul 2>&1
timeout /t 3 /nobreak >nul

echo [2] 启动 Chrome (调试端口 9222)...
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\Users\28127\AppData\Local\Google\Chrome\User Data" --profile-directory="Default" --no-first-run "https://xueshu.baidu.com/s?wd=乡村振兴"

echo [3] 等待 Chrome 启动...
timeout /t 3 /nobreak >nul

echo ========================================
echo Chrome 已启动！
echo 请确认浏览器已打开百度学术搜索页面
echo 然后运行测试脚本：
echo   python F:\guokai_paper\thesis-workflow-new-2026-1-29\test_cdp_connection.py
echo ========================================
pause
