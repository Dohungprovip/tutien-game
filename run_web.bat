@echo off
cd /d %~dp0
python -m pip install -r requirements.txt
set WEB_FAST_MODE=1
rem Dữ liệu (DB, sao lưu, nhật ký) nằm NGOÀI thư mục code để thay code khi cập nhật không đụng dữ liệu người chơi.
rem Lần chạy đầu, tutien.db cạnh code (nếu có) được tự chuyển sang đây. Đổi chỗ khác: đặt sẵn biến TU_TIEN_DATA_DIR.
if not defined TU_TIEN_DATA_DIR set TU_TIEN_DATA_DIR=..\tsq_data
python -m uvicorn app:app --host 0.0.0.0 --port 8000
pause
