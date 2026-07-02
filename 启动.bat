@echo off
chcp 65001 >nul
title AI 短视频提示词工作流
echo ================================================
echo   AI 短视频提示词工作流
echo   DeepSeek 搜索 - 分镜 - 提示词 - 评估
echo ================================================
echo.
echo 正在启动服务...
start "" http://127.0.0.1:8000/storyboard
python -m ai_video_workflow.webapp
pause
