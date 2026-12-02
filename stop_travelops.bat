@echo off
cd /d "%~dp0"
echo Stopping TravelOps AI...
docker compose down
echo Done. Data is kept in Docker volumes; run reset_demo.bat to wipe it.
pause
