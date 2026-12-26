@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"

rem 第一次執行：建立虛擬環境並安裝套件
if not exist "%VENV_PY%" (
    echo [設定] 找不到 .venv，正在建立虛擬環境...
    python -m venv .venv
    if errorlevel 1 (
        echo [錯誤] 建立虛擬環境失敗，請確認已安裝 Python 3.12 以上並加入 PATH。
        pause
        exit /b 1
    )
    echo [設定] 正在安裝套件，第一次需要幾分鐘...
    "%VENV_PY%" -m pip install --upgrade pip -q
    "%VENV_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [錯誤] 安裝套件失敗，請檢查網路後重新執行 run.bat。
        rmdir /s /q .venv
        pause
        exit /b 1
    )
)

echo [啟動] BD2 自動釣魚...
"%VENV_PY%" main.py
if errorlevel 1 (
    echo.
    echo [錯誤] 程式異常結束，請把上方的錯誤訊息貼給開發者。
    pause
)
endlocal
