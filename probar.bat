@echo off
cd /d "%~dp0"
python -m pip install pytest
python -m pytest
pause
