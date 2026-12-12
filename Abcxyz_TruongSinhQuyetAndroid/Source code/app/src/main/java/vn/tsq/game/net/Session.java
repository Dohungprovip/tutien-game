package vn.tsq.game.net;

import android.content.Context;
import android.content.SharedPreferences;

import vn.tsq.game.BuildConfig;

/** Lưu địa chỉ máy chủ, token đăng nhập và tên tài khoản bằng SharedPreferences. */
public final class Session {
    private static final String PREF = "tsq_session";
    private static SharedPreferences prefs;

    private Session() { }

    public static void init(Context c) {
        if (prefs == null) prefs = c.getApplicationContext().getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    public static String baseUrl() {
        String u = prefs.getString("base_url", BuildConfig.DEFAULT_BASE_URL);
        return u.endsWith("/") ? u.substring(0, u.length() - 1) : u;
    }

    public static void setBaseUrl(String url) {
        String u = url == null ? "" : url.trim();
        if (u.isEmpty()) {
            prefs.edit().remove("base_url").apply();
            return;
        }
        if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://" + u;
        prefs.edit().putString("base_url", u).apply();
    }

    public static String token() { return prefs.getString("token", ""); }

    public static String username() { return prefs.getString("username", ""); }

    public static boolean loggedIn() { return !token().isEmpty(); }

    public static void save(String token, String username) {
        prefs.edit().putString("token", token).putString("username", username).apply();
    }

    public static void clearToken() { prefs.edit().remove("token").apply(); }
}
