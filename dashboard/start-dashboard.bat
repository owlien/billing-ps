@echo off
REM PS3 Timer — Dashboard Server (Windows).
REM Klik 2x file ini untuk menjalankan server dashboard.
REM Syarat: Python 3 terinstall (https://www.python.org/downloads/).
REM Setelah jalan, buka di browser (PC atau HP, satu WiFi):
REM   http://<IP-PC>:8080
REM Supaya alamat tidak berubah: set IP statis / DHCP reservation untuk PC ini di router.
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
  echo Python 3 tidak ditemukan. Install dulu dari https://www.python.org/downloads/
  echo (centang "Add Python to PATH" saat install).
  pause
  exit /b 1
)
echo Menjalankan PS3 Timer Dashboard Server...
echo Buka http://127.0.0.1:8080 di browser (atau http://IP-PC:8080 dari HP).
start "" "http://127.0.0.1:8080"
python server.py
pause
