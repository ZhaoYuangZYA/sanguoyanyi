@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo Python 3.10 or newer was not found.
  echo Install Python from https://www.python.org/ and run this file again.
  pause
  exit /b 1
)
%PY% -c "import numpy" >nul 2>nul
if errorlevel 1 (
  echo First run: installing dependencies from requirements.txt ...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed. Check the internet connection and try again.
    pause
    exit /b 1
  )
)
%PY% ui_app.py
if errorlevel 1 (
  echo.
  echo The window closed with an error. See the messages above.
  pause
)
