@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PY

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PYTHON

echo [오류] Python 3.11 이상이 필요합니다.
echo Python 공식 사이트에서 Python 3.11 이상을 설치한 뒤 다시 실행해 주세요.
echo https://www.python.org/downloads/
pause
endlocal
exit /b 1

:USE_PY
set "PY_CMD=py -3"
goto DO_REPORT

:USE_PYTHON
set "PY_CMD=python"
goto DO_REPORT

:DO_REPORT
%PY_CMD% -B "%~dp0start.py" --report
if %errorlevel% neq 0 goto ON_ERROR
echo.
pause
endlocal
exit /b 0

:ON_ERROR
echo.
echo [오류] 문제 기록을 만들지 못했어요. install-deps.bat을 먼저 눌러 주세요.
pause
endlocal
exit /b 1
