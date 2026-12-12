package vn.tsq.game.model;

import org.json.JSONObject;

import vn.tsq.game.db.InventoryEntity;

public class InventoryItem {
    public final String vpKey;
    public final String ten;
    public final String moTa;
    public final String phamCap;
    public final int qty;
    public final boolean equipped;
    public final boolean isPill;

    public InventoryItem(JSONObject o) {
        vpKey = o.optString("vp_key");
        ten = o.optString("ten");
        moTa = o.optString("mo_ta");
        phamCap = o.optString("pham_cap_ten");
        qty = o.optInt("qty", 1);
        equipped = o.optBoolean("equipped");
        isPill = o.optBoolean("is_pill");
    }

    /** Dựng lại từ bộ nhớ đệm Room. */
    public InventoryItem(InventoryEntity e) {
        vpKey = e.vpKey;
        ten = e.ten;
        moTa = e.moTa;
        phamCap = e.phamCap;
        qty = e.qty;
        equipped = e.equipped;
        isPill = e.isPill;
    }

    public InventoryEntity toEntity(String owner, int position, long updatedAt) {
        InventoryEntity e = new InventoryEntity();
        e.owner = owner;
        e.position = position;
        e.vpKey = vpKey;
        e.ten = ten;
        e.moTa = moTa;
        e.phamCap = phamCap;
        e.qty = qty;
        e.equipped = equipped;
        e.isPill = isPill;
        e.updatedAt = updatedAt;
        return e;
    }
}
