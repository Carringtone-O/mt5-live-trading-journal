@echo off
title Install MT5 Trading Journal
cd /d "%~dp0"
echo Creating virtual environment...
python -m venv .venv
call .venv\Scripts\activate.bat
echo Installing packages...
pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Installation complete.
echo To start the journal, double-click RUN_JOURNAL.bat
pause
