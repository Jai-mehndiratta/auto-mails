@echo off
:: Navigate to the directory where the project sits
cd /d "C:\Users\admin\OneDrive\Desktop\hvac_lead_gen"

:: Set authentication credentials
set GOOGLE_PLACES_API_KEY=AIzaSyBx-wrpP5s92gAcEgrEPBgaBTY8sdKge3w
set SMTP_USER=mendiratta.jai12@gmail.com
set SMTP_PASSWORD=iaaq jlqr zgow xsbe

:: Execute the pipeline (uses dynamic warmup limit automatically)
python run_pipeline_free.py --location "Denver, CO" --name "Jai" --company "Voice Calling AI" --delay 60
