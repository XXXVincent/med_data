@echo off
chcp 65001 >nul

echo Starting EEG System...
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: Python not found
    pause
    exit /b 1
)

if not exist "src\mainxj.py" (
    echo Error: mainxj.py not found
    pause
    exit /b 1
)

if not exist "D:\eeg_data" (
    mkdir "D:\eeg_data"
    echo Created data directory
)

echo Starting mainxj.py...
python "src\mainxj.py"

if %errorlevel% neq 0 (
    echo Error: Failed to start
    pause
    exit /b 1
)

pause
