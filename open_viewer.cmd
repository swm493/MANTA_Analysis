@echo off
node "%~dp0viewer\manta_viewer_server.cjs" --open
if errorlevel 1 pause
