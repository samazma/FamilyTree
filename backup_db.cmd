@echo off
"%~dp0.venv\Scripts\python.exe" -X utf8 "%~dp0manage.py" backup_db %*
exit /b %ERRORLEVEL%
