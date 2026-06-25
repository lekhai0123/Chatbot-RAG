@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "CONDA_ENV=rag"

cd /d "%PROJECT_DIR%"

where conda >nul 2>nul
if errorlevel 1 (
    echo.
    echo [LOI] Khong tim thay Conda trong PATH.
    echo Vui long cai Miniconda truoc, sau do mo lai Terminal/Anaconda Prompt moi:
    echo   https://docs.conda.io/en/latest/miniconda.html
    echo Xem huong dan day du trong SETUP.md.
    echo.
    pause
    exit /b 1
)

call conda activate %CONDA_ENV% 2>nul
if errorlevel 1 (
    echo.
    echo [LOI] Chua co conda environment "%CONDA_ENV%".
    echo Vui long tao truoc bang cac lenh sau roi chay lai run.bat:
    echo   conda create -n %CONDA_ENV% python=3.11 -y
    echo   conda activate %CONDA_ENV%
    echo   pip install -r backend\requirements.txt
    echo Xem huong dan day du trong SETUP.md.
    echo.
    pause
    exit /b 1
)

if not exist "%PROJECT_DIR%backend\.env" (
    echo.
    echo [LOI] Chua co file backend\.env.
    echo Vui long copy backend\.env.example thanh backend\.env va dieu chinh cho phu hop.
    echo Xem huong dan day du trong SETUP.md.
    echo.
    pause
    exit /b 1
)

start "" pythonw "%PROJECT_DIR%control_panel.py"
