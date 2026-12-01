@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "CLI_ARG=%~1"
set "LAST_EXIT=0"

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
    if "%CLI_ARG%"=="" pause
    exit /b 1
)

if not exist "%~dp0.env" (
    echo [WARN] .env file not found in project root. Copy .env.example to .env before running full-stack features.
)

:menu
if "%CLI_ARG%"=="" cls
echo =====================================================================
echo                     DocSage Full-Stack Platform
echo     (FastAPI Server + React 18 / Vite + Neon Postgres + STAIR RAG)
echo =====================================================================
echo.
echo   1. Start Full-Stack App (Backend :8000 + Frontend :5173)
echo   2. Start Dev Environment (Backend API :8000 + Vite Dev Server :5173)
echo   3. Run All Automated Tests (107 Backend Pytest + 12 Frontend Vitest)
echo   4. Run System Diagnostic Check (scripts.doctor)
echo   5. Apply Database Migrations (scripts.migrate)
echo   6. Interactive RAG Terminal CLI (predict.py)
echo   7. Rebuild Frontend Production Bundle (npm run build)
echo   8. Start Original HTML Website (lets-scroll-main at :8080)
echo   0. Run Playwright E2E Tests (e2e/)
echo   9. Exit
echo.
echo =====================================================================
set "choice="
if not "%CLI_ARG%"=="" (
    set "choice=%CLI_ARG%"
) else (
    set /p "choice=Choose an option (0-9): "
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
if "%choice%"=="0" goto run_e2e
if /I "%choice%"=="e2e" goto run_e2e
if "%choice%"=="9" exit /b 0
if /I "%choice%"=="q" exit /b 0

echo.
echo [ERROR] Invalid choice "%choice%". Please enter a valid option (0-9).
if not "%CLI_ARG%"=="" exit /b 1
ping 127.0.0.1 -n 2 >nul
goto menu

:: -----------------------------------------------------------------------------
:: 1. Start Full-Stack App
:: -----------------------------------------------------------------------------
:fullstack_app
echo.
set "LAST_EXIT=0"
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm not found on PATH.
    set "LAST_EXIT=1"
    goto finish
)
if not exist "%~dp0frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    call npm install --prefix frontend
    if errorlevel 1 (
        echo [ERROR] Frontend dependency installation failed.
        set "LAST_EXIT=1"
        goto finish
    )
)
if not exist "%~dp0frontend\dist\index.html" (
    echo [INFO] Production build not found. Building React frontend...
    call npm run build --prefix frontend
    if errorlevel 1 (
        echo [ERROR] Frontend build failed.
        set "LAST_EXIT=1"
        goto finish
    )
)

"%PYTHON%" "%~dp0server.py" --check >nul 2>&1
if errorlevel 1 goto fullstack_start_backend
echo [INFO] DocSage Server is already running at http://127.0.0.1:8000/
goto fullstack_backend_ready

:fullstack_start_backend
echo [INFO] Starting DocSage Server...
echo Close the "DocSage Server" window to stop the server.
start "DocSage Server" /D "%~dp0" "%PYTHON%" "%~dp0server.py"
echo Waiting for server to become ready at http://127.0.0.1:8000 ...
"%PYTHON%" "%~dp0server.py" --wait
if not errorlevel 1 goto fullstack_backend_ready
echo.
echo [WARN] Server took longer than expected to report healthy.
echo Please check the "DocSage Server" window for logs.
set "LAST_EXIT=1"

:fullstack_backend_ready

"%PYTHON%" -c "import socket,sys; s=socket.create_connection(('localhost',5173),0.5); s.close(); sys.exit(0)" >nul 2>&1
if errorlevel 1 goto fullstack_start_frontend
echo [INFO] Vite Frontend is already listening on http://localhost:5173
goto fullstack_frontend_ready

:fullstack_start_frontend
echo [INFO] Starting Vite Frontend (:5173)...
start "DocSage Frontend (:5173)" /D "%~dp0frontend" "%ComSpec%" /k npm run dev
call :wait_for_vite
if not errorlevel 1 goto fullstack_frontend_ready
echo [WARN] Frontend did not start listening on port 5173. Check the "DocSage Frontend (:5173)" window.
set "LAST_EXIT=1"

:fullstack_frontend_ready

echo.
echo Full-stack services:
echo   Production app : http://127.0.0.1:8000/
echo   Vite frontend  : http://localhost:5173/
echo   Backend API    : http://127.0.0.1:8000/api
echo Opening the Vite frontend...
start "" "http://localhost:5173/"
goto finish

:: -----------------------------------------------------------------------------
:: 2. Start Dev Environment
:: -----------------------------------------------------------------------------
:dev_mode
echo.
set "LAST_EXIT=0"
call :ensure_frontend_deps
if errorlevel 1 (
    set "LAST_EXIT=1"
    goto finish
)

"%PYTHON%" "%~dp0server.py" --check >nul 2>&1
if errorlevel 1 goto dev_start_backend
echo [INFO] DocSage Backend API is already running at http://127.0.0.1:8000
goto dev_backend_ready

:dev_start_backend
echo [INFO] Starting DocSage Backend API (:8000)...
start "DocSage API (:8000)" /D "%~dp0" "%PYTHON%" "%~dp0server.py"
echo Waiting for Backend API at http://127.0.0.1:8000 ...
"%PYTHON%" "%~dp0server.py" --wait
if not errorlevel 1 goto dev_backend_ready
echo [WARN] Backend API did not respond within timeout. Check the "DocSage API (:8000)" window.

:dev_backend_ready

"%PYTHON%" -c "import socket,sys; s=socket.create_connection(('localhost',5173),0.5); s.close(); sys.exit(0)" >nul 2>&1
if errorlevel 1 goto dev_start_frontend
echo [INFO] Vite Frontend is already listening on http://localhost:5173
goto dev_frontend_ready

:dev_start_frontend
echo [INFO] Starting Vite Frontend (:5173) with live reload...
start "DocSage Frontend (:5173)" /D "%~dp0frontend" "%ComSpec%" /k npm run dev
call :wait_for_vite
if not errorlevel 1 goto dev_frontend_ready
echo [WARN] Frontend did not start listening on port 5173. Check the "DocSage Frontend (:5173)" window.
set "LAST_EXIT=1"

:dev_frontend_ready

echo.
echo Both services are ready:
echo   Backend API : http://127.0.0.1:8000
echo   Frontend UI : http://localhost:5173
echo.
start "" "http://localhost:5173/"
goto finish

:: -----------------------------------------------------------------------------
:: 3. Run Automated Tests
:: -----------------------------------------------------------------------------
:run_tests
echo.
set "LAST_EXIT=0"
echo =====================================================================
echo            Running Full Test Suite (Backend + Frontend)
echo =====================================================================
echo.
echo [1/2] Running Backend Pytest Suite (107 tests)...
"%PYTHON%" -m pytest tests/ -v --tb=short
if errorlevel 1 (
    echo.
    echo [WARN] Some backend tests encountered failures.
    set "LAST_EXIT=1"
) else (
    echo.
    echo [SUCCESS] All backend integration tests passed!
)
echo.
echo [2/2] Running Frontend Vitest Suite (12 tests)...
call :ensure_frontend_deps
if errorlevel 1 (
    set "LAST_EXIT=1"
    goto finish
)
call npm test --prefix frontend
if errorlevel 1 (
    echo.
    echo [WARN] Some frontend tests encountered failures.
    set "LAST_EXIT=1"
) else (
    echo.
    echo [SUCCESS] All frontend component tests passed!
)
echo.
goto finish

:: -----------------------------------------------------------------------------
:: 4. Run System Diagnostic
:: -----------------------------------------------------------------------------
:run_doctor
echo.
set "LAST_EXIT=0"
echo =====================================================================
echo            Running DocSage Architecture Diagnostic (Doctor)
echo =====================================================================
"%PYTHON%" -m scripts.doctor
if errorlevel 1 set "LAST_EXIT=1"
echo.
goto finish

:: -----------------------------------------------------------------------------
:: 5. Apply Database Migrations
:: -----------------------------------------------------------------------------
:run_migrate
echo.
set "LAST_EXIT=0"
echo =====================================================================
echo            Applying PostgreSQL Database Migrations (Alembic)
echo =====================================================================
"%PYTHON%" -m scripts.migrate
if errorlevel 1 set "LAST_EXIT=1"
echo.
goto finish

:: -----------------------------------------------------------------------------
:: 6. Interactive RAG CLI
:: -----------------------------------------------------------------------------
:run_rag_cli
set "LAST_EXIT=0"
set "FOUND_CHROMA="
if exist "%~dp0chroma_db_stair_v2" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_db" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_db_baseline" set "FOUND_CHROMA=1"
if exist "%~dp0chroma_store" set "FOUND_CHROMA=1"

if "%FOUND_CHROMA%"=="" (
    echo.
    echo [WARN] No existing Chroma vector database was detected.
    echo You can index documents by uploading files at http://127.0.0.1:8000/try
    echo or by running: "%PYTHON%" doc_loader.py "path/to/document.pdf"
    echo.
)

echo.
echo =====================================================================
echo            DocSage Interactive RAG Terminal (predict.py)
echo =====================================================================
"%PYTHON%" "%~dp0predict.py"
if errorlevel 1 set "LAST_EXIT=1"
echo.
goto finish

:: -----------------------------------------------------------------------------
:: 7. Rebuild Frontend
:: -----------------------------------------------------------------------------
:rebuild_frontend
echo.
set "LAST_EXIT=0"
echo =====================================================================
echo            Building Production Frontend Bundle (Vite)
echo =====================================================================
call :ensure_frontend_deps
if errorlevel 1 (
    set "LAST_EXIT=1"
    goto finish
)
call npm run build --prefix frontend
echo.
if not errorlevel 1 (
    echo [SUCCESS] Frontend built successfully in frontend\dist\
) else (
    echo [ERROR] Build encountered errors.
    set "LAST_EXIT=1"
)
echo.
goto finish

:: -----------------------------------------------------------------------------
:: 8. Original HTML Website
:: -----------------------------------------------------------------------------
:original_site
set "LAST_EXIT=0"
if not exist "%~dp0lets-scroll-main\index.html" (
    echo.
    echo [ERROR] Original website files not found in lets-scroll-main.
    set "LAST_EXIT=1"
    goto finish
)

netstat -ano 2>nul | findstr /R ":8080 .*LISTENING" >nul 2>&1
if not errorlevel 1 (
    echo.
    echo [INFO] Static server is already listening on http://127.0.0.1:8080
) else (
    echo.
    echo Starting original static website at http://127.0.0.1:8080 ...
    start "DocSage Static Site (:8080)" /D "%~dp0lets-scroll-main" cmd /k ""%PYTHON%" -m http.server 8080 --bind 127.0.0.1"
    ping 127.0.0.1 -n 3 >nul
)
start "" "http://127.0.0.1:8080/"
goto finish

:: -----------------------------------------------------------------------------
:: 0. Run Playwright E2E Tests
:: -----------------------------------------------------------------------------
:run_e2e
echo.
set "LAST_EXIT=0"
echo =====================================================================
echo            Running Playwright End-to-End Tests (e2e/)
echo =====================================================================
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm not found on PATH.
    set "LAST_EXIT=1"
    goto finish
)
if not exist "%~dp0node_modules\@playwright\test" (
    echo [INFO] Playwright dependency not found in root node_modules. Installing...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed.
        set "LAST_EXIT=1"
        goto finish
    )
)
call npm run test:e2e
if errorlevel 1 (
    echo.
    echo [WARN] Playwright E2E suite encountered failures.
    set "LAST_EXIT=1"
) else (
    echo.
    echo [SUCCESS] Playwright E2E suite passed!
)
echo.
goto finish

:: -----------------------------------------------------------------------------
:: Helpers
:: -----------------------------------------------------------------------------
:ensure_frontend_deps
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm not found on PATH.
    exit /b 1
)
if not exist "%~dp0frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    call npm install --prefix frontend
    if errorlevel 1 (
        echo [ERROR] Frontend dependency installation failed.
        exit /b 1
    )
)
exit /b 0

:wait_for_vite
set "VITE_WAIT_COUNT=0"
:wait_for_vite_retry
"%PYTHON%" -c "import socket,sys; s=socket.create_connection(('localhost',5173),0.5); s.close(); sys.exit(0)" >nul 2>&1
if not errorlevel 1 exit /b 0
set /a VITE_WAIT_COUNT+=1
if %VITE_WAIT_COUNT% GEQ 20 exit /b 1
ping 127.0.0.1 -n 2 >nul
goto wait_for_vite_retry

:finish
if not "%CLI_ARG%"=="" exit /b %LAST_EXIT%
pause
goto menu
