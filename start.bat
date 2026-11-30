@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

:: -----------------------------------------------------------------------------
:: Python Environment Detection
:: -----------------------------------------------------------------------------
set "PYTHON="
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON=%~dp0.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON=python"
    ) else (
        where py >nul 2>&1
        if not errorlevel 1 (
            set "PYTHON=py"
        )
    )
)

if "%PYTHON%"=="" (
    echo [ERROR] Python environment not found!
    echo Please create the virtual environment using: py -m venv .venv
    echo Or install Python and add it to your system PATH.
    pause
    exit /b 1
)

:menu
cls
echo =====================================================================
echo                     DocSage Full-Stack Platform
echo     (FastAPI Server + React 18 / Vite + Neon Postgres + STAIR RAG)
echo =====================================================================
echo.
echo   1. Start Full-Stack App (Production Server at http://127.0.0.1:8000)
echo   2. Start Dev Environment (Backend API :8000 + Vite Dev Server :5173)
echo   3. Run All Automated Tests (Backend Pytest + Frontend Vitest)
echo   4. Run System Diagnostic Check (scripts.doctor)
echo   5. Apply Database Migrations (scripts.migrate)
echo   6. Interactive RAG Terminal CLI (predict.py)
echo   7. Rebuild Frontend Production Bundle (npm run build)
echo   8. Start Original HTML Website (lets-scroll-main at :8080)
echo   9. Exit
echo.
echo =====================================================================
set "choice="
if not "%~1"=="" (
    set "choice=%~1"
) else (
    set /p "choice=Choose an option (1-9): "
)

if "%choice%"=="" goto menu
if "%choice%"=="1" goto fullstack_app
if "%choice%"=="2" goto dev_mode
if "%choice%"=="3" goto run_tests
if "%choice%"=="4" goto run_doctor
if "%choice%"=="5" goto run_migrate
if "%choice%"=="6" goto run_rag_cli
if "%choice%"=="7" goto rebuild_frontend
if "%choice%"=="8" goto original_site
if "%choice%"=="9" exit /b 0

echo.
echo Invalid choice "%choice%". Please enter a number between 1 and 9.
ping 127.0.0.1 -n 2 >nul
goto menu

:: -----------------------------------------------------------------------------
:: 1. Start Full-Stack App
:: -----------------------------------------------------------------------------
:fullstack_app
echo.
if not exist "%~dp0frontend\dist\index.html" (
    echo [INFO] Production build not found. Building React frontend...
    call npm run build --prefix frontend
    if errorlevel 1 (
        echo [ERROR] Frontend build failed.
        pause
        goto menu
    )
)

"%PYTHON%" "%~dp0server.py" --check >nul 2>&1
if not errorlevel 1 (
    echo [INFO] DocSage Server is already running at http://127.0.0.1:8000/
    echo Opening browser...
    start "" "http://127.0.0.1:8000/"
    pause
    goto menu
)

echo [INFO] Starting DocSage Server...
echo Close the "DocSage Server" window to stop the server.
start "DocSage Server" /D "%~dp0" cmd /k ""%PYTHON%" "%~dp0server.py""

echo Waiting for server to become ready at http://127.0.0.1:8000 ...
"%PYTHON%" "%~dp0server.py" --wait
if errorlevel 1 (
    echo.
    echo [WARN] Server took longer than expected to report healthy.
    echo Please check the "DocSage Server" window for logs.
    pause
    goto menu
)

echo.
echo [SUCCESS] Server is ready! Opening http://127.0.0.1:8000/ ...
start "" "http://127.0.0.1:8000/"
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 2. Start Dev Environment
:: -----------------------------------------------------------------------------
:dev_mode
echo.
echo [INFO] Starting DocSage Backend API (:8000)...
start "DocSage API (:8000)" /D "%~dp0" cmd /k ""%PYTHON%" "%~dp0server.py""

echo [INFO] Starting Vite Frontend (:5173) with live reload...
start "DocSage Frontend (:5173)" /D "%~dp0" cmd /k "npm run dev --prefix frontend"

echo.
echo Both servers are launching.
echo Backend API : http://127.0.0.1:8000
echo Frontend UI : http://localhost:5173
echo.
ping 127.0.0.1 -n 4 >nul
start "" "http://localhost:5173/"
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 3. Run Automated Tests
:: -----------------------------------------------------------------------------
:run_tests
echo.
echo =====================================================================
echo            Running Full Test Suite (Backend + Frontend)
echo =====================================================================
echo.
echo [1/2] Running Backend Pytest Suite (107 tests)...
"%PYTHON%" -m pytest tests/ -v --tb=short
if errorlevel 1 (
    echo.
    echo [WARN] Some backend tests encountered failures.
) else (
    echo.
    echo [SUCCESS] All backend integration tests passed!
)
echo.
echo [2/2] Running Frontend Vitest Suite...
call npm test --prefix frontend
if errorlevel 1 (
    echo.
    echo [WARN] Some frontend tests encountered failures.
) else (
    echo.
    echo [SUCCESS] All frontend component tests passed!
)
echo.
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 4. Run System Diagnostic
:: -----------------------------------------------------------------------------
:run_doctor
echo.
echo =====================================================================
echo            Running DocSage Architecture Diagnostic (Doctor)
echo =====================================================================
"%PYTHON%" -m scripts.doctor
echo.
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 5. Apply Database Migrations
:: -----------------------------------------------------------------------------
:run_migrate
echo.
echo =====================================================================
echo            Applying PostgreSQL Database Migrations (Alembic)
echo =====================================================================
"%PYTHON%" -m scripts.migrate
echo.
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 6. Interactive RAG CLI
:: -----------------------------------------------------------------------------
:run_rag_cli
set "FOUND_CHROMA="
if exist "%~dp0chroma_db_stair_v2" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_db" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_db_baseline" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_store" set "FOUND_CHROMA=1"

if "%FOUND_CHROMA%"=="" (
    echo.
    echo [WARN] No existing Chroma vector database was detected.
    echo You can index documents by uploading files at http://127.0.0.1:8000/try
    echo or by running: python doc_loader.py "path/to/document.pdf"
    echo.
)

echo.
echo =====================================================================
echo            DocSage Interactive RAG Terminal (predict.py)
echo =====================================================================
"%PYTHON%" "%~dp0predict.py"
echo.
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 7. Rebuild Frontend
:: -----------------------------------------------------------------------------
:rebuild_frontend
echo.
echo =====================================================================
echo            Building Production Frontend Bundle (Vite)
echo =====================================================================
call npm run build --prefix frontend
echo.
if not errorlevel 1 (
    echo [SUCCESS] Frontend built successfully in frontend\dist\
) else (
    echo [ERROR] Build encountered errors.
)
echo.
pause
if not "%~1"=="" exit /b 0
goto menu

:: -----------------------------------------------------------------------------
:: 8. Original HTML Website
:: -----------------------------------------------------------------------------
:original_site
if not exist "%~dp0lets-scroll-main\index.html" (
    echo.
    echo [ERROR] Original website files not found in lets-scroll-main.
    pause
    goto menu
)

echo.
echo Starting original static website at http://127.0.0.1:8080 ...
start "DocSage Static Site (:8080)" /D "%~dp0lets-scroll-main" "%PYTHON%" -m http.server 8080 --bind 127.0.0.1
ping 127.0.0.1 -n 3 >nul
start "" "http://127.0.0.1:8080/"
pause
if not "%~1"=="" exit /b 0
goto menu
