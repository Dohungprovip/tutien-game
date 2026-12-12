package vn.tsq.game.db;

import androidx.annotation.NonNull;
import androidx.room.Entity;
import androidx.room.PrimaryKey;

/** Bản chụp nhân vật lần cuối tải được. owner = máy chủ + tên tài khoản. */
@Entity(tableName = "player")
public class PlayerEntity {
    @PrimaryKey
    @NonNull
    public String owner = "";
    public String json;
    public long updatedAt;
}
