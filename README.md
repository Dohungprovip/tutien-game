# Trường Sinh Quyết — Tu Tiên Giới Web Game

FastAPI + SQLite (backend) và HTML/JS/CSS thuần (frontend).

## Chạy
Dùng `run_web.sh` (Linux) hoặc `run_web.bat` (Windows). Cấu hình máy chủ: xem `.env.example`.

## Cấu trúc
- `app.py` — điểm vào cho uvicorn.
- `src/` — toàn bộ mã máy chủ (api, core, features, services, migrations, seeds).
- `static/` — mã nguồn giao diện (đọc được, dùng khi sửa). Server KHÔNG phục vụ thư mục này khi đã có `public/`.
- `public/` — bản giao diện đã đóng gói: HTML chỉ còn khung rỗng, JS nén + làm rối, CSS nén. Server phục vụ thư mục này.
- `build/` — công cụ đóng gói (chỉ cần trên máy dev, cần Node.js).

## Dữ liệu nằm ngoài thư mục code
`run_web.*` đặt `TU_TIEN_DATA_DIR=../tsq_data`, tức một thư mục **cạnh** thư mục code:
```
tsq_data/          <- dữ liệu người chơi, KHÔNG BAO GIỜ thay khi cập nhật
  tutien.db
  .backups/        <- sao lưu tự động
  logs/
tt/                <- thư mục code, cập nhật bằng cách thay cả thư mục
```
Lần chạy đầu tiên, `tutien.db` cạnh code (nếu có) được tự chụp sang `tsq_data/`. Từ đó về sau, server chỉ dùng
`tsq_data/tutien.db`; gói code mới có kèm `tutien.db` cũ cũng bị bỏ qua, nên không thể ghi đè dữ liệu.

## Sao lưu
- Server tự sao lưu khi khởi động và mỗi 24 giờ vào `tsq_data/.backups/`, giữ 14 ngày (đổi trong `.env.example`).
- Sao lưu dùng backup API của SQLite: bản sao nhất quán kể cả khi server đang chạy, là một file `.db` duy nhất.
  **Không chép tay `tutien.db` khi server đang chạy** (thiếu phần còn trong `tutien.db-wal`).
- Sao lưu ngay (vd trước khi cập nhật): `python -m src.core.db_backup` (đặt cùng `TU_TIEN_DATA_DIR` như khi chạy).
- Nên đặt `TU_TIEN_BACKUP_MIRROR_DIR` tới ổ khác hoặc thư mục được đồng bộ ra ngoài máy chủ (rclone, Google Drive...).
- Khôi phục: tắt server, chép một file trong `.backups/` thành `tsq_data/tutien.db`, xóa `tutien.db-wal`/`-shm` cũ nếu có, bật lại.

## Cập nhật lên VPS (an toàn cho dữ liệu người chơi cũ)
Cách nhanh nhất:
1. `python tools/thu_cap_nhat.py` — chạy toàn bộ migration trên **bản sao** DB thật và báo cột dữ liệu người chơi nào bị đổi
   (mong đợi: "không có"). Không đụng DB gốc.
2. `python tools/dong_goi_vps.py` — build `public/` rồi nén `../tt_cap_nhat_VPS_<ngày>.zip`, chỉ gồm mã + giao diện, không có dữ liệu.
3. Trên VPS: `python -m src.core.db_backup` (sao lưu) → tắt server → giải nén đè thư mục `tt/` → bật lại. `tsq_data/` giữ nguyên.

Chi tiết từng bước:
1. Trên máy dev: sửa `static/` thì chạy `cd build && npm run build` (lần đầu thêm `npm install`).
2. Gửi lên VPS: `app.py`, `requirements.txt`, `run_web.*`, `src/`, `public/`. Không cần `static/`, `build/`, `tutien.db`.
3. Trên VPS: tắt server, thay thư mục code, bật lại. Dữ liệu trong `tsq_data/` giữ nguyên.

Mã nguồn đầy đủ kèm tài liệu, test, công cụ và ảnh gốc được lưu ở bản sao lưu
`tt_sao_luu_truoc_khi_don_20261026.zip` (ngoài thư mục game).
