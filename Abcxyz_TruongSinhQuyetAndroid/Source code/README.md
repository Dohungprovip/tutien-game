# Trường Sinh Quyết — ứng dụng Android (Java + XML)

Đồ án môn **Lập trình ứng dụng trên thiết bị di động**. App là client di động của game Tu Tiên (máy chủ FastAPI ở thư mục gốc của repository).
Toàn bộ màn hình viết native bằng Java/XML và gọi REST API của máy chủ. Một số hệ thống chỉ có trên bản web (tông môn, luyện đan, chợ đen, ...) chưa đưa vào app.
Dữ liệu đã xem được lưu bằng **Room (SQLite)** nên vẫn mở được khi mất mạng.

## Mở và chạy
1. Android Studio (Koala trở lên) → **Open** → chọn thư mục `Source code/`. Studio tự tải Gradle 8.7 và Android SDK 34 (SDK Manager nếu được hỏi).
2. Địa chỉ máy chủ: thêm dòng `tsq.server=https://ten-mien-cua-ban` vào `local.properties` (cạnh `settings.gradle`) rồi build (không có dòng này thì app trỏ `http://10.0.2.2:8000`, tức máy tính chạy emulator). Địa chỉ không hiện trên giao diện; khi phát triển, giữ lâu con dấu 仙 ở màn đăng nhập để đổi máy chủ.
   - Dùng HTTPS thì ghi `https://domain-cua-ban`. Manifest đang bật `usesCleartextTraffic` để chạy được HTTP khi thử; nên tắt khi nộp bản dùng HTTPS.
3. Chạy server nếu thử local: `run_web.bat` ở thư mục gốc. Chạy app (Shift+F10) trên emulator hoặc điện thoại.

Giao diện dùng lại bảng màu, font (Be Vietnam Pro, Cormorant Garamond), tranh nền và icon của bản web.

## Cấu trúc
```
app/src/main/java/vn/tsq/game/
  net/    ApiClient (HttpURLConnection + ExecutorService + Handler), Session (SharedPreferences)
  model/  Player, InventoryItem (parse JSON bằng org.json)
  db/     AppDatabase, GameDao, LocalStore và 4 bảng: player, inventory, rank, journal (Room)
  ui/     MinigameActivity, HuntActivity, JournalActivity, LoginActivity, CreateCharacterActivity, MainActivity (BottomNavigationView)
          HomeFragment, CombatFragment, InventoryFragment, RankFragment, CityFragment (cửa hàng)
app/src/main/res/  layout/*.xml, menu/bottom_nav.xml, values/{strings,colors,themes}.xml
```

## Màn hình ↔ API
| Màn hình | Thành phần Android | API |
|---|---|---|
| Đăng nhập / Đăng ký | Activity, TextInputLayout | `POST /api/login`, `/api/register` |
| Tạo nhân vật | Activity, RadioGroup | `POST /api/character/create` |
| Nhân vật + Tu luyện | Fragment, SwipeRefreshLayout, ProgressBar | `GET /api/me`, `POST /api/cultivate` |
| Đột Phá (mini game Ngũ Hành) | Activity, Handler hẹn giờ, nút tạo bằng code | `POST /api/breakthrough/minigame/start`, `/submit` (máy chủ tắt mini game thì dùng `/api/breakthrough`) |
| Săn quái | ListView, AlertDialog, đếm ngược | `GET /api/lich-luyen`, `POST /api/di-chuyen`, `/hoan-tat`, `GET /api/chien-truong`, `POST /api/chien-truong/vi-tri`, `/tan-cong` |
| Nhật ký (xem được khi mất mạng) | ListView, xóa một dòng / xóa tất cả | Room, không gọi API |
| Chiến đấu | Fragment, ScrollView log | `GET /api/combat/state`, `POST /api/combat/normal`, `/api/combat/flee` |
| Túi đồ | RecyclerView + Adapter, AlertDialog | `GET /api/inventory`, `POST /api/inventory/use`, `/api/equip/{id}`, `/api/inventory/discard/{id}` |
| Xếp hạng | TabLayout + ListView | `GET /api/leaderboard?type=` |
| Vào thành | native | `/api/thanh`, `/api/shop`, `/api/shop/buy`, `/api/thanh/ban`; ở ngoài thành thì truyền tống về |

## Kiến thức môn học được dùng
Activity/Fragment và vòng đời, Intent, layout XML (LinearLayout, ConstraintLayout/FrameLayout, ScrollView), Material Components, RecyclerView/Adapter/ViewHolder,
SharedPreferences, cơ sở dữ liệu Room (Entity, DAO, Transaction), chế độ ngoại tuyến, xử lý đa luồng (ExecutorService + Handler), gọi REST/JSON qua HTTP, quản lý phiên (token, tự đăng xuất khi 401), quyền INTERNET.

## Giới hạn đã biết
- Trong trận chỉ có Đánh thường và Chạy trốn; dùng kỹ năng, vật phẩm, tổ đội, PvP mới chỉ có trên bản web.
- Ngoại tuyến chỉ xem được, mọi thao tác thay đổi dữ liệu đều cần máy chủ.
- Mở bằng Android Studio: chọn **Gradle JDK 17** (Gradle 8.7 không chạy với JDK 25).
- Chưa có icon launcher đúng chuẩn adaptive (đang dùng vector đơn giản).
