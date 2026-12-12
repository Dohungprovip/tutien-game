package vn.tsq.game.net;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import vn.tsq.game.BuildConfig;

/**
 * Gọi REST API của máy chủ FastAPI bằng HttpURLConnection.
 * Mỗi yêu cầu chạy trên luồng nền (ExecutorService), kết quả trả về luồng giao diện qua Callback.
 */
public final class ApiClient {
    public interface Callback {
        void onSuccess(JSONObject json);

        /** code = mã HTTP (401 = hết phiên), 0 = lỗi mạng. */
        void onError(String message, int code);
    }

    private static final ExecutorService POOL = Executors.newFixedThreadPool(3);
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private ApiClient() { }

    public static void get(String path, Callback cb) { request("GET", path, null, cb); }

    public static void post(String path, JSONObject body, Callback cb) { request("POST", path, body, cb); }

    public static void request(String method, String path, JSONObject body, Callback cb) {
        POOL.execute(() -> {
            HttpURLConnection con = null;
            try {
                con = (HttpURLConnection) new URL(Session.baseUrl() + path).openConnection();
                con.setRequestMethod(method);
                con.setConnectTimeout(8000);
                con.setReadTimeout(15000);
                con.setRequestProperty("Accept", "application/json");
                // Máy chủ chặn công cụ tự động: yêu cầu từ ngoài phải có User-Agent rõ ràng và Accept-Language.
                con.setRequestProperty("User-Agent", "TruongSinhQuyet-Android/" + BuildConfig.VERSION_NAME);
                con.setRequestProperty("Accept-Language", "vi-VN,vi;q=0.9");
                con.setRequestProperty("Content-Type", "application/json");
                if (Session.loggedIn()) con.setRequestProperty("Authorization", "Bearer " + Session.token());
                if (body != null || "POST".equals(method)) {
                    con.setDoOutput(true);
                    byte[] data = (body == null ? "{}" : body.toString()).getBytes(StandardCharsets.UTF_8);
                    try (OutputStream os = con.getOutputStream()) { os.write(data); }
                }
                int code = con.getResponseCode();
                InputStream is = code >= 400 ? con.getErrorStream() : con.getInputStream();
                String text = is == null ? "" : read(is);
                JSONObject json;
                try {
                    json = new JSONObject(text.isEmpty() ? "{}" : text);
                } catch (Exception e) {
                    json = new JSONObject();
                }
                if (code >= 400) {
                    String msg = json.optString("detail", "Lỗi máy chủ (" + code + ")");
                    MAIN.post(() -> cb.onError(msg, code));
                } else {
                    final JSONObject ok = json;
                    MAIN.post(() -> cb.onSuccess(ok));
                }
            } catch (Exception e) {
                // Không kèm e.getMessage(): nó chứa địa chỉ máy chủ.
                String msg = "Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.";
                MAIN.post(() -> cb.onError(msg, 0));
            } finally {
                if (con != null) con.disconnect();
            }
        });
    }

    private static String read(InputStream is) throws Exception {
        try (InputStream in = is; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toString("UTF-8");
        }
    }
}
