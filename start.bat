@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo ERROR: Python virtual environment not found.
    echo Expected: "%PYTHON%"
    echo Create it with: py -m venv .venv
    pause
    exit /b 1
)

:menu
echo.
echo ===================================================
echo               Mondroid RAG Project
echo ===================================================
echo  1. Start React Web App (Frontend + RAG API)
echo  2. Start Original HTML Website (lets-scroll-main)
echo  3. Start Interactive RAG CLI (predict.py)
echo  4. Exit
echo ===================================================
set "choice="
set /p "choice=Choose an option (1-4): "

if "%choice%"=="1" goto react_app
if "%choice%"=="2" goto original_site
if "%choice%"=="3" goto rag
if "%choice%"=="4" exit /b 0
echo Invalid choice. Please enter 1, 2, 3, or 4.
goto menu

:react_app
if not exist "%~dp0frontend\dist\index.html" (
    echo.
    echo Production build not found. Building React frontend...
    cd /d "%~dp0frontend"
    call npm run build
    cd /d "%~dp0"
)

:: Check if server is already running on port 8000
"%PYTHON%" "%~dp0server.py" --check >nul 2>&1
if not errorlevel 1 (
    echo.
    echo Mondroid Server is already running at http://127.0.0.1:8000/
    echo Opening browser...
    start "" "http://127.0.0.1:8000/"
    goto menu
)

echo.
echo Starting Mondroid Server...
echo Close the "Mondroid Server" window to stop the server.
start "Mondroid Server" /D "%~dp0" cmd /k ""%PYTHON%" "%~dp0server.py""

echo Waiting for server to become ready at http://127.0.0.1:8000 ...
"%PYTHON%" "%~dp0server.py" --wait

if errorlevel 1 (
    echo.
    echo Server took longer than expected to start.
    echo Check the "Mondroid Server" window for any error messages.
    pause
    goto menu
)

echo.
echo Server is ready! Opening http://127.0.0.1:8000/ ...
start "" "http://127.0.0.1:8000/"
goto menu

:original_site
if not exist "%~dp0lets-scroll-main\index.html" (
    echo.
    echo ERROR: Original website files were not found.
    pause
    goto menu
)

echo.
echo Starting original website at http://127.0.0.1:8000 ...
echo Close the server window to stop the website.
start "Original Website Server" /D "%~dp0lets-scroll-main" "%PYTHON%" -m http.server 8000 --bind 127.0.0.1
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8000/"
goto menu

:rag
if not exist "%~dp0chroma_db\chroma.sqlite3" (
    echo.
    echo ERROR: Chroma database is missing.
    echo Restore or build the database before starting question answering.
    pause
    goto menu
)

echo.
echo Starting interactive RAG question answering...
"%PYTHON%" "%~dp0predict.py"
if errorlevel 1 (
    echo.
    echo RAG question answering exited with an error.
    pause
)
goto menu
