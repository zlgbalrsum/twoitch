@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PY

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if %errorlevel% equ 0 goto USE_PYTHON

echo [오류] Python 3.10 이상이 필요합니다.
echo https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행해 주세요.
pause
endlocal
exit /b 1

:USE_PY
set "PY_CMD=py -3"
goto CHECK_DEPS

:USE_PYTHON
set "PY_CMD=python"
goto CHECK_DEPS

:CHECK_DEPS
%PY_CMD% -B -c "import mss, PIL, requests" >nul 2>&1
if %errorlevel% neq 0 goto MISSING_DEPS
goto DO_RUN

:MISSING_DEPS
echo 필수 패키지가 설치되지 않았습니다. 먼저 install-deps.bat을 실행해 주세요.
pause
endlocal
exit /b 1

:DO_RUN
%PY_CMD% -B "%~dp0start.py" %*
set EXIT_CODE=%errorlevel%
if not %EXIT_CODE%==0 goto ON_ERROR
endlocal
exit /b 0

:ON_ERROR
echo.
echo [오류] 프로그램이 비정상 종료되었습니다. 코드: %EXIT_CODE%
pause
endlocal
exit /b %EXIT_CODE%
