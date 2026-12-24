@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem SSM installer/updater - run on the Windows host with Docker Desktop and Git.
set "REPO=https://github.com/n00bgames/ssm.git"
set "DIR=%USERPROFILE%\ssm"
if defined SSM_INSTALL_DIR set "DIR=%SSM_INSTALL_DIR%"
set "REF=main"
:parse
if "%~1"=="" goto validate
if /I "%~1"=="--dir" (
  if "%~2"=="" goto usage
  set "DIR=%~2"
  shift
  shift
  goto parse
)
if /I "%~1"=="--ref" (
  if "%~2"=="" goto usage
  set "REF=%~2"
  shift
  shift
  goto parse
)
goto usage
:validate
rem Validate ref via environment, never inject arbitrary user input in PowerShell code.
powershell -NoProfile -NonInteractive -Command "if ($env:REF -notmatch '^(main|v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*))$') { exit 1 }" || goto usage
where git >nul 2>&1 || (echo Install Git first.& exit /b 1)
where docker >nul 2>&1 || (echo Install Docker Desktop first.& exit /b 1)
docker info >nul 2>&1 || (echo Start Docker Desktop first.& exit /b 1)
docker compose version >nul 2>&1 || (echo Docker Compose v2 required.& exit /b 1)
if exist "%DIR%\.git" goto enter
if exist "%DIR%" (echo Refusing to overwrite the existing install path.& exit /b 1)
git clone --no-checkout "%REPO%" "%DIR%" || exit /b 1
:enter
pushd "%DIR%" || exit /b 1
set "ORIGIN="
for /f "delims=" %%a in ('git remote get-url origin 2^>nul') do set "ORIGIN=%%a"
if not "%ORIGIN%"=="%REPO%" (echo Not the official SSM repository.& goto fail)
set "PREVIOUS="
if not exist compose.yaml goto newcheckout
for /f "delims=" %%a in ('git status --porcelain --untracked-files^=normal') do (echo Local changes detected. Commit or stash before updating.& goto fail)
for /f "delims=" %%a in ('git rev-parse HEAD') do set "PREVIOUS=%%a"
goto fetch
:newcheckout
for /f "delims=" %%a in ('git ls-files') do (echo Existing checkout incomplete. Repair it before continuing.& goto fail)
:fetch
git fetch --tags origin || goto fail
set "TARGETREF=refs/tags/%REF%"
if "%REF%"=="main" set "TARGETREF=refs/remotes/origin/main"
set "TARGET="
for /f "delims=" %%a in ('git rev-parse --verify "%TARGETREF%^{commit}" 2^>nul') do set "TARGET=%%a"
if not defined TARGET (echo Requested version does not exist.& goto fail)
set "TARGET_VERSION="
for /f "delims=" %%a in ('git show "%TARGET%:VERSION" 2^>nul') do set "TARGET_VERSION=%%a"
if not defined TARGET_VERSION goto fail
powershell -NoProfile -NonInteractive -Command "if ($env:REF -ne 'main' -and $env:REF.TrimStart('v') -ne $env:TARGET_VERSION.Trim()) { exit 1 }" || (echo Tag and VERSION disagree.& goto fail)
git show "%TARGET%:compose.yaml" >nul 2>&1 || goto fail
if not defined PREVIOUS goto checkout
set "RUNNING="
for /f "delims=" %%a in ('docker compose -p ssm ps --status running -q seed') do set "RUNNING=%%a"
if not defined RUNNING goto checkout
echo Creating consistent SQLite backup inside persistent volume...
docker compose -p ssm exec -T seed python -c "import sqlite3,pathlib,datetime; p=pathlib.Path('/data/backups'); p.mkdir(exist_ok=True); src=sqlite3.connect('/data/seed.sqlite3'); dst=sqlite3.connect(p/('pre-update-'+datetime.datetime.now(datetime.timezone.utc).strftime('%%Y%%m%%dT%%H%%M%%S%%fZ')+'.sqlite3')); src.backup(dst); dst.close(); src.close()" || goto fail
:checkout
git checkout --detach "%TARGET%" || goto fail
set "SSM_REVISION=%TARGET%"
echo Building SSM...
docker compose -p ssm build || goto buildfailed
docker compose -p ssm up -d --wait --wait-timeout 180 || goto rollback
echo SSM is running at http://127.0.0.1:28467
echo Imported data persists in the configured Docker volume. Never run down -v to update.
popd
exit /b 0
:buildfailed
echo Build failed; the running deployment was not replaced.
if defined PREVIOUS git checkout --detach "%PREVIOUS%"
goto fail
:rollback
echo New container failed health checks.
if not defined PREVIOUS goto fail
echo Attempting prior application rebuild. Database backup retained.
git checkout --detach "%PREVIOUS%" || goto fail
set "SSM_REVISION=%PREVIOUS%"
docker compose -p ssm build && docker compose -p ssm up -d --wait --wait-timeout 180
goto fail
:usage
echo Usage: install.bat [--dir PATH] [--ref main or vX.Y.Z]
exit /b 2
:fail
popd
exit /b 1
