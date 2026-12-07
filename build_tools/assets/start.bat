@echo off
rem 好居智检Agent 启动器——与直接双击 HouseAdvisor.exe 等价；崩溃时控制台保留现场
cd /d "%~dp0"
HouseAdvisor.exe
pause
