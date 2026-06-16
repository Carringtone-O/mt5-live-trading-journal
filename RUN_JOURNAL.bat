@echo off
title MT5 Trading Journal
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
    echo Virtual environment not found. Run INSTALL.bat first.
    pause
    exit /b
)
call .venv\Scripts\activate.bat
streamlit run app.py
pause
