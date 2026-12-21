@echo off
"%~dp0.venv\Scripts\python.exe" -X utf8 "%~dp0manage.py" export_site %*
exit /b %ERRORLEVEL%
