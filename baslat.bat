@echo off
REM AjanSinav - Windows baslatma (kurulum gerekmez, sadece Python 3.9+)
cd /d %~dp0
if not exist .env copy .env.example .env >nul
where py >nul 2>nul && (py -3 sunucu.py) || (python sunucu.py)
pause
