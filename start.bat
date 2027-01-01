@echo off
cd /d "%~dp0"

echo Checking Python dependencies...
python -c "import numpy, scipy, PIL, docx" 2>nul || pip install -r requirements.txt

echo.
echo Launching Urdu Line Segmenter ^& RTL Annotator...
python tools\annotator_server.py %*
pause
