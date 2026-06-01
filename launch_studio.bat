@echo off
cd /d "D:\apppdfconv"
"C:\Users\Pc\AppData\Local\Python\bin\python.exe" -m streamlit run app.py --server.port 80 --server.maxUploadSize 100000 --server.address 0.0.0.0 --server.headless true