@echo off
setlocal
cd /d "%~dp0"
echo === Meeting Copilot - Setup.exe derleme ===
echo Gerekenler: setup.bat ile kurulmus .venv ve Inno Setup 6 (https://jrsoftware.org/isdl.php)
echo.
if not exist .venv\Scripts\python.exe (
    echo [HATA] Once setup.bat calistirin.
    pause
    exit /b 1
)
for /f "delims=" %%v in ('.venv\Scripts\python.exe -c "import app; print(app.__version__)"') do set "VER=%%v"
echo Surum: %VER%

.venv\Scripts\python.exe -m pip install --quiet "pyinstaller>=6.6" || (echo [HATA] PyInstaller kurulamadi & pause & exit /b 1)
if exist build rmdir /s /q build
if exist dist\MeetingCopilot rmdir /s /q dist\MeetingCopilot
.venv\Scripts\python.exe -m PyInstaller packaging\meeting_copilot.spec --noconfirm --distpath dist --workpath build || (echo [HATA] PyInstaller derlemesi basarisiz & pause & exit /b 1)

set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
    if exist %%P set "ISCC=%%~P"
)
if not defined ISCC (
    echo.
    echo [UYARI] Inno Setup 6 bulunamadi. Program klasoru hazir: dist\MeetingCopilot\MeetingCopilot.exe
    echo Setup.exe icin Inno Setup 6 kurun ^(winget install JRSoftware.InnoSetup^) ve bu dosyayi tekrar calistirin.
    pause
    exit /b 0
)
"%ISCC%" /DAppVersion=%VER% packaging\installer.iss || (echo [HATA] Inno Setup derlemesi basarisiz & pause & exit /b 1)
echo.
echo Tamam: dist\MeetingCopilot-Setup-%VER%.exe
if /i not "%~1"=="/quiet" pause
