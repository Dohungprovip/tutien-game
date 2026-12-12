package vn.tsq.game.db;

import androidx.room.Dao;
import androidx.room.Delete;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.Query;
import androidx.room.Transaction;

import java.util.List;

/** Câu lệnh SQL của ứng dụng. */
@Dao
public abstract class GameDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    public abstract void savePlayer(PlayerEntity player);

    @Query("SELECT * FROM player WHERE owner = :owner")
    public abstract PlayerEntity player(String owner);

    @Query("SELECT * FROM inventory WHERE owner = :owner ORDER BY position")
    public abstract List<InventoryEntity> inventory(String owner);

    @Query("DELETE FROM inventory WHERE owner = :owner")
    abstract void clearInventory(String owner);

    @Insert
    abstract void insertInventory(List<InventoryEntity> rows);

    @Transaction
    public void replaceInventory(String owner, List<InventoryEntity> rows) {
        clearInventory(owner);
        insertInventory(rows);
    }

    @Query("SELECT * FROM rank WHERE owner = :owner AND type = :type ORDER BY position")
    public abstract List<RankEntity> ranks(String owner, String type);

    @Query("DELETE FROM rank WHERE owner = :owner AND type = :type")
    abstract void clearRanks(String owner, String type);

    @Insert
    abstract void insertRanks(List<RankEntity> rows);

    @Transaction
    public void replaceRanks(String owner, String type, List<RankEntity> rows) {
        clearRanks(owner, type);
        insertRanks(rows);
    }

    @Insert
    public abstract void addJournal(JournalEntity entry);

    @Query("SELECT * FROM journal WHERE owner = :owner ORDER BY createdAt DESC, id DESC LIMIT 200")
    public abstract List<JournalEntity> journal(String owner);

    @Delete
    public abstract void deleteJournal(JournalEntity entry);

    @Query("DELETE FROM journal WHERE owner = :owner")
    public abstract void clearJournal(String owner);
}
