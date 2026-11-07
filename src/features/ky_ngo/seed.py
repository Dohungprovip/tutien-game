from __future__ import annotations

# Seed mặc định. Tất cả thông số sau khi seed đều nằm trong DB và có thể chỉnh trực tiếp.
EVENTS = [
    {
        'key':'lao_gia_bi_thuong','ten':'Lão Giả Bị Thương','loai':'nhan_qua','sources':['lich_luyen','di_chuyen'],
        'mo_ta':'Bên đường núi, một lão giả áo xám trọng thương dựa vào vách đá. Khí tức tuy yếu nhưng ánh mắt vẫn sâu không thấy đáy.',
        'chance':0.14,'weight':110,'cooldown':1800,'daily':1,
        'choices':[
            {'key':'cuu_bang_dan','ten':'Dùng Hồi Máu Đan cứu người','mo_ta':'Tốn 1 Hồi Máu Đan. Thiện niệm thường lưu nhân quả.','cond':{'item_id':111,'item_qty':1},'cost':{'items':[{'id':111,'qty':1}]},'results':[
                {'key':'duoc_cuu','weight':100,'text':'Lão giả tỉnh lại, ghi nhớ khí tức của bạn rồi lặng lẽ rời đi.','reward':{'co_duyen':2},'changes':{'khi_van':5},'next':'lao_gia_tai_ngo','delay':300,'expire':86400},
            ]},
            {'key':'truyen_linh_luc','ten':'Truyền linh lực ổn định thương thế','mo_ta':'Không cần đan dược nhưng bản thân bị hao tổn.','cost':{},'results':[
                {'key':'on_dinh','weight':100,'text':'Bạn vận công giúp lão giả ổn định kinh mạch. Ông ta chắp tay cảm tạ.','reward':{'co_duyen':1},'changes':{'khi_van':3,'hp_percent':-12},'next':'lao_gia_tai_ngo','delay':600,'expire':86400},
            ]},
            {'key':'cuop','ten':'Lục tìm túi trữ vật','mo_ta':'Lợi trước mắt, nghiệp về sau.','cost':{},'results':[
                {'key':'tham','weight':100,'text':'Bạn lấy được một túi linh thạch, nhưng một sợi nhân quả đen đã quấn quanh đạo tâm.','reward':{'linh_thach':1200},'changes':{'nghiep_luc':18,'khi_van':-4}},
            ]},
            {'key':'bo_qua','ten':'Bỏ qua','mo_ta':'Không xen vào nhân quả xa lạ.','cost':{},'results':[{'key':'bo_qua','weight':100,'text':'Bạn tiếp tục lên đường. Không phải nhân quả nào cũng cần cưỡng cầu.','reward':{},'changes':{}}]},
        ]
    },
    {
        'key':'lao_gia_tai_ngo','ten':'Tái Ngộ Vô Danh Lão Giả','loai':'chuoi','sources':['chuoi'],'chain_only':1,
        'mo_ta':'Lão giả từng được bạn cứu đã đứng chờ trước một gốc cổ tùng. Lần này khí tức trên người ông mênh mang như biển.',
        'chance':1.0,'weight':1,'cooldown':0,'daily':1,
        'choices':[
            {'key':'nhan_chi_diem','ten':'Cung kính nghe chỉ điểm','mo_ta':'Một câu của đại năng có thể hơn nhiều ngày khổ tu.','cost':{},'results':[
                {'key':'chi_diem','weight':100,'text':'Ông chỉ nói ba câu, nhưng từng chữ như chuông đạo vang trong thức hải.','reward':{'diem_linh_ngo':3,'co_duyen':3,'linh_thach':1800},'changes':{'khi_van':8,'nghiep_luc':-3}},
            ]},
            {'key':'tu_choi','ten':'Tạ ơn rồi rời đi','mo_ta':'Giữ đạo của chính mình.','cost':{},'results':[{'key':'tu_choi','weight':100,'text':'Lão giả cười lớn: “Biết đủ cũng là một loại đạo.”','reward':{'co_duyen':1},'changes':{'khi_van':2}}]},
        ]
    },
    {
        'key':'dong_phu_co_tu','ten':'Động Phủ Cổ Tu','loai':'truyen_thua','sources':['di_chuyen','lich_luyen'],
        'mo_ta':'Một khe nứt sau vách đá lộ ra cửa động phủ phủ đầy trận văn. Linh khí bên trong vẫn chưa hoàn toàn tiêu tán.',
        'chance':0.10,'weight':90,'cooldown':2400,'daily':2,
        'choices':[
            {'key':'pha_tran','ten':'Cưỡng ép phá trận','mo_ta':'Nhanh nhưng nguy hiểm.','cost':{},'results':[
                {'key':'pha_duoc','weight':55,'text':'Trận văn vỡ tan. Bạn thu được một phần di vật còn sót lại.','reward':{'linh_thach':1600,'items':[{'id':20001,'qty':2}],'co_duyen':1},'changes':{}},
                {'key':'phan_phe','weight':45,'text':'Trận pháp phản phệ, khí huyết chấn động. Bạn chỉ kịp lấy một ít linh thạch rồi rút lui.','reward':{'linh_thach':500},'changes':{'hp_percent':-22}},
            ]},
            {'key':'dung_co_duyen','ten':'Dùng Cơ Duyên cảm ứng sinh môn','mo_ta':'Tiêu hao 2 Cơ Duyên để tránh cưỡng phá.','cond':{'min_co_duyen':2},'cost':{'co_duyen':2},'results':[
                {'key':'sinh_mon','weight':100,'text':'Một tia linh quang dẫn bạn xuyên qua sinh môn. Trên bàn đá còn lưu một đoạn đạo vận.','reward':{'diem_linh_ngo':2,'linh_thach':1200},'changes':{'khi_van':4}},
            ]},
            {'key':'roi_di','ten':'Rời đi','mo_ta':'Không phải cổ động nào cũng đáng liều mạng.','cost':{},'results':[{'key':'roi','weight':100,'text':'Bạn ghi nhớ vị trí rồi rời đi trước khi trận văn biến động.','reward':{},'changes':{'khi_van':1}}]},
        ]
    },
    {
        'key':'co_duoc_vien','ten':'Cổ Dược Viên','loai':'tai_nguyen','sources':['lich_luyen','di_chuyen'],'map_id':8,
        'mo_ta':'Sau màn sương của Dược Vương Cốc hiện ra một dược viên bị bỏ quên. Mùi linh thảo lâu năm lan khắp sơn cốc.',
        'chance':0.24,'weight':140,'cooldown':1800,'daily':2,
        'choices':[
            {'key':'thu_hoach','ten':'Thu hoạch phần linh thảo đã chín','mo_ta':'Không động tới căn mạch của dược viên.','cost':{},'results':[{'key':'thu_hoach','weight':100,'text':'Bạn chỉ hái những cây đã chín, giữ lại sinh cơ cho dược viên.','reward':{'items':[{'id':30001,'qty':4},{'id':30002,'qty':2}]},'changes':{'khi_van':3}}]},
            {'key':'vet_sach','ten':'Vét sạch dược viên','mo_ta':'Thu được nhiều hơn nhưng tổn hại địa mạch.','cost':{},'results':[{'key':'vet_sach','weight':100,'text':'Linh thảo đầy túi, nhưng dược viên nhanh chóng héo úa sau lưng bạn.','reward':{'items':[{'id':30001,'qty':8},{'id':30002,'qty':4}]},'changes':{'nghiep_luc':12,'khi_van':-4}}]},
        ]
    },
    {
        'key':'hoa_linh_tan_y','ten':'Hỏa Linh Tàn Ý','loai':'linh_can','sources':['lich_luyen','be_quan'],'conditions':{'linh_can_he':'hoa'},
        'mo_ta':'Một đốm hỏa quang cổ xưa cộng hưởng với Hỏa Linh Căn của bạn, hóa thành từng dòng đạo văn trong thức hải.',
        'chance':0.13,'weight':70,'cooldown':2700,'daily':1,
        'choices':[
            {'key':'tham_ngo','ten':'Tĩnh tâm tham ngộ','mo_ta':'Cần Hỏa Linh Căn.','cond':{'linh_can_he':'hoa'},'cost':{},'results':[{'key':'ngo_hoa','weight':100,'text':'Hỏa ý nhập tâm, bạn hiểu thêm một tầng về vận chuyển linh lực.','reward':{'diem_linh_ngo':2,'co_duyen':1},'changes':{'khi_van':2}}]},
            {'key':'thu_hoa','ten':'Cưỡng ép thu hỏa ý','mo_ta':'Đổi an toàn lấy tốc độ.','cond':{'linh_can_he':'hoa'},'cost':{},'results':[{'key':'thu_hoa','weight':60,'text':'Bạn thu được phần lớn hỏa ý.','reward':{'diem_linh_ngo':3},'changes':{'hp_percent':-8}}, {'key':'phan_hoa','weight':40,'text':'Hỏa ý bùng nổ trong kinh mạch, nhưng sau đau đớn là một tia minh ngộ.','reward':{'diem_linh_ngo':1},'changes':{'hp_percent':-20}}]},
        ]
    },
    {
        'key':'thuy_han_tuyen','ten':'Hàn Tuyền Dưới Trăng','loai':'linh_can','sources':['di_chuyen','be_quan'],'conditions':{'linh_can_he':'thuy'},
        'mo_ta':'Một mạch hàn tuyền hiện ra dưới ánh trăng. Thủy Linh Căn trong cơ thể rung động nhè nhẹ.',
        'chance':0.12,'weight':65,'cooldown':2700,'daily':1,
        'choices':[{'key':'nhap_tuyen','ten':'Ngồi vào hàn tuyền','mo_ta':'Dùng hàn khí rèn kinh mạch.','cond':{'linh_can_he':'thuy'},'cost':{},'results':[{'key':'luyen_mach','weight':100,'text':'Hàn khí thấu xương nhưng linh lực sau đó vận chuyển trơn tru hơn.','reward':{'diem_linh_ngo':2,'co_duyen':1},'changes':{'hp_percent':-10,'khi_van':2}}]}]
    },
    {
        'key':'kiem_y_co_bia','ten':'Cổ Bia Kiếm Ý','loai':'linh_can','sources':['lich_luyen','bi_canh'],'conditions':{'linh_can_he':'kim'},
        'mo_ta':'Trên bia đá chỉ còn một vết kiếm. Kim khí sắc bén khiến toàn bộ lông tóc trên người dựng đứng.',
        'chance':0.12,'weight':65,'cooldown':2700,'daily':1,
        'choices':[{'key':'quan_kiem','ten':'Quan sát vết kiếm','mo_ta':'Cần Kim Linh Căn.','cond':{'linh_can_he':'kim'},'cost':{},'results':[{'key':'kiem_ngo','weight':100,'text':'Bạn không học được chiêu thức, nhưng lĩnh ngộ được một phần “ý” trong kiếm.','reward':{'diem_linh_ngo':3},'changes':{'khi_van':2}}]}]
    },
    {
        'key':'moc_linh_co_thu','ten':'Cổ Thụ Sinh Linh','loai':'linh_can','sources':['di_chuyen','lich_luyen'],'conditions':{'linh_can_he':'moc'},
        'mo_ta':'Một cổ thụ vạn năm truyền đến ý niệm mơ hồ. Mộc Linh Căn của bạn đáp lại như gặp đồng loại.',
        'chance':0.12,'weight':65,'cooldown':2700,'daily':1,
        'choices':[{'key':'ket_duyen','ten':'Đặt tay lên thân cây','mo_ta':'Giao cảm với sinh cơ cổ thụ.','cond':{'linh_can_he':'moc'},'cost':{},'results':[{'key':'sinh_co','weight':100,'text':'Một luồng sinh cơ dịu dàng chảy qua kinh mạch.','reward':{'co_duyen':2,'items':[{'id':30001,'qty':3}]},'changes':{'khi_van':3}}]}]
    },
    {
        'key':'tho_mach_tinh_tuy','ten':'Địa Mạch Tinh Tủy','loai':'linh_can','sources':['lich_luyen','bi_canh'],'conditions':{'linh_can_he':'tho'},
        'mo_ta':'Đất đá dưới chân rung lên. Thổ Linh Căn cảm nhận được một luồng địa mạch tinh thuần đang đi qua.',
        'chance':0.12,'weight':65,'cooldown':2700,'daily':1,
        'choices':[{'key':'dan_mach','ten':'Dẫn địa khí nhập thể','mo_ta':'Cần Thổ Linh Căn.','cond':{'linh_can_he':'tho'},'cost':{},'results':[{'key':'dia_khi','weight':100,'text':'Địa khí nặng nề tôi luyện thân thể và củng cố căn cơ.','reward':{'diem_linh_ngo':2,'items':[{'id':20001,'qty':3}]},'changes':{'khi_van':2}}]}]
    },
    {
        'key':'linh_thu_bi_thuong','ten':'Linh Thú Bị Thương','loai':'nhan_qua','sources':['lich_luyen','di_chuyen'],
        'mo_ta':'Một linh thú non bị thương nằm giữa bụi cỏ. Nó vẫn nhe nanh cảnh giác nhưng đã không còn sức chạy.',
        'chance':0.11,'weight':90,'cooldown':2200,'daily':2,
        'choices':[
            {'key':'chua_tri','ten':'Chữa trị rồi thả đi','mo_ta':'Tốn 1 Hồi Máu Đan.','cond':{'item_id':111,'item_qty':1},'cost':{'items':[{'id':111,'qty':1}]},'results':[{'key':'tha','weight':92,'text':'Linh thú liếm tay bạn rồi biến mất vào rừng.','reward':{'co_duyen':2},'changes':{'khi_van':5}}, {'key':'nhan_chu','weight':8,'text':'Nó không chịu rời đi. Một quả linh thú noãn kỳ lạ được phát hiện gần tổ cũ.','reward':{'items':[{'id':940001,'qty':1}],'co_duyen':3},'changes':{'khi_van':8}}]},
            {'key':'lay_vat','ten':'Lấy linh vật cạnh tổ','mo_ta':'Không quan tâm tới linh thú.','cost':{},'results':[{'key':'lay','weight':100,'text':'Bạn lấy được chút tài nguyên nhưng ánh mắt con thú non vẫn theo bạn rất lâu.','reward':{'linh_thach':900},'changes':{'nghiep_luc':8,'khi_van':-2}}]},
        ]
    },
    {
        'key':'thuong_nhan_than_bi','ten':'Thương Nhân Thần Bí','loai':'chuoi','sources':['di_chuyen'],
        'mo_ta':'Một thương nhân che mặt bày đúng một mảnh ngọc nứt vỡ. Hắn chỉ nói: “Mua nhân quả, không mua món đồ.”',
        'chance':0.09,'weight':75,'cooldown':3600,'daily':1,
        'choices':[
            {'key':'mua_ngoc','ten':'Mua mảnh ngọc với 1.500 Linh Thạch','mo_ta':'Có vẻ đắt một cách vô lý.','cond':{'min_linh_thach':1500},'cost':{'linh_thach':1500},'results':[{'key':'mua','weight':100,'text':'Mảnh ngọc lạnh như băng. Khi thương nhân biến mất, trên ngọc xuất hiện một đường sáng.','reward':{},'changes':{'khi_van':2},'next':'manh_ngoc_thuc_tinh','delay':480,'expire':172800}]},
            {'key':'khong_mua','ten':'Không mua','mo_ta':'Giữ linh thạch cho con đường chắc chắn hơn.','cost':{},'results':[{'key':'bo','weight':100,'text':'Bạn vừa quay lưng, cả quầy hàng đã biến mất như chưa từng tồn tại.','reward':{},'changes':{}}]},
        ]
    },
    {
        'key':'manh_ngoc_thuc_tinh','ten':'Mảnh Ngọc Thức Tỉnh','loai':'chuoi','sources':['chuoi'],'chain_only':1,
        'mo_ta':'Mảnh ngọc mua từ thương nhân thần bí tự phát sáng, chiếu ra một đoạn kinh văn không thuộc bất kỳ văn tự nào bạn từng biết.',
        'chance':1.0,'weight':1,'cooldown':0,'daily':1,
        'choices':[{
            'key':'tham_ngo','ten':'Tham ngộ kinh văn','mo_ta':'Để thần niệm chìm vào ánh ngọc.','cost':{},
            'results':[
                {'key':'vo_tu','weight':85,'text':'Kinh văn tan thành quang điểm, để lại một đoạn lĩnh ngộ thuần túy.','reward':{'diem_linh_ngo':4,'co_duyen':2},'changes':{'khi_van':5}},
                {'key':'bi_mat','weight':15,'text':'Ngoài lĩnh ngộ, trong mảnh ngọc còn ẩn một quyển võ kinh cổ.','reward':{'diem_linh_ngo':4,'items':[{'id':60001,'qty':1}]},'changes':{'khi_van':7}},
            ]
        }]
    },
    {
        'key':'ma_tu_tan_tich','ten':'Ma Tu Tàn Tích','loai':'ma_dao','sources':['di_chuyen','lich_luyen'],'khu_vuc_id':3,'conditions':{'min_nghiep_luc':10},
        'mo_ta':'Trong Ma Vực, bạn phát hiện một tế đàn còn vương huyết khí. Nghiệp lực trong cơ thể lại có phản ứng kỳ lạ.',
        'chance':0.18,'weight':95,'cooldown':2400,'daily':2,
        'choices':[
            {'key':'hap_thu','ten':'Hấp thu tàn dư ma khí','mo_ta':'Nhanh và mạnh, nhưng nghiệp lực sẽ tăng.','cond':{'min_nghiep_luc':10},'cost':{},'results':[{'key':'ma_khi','weight':100,'text':'Ma khí nhập thể. Sức mạnh đến cùng tiếng thì thầm khó chịu trong đạo tâm.','reward':{'diem_linh_ngo':3,'linh_thach':1400},'changes':{'nghiep_luc':20,'hp_percent':-8}}]},
            {'key':'tinh_hoa','ten':'Dùng linh lực tinh hóa tế đàn','mo_ta':'Không lấy ma khí, đổi lấy thiện quả.','cost':{},'results':[{'key':'tinh_hoa','weight':100,'text':'Huyết khí tiêu tán, một tia công đức vô hình rơi xuống.','reward':{'co_duyen':2},'changes':{'nghiep_luc':-8,'khi_van':5}}]},
        ]
    },
    {
        'key':'yeu_toc_le_vat','ten':'Lễ Vật Của Yêu Tộc','loai':'dia_vuc','sources':['di_chuyen','lich_luyen'],'khu_vuc_id':2,
        'mo_ta':'Một nhóm tiểu yêu đặt trái cây và linh thảo trước bia đá cổ. Chúng bỏ chạy khi nhìn thấy bạn.',
        'chance':0.16,'weight':100,'cooldown':1800,'daily':2,
        'choices':[
            {'key':'khong_dong','ten':'Không động vào lễ vật','mo_ta':'Tôn trọng phong tục bản địa.','cost':{},'results':[{'key':'ton_trong','weight':100,'text':'Khi bạn rời đi, một luồng khí vận nhẹ nhàng nhập vào mi tâm.','reward':{'co_duyen':1},'changes':{'khi_van':5}}]},
            {'key':'lay_le','ten':'Lấy lễ vật','mo_ta':'Tài nguyên không có chủ trước mắt.','cost':{},'results':[{'key':'lay','weight':100,'text':'Bạn thu lấy lễ vật. Xa xa vang lên tiếng gầm bất mãn.','reward':{'items':[{'id':30001,'qty':5}],'linh_thach':700},'changes':{'nghiep_luc':6,'khi_van':-2}}]},
        ]
    },
    {
        'key':'nhan_linh_co_bia','ten':'Nhân Lĩnh Cổ Bia','loai':'dia_vuc','sources':['di_chuyen','lich_luyen'],'khu_vuc_id':1,
        'mo_ta':'Một tấm bia vô danh ghi lại tâm đắc của các tu sĩ tiền bối từng trấn thủ Nhân Lĩnh.',
        'chance':0.15,'weight':100,'cooldown':1800,'daily':2,
        'choices':[{'key':'doc_bia','ten':'Đọc kỹ từng dòng','mo_ta':'Mất thời gian nhưng có thể hiểu thêm đạo lý.','cost':{},'results':[{'key':'doc','weight':100,'text':'Một đoạn tâm đắc vừa lúc giải được nghi hoặc trong lòng bạn.','reward':{'diem_linh_ngo':2},'changes':{'khi_van':2}}]}]
    },
    {
        'key':'dao_tam_trong_mong','ten':'Đạo Tâm Trong Mộng','loai':'be_quan','sources':['be_quan'],
        'mo_ta':'Sau khi xuất quan, bạn vẫn nhớ rõ một giấc mộng: bản thân đứng trước hai con đường, một sáng một tối.',
        'chance':0.48,'weight':130,'cooldown':3600,'daily':1,
        'choices':[
            {'key':'giu_ban_tam','ten':'Giữ bản tâm','mo_ta':'Không đuổi theo sức mạnh trong mộng.','cost':{},'results':[{'key':'ban_tam','weight':100,'text':'Mộng cảnh tan đi. Đạo tâm bình ổn hơn trước.','reward':{'co_duyen':2,'diem_linh_ngo':1},'changes':{'nghiep_luc':-5,'khi_van':3}}]},
            {'key':'theo_bong_toi','ten':'Theo con đường tối trong mộng','mo_ta':'Đổi nghiệp lực lấy một đoạn lĩnh ngộ sắc bén.','cost':{},'results':[{'key':'ma_ngo','weight':100,'text':'Bạn thấy vô số phương pháp cưỡng cầu đại đạo. Tỉnh lại, lòng bàn tay đã lạnh ngắt.','reward':{'diem_linh_ngo':4},'changes':{'nghiep_luc':15,'khi_van':-1}}]},
        ]
    },
    {
        'key':'thien_dao_hoi_am','ten':'Thiên Đạo Hồi Âm','loai':'thien_menh','sources':['be_quan','dot_pha'],'conditions':{'min_khi_van':25},
        'mo_ta':'Trong khoảnh khắc tâm thần thanh minh, bạn nghe như có tiếng chuông từ ngoài cửu thiên vọng xuống.',
        'chance':0.18,'weight':45,'cooldown':7200,'daily':1,
        'choices':[{'key':'tinh_tam','ten':'Không cầu gì, chỉ lắng nghe','mo_ta':'Cần Khí Vận ít nhất 25.','cond':{'min_khi_van':25},'cost':{},'results':[{'key':'hoi_am','weight':100,'text':'Chuông đạo tan vào thức hải. Một phần nghiệp cũ cũng theo đó phai nhạt.','reward':{'diem_linh_ngo':3,'co_duyen':3},'changes':{'nghiep_luc':-10,'khi_van':4}}]}]
    },
    {
        'key':'loi_kiep_tan_van','ten':'Lôi Kiếp Tàn Vận','loai':'dot_pha','sources':['dot_pha'],
        'mo_ta':'Sau khi cảnh giới ổn định, một tia lôi vận chưa tan lưu lại quanh kinh mạch. Nó vừa là nguy hiểm vừa là cơ hội.',
        'chance':0.28,'weight':100,'cooldown':7200,'daily':1,
        'choices':[
            {'key':'luyen_hoa','ten':'Luyện hóa lôi vận','mo_ta':'Chấp nhận tổn thương để đổi lấy lĩnh ngộ.','cost':{},'results':[{'key':'thanh','weight':70,'text':'Lôi vận được luyện hóa thành đạo ý tinh thuần.','reward':{'diem_linh_ngo':3},'changes':{'hp_percent':-12,'khi_van':2}}, {'key':'that','weight':30,'text':'Lôi vận bùng nổ, bạn bị thương nhưng vẫn kịp lĩnh hội một chút.','reward':{'diem_linh_ngo':1},'changes':{'hp_percent':-25}}]},
            {'key':'tan_di','ten':'Để lôi vận tự tan','mo_ta':'An toàn là trên hết.','cost':{},'results':[{'key':'tan','weight':100,'text':'Lôi vận chậm rãi tiêu tán. Căn cơ của bạn không bị ảnh hưởng.','reward':{'co_duyen':1},'changes':{}}]},
        ]
    },
    {
        'key':'co_kiem_vo_chu','ten':'Cổ Kiếm Vô Chủ','loai':'bi_canh','sources':['bi_canh'],'realm_min':4,
        'mo_ta':'Sau khi hạ một Huyễn Thú, bạn thấy một thanh cổ kiếm cắm trong nền đá. Kiếm đã gỉ nhưng kiếm ý chưa tắt.',
        'chance':0.20,'weight':80,'cooldown':2400,'daily':2,
        'choices':[
            {'key':'rut_kiem','ten':'Rút kiếm','mo_ta':'Thử xem bản thân có được kiếm ý chấp nhận.','cost':{},'results':[{'key':'nhan','weight':45,'text':'Cổ kiếm vỡ thành bụi, kiếm ý còn lại nhập vào thức hải.','reward':{'diem_linh_ngo':4},'changes':{'khi_van':4}}, {'key':'cuong','weight':55,'text':'Kiếm ý bài xích dữ dội. Bạn buộc phải buông tay.','reward':{'diem_linh_ngo':1},'changes':{'hp_percent':-15}}]},
            {'key':'tham_bai','ten':'Cúi người tham bái rồi rời đi','mo_ta':'Không cưỡng cầu truyền thừa vô chủ.','cost':{},'results':[{'key':'le','weight':100,'text':'Kiếm rung nhẹ một tiếng như đáp lễ.','reward':{'co_duyen':2},'changes':{'khi_van':3}}]},
        ]
    },
    {
        'key':'huyet_te_co_dien','ten':'Huyết Tế Cổ Điện','loai':'ma_dao','sources':['bi_canh'],'realm_min':7,'conditions':{'min_nghiep_luc':50},
        'mo_ta':'Một cánh cửa máu hiện ra trong Bí Cảnh. Người có nghiệp lực thấp thậm chí sẽ không nhìn thấy nó.',
        'chance':0.16,'weight':35,'cooldown':7200,'daily':1,
        'choices':[
            {'key':'te_luyen','ten':'Dùng nghiệp lực mở cửa','mo_ta':'Cần Nghiệp Lực ≥ 50. Phần thưởng lớn nhưng hậu quả khó lường.','cond':{'min_nghiep_luc':50},'cost':{},'results':[{'key':'huyet','weight':100,'text':'Cổ điện nuốt lấy một phần huyết khí rồi trả lại đạo văn ma đạo.','reward':{'diem_linh_ngo':6,'linh_thach':4000},'changes':{'nghiep_luc':25,'hp_percent':-20,'khi_van':-4}}]},
            {'key':'phong_an','ten':'Phong ấn cánh cửa','mo_ta':'Dập tắt một mối họa trước khi nó mở rộng.','cost':{},'results':[{'key':'phong','weight':100,'text':'Cánh cửa máu khép lại. Một phần nghiệp lực trên người bạn bị thiêu sạch.','reward':{'co_duyen':3},'changes':{'nghiep_luc':-18,'khi_van':6}}]},
        ]
    },
    {
        'key':'dan_su_tan_hon','ten':'Tàn Hồn Đan Sư','loai':'chuoi','sources':['di_chuyen','lich_luyen'],
        'mo_ta':'Một tàn hồn yếu ớt bám trên đan lô nứt vỡ. Ông ta xin bạn tìm giúp chút linh thảo để giữ hồn phách.',
        'chance':0.08,'weight':70,'cooldown':3600,'daily':1,
        'choices':[
            {'key':'dua_thao','ten':'Đưa 3 Thanh Linh Chi','mo_ta':'Tốn 3 Thanh Linh Chi · Mầm.','cond':{'item_id':30001,'item_qty':3},'cost':{'items':[{'id':30001,'qty':3}]},'results':[{'key':'giu_hon','weight':100,'text':'Tàn hồn ổn định. Đan sư hẹn khi hồn lực phục hồi sẽ truyền lại một phần sở học.','reward':{'co_duyen':2},'changes':{'khi_van':4},'next':'dan_su_bao_dap','delay':600,'expire':172800}]},
            {'key':'bo_qua','ten':'Không can dự','mo_ta':'Tàn hồn có thể tan biến bất cứ lúc nào.','cost':{},'results':[{'key':'tan','weight':100,'text':'Bạn rời đi. Sau lưng, ánh lửa trên đan lô dần tắt.','reward':{},'changes':{}}]},
        ]
    },
    {
        'key':'dan_su_bao_dap','ten':'Đan Sư Báo Đáp','loai':'chuoi','sources':['chuoi'],'chain_only':1,
        'mo_ta':'Tàn hồn đan sư đã ổn định hơn. Ông ta không thể rời đan lô, nhưng có thể truyền cho bạn một chút tài nguyên và tâm đắc.',
        'chance':1.0,'weight':1,'cooldown':0,'daily':1,
        'choices':[{'key':'nhan','ten':'Nhận truyền thừa','mo_ta':'Cung kính nhận lấy.','cost':{},'results':[{'key':'truyen','weight':100,'text':'Một luồng thần niệm nhập vào thức hải cùng vài viên linh đan còn sót lại.','reward':{'diem_linh_ngo':3,'items':[{'id':40001,'qty':2},{'id':30002,'qty':3}]},'changes':{'khi_van':5}}]}]
    },
]
