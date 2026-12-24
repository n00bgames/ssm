@echo off
setlocal
pushd "%~dp0" || exit /b 1
docker compose exec seed python setup_host.py --db /data/seed.sqlite3 %*
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
