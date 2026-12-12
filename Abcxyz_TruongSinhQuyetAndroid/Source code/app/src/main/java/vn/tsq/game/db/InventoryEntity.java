package vn.tsq.game.db;

import androidx.annotation.NonNull;
import androidx.room.Entity;

/** Một món trong túi đồ (bộ nhớ đệm). */
@Entity(tableName = "inventory", primaryKeys = {"owner", "position"})
public class InventoryEntity {
    @NonNull
    public String owner = "";
    public int position;
    public String vpKey;
    public String ten;
    public String moTa;
    public String phamCap;
    public int qty;
    public boolean equipped;
    public boolean isPill;
    public long updatedAt;
}
