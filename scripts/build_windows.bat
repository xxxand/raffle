@echo off
chcp 65001 >nul
cd /d "%~dp0.."
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1
set "DATA_OPT=--add-data assets;assets"
if not exist assets mkdir assets
py -m PyInstaller --noconfirm --clean --windowed --onefile ^
  --name "抽签助手" ^
  --hidden-import PySide6.QtMultimedia ^
  %DATA_OPT% ^
  run.py
if errorlevel 1 exit /b 1
echo.
echo 构建完成：dist\抽签助手.exe
