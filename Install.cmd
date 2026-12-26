@echo off
setlocal
cd /d "%~dp0"
python -c "import sys; assert sys.version_info[:2]==(3,12), 'Install 64-bit Python 3.12 and add it to PATH.'" || goto failed
python -B configure.py detect || goto failed
echo This setup needs an isolated Fabric profile. See docs\INSTALL.md first.
echo The next step installs the two packages from requirements.txt with pip.
choice /M "Install Python dependencies"
if errorlevel 2 goto done
python -m pip install -r requirements.txt || goto failed
echo Trusted MCP clients can edit the dedicated lab, access local lab records
echo and send those records to their AI provider. Image sharing is a separate opt-in.
choice /M "Enable lab access for this folder"
if errorlevel 2 goto done
python -B configure.py enable || goto failed
choice /M "Append a server entry to this Windows user's Codex configuration"
if errorlevel 2 goto done
python -B configure.py codex || goto failed
:done
echo Review docs\INSTALL.md to finish the Fabric profile and launch the game.
pause
exit /b 0
:failed
echo Setup stopped. Check the error above and docs\INSTALL.md.
pause
exit /b 1
