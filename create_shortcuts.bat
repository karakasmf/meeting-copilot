@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
    echo Once setup.bat calistirin.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%~dp0'.TrimEnd('\');" ^
  "$shell = New-Object -ComObject WScript.Shell;" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $lnk = $shell.CreateShortcut((Join-Path $dir 'Meeting Copilot.lnk'));" ^
  "  $lnk.TargetPath = Join-Path $root '.venv\Scripts\pythonw.exe';" ^
  "  $lnk.Arguments = '-m app';" ^
  "  $lnk.WorkingDirectory = $root;" ^
  "  $lnk.IconLocation = (Join-Path $root 'app\assets\icon.ico') + ',0';" ^
  "  $lnk.Description = 'Live captions, translation and AI answers for online meetings';" ^
  "  $lnk.Save();" ^
  "  Write-Host ('Kisayol olusturuldu: ' + $lnk.FullName)" ^
  "}"
if errorlevel 1 (
    echo [HATA] Kisayol olusturulamadi.
    pause
    exit /b 1
)
echo.
echo Masaustundeki ve Baslat menusundeki "Meeting Copilot" ile acabilirsiniz.
if /i not "%~1"=="/quiet" pause
