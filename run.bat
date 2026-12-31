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
if not "%~1"=="" goto NO_PYTHON_TEXT
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0app\no-python.ps1" "%~f0"
endlocal
exit /b 1

:USE_PY
set "PY_CMD=py -3"
set "QUIET_CMD=pyw -3"
where pyw >nul 2>&1 || set "QUIET_CMD=py -3"
goto CHOOSE

:USE_PYTHON
set "PY_CMD=python"
set "QUIET_CMD=pythonw"
where pythonw >nul 2>&1 || set "QUIET_CMD=python"
goto CHOOSE

:NO_PYTHON_TEXT
echo [오류] Python 3.11 이상이 필요합니다.
echo https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행해 주세요.
pause
endlocal
exit /b 1

:CHOOSE
if not "%~1"=="" goto CHECK_DEPS
rem 검은 창은 여기서 닫히고, 진행과 오류는 준비 화면(app/prepare.py)에 나와요.
start "" /min %QUIET_CMD% -B -m app.prepare run
endlocal
exit /b 0

rem 뒤에 옵션(--tab · --no-browser · --port 등)을 붙이면 주소를 볼 수 있게 예전처럼 검은 창에서 켜요.
:CHECK_DEPS
%PY_CMD% -B "%~dp0app\deps.py"
if %errorlevel% neq 0 goto MISSING_DEPS
goto DO_RUN

:MISSING_DEPS
echo 위 패키지가 없거나 판이 낮아요. install-deps.bat을 다시 눌러 주세요.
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
