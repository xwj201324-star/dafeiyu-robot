@echo off
chcp 65001 >nul
title DSH 局域网中继 (robot)
cd /d "%~dp0"
echo 启动中继... 关掉这个窗口就停了
"C:\Users\Ayan\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe" "%~dp0relay.mjs"
echo.
echo 中继已退出。
pause
