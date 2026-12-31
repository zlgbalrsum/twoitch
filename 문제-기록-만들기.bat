@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PY

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PYTHON

rem 파이썬이 없으면 준비 화면도 못 띄워서, 윈도우에 든 PowerShell 로 같은 모양의 안내 창을 열어요.
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0app\no-python.ps1" "%~f0"
endlocal
exit /b 1

:USE_PY
set "PY_CMD=py -3"
set "QUIET_CMD=pyw -3"
where pyw >nul 2>&1 || set "QUIET_CMD=py -3"
goto DO_REPORT

:USE_PYTHON
set "PY_CMD=python"
set "QUIET_CMD=pythonw"
where pythonw >nul 2>&1 || set "QUIET_CMD=python"
goto DO_REPORT

:DO_REPORT
rem start.py --report 를 창 없이 불러요.
rem 검은 창은 여기서 닫히고, 진행과 오류는 준비 화면(app/prepare.py)에 나와요.
start "" /min %QUIET_CMD% -B -m app.prepare report
endlocal
exit /b 0
