@echo off
setlocal EnableDelayedExpansion
title NexusAI - setup and start
REM ===================================================================
REM  NexusAI one-click setup + start (Windows)
REM  Put this file in the Nexus-AI-Chatbot folder (the one that has
REM  a_project and chatbot-ui inside it), then double-click it.
REM ===================================================================

cd /d "%~dp0"
if not exist "a_project\manage.py" (
  echo [ERROR] Put this file inside the Nexus-AI-Chatbot folder
  echo         ^(the folder that contains a_project and chatbot-ui^).
  pause & exit /b 1
)

REM ---------- 1. Check Python ----------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo [ERROR] Python is not installed. Install Python 3.10+ from python.org
  echo         and tick "Add python.exe to PATH" during install.
  pause & exit /b 1
)
echo [OK] Python found:
%PY% --version

REM ---------- 2. Check Node.js ----------
where npm >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js is not installed. Install the LTS version from nodejs.org
  pause & exit /b 1
)
for /f "tokens=1 delims=v." %%v in ('node -v') do set "NODEMAJ=%%v"
echo [OK] Node.js found: v!NODEMAJ!
if not "!NODEMAJ!"=="18" if not "!NODEMAJ!"=="20" (
  echo [WARN] This project uses Angular 17, which officially supports Node 18 or 20.
  echo        You have Node !NODEMAJ!. If the frontend fails, install Node 20 LTS from nodejs.org
)

REM ---------- 3. Backend: virtual env + packages ----------
cd a_project
if not exist "venv\Scripts\python.exe" (
  echo Creating Python virtual environment...
  %PY% -m venv venv || (echo [ERROR] Could not create venv & pause & exit /b 1)
)
echo Installing backend packages ^(first time takes a few minutes^)...
venv\Scripts\python.exe -m pip install --upgrade pip >nul
venv\Scripts\python.exe -m pip install -r requirements.txt || (echo [ERROR] pip install failed - check internet & pause & exit /b 1)

REM ---------- 4. .env file (keys) ----------
if not exist ".env" (
  echo.
  echo No .env file found - creating one now.
  echo You need at least ONE AI key. Groq is free: https://console.groq.com/keys
  echo Press Enter to skip any key you do not have.
  echo.
  set /p GROQ_KEY=Groq API key:
  set /p GEMINI_KEY=Gemini API key:
  set /p OPENROUTER_KEY=OpenRouter API key:
  (
    echo # Created by START_NEXUS.bat
    echo USE_SQLITE=true
    echo DEBUG=true
    echo DJANGO_SECRET_KEY=dev-only-change-me-%RANDOM%%RANDOM%%RANDOM%
    echo GROQ_API_KEY=!GROQ_KEY!
    echo GEMINI_API_KEY=!GEMINI_KEY!
    echo OPENROUTER_API_KEY=!OPENROUTER_KEY!
    echo OLLAMA_URL=http://localhost:11434
    echo MAX_MESSAGE_LENGTH=4000
  ) > .env
  echo [OK] .env created ^(uses SQLite, so PostgreSQL is NOT needed^)
) else (
  echo [OK] .env already exists - keeping it
)

REM ---------- 5. Database tables ----------
echo Creating database tables...
venv\Scripts\python.exe manage.py migrate || (
  echo [ERROR] migrate failed. If your .env has USE_SQLITE=false, PostgreSQL must be
  echo         installed and running with the right DB_PASSWORD. Easiest fix:
  echo         open a_project\.env and set USE_SQLITE=true, then run this again.
  pause & exit /b 1
)

REM ---------- 6. Start backend in its own window ----------
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo [WARN] Something is already using port 8000. Close it, then run this again.
  pause & exit /b 1
)
start "NexusAI BACKEND (keep open)" cmd /k "venv\Scripts\python.exe manage.py runserver 8000"
cd ..

REM ---------- 7. Frontend ----------
cd chatbot-ui
if not exist "node_modules" (
  echo Installing frontend packages ^(first time takes a few minutes^)...
  call npm install || (echo [ERROR] npm install failed & pause & exit /b 1)
)
netstat -ano | findstr /r /c:":4200 .*LISTENING" >nul
if not errorlevel 1 (
  echo [OK] Frontend is already running on port 4200 - not starting a second copy
) else (
  start "NexusAI FRONTEND (keep open)" cmd /k "npx ng serve --open"
)
cd ..

echo.
echo ===================================================================
echo  Started. Keep both new black windows open.
echo  Backend health:  http://localhost:8000/api/health/
echo  App:             http://localhost:4200
echo ===================================================================
timeout /t 8 >nul
start "" http://localhost:8000/api/health/
pause
