@echo off
setlocal
cd /d "%~dp0"
echo === Meeting Copilot kurulumu ===

set "PY="
for %%V in (3.12 3.13 3.11) do (
    if not defined PY (
        py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
    )
)
if not defined PY (
    python -c "import sys; assert (3, 11) <= sys.version_info[:2] <= (3, 13)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [HATA] Python 3.11-3.13 bulunamadi. https://www.python.org/downloads/ adresinden kurun
    echo        ^(kurulumda "Add python.exe to PATH" kutusunu isaretleyin^).
    pause
    exit /b 1
)
echo Python: %PY%

if not exist .venv (
    %PY% -m venv .venv || (echo [HATA] Sanal ortam olusturulamadi & pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || (echo [HATA] Paketler kurulamadi & pause & exit /b 1)

nvidia-smi >nul 2>&1
if %errorlevel%==0 (
    echo NVIDIA GPU bulundu, GPU kutuphaneleri kuruluyor ^(~1 GB^)...
    python -m pip install -r requirements-gpu.txt
) else (
    echo NVIDIA GPU bulunamadi, CPU modunda calisacak.
)

echo.
echo Kurulum tamam. Simdi sistem kontrolu yapiliyor ^(model ilk seferde indirilir, ~1.6 GB^)...
python -m app --check
echo.
echo Masaustu ve Baslat menusu kisayollari olusturuluyor...
call create_shortcuts.bat /quiet
echo.
echo Baslatmak icin masaustundeki "Meeting Copilot" kisayolunu kullanin (ya da run.bat).
pause
