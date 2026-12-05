@echo off
rem Start or stop the local PostgreSQL used when Docker is not available.
rem
rem The cluster lives OUTSIDE the repository, at %PGROOT%, so that nothing in
rem the database can ever be committed and so that `git clean` cannot wipe it.
rem The binaries are the official PostgreSQL Windows build, unzipped rather
rem than installed, so this needs no administrator rights and no service.
rem
rem Usage:   scripts\local-db start
rem          scripts\local-db stop
rem          scripts\local-db status
rem          scripts\local-db psql
rem
rem Everything this starts is local to 127.0.0.1 and is for development only.
rem Production is the DATABASE_URL in the environment, nothing here.

setlocal
set PGROOT=%USERPROFILE%\marketgrind-db
set PGBIN=%PGROOT%\pgsql\bin
set PGDATA=%PGROOT%\data
set PGLOG=%PGROOT%\postgres.log

if not exist "%PGBIN%\pg_ctl.exe" (
  echo No local PostgreSQL at %PGROOT%.
  echo Download the Windows binaries zip from get.enterprisedb.com, unzip it
  echo there, then run:  "%%PGBIN%%\initdb" -D "%%PGDATA%%" -U marketgrind -A scram-sha-256 --pwfile=... --encoding=UTF8 --locale=C
  exit /b 1
)

if "%~1"=="stop" (
  "%PGBIN%\pg_ctl.exe" -D "%PGDATA%" -m fast stop
  exit /b %errorlevel%
)
if "%~1"=="status" (
  "%PGBIN%\pg_ctl.exe" -D "%PGDATA%" status
  exit /b %errorlevel%
)
if "%~1"=="psql" (
  "%PGBIN%\psql.exe" -h 127.0.0.1 -p 5432 -U marketgrind -d marketgrind
  exit /b %errorlevel%
)

"%PGBIN%\pg_ctl.exe" -D "%PGDATA%" -l "%PGLOG%" -o "-p 5432 -h 127.0.0.1" start
echo.
echo PostgreSQL is on 127.0.0.1:5432, data in %PGDATA%, log in %PGLOG%.
endlocal
