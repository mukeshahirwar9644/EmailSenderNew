@echo off
echo Starting Outreach Pro Dashboard...

:: Start Backend in a new window
echo Starting Backend (FastAPI)...
start "Outreach Backend" cmd /k "python app.py"

:: Start Frontend
echo Starting Frontend (Vite)...
cd frontend
npm run dev

pause
