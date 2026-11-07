#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
export WEB_FAST_MODE=1
# Dữ liệu (DB, sao lưu, nhật ký) nằm NGOÀI thư mục code để thay code khi cập nhật không đụng dữ liệu người chơi.
# Lần chạy đầu, tutien.db cạnh code (nếu có) được tự chuyển sang đây. Đổi chỗ khác: đặt sẵn biến TU_TIEN_DATA_DIR.
export TU_TIEN_DATA_DIR="${TU_TIEN_DATA_DIR:-../tsq_data}"
python3 -m uvicorn app:app --host 0.0.0.0 --port 8000
