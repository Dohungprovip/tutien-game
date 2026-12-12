package vn.tsq.game.db;

import android.content.Context;

import androidx.room.Database;
import androidx.room.Room;
import androidx.room.RoomDatabase;

/** CSDL SQLite cục bộ (Room). Dùng một thể hiện duy nhất cho cả ứng dụng. */
@Database(entities = {PlayerEntity.class, InventoryEntity.class, RankEntity.class, JournalEntity.class},
        version = 1, exportSchema = false)
public abstract class AppDatabase extends RoomDatabase {
    private static volatile AppDatabase instance;

    public abstract GameDao dao();

    public static AppDatabase get(Context c) {
        if (instance == null) {
            synchronized (AppDatabase.class) {
                if (instance == null) {
                    instance = Room.databaseBuilder(c.getApplicationContext(), AppDatabase.class, "tsq_cache.db").build();
                }
            }
        }
        return instance;
    }
}
