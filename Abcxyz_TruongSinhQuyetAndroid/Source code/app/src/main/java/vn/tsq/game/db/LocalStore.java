package vn.tsq.game.db;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import vn.tsq.game.net.Session;

/**
 * Chạy truy vấn Room trên một luồng nền riêng (Room cấm truy vấn trên luồng giao diện),
 * rồi trả kết quả về luồng giao diện.
 */
public final class LocalStore {
    public interface Query<T> {
        T run(GameDao dao);
    }

    public interface Result<T> {
        void accept(T value);
    }

    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private LocalStore() { }

    /** Khóa phân biệt dữ liệu giữa các máy chủ và tài khoản. */
    public static String owner() { return Session.baseUrl() + "|" + Session.username().toLowerCase(Locale.ROOT); }

    public static <T> void read(Context c, Query<T> query, Result<T> result) {
        Context app = c.getApplicationContext();
        IO.execute(() -> {
            try {
                T value = query.run(AppDatabase.get(app).dao());
                MAIN.post(() -> result.accept(value));
            } catch (RuntimeException e) {
                Log.e("LocalStore", "Không đọc được dữ liệu cục bộ", e);
            }
        });
    }

    public static void write(Context c, Result<GameDao> action) {
        Context app = c.getApplicationContext();
        IO.execute(() -> {
            try {
                action.accept(AppDatabase.get(app).dao());
            } catch (RuntimeException e) {
                Log.e("LocalStore", "Không ghi được dữ liệu cục bộ", e);
            }
        });
    }

    /** Ghi một dòng nhật ký cho tài khoản hiện tại. */
    public static void log(Context c, String action, String detail) {
        JournalEntity e = new JournalEntity();
        e.owner = owner();
        e.action = action;
        e.detail = detail;
        e.createdAt = System.currentTimeMillis();
        write(c, dao -> dao.addJournal(e));
    }

    public static String time(long millis) {
        return new SimpleDateFormat("HH:mm dd/MM", Locale.ROOT).format(new Date(millis));
    }
}
