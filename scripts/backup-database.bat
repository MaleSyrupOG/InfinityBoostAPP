@echo off
REM Database Backup Script for Infinity Boost (Windows)
REM Run this script to create a database backup

setlocal enabledelayedexpansion

REM Configuration
set BACKUP_DIR=.\backups
set CONTAINER_NAME=wow_pos_db
set DB_NAME=wow_pos
set DB_USER=postgres

REM Create backup directory if it doesn't exist
if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

REM Generate filename with timestamp
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set datetime=%%I
set TIMESTAMP=%datetime:~0,8%_%datetime:~8,6%
set BACKUP_FILE=%BACKUP_DIR%\wow_pos_backup_%TIMESTAMP%.sql

echo ==========================================
echo Infinity Boost Database Backup
echo ==========================================
echo.
echo Container: %CONTAINER_NAME%
echo Database: %DB_NAME%
echo Output: %BACKUP_FILE%
echo.
echo Starting backup...

REM Create backup using pg_dump inside container
docker exec %CONTAINER_NAME% pg_dump -U %DB_USER% %DB_NAME% > "%BACKUP_FILE%"

if %ERRORLEVEL% EQU 0 (
    echo.
    echo Backup completed successfully!
    echo.

    REM Show file size
    for %%A in ("%BACKUP_FILE%") do echo File size: %%~zA bytes

    echo.
    echo Current backups in %BACKUP_DIR%:
    dir /b "%BACKUP_DIR%\wow_pos_backup_*.sql" 2>nul

    echo.
    echo To restore, run:
    echo   type "%BACKUP_FILE%" ^| docker exec -i %CONTAINER_NAME% psql -U %DB_USER% %DB_NAME%
) else (
    echo.
    echo BACKUP FAILED!
    exit /b 1
)

echo.
echo ==========================================
pause
