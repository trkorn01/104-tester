@echo off
REM 104 Tester'i baslatir. Ilk calistirmada sanal ortami kurar.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Sanal ortam kuruluyor...
  py -3 -m venv .venv || goto :err
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :err
)
".venv\Scripts\python.exe" -m tester104 %*
goto :eof
:err
echo Kurulum basarisiz. Python 3.11+ kurulu mu? (py -3 --version)
pause
