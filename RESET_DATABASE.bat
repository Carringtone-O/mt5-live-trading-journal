@echo off
cd /d "%~dp0"
echo This will delete journal.db and remove all saved trades/journal data.
echo MT5 and Discord settings stored inside the DB will also be removed.
pause
del /q journal.db 2>nul
echo Database reset. Now run RUN_JOURNAL.bat and sync from MT5 again.
pause
