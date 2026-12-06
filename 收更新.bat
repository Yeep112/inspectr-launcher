@echo off
REM ============================================================
REM  Developer only: receive the update Claude prepared.
REM  1. downloads the "pending" branch from GitHub
REM  2. checks the cloud tests (real Windows + Mac) all passed
REM  3. moves main to it; a higher version also gets its tag (v1.5.4 ...)
REM  4. GitHub then builds the Windows / Mac zips and publishes the Release,
REM     and the copies installed on co-workers' computers update themselves.
REM  If any step fails, nothing is published.  Settings: tools\release.json
REM ============================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\receive_update.ps1" %* & pause & exit /b
