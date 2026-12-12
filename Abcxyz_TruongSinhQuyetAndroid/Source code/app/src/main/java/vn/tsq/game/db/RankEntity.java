package vn.tsq.game.db;

import androidx.annotation.NonNull;
import androidx.room.Entity;

/** Một dòng Thiên Bảng (bộ nhớ đệm), tách theo loại bảng. */
@Entity(tableName = "rank", primaryKeys = {"owner", "type", "position"})
public class RankEntity {
    @NonNull
    public String owner = "";
    @NonNull
    public String type = "";
    public int position;
    public String line;
    public long updatedAt;
}
