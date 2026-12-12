package vn.tsq.game.model;

import org.json.JSONObject;

/** Ánh xạ phần cần dùng của payload nhân vật (/api/me). */
public class Player {
    public final String ten, canhGioi, banDo, linhCan, theChat;
    public final long tuVi, tuViCan, linhThach;
    public final int gender;
    public final double critRate, critDamage;
    public final int hp, hpMax, noiNang, noiNangMax, atk, def, tocDo, cultivateCd;
    public final double progress;

    public Player(JSONObject o) {
        ten = o.optString("ten");
        gender = o.optInt("gioi_tinh");
        critRate = o.optDouble("ti_le_bao_kich", 0);
        critDamage = o.optDouble("sat_thuong_bao_kich", 0);
        canhGioi = o.optString("canh_gioi");
        banDo = o.optString("ban_do_hien_tai");
        linhCan = o.optString("linh_can");
        theChat = o.optString("the_chat");
        tuVi = o.optLong("tu_vi");
        tuViCan = o.optLong("tu_vi_can");
        linhThach = o.optLong("linh_thach");
        hp = o.optInt("hp");
        hpMax = o.optInt("hp_max");
        noiNang = o.optInt("noi_nang");
        noiNangMax = o.optInt("noi_nang_max");
        atk = o.optInt("atk");
        def = o.optInt("def");
        tocDo = o.optInt("toc_do");
        cultivateCd = o.optInt("cultivate_cd");
        progress = o.optDouble("progress", 0);
    }
}
