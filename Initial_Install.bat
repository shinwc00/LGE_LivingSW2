@echo off
setlocal
rem ── bat 파일이 있는 폴더로 이동 (경로에 공백/한글 있어도 안전)
cd /d "%~dp0"

rem ── 가상환경 없으면 생성 + 의존성 설치 + 브라우저 설치
if not exist ".venv\Scripts\python.exe" (
  echo [setup] creating venv...
  py -3 -m venv .venv
  call ".venv\Scripts\python.exe" -m pip install --upgrade pip
  call ".venv\Scripts\pip.exe" install -r requirements.txt
  call ".venv\Scripts\python.exe" -m playwright install chromium
)

rem ── 가상환경 활성화
call ".venv\Scripts\activate.bat"

rem ── 앱 실행 (필요 시 인자 전달 가능: run.py %*)
python run.py

echo.
echo [done] 창을 닫으려면 아무 키나 누르세요...
pause >nul
