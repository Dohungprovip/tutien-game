# Tu Tiên Giới — Web Game v1

Bản chuyển web từ source Telegram Bot trong `tt.zip`.

## Có trong v1
- Đăng ký / đăng nhập web.
- Dùng trực tiếp `config.py`, `database.py` và database SQLite của game gốc.
- Hồ sơ nhân vật, cảnh giới, linh căn, tu vi, linh thạch, HP/ATK/DEF.
- Tu luyện + ngộ đạo + cooldown.
- Đột phá theo tỷ lệ/cảnh giới của source gốc.
- Đánh quái theo cảnh giới, combat theo lượt, phần thưởng + rơi trang bị.
- Túi đồ, trang bị.
- Shop trang bị tier thấp.
- BXH tu vi.
- Giao diện responsive cho PC/điện thoại.
- Artwork chính tự tạo: `static/assets/tu-tien-concept.png`.

## Chạy trên Windows
Nhấp đúp `run_web.bat`, sau đó mở:

    http://127.0.0.1:8000

## Chạy thủ công
```bash
pip install -r requirements.txt
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

## Cooldown
Mặc định `run_web.bat` bật `WEB_FAST_MODE=1` để test nhanh (Tu luyện 8 giây, Đánh quái 6 giây).
Muốn dùng đúng cooldown gốc 10 phút, đổi thành:

    set WEB_FAST_MODE=0

## Dữ liệu
`tutien.db` là bản sao database từ source gốc tại thời điểm chuyển đổi. Tài khoản web được thêm vào bảng `web_tai_khoan`; dữ liệu nhân vật vẫn lưu trong `nguoi_choi`.

## Phần chưa chuyển trong v1
Bí cảnh, nhiệm vụ, chính tuyến, tông môn, đạo lữ, kỹ năng, cường hóa, rương và admin panel vẫn còn trong source gốc nhưng chưa có UI/API web ở bản này.
