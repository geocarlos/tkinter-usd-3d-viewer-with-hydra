@echo off
rmdir /s /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Tkinter USD 3D Viewer" 2>nul
"%PREFIX%\python.exe" "%PREFIX%\app.py" --unregister
exit /b 0
