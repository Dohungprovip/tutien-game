"""V108 · Bảng Thiên Phú.

Điểm Thiên Phú tính từ vị trí tu vi CAO NHẤT từng đạt (đỉnh), không trừ khi Nhập Ma rơi cảnh giới:
- Bắt đầu: 1 điểm (đủ mở ô Đạo Cơ).
- Mỗi lần thăng tầng (tiểu cảnh giới): +1 (Thối Thể → Khí Động), +2 (Ly Hợp → Thần Du), +4 (Siêu Phàm trở lên).
- Mỗi lần đột phá đại cảnh giới: +3 (tới Khai Nguyên → Thần Du), +6 (Siêu Phàm → Đế Tôn), +10 (Ngụy Đế, Đại Đế).

Cây gồm ô gốc Đạo Cơ → 6 nhánh Căn Cơ (Công, Thủ, Huyết, Tốc, Vận, Nội; mỗi nhánh 2 bậc)
→ 4 nhánh Đại Đạo (Chiến Thể, Sát Đạo, Đan Đạo, Khí Đạo; mỗi nhánh 4 bậc mở dần theo cột mốc cảnh giới)
→ ô cuối Vạn Đạo Quy Nhất ở Đế Tôn.
Mỗi người chỉ đi được MỘT nhánh Đại Đạo: học ô đầu tiên của một nhánh là khóa ba nhánh còn lại
cho tới khi tẩy điểm. Sáu nhánh Căn Cơ không bị giới hạn.
"""
from __future__ import annotations

import json
import time

from src.core.player_locks import player_lock

RESET_COOLDOWN = 24 * 3600
FORGE_REFUND_CAP = 40.0

# Cột mốc cảnh giới (realm_order) mở thêm tầng Thiên Phú.
MILESTONES = [
    {'realm': 1, 'title': 'Thối Thể', 'text': 'Mở ô Đạo Cơ và bậc I của sáu nhánh Căn Cơ.'},
    {'realm': 2, 'title': 'Khai Nguyên', 'text': 'Mở bậc 1 của bốn nhánh Đại Đạo.'},
    {'realm': 3, 'title': 'Khí Động', 'text': 'Mở bậc II của sáu nhánh Căn Cơ.'},
    {'realm': 4, 'title': 'Ly Hợp', 'text': 'Mở bậc 2 Đại Đạo; thăng tầng nhận 2 điểm.'},
    {'realm': 7, 'title': 'Siêu Phàm', 'text': 'Mở bậc 3 Đại Đạo; thăng tầng nhận 4 điểm, đột phá nhận 6 điểm.'},
    {'realm': 10, 'title': 'Phản Hư', 'text': 'Mở Thiên Phú tối thượng của từng nhánh Đại Đạo.'},
    {'realm': 13, 'title': 'Đế Tôn', 'text': 'Mở Vạn Đạo Quy Nhất.'},
    {'realm': 14, 'title': 'Ngụy Đế', 'text': 'Mỗi lần đột phá nhận 10 điểm.'},
]

BRANCHES = {
    'goc': {'name': 'Đạo Cơ', 'group': 'goc'},
    'cong': {'name': 'Công', 'group': 'can_co'},
    'thu': {'name': 'Thủ', 'group': 'can_co'},
    'huyet': {'name': 'Huyết', 'group': 'can_co'},
    'toc': {'name': 'Tốc', 'group': 'can_co'},
    'van': {'name': 'Khí Vận', 'group': 'can_co'},
    'noi': {'name': 'Nội Năng', 'group': 'can_co'},
    'chien_the': {'name': 'Chiến Thể', 'group': 'dai_dao', 'desc': 'Tăng sát thương, khí huyết và phòng ngự.'},
    'sat_dao': {'name': 'Sát Đạo', 'group': 'dai_dao', 'desc': 'Tăng thân pháp, sát thương, tỷ lệ và sát thương bạo kích.'},
    'dan_dao': {'name': 'Đan Đạo', 'group': 'dai_dao', 'desc': 'Tăng tỷ lệ thành đan và số đan nhận được.'},
    'khi_dao': {'name': 'Khí Đạo', 'group': 'dai_dao', 'desc': 'Tăng tỷ lệ luyện khí thành công và cơ hội hoàn lại nguyên liệu.'},
    'ma_dao': {'name': 'Ma Đạo', 'group': 'dai_dao', 'desc': 'Đổi máu lấy sức mạnh: tăng công, hút máu, bạo kích.'},
    'thu_dao': {'name': 'Thú Đạo', 'group': 'dai_dao', 'desc': 'Tăng sức mạnh Linh Thú, cho mang thêm một Linh Thú ra trận.'},
    'phat_dao': {'name': 'Phật Đạo', 'group': 'dai_dao', 'desc': 'Tăng khí huyết, phòng thủ, hồi phục và khống chế.'},
    'van_dao': {'name': 'Vạn Đạo', 'group': 'dinh'},
}

# effect: giá trị cộng thêm cho MỖI bậc đã học.
NODES = [
    {'key': 'dao_co', 'branch': 'goc', 'tier': 0, 'name': 'Đạo Cơ', 'max': 1, 'cost': 1, 'realm': 1, 'req': {},
     'effect': {'atk_percent': 2, 'def_percent': 2, 'hp_percent': 2, 'noi_nang_percent': 2}},

    {'key': 'cong_1', 'branch': 'cong', 'tier': 1, 'name': 'Kim Cương Lực', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'atk_percent': 1}},
    {'key': 'thu_1', 'branch': 'thu', 'tier': 1, 'name': 'Huyền Quy Giáp', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'def_percent': 1.5}},
    {'key': 'huyet_1', 'branch': 'huyet', 'tier': 1, 'name': 'Huyết Hải', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'hp_percent': 1.5}},
    {'key': 'toc_1', 'branch': 'toc', 'tier': 1, 'name': 'Lưu Phong Bộ', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'speed_percent': 1}},
    {'key': 'van_1', 'branch': 'van', 'tier': 1, 'name': 'Tụ Vận', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'luck_flat': 250}},
    {'key': 'noi_1', 'branch': 'noi', 'tier': 1, 'name': 'Đan Điền Khoáng', 'max': 10, 'cost': 1, 'realm': 1, 'req': {'dao_co': 1}, 'effect': {'noi_nang_percent': 2}},

    {'key': 'cong_2', 'branch': 'cong', 'tier': 2, 'name': 'Phá Quân', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'cong_1': 10}, 'effect': {'atk_percent': 1.5}},
    {'key': 'thu_2', 'branch': 'thu', 'tier': 2, 'name': 'Bàn Thạch', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'thu_1': 10}, 'effect': {'def_percent': 2}},
    {'key': 'huyet_2', 'branch': 'huyet', 'tier': 2, 'name': 'Bất Diệt Huyết', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'huyet_1': 10}, 'effect': {'hp_percent': 2}},
    {'key': 'toc_2', 'branch': 'toc', 'tier': 2, 'name': 'Tật Ảnh', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'toc_1': 10}, 'effect': {'speed_percent': 1.5}},
    {'key': 'van_2', 'branch': 'van', 'tier': 2, 'name': 'Hồng Phúc', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'van_1': 10}, 'effect': {'luck_flat': 400}},
    {'key': 'noi_2', 'branch': 'noi', 'tier': 2, 'name': 'Tử Phủ Linh Hải', 'max': 10, 'cost': 2, 'realm': 3, 'req': {'noi_1': 10}, 'effect': {'noi_nang_percent': 3}},

    {'key': 'ct_1', 'branch': 'chien_the', 'tier': 1, 'name': 'Thiết Cốt', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'hp_percent': 2, 'def_percent': 1}},
    {'key': 'ct_2', 'branch': 'chien_the', 'tier': 2, 'name': 'Bá Thể', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'ct_1': 5}, 'effect': {'atk_percent': 2, 'hp_percent': 1}},
    {'key': 'ct_3', 'branch': 'chien_the', 'tier': 3, 'name': 'Kim Thân Bất Hoại', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'ct_2': 5}, 'effect': {'def_percent': 3, 'hp_percent': 3}},
    {'key': 'ct_4', 'branch': 'chien_the', 'tier': 4, 'name': 'Chiến Thần Pháp Tướng', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'ct_3': 5}, 'effect': {'atk_percent': 10, 'def_percent': 10, 'hp_percent': 10}},

    {'key': 'sd_1', 'branch': 'sat_dao', 'tier': 1, 'name': 'Phong Nhận', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'speed_percent': 2, 'atk_percent': 1}},
    {'key': 'sd_2', 'branch': 'sat_dao', 'tier': 2, 'name': 'Ưng Nhãn', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'sd_1': 5}, 'effect': {'crit_rate_percent': 1}},
    {'key': 'sd_3', 'branch': 'sat_dao', 'tier': 3, 'name': 'Đoạt Mệnh', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'sd_2': 5}, 'effect': {'crit_damage_percent': 6, 'atk_percent': 1}},
    {'key': 'sd_4', 'branch': 'sat_dao', 'tier': 4, 'name': 'Kiếm Tâm Thông Minh', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'sd_3': 5}, 'effect': {'crit_rate_percent': 5, 'crit_damage_percent': 30, 'speed_percent': 5}},

    {'key': 'dd_1', 'branch': 'dan_dao', 'tier': 1, 'name': 'Thức Dược', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'alchemy_success': 1.5}},
    {'key': 'dd_2', 'branch': 'dan_dao', 'tier': 2, 'name': 'Hỏa Hầu', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'dd_1': 5}, 'effect': {'alchemy_extra': 6}},
    {'key': 'dd_3', 'branch': 'dan_dao', 'tier': 3, 'name': 'Đan Tâm', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'dd_2': 5}, 'effect': {'alchemy_success': 2, 'alchemy_extra': 6}},
    {'key': 'dd_4', 'branch': 'dan_dao', 'tier': 4, 'name': 'Đan Thánh', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'dd_3': 5}, 'effect': {'alchemy_success': 8, 'alchemy_extra': 25}},

    {'key': 'kd_1', 'branch': 'khi_dao', 'tier': 1, 'name': 'Luyện Thiết', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'forge_success': 1.5}},
    {'key': 'kd_2', 'branch': 'khi_dao', 'tier': 2, 'name': 'Tiết Liệu', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'kd_1': 5}, 'effect': {'forge_refund': 3}},
    {'key': 'kd_3', 'branch': 'khi_dao', 'tier': 3, 'name': 'Khí Tâm', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'kd_2': 5}, 'effect': {'forge_success': 2, 'forge_refund': 3}},
    {'key': 'kd_4', 'branch': 'khi_dao', 'tier': 4, 'name': 'Thần Tượng', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'kd_3': 5}, 'effect': {'forge_success': 8, 'forge_refund': 10}},

    {'key': 'md_1', 'branch': 'ma_dao', 'tier': 1, 'name': 'Huyết Ma', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'atk_percent': 1.5, 'hut_mau': 0.4}},
    {'key': 'md_2', 'branch': 'ma_dao', 'tier': 2, 'name': 'Khát Máu', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'md_1': 5}, 'effect': {'atk_percent': 1.5}},
    {'key': 'md_3', 'branch': 'ma_dao', 'tier': 3, 'name': 'Ma Hóa', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'md_2': 5}, 'effect': {'crit_rate_percent': 1, 'atk_percent': 1}},
    {'key': 'md_4', 'branch': 'ma_dao', 'tier': 4, 'name': 'Thiên Ma Giáng Thế', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'md_3': 5}, 'effect': {'atk_percent': 10, 'crit_damage_percent': 30, 'hut_mau': 3}},

    {'key': 'td_1', 'branch': 'thu_dao', 'tier': 1, 'name': 'Ngự Thú', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'pet_atk_percent': 3, 'hp_percent': 0.5}},
    {'key': 'td_2', 'branch': 'thu_dao', 'tier': 2, 'name': 'Tâm Linh Tương Thông', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'td_1': 5}, 'effect': {'pet_crit_percent': 1.5, 'pet_atk_percent': 1}},
    {'key': 'td_3', 'branch': 'thu_dao', 'tier': 3, 'name': 'Thú Hộ Chủ', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'td_2': 5}, 'effect': {'hp_percent': 1.5, 'def_percent': 1}},
    {'key': 'td_4', 'branch': 'thu_dao', 'tier': 4, 'name': 'Bách Thú Chi Vương', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'td_3': 5}, 'effect': {'pet_atk_percent': 10, 'atk_percent': 5, 'hp_percent': 5}},

    {'key': 'pd_1', 'branch': 'phat_dao', 'tier': 1, 'name': 'Từ Bi', 'max': 5, 'cost': 2, 'realm': 2, 'req': {'dao_co': 1}, 'effect': {'hp_percent': 2, 'def_percent': 1}},
    {'key': 'pd_2', 'branch': 'phat_dao', 'tier': 2, 'name': 'Kim Cang Hộ Thể', 'max': 5, 'cost': 3, 'realm': 4, 'req': {'pd_1': 5}, 'effect': {'def_percent': 2}},
    {'key': 'pd_3', 'branch': 'phat_dao', 'tier': 3, 'name': 'Độ Hóa', 'max': 5, 'cost': 4, 'realm': 7, 'req': {'pd_2': 5}, 'effect': {'luck_flat': 100, 'hp_percent': 1}},
    {'key': 'pd_4', 'branch': 'phat_dao', 'tier': 4, 'name': 'Phật Quang Phổ Chiếu', 'max': 1, 'cost': 8, 'realm': 10, 'req': {'pd_3': 5}, 'effect': {'hp_percent': 10, 'def_percent': 10}},

    {'key': 'van_dao', 'branch': 'van_dao', 'tier': 5, 'name': 'Vạn Đạo Quy Nhất', 'max': 3, 'cost': 10, 'realm': 13,
     'req': {}, 'req_any': ['ct_4', 'sd_4', 'dd_4', 'kd_4', 'md_4', 'td_4', 'pd_4'],
     'effect': {'atk_percent': 3, 'def_percent': 3, 'hp_percent': 3, 'speed_percent': 3, 'noi_nang_percent': 3}},
]
# Kỹ năng đặc biệt gắn với ô: mở từ bậc 1 của ô, mạnh dần tới hết bậc (sức mạnh = bậc/tối đa).
# Số liệu chi tiết nằm ở skills.py; ở đây chỉ để hiển thị và tra cứu.
SKILLS = {
    'the_phach': {'name': 'Thể Phách', 'branch': 'chien_the', 'desc': 'Mỗi lần bị đánh được 1 tầng giảm sát thương nhận (1,5%/tầng, tối đa 10 tầng, hết trận thì mất).'},
    'phan_chan': {'name': 'Phản Chấn', 'branch': 'chien_the', 'desc': 'Phản 12% sát thương nhận vào quái, và 15% cơ hội chặn hẳn một đòn.'},
    'bat_khuat': {'name': 'Bất Khuất', 'branch': 'chien_the', 'desc': 'Một lần mỗi trận, đòn chí tử không hạ được bạn: hồi 30% Khí huyết tối đa và miễn sát thương 1 đòn kế tiếp.'},
    'pha_giap': {'name': 'Phá Giáp', 'branch': 'sat_dao', 'desc': 'Đòn bạo kích bỏ qua 25% phòng thủ của đối thủ.'},
    'ket_lieu': {'name': 'Kết Liễu', 'branch': 'sat_dao', 'desc': 'Đòn thường khiến quái thường còn dưới 15% HP chết ngay; với Boss thì thêm 30% sát thương.'},
    'kiem_y': {'name': 'Kiếm Ý', 'branch': 'sat_dao', 'desc': 'Mỗi lần bạo kích được 1 tầng Kiếm Ý (tối đa 5). Đủ 5 tầng, đòn thường kế tiếp chắc chắn bạo kích và tung thêm một nhát phụ 50% sát thương.'},
    'giu_lua': {'name': 'Giữ Lửa', 'branch': 'dan_dao', 'desc': 'Luyện đan đúng công thức mà thất bại/nổ lò có 50% cơ hội hoàn lại một nửa dược liệu.'},
    'dan_van': {'name': 'Đan Văn', 'branch': 'dan_dao', 'desc': 'Khi thành đan có 25% cơ hội đan lên một bậc phẩm chất (hiệu lực cao hơn).'},
    'duoc_linh': {'name': 'Dược Linh', 'branch': 'dan_dao', 'desc': 'Đan hồi Khí huyết dùng trong chiến đấu hiệu quả +30%. Một lần mỗi trận, bạn uống liên tiếp tối đa 5 viên cùng loại (dừng khi đầy máu) mà không mất lượt.'},
    'bao_phoi': {'name': 'Bảo Phôi', 'branch': 'khi_dao', 'desc': 'Luyện khí thất bại có 35% cơ hội giữ nguyên toàn bộ nguyên liệu.'},
    'khai_van': {'name': 'Khai Văn', 'branch': 'khi_dao', 'desc': 'Luyện khí thành công có 25% cơ hội trang bị nhận thêm một dòng thuộc tính phụ.'},
    'khi_linh': {'name': 'Khí Linh', 'branch': 'khi_dao', 'desc': 'Luyện khí thành công có 6% cơ hội ra Thần Phẩm (độ tinh khiết tối đa).'},
    'khat_mau': {'name': 'Khát Máu', 'branch': 'ma_dao', 'desc': 'Sát thương gây ra tăng theo lượng máu đã mất, tối đa +40% khi sắp chết.'},
    'ma_tam': {'name': 'Ma Tâm', 'branch': 'ma_dao', 'desc': 'Đòn thường 15% cơ hội châm Đốt Hồn: mỗi lượt thiêu đối thủ bằng 20% đòn vừa gây, trong 3 lượt. Giảm 30% hình phạt khi Nhập Ma.'},
    'ma_the': {'name': 'Ma Thể', 'branch': 'ma_dao', 'desc': 'Một lần mỗi trận, khi HP dưới 30%, vào Ma Hóa 3 lượt: sát thương +50%, hút máu +25%, nhưng nhận thêm 20% sát thương.'},
    'linh_tinh': {'name': 'Linh Tính', 'branch': 'thu_dao', 'desc': 'Linh Thú đồng hành gây thêm 20% sát thương.'},
    'the_than': {'name': 'Thế Thân', 'branch': 'thu_dao', 'desc': 'Khi bạn bị đánh, 20% cơ hội Linh Thú lao ra đỡ, bạn chỉ chịu 50% sát thương (cần có Linh Thú đồng hành).'},
    'song_thu': {'name': 'Song Thú', 'branch': 'thu_dao', 'desc': 'Được mang ra trận 2 Linh Thú cùng ra đòn mỗi lượt.'},
    'tu_quang': {'name': 'Từ Quang', 'branch': 'phat_dao', 'desc': 'Đầu mỗi lượt của bạn hồi 2% Khí huyết tối đa.'},
    'do_hoa': {'name': 'Độ Hóa', 'branch': 'phat_dao', 'desc': 'Đòn thường 10% cơ hội làm đối thủ mất lượt (PvP: 5%, và đối thủ miễn choáng 1 lượt sau đó). Kỳ ngộ ít mất nghiệp lực hơn.'},
    'kim_than': {'name': 'Kim Thân La Hán', 'branch': 'phat_dao', 'desc': 'Một lần mỗi trận, khi bị đánh xuống dưới 40% HP: 3 lượt giảm 50% sát thương nhận và hồi 5% HP mỗi lượt.'},
    'muon_dao': {'name': 'Mượn Đạo', 'branch': 'van_dao', 'desc': 'Chọn một nhánh Đại Đạo khác để dùng kỹ năng bậc 2 của nhánh đó (sức mạnh 50% / 75% / 100% theo bậc). Đổi được khi tẩy điểm.'},
}
NODE_SKILL = {'ct_2': 'the_phach', 'ct_3': 'phan_chan', 'ct_4': 'bat_khuat',
              'sd_2': 'pha_giap', 'sd_3': 'ket_lieu', 'sd_4': 'kiem_y',
              'dd_2': 'giu_lua', 'dd_3': 'dan_van', 'dd_4': 'duoc_linh',
              'kd_2': 'bao_phoi', 'kd_3': 'khai_van', 'kd_4': 'khi_linh',
              'md_2': 'khat_mau', 'md_3': 'ma_tam', 'md_4': 'ma_the',
              'td_2': 'linh_tinh', 'td_3': 'the_than', 'td_4': 'song_thu',
              'pd_2': 'tu_quang', 'pd_3': 'do_hoa', 'pd_4': 'kim_than',
              'van_dao': 'muon_dao'}
# Kỹ năng bậc 2 của từng nhánh Đại Đạo, là thứ Mượn Đạo cho phép mượn.
BORROWABLE = {'chien_the': 'the_phach', 'sat_dao': 'pha_giap', 'dan_dao': 'giu_lua', 'khi_dao': 'bao_phoi',
              'ma_dao': 'khat_mau', 'thu_dao': 'linh_tinh', 'phat_dao': 'tu_quang'}
for _n in NODES:
    _n['skill'] = NODE_SKILL.get(_n['key'], '')
NODE_BY_KEY = {n['key']: n for n in NODES}

EFFECT_LABELS = {
    'atk_percent': ('Công', '%'), 'def_percent': ('Thủ', '%'), 'hp_percent': ('Khí huyết', '%'),
    'speed_percent': ('Thân pháp', '%'), 'noi_nang_percent': ('Nội năng', '%'), 'luck_flat': ('Khí vận', ''),
    'crit_rate_percent': ('Tỷ lệ bạo kích', '%'), 'crit_damage_percent': ('Sát thương bạo kích', '%'),
    'alchemy_success': ('Tỷ lệ thành đan', '%'), 'alchemy_extra': ('Số đan nhận thêm', '%'),
    'forge_success': ('Tỷ lệ luyện khí', '%'), 'forge_refund': ('Cơ hội hoàn nguyên liệu', '%'),
    'hut_mau': ('Hút máu', '%'), 'pet_atk_percent': ('Công Linh Thú', '%'), 'pet_crit_percent': ('Bạo kích Linh Thú', '%'),
}


# ------------------------------------------------------------------ điểm theo cảnh giới
def stage_points(realm_order: int) -> int:
    r = int(realm_order)
    return 1 if r <= 3 else 2 if r <= 6 else 4


def breakthrough_points(realm_order: int) -> int:
    """Điểm nhận khi đột phá VÀO cảnh giới realm_order."""
    r = int(realm_order)
    return 0 if r <= 1 else 3 if r <= 6 else 6 if r <= 13 else 10


def points_for_position(realms: list[dict], realm_order: int, stage: int) -> int:
    """realms: [{'realm_order','max_stage'}] sắp theo realm_order."""
    total = 1
    for r in realms:
        ro = int(r['realm_order'])
        if ro > realm_order:
            break
        total += breakthrough_points(ro)
        reached = int(r['max_stage']) if ro < realm_order else max(1, min(int(stage), int(r['max_stage'])))
        total += (reached - 1) * stage_points(ro)
    return total


# ------------------------------------------------------------------ dữ liệu
async def init_thien_phu(db):
    await db._conn.execute("""CREATE TABLE IF NOT EXISTS thien_phu_nguoi_choi(
        user_id INTEGER PRIMARY KEY,
        phan_bo_json TEXT NOT NULL DEFAULT '{}',
        dinh_realm_order INTEGER NOT NULL DEFAULT 1,
        dinh_stage INTEGER NOT NULL DEFAULT 1,
        reset_at INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL DEFAULT 0)""")
    cols = {r['name'] for r in await (await db._conn.execute('PRAGMA table_info(thien_phu_nguoi_choi)')).fetchall()}
    if 'muon_dao' not in cols:
        await db._conn.execute("ALTER TABLE thien_phu_nguoi_choi ADD COLUMN muon_dao TEXT NOT NULL DEFAULT ''")
    # Trạng thái kỹ năng Thiên Phú riêng từng trận (tầng Thể Phách, Kiếm Ý, cờ Bất Khuất/Dược Linh, hiệu ứng đang chạy).
    # Lưu ở nguoi_choi để dùng chung cho PvE và PvP; xóa khi bắt đầu và kết thúc trận.
    pcols = {r['name'] for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if pcols and 'tp_trang_thai' not in pcols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN tp_trang_thai TEXT NOT NULL DEFAULT '{}'")
    await db._conn.commit()


def _alloc(raw) -> dict[str, int]:
    try:
        data = json.loads(raw or '{}')
    except Exception:
        return {}
    out = {}
    for k, v in (data.items() if isinstance(data, dict) else []):
        node = NODE_BY_KEY.get(str(k))
        if node:
            out[node['key']] = max(0, min(int(node['max']), int(v or 0)))
    return {k: v for k, v in out.items() if v > 0}


async def _realms(db) -> list[dict]:
    rows = await (await db._conn.execute('SELECT id,realm_order,name,max_stage FROM cultivation_realm ORDER BY realm_order')).fetchall()
    return [dict(r) for r in rows]


async def _row(db, user_id: int):
    return await (await db._conn.execute('SELECT * FROM thien_phu_nguoi_choi WHERE user_id=?', (int(user_id),))).fetchone()


async def _current_position(db, user_id: int, realms: list[dict]) -> tuple[int, int]:
    p = await (await db._conn.execute('SELECT cultivation_realm_id,cultivation_stage FROM nguoi_choi WHERE user_id=?', (int(user_id),))).fetchone()
    if not p:
        return 1, 1
    order = next((int(r['realm_order']) for r in realms if int(r['id']) == int(p['cultivation_realm_id'] or 1)), 1)
    return order, max(1, int(p['cultivation_stage'] or 1))


async def sync_peak(db, user_id: int) -> int:
    """Cập nhật đỉnh tu vi; trả về số điểm Thiên Phú vừa nhận thêm (0 nếu không đổi)."""
    realms = await _realms(db)
    cur = await _current_position(db, user_id, realms)
    row = await _row(db, user_id)
    now = int(time.time())
    if not row:
        # Người chơi cũ đã được V108 tạo sẵn theo vị trí lúc nâng cấp; người mới bắt đầu từ Thối Thể tầng 1.
        await db._conn.execute('INSERT OR IGNORE INTO thien_phu_nguoi_choi(user_id,phan_bo_json,dinh_realm_order,dinh_stage,updated_at) VALUES(?,?,1,1,?)',
                               (int(user_id), '{}', now))
        await db._conn.commit()
        row = await _row(db, user_id)
    old = (int(row['dinh_realm_order']), int(row['dinh_stage']))
    if cur <= old:
        return 0
    await db._conn.execute('UPDATE thien_phu_nguoi_choi SET dinh_realm_order=?,dinh_stage=?,updated_at=? WHERE user_id=?',
                           (cur[0], cur[1], now, int(user_id)))
    await db._conn.commit()
    return points_for_position(realms, *cur) - points_for_position(realms, *old)


def _spent(alloc: dict[str, int]) -> int:
    return sum(int(NODE_BY_KEY[k]['cost']) * int(v) for k, v in alloc.items())


def _sum_effects(alloc: dict[str, int]) -> dict[str, float]:
    total: dict[str, float] = {}
    for k, rank in alloc.items():
        for ek, ev in NODE_BY_KEY[k]['effect'].items():
            total[ek] = total.get(ek, 0.0) + float(ev) * int(rank)
    if 'forge_refund' in total:
        total['forge_refund'] = min(FORGE_REFUND_CAP, total['forge_refund'])
    return total


async def get_thien_phu_bonuses(db, user_id: int) -> dict[str, float]:
    """Tổng hiệu ứng Thiên Phú đã học (dùng khi tính chỉ số, luyện đan, luyện khí)."""
    try:
        row = await _row(db, user_id)
    except Exception:
        return {}
    return _sum_effects(_alloc(row['phan_bo_json'])) if row else {}


def _borrowed(row) -> str:
    """Nhánh đang Mượn Đạo; '' nếu chưa chọn hoặc DB chưa có cột (chưa chạy lại init_v108)."""
    try:
        return str(row['muon_dao'] or '')
    except (IndexError, KeyError):
        return ''


def _skill_strengths(alloc: dict[str, int], borrowed: str = '') -> dict[str, float]:
    """{khóa kỹ năng: sức mạnh 0..1}. Sức mạnh = bậc đã học / bậc tối đa của ô; Mượn Đạo cho thêm một kỹ năng bậc 2."""
    out: dict[str, float] = {}
    for k, rank in alloc.items():
        node = NODE_BY_KEY[k]
        if node.get('skill') and k != 'van_dao':
            out[node['skill']] = int(rank) / int(node['max'])
    rank = alloc.get('van_dao', 0)
    if rank:
        out['muon_dao'] = 0.25 + 0.25 * rank
        skill = BORROWABLE.get(borrowed)
        if skill and borrowed != chosen_path(alloc):
            out[skill] = max(out.get(skill, 0.0), out['muon_dao'])
    return out


async def get_thien_phu_skills(db, user_id: int) -> dict[str, float]:
    """Kỹ năng đặc biệt đang có của người chơi, dùng trong chiến đấu, luyện đan, luyện khí."""
    try:
        row = await _row(db, user_id)
    except Exception:
        return {}
    return _skill_strengths(_alloc(row['phan_bo_json']), _borrowed(row)) if row else {}


async def set_muon_dao(db, user_id: int, branch: str) -> tuple[bool, str]:
    async with player_lock(int(user_id)):
        row = await _row(db, user_id)
        alloc = _alloc(row['phan_bo_json']) if row else {}
        if not alloc.get('van_dao'):
            return False, 'Cần học Vạn Đạo Quy Nhất trước khi Mượn Đạo.'
        if branch not in BORROWABLE:
            return False, 'Nhánh Đại Đạo không hợp lệ.'
        if branch == chosen_path(alloc):
            return False, 'Đây là đường bạn đang đi, hãy mượn kỹ năng của nhánh khác.'
        await db._conn.execute('UPDATE thien_phu_nguoi_choi SET muon_dao=?,updated_at=? WHERE user_id=?', (branch, int(time.time()), int(user_id)))
        await db._conn.commit()
    return True, f"Mượn Đạo: dùng {SKILLS[BORROWABLE[branch]]['name']} của nhánh {BRANCHES[branch]['name']}."


def _effect_text(effect: dict, mult: float = 1.0) -> str:
    parts = []
    for k, v in effect.items():
        label, unit = EFFECT_LABELS.get(k, (k, ''))
        val = float(v) * mult
        num = f"{val:,.0f}".replace(',', '.') if unit == '' else f"{round(val, 2):g}".replace('.', ',')
        parts.append(f"{label} +{num}{unit}")
    return ' · '.join(parts)


def chosen_path(alloc: dict[str, int]) -> str:
    """Nhánh Đại Đạo người chơi đã chọn ('' nếu chưa học ô nào của Đại Đạo)."""
    for k in alloc:
        branch = NODE_BY_KEY[k]['branch']
        if BRANCHES[branch]['group'] == 'dai_dao':
            return branch
    return ''


def _check(node: dict, alloc: dict[str, int], peak_order: int) -> str:
    """'' nếu đủ điều kiện mở; 'path' nếu thuộc nhánh Đại Đạo khác nhánh đã chọn; ngược lại là lý do chưa mở."""
    path = chosen_path(alloc)
    if path and BRANCHES[node['branch']]['group'] == 'dai_dao' and node['branch'] != path:
        return 'path'
    if peak_order < int(node['realm']):
        return 'realm'
    for k, need in node['req'].items():
        if alloc.get(k, 0) < int(need):
            return f"{NODE_BY_KEY[k]['name']} {need}"
    any_keys = node.get('req_any') or []
    if any_keys and not any(alloc.get(k, 0) >= int(NODE_BY_KEY[k]['max']) for k in any_keys):
        return 'Một Thiên Phú tối thượng'
    return ''


async def thien_phu_payload(db, user_id: int) -> dict:
    await sync_peak(db, user_id)
    realms = await _realms(db)
    row = await _row(db, user_id)
    alloc = _alloc(row['phan_bo_json'])
    peak = (int(row['dinh_realm_order']), int(row['dinh_stage']))
    names = {int(r['realm_order']): r['name'] for r in realms}
    total = points_for_position(realms, *peak)
    spent = _spent(alloc)
    path = chosen_path(alloc)
    borrowed = _borrowed(row)
    skills = _skill_strengths(alloc, borrowed)
    nodes = []
    for n in NODES:
        rank = alloc.get(n['key'], 0)
        why = _check(n, alloc, peak[0])
        locked_reason = ''
        if why == 'path':
            locked_reason = f"Đã chọn đường {BRANCHES[path]['name']}; tẩy điểm để đổi đường"
        elif why == 'realm':
            locked_reason = f"Cần đạt {names.get(int(n['realm']), 'cảnh giới cao hơn')}"
        elif why:
            locked_reason = f"Cần {why}"
        nodes.append({
            'key': n['key'], 'branch': n['branch'], 'tier': n['tier'], 'name': n['name'],
            'rank': rank, 'max': n['max'], 'cost': n['cost'],
            'realm': n['realm'], 'realm_name': names.get(int(n['realm']), ''),
            'effect_text': _effect_text(n['effect']), 'current_text': _effect_text(n['effect'], rank) if rank else '',
            'skill': {'key': n['skill'], 'name': SKILLS[n['skill']]['name'], 'desc': SKILLS[n['skill']]['desc'],
                      'power': round(skills.get(n['skill'], 0.0), 2)} if n['skill'] else None,
            'unlocked': not why, 'locked_reason': locked_reason, 'path_locked': why == 'path',
            'can_learn': (not why) and rank < int(n['max']) and total - spent >= int(n['cost']),
        })
    # Điểm sẽ nhận ở lần thăng tầng / đột phá kế tiếp, tính theo vị trí hiện tại.
    cur = await _current_position(db, user_id, realms)
    cur_realm = next((r for r in realms if int(r['realm_order']) == cur[0]), None)
    if cur_realm and cur[1] < int(cur_realm['max_stage']):
        next_gain = {'kind': 'stage', 'points': stage_points(cur[0])}
    else:
        next_gain = {'kind': 'realm', 'points': breakthrough_points(cur[0] + 1)} if cur[0] < len(realms) else None
    if next_gain and cur < peak:
        next_gain = {'kind': 'recover', 'points': 0}
    now = int(time.time())
    totals = _sum_effects(alloc)
    return {
        'points_total': total, 'points_spent': spent, 'points_free': max(0, total - spent),
        'peak': {'realm_order': peak[0], 'stage': peak[1], 'name': f"{names.get(peak[0], '')} Tầng {peak[1]}"},
        'next_gain': next_gain,
        'path': {'key': path, 'name': BRANCHES[path]['name']} if path else None,
        'nodes': nodes,
        'muon_dao': {'unlocked': bool(alloc.get('van_dao')), 'current': borrowed if borrowed != path else '',
                     'options': [{'branch': b, 'branch_name': BRANCHES[b]['name'], 'skill': SKILLS[s]['name'], 'desc': SKILLS[s]['desc']}
                                 for b, s in BORROWABLE.items() if b != path]},
        'branches': [{'key': k, **v} for k, v in BRANCHES.items()],
        'milestones': [{**m, 'reached': peak[0] >= m['realm']} for m in MILESTONES],
        'totals': totals, 'totals_text': _effect_text(totals) if totals else '',
        'reset_in': max(0, int(row['reset_at'] or 0) + RESET_COOLDOWN - now) if int(row['reset_at'] or 0) else 0,
    }


async def learn_thien_phu(db, user_id: int, key: str) -> tuple[bool, str]:
    node = NODE_BY_KEY.get(str(key))
    if not node:
        return False, 'Thiên Phú không tồn tại.'
    async with player_lock(int(user_id)):
        await sync_peak(db, user_id)
        realms = await _realms(db)
        row = await _row(db, user_id)
        alloc = _alloc(row['phan_bo_json'])
        peak_order = int(row['dinh_realm_order'])
        why = _check(node, alloc, peak_order)
        if why == 'path':
            return False, f"Bạn đã chọn đường {BRANCHES[chosen_path(alloc)]['name']}. Chỉ được đi một nhánh Đại Đạo; tẩy điểm nếu muốn đổi."
        if why == 'realm':
            name = next((r['name'] for r in realms if int(r['realm_order']) == int(node['realm'])), 'cảnh giới cao hơn')
            return False, f"Cần đạt {name} mới mở được {node['name']}."
        if why:
            return False, f"Cần {why} trước khi học {node['name']}."
        rank = alloc.get(node['key'], 0)
        if rank >= int(node['max']):
            return False, f"{node['name']} đã đạt bậc tối đa."
        free = points_for_position(realms, peak_order, int(row['dinh_stage'])) - _spent(alloc)
        if free < int(node['cost']):
            return False, f"Cần {node['cost']} điểm Thiên Phú, hiện còn {max(0, free)}."
        alloc[node['key']] = rank + 1
        await db._conn.execute('UPDATE thien_phu_nguoi_choi SET phan_bo_json=?,updated_at=? WHERE user_id=?',
                               (json.dumps(alloc, separators=(',', ':')), int(time.time()), int(user_id)))
        await db._conn.commit()
    await _refresh_vitals(db, user_id)
    msg = f"Lĩnh ngộ {node['name']} bậc {rank + 1}/{node['max']}: {_effect_text(node['effect'])}."
    if BRANCHES[node['branch']]['group'] == 'dai_dao' and rank == 0 and node['tier'] == 1:
        msg += f" Đã chọn đường {BRANCHES[node['branch']]['name']}, ba nhánh Đại Đạo còn lại bị khóa."
    return True, msg


async def reset_thien_phu(db, user_id: int) -> tuple[bool, str]:
    async with player_lock(int(user_id)):
        await sync_peak(db, user_id)
        row = await _row(db, user_id)
        now = int(time.time())
        if not _alloc(row['phan_bo_json']):
            return False, 'Chưa học Thiên Phú nào để tẩy.'
        wait = int(row['reset_at'] or 0) + RESET_COOLDOWN - now
        if int(row['reset_at'] or 0) and wait > 0:
            return False, f"Tẩy Thiên Phú mỗi 24 giờ một lần, còn {wait // 3600} giờ {wait % 3600 // 60} phút."
        await db._conn.execute("UPDATE thien_phu_nguoi_choi SET phan_bo_json='{}',muon_dao='',reset_at=?,updated_at=? WHERE user_id=?",
                               (now, now, int(user_id)))
        # Mất Song Thú thì chỉ giữ lại một Linh Thú đồng hành (con đeo sớm nhất).
        try:
            await db._conn.execute("""UPDATE linh_thu_so_huu SET dang_chien_dau=0 WHERE user_id=? AND dang_chien_dau=1
                                      AND id NOT IN (SELECT id FROM linh_thu_so_huu WHERE user_id=? AND dang_chien_dau=1 ORDER BY id LIMIT 1)""",
                                   (int(user_id), int(user_id)))
        except Exception:
            pass
        await db._conn.commit()
    await _refresh_vitals(db, user_id)
    return True, 'Đã tẩy toàn bộ Thiên Phú, điểm được hoàn lại đầy đủ.'


async def _refresh_vitals(db, user_id: int):
    """HP/Nội năng hiện tại không được vượt giới hạn mới sau khi đổi Thiên Phú."""
    from src.services.game_service import effective_stats
    p = await db.get_player(int(user_id))
    if not p:
        return
    stats = await effective_stats(db, p)
    hp, nn = min(int(p['hp']), int(stats['hp_max'])), min(int(p['noi_nang']), int(stats['noi_nang_max']))
    if hp != int(p['hp']) or nn != int(p['noi_nang']):
        await db._conn.execute('UPDATE nguoi_choi SET hp=?,noi_nang=? WHERE user_id=?', (hp, nn, int(user_id)))
        await db._conn.commit()
