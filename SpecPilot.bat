@echo off
title SpecPilot
rem Double-click to start SpecPilot on Windows.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher\launch.ps1"
if errorlevel 1 pause
