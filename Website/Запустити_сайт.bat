@echo off
cd /d "%~dp0"
echo Запуск веб-платформи CardioRisk AI (Streamlit)...
python -m streamlit run app.py
pause
