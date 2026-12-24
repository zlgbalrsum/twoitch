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
goto DO_INSTALL

:USE_PYTHON
set "PY_CMD=python"
goto DO_INSTALL

:DO_INSTALL
echo 필수 패키지를 설치하고 있어요...
%PY_CMD% -B -m pip install -r "%~dp0requirements.txt"
if %errorlevel% neq 0 goto ON_ERROR
%PY_CMD% -B "%~dp0app\deps.py" --ask
if %errorlevel% neq 0 goto ON_ERROR
echo.
echo 설치가 끝났어요. 이제 run.bat을 실행해 주세요.
pause
endlocal
exit /b 0

:ON_ERROR
echo.
echo [오류] 패키지 설치에 실패했어요. 인터넷 연결과 Python 환경을 확인해 주세요.
pause
endlocal
exit /b 1
