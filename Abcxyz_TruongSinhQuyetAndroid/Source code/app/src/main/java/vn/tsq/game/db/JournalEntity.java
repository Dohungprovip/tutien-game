package vn.tsq.game.db;

import androidx.room.Entity;
import androidx.room.PrimaryKey;

/** Nhật ký hoạt động lưu trên máy: tu luyện, đột phá, chiến đấu, di chuyển. */
@Entity(tableName = "journal")
public class JournalEntity {
    @PrimaryKey(autoGenerate = true)
    public long id;
    public String owner;
    public String action;
    public String detail;
    public long createdAt;
}
