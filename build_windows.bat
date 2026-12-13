@echo off
REM Urdu Unicode Extractor - MEEM ONLINE ACADEMY - Windows build
REM Run on Windows 10/11 64-bit with Python 3.12 installed.
setlocal
cd /d %~dp0
py -3.12 -m venv .venv || python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python test_core.py || exit /b 1
pyinstaller --noconfirm --windowed --onefile --name UrduUnicodeExtractor ^
  --icon icon.ico --version-file version_info.txt app.py
echo.
echo Built: dist\UrduUnicodeExtractor.exe
echo Optional installer: compile installer.iss with Inno Setup 6.
endlocal
