@echo off
rem Shortcut for:  py -3 fontcloner.py <script> [args]   (Windows PowerShell or Command Prompt)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0fontcloner.py" %*
) else (
  python "%~dp0fontcloner.py" %*
)
exit /b %errorlevel%
