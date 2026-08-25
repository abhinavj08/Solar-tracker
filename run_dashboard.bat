@echo off
echo ================================================================
echo  Launching Solar Tracker with AI Sun-Position Optimization
echo  Chandigarh Engineering College, CGC University Mohali
echo ================================================================
echo.
echo [1/2] Checking & installing Python dependencies...
python -m pip install -r requirements.txt
echo.
echo [2/2] Starting Streamlit Real-Time Dashboard...
if exist "solar_tracker_ai\python_app\app.py" (
    cd solar_tracker_ai\python_app
) else if exist "python_app\app.py" (
    cd python_app
)
python -m streamlit run app.py
pause

