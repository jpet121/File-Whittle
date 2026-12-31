@echo off
setlocal
call scripts\build-native.cmd
if errorlevel 1 exit /b 5
set TEMP=%CD%\tmp
set TMP=%TEMP%
set PYINSTALLER_CONFIG_DIR=%CD%\pyicache
set PYTHONDONTWRITEBYTECODE=1
if not exist tmp mkdir tmp
if not exist env\Scripts\python.exe python -m venv env
if errorlevel 1 exit /b 1
env\Scripts\python.exe -m pip install --disable-pip-version-check --no-cache-dir PyInstaller==6.22.3
if errorlevel 1 exit /b 2
env\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --add-binary "whittle.dll:." --onedir --name "File Whittle" file_whittle.py
if errorlevel 1 exit /b 3
copy docs\Quickstart.txt "dist\File Whittle"
if errorlevel 1 exit /b 4
env\Scripts\python.exe -c "import shutil;shutil.make_archive('File Whittle-Windows-x64','zip','dist','File Whittle')"
exit /b %errorlevel%
