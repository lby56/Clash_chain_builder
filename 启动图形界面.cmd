@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\pythonw.exe" if exist ".venv\Lib\site-packages\PySide6\QtWidgets.pyd" goto launch
set "UV_EXE=uv"
if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
"%UV_EXE%" sync --frozen --extra gui
if errorlevel 1 (
    echo Setup failed. Install uv and check your network. See README.md.
    pause
    popd
    exit /b 1
)
:launch
start "" ".venv\Scripts\pythonw.exe" -m chain_builder gui %*
popd
endlocal
