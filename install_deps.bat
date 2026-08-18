@echo off
chcp 936 >nul
echo ============================================
echo   Screenshot OCR - Install Dependencies
echo ============================================
echo.

set PIP_MIRROR=-i https://pypi.tuna.tsinghua.edu.cn/simple

python --version >nul 2>&1
if errorlevel 1 (
    echo [Error] Python not found
    pause
    exit /b 1
)

echo Installing dependencies...
pip install PyQt5 pillow numpy mss pyperclip rapidocr-onnxruntime pyinstaller %PIP_MIRROR%

echo.
echo ============================================
echo   Done! Run: python main.py
echo ============================================
pause
