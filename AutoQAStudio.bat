@echo off
title AutoQA Studio
rem Double-click to start AutoQA Studio on Windows.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher\launch.ps1"
if errorlevel 1 pause
