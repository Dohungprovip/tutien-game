package vn.tsq.game.ui;

import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.ListView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.ApiClient;
import vn.tsq.game.net.Session;

/**
 * Săn quái hoàn toàn native: chọn bản đồ → truyền tống (đếm ngược) → xem quái →
 * áp sát mục tiêu → khai chiến. Trận đấu tiếp tục ở tab Chiến đấu.
 */
public class HuntActivity extends AppCompatActivity {
    /** Tầm khai chiến của máy chủ là 170 (cộng 30 dung sai) trên bản đồ 1600×1000. */
    private static final double ATTACK_RANGE = 170;
    private static final int MOVE_INTERVAL_MS = 600;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<String> lines = new ArrayList<>();
    private final List<Runnable> clicks = new ArrayList<>();
    private ArrayAdapter<String> adapter;
    private TextView tvTitle, tvStatus;
    private Button btnPrimary;
    private boolean busy;
    private double meX, meY;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_list);
        tvTitle = findViewById(R.id.tvTitle);
        tvStatus = findViewById(R.id.tvStatus);
        btnPrimary = findViewById(R.id.btnPrimary);
        ListView list = findViewById(R.id.list);
        adapter = new ArrayAdapter<>(this, R.layout.item_rank, R.id.tvRankLine, lines);
        list.setAdapter(adapter);
        list.setOnItemClickListener((parent, view, position, id) -> {
            if (!busy && position < clicks.size()) clicks.get(position).run();
        });
        findViewById(R.id.btnClose).setOnClickListener(v -> finish());
        openBattlefield();
    }

    /* ---------- Chiến Trường ở bản đồ hiện tại ---------- */

    private void openBattlefield() {
        handler.removeCallbacksAndMessages(null);
        busy = false;
        btnPrimary.setText(R.string.refresh);
        btnPrimary.setOnClickListener(v -> openBattlefield());
        tvStatus.setText("Đang dò xét…");
        ApiClient.get("/api/chien-truong", new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                if (json.optBoolean("battle_active")) {
                    done("Đang trong một trận đấu.");
                } else if (json.optBoolean("ok")) {
                    showMonsters(json);
                } else if (json.optJSONObject("truyen_tong") != null) {
                    countdown(json.optJSONObject("truyen_tong"));
                } else {
                    showMaps();
                }
            }
        });
    }

    private void showMonsters(JSONObject json) {
        JSONObject map = json.optJSONObject("map");
        tvTitle.setText(map == null ? getString(R.string.hunt_title) : map.optString("ten"));
        JSONObject me = json.optJSONObject("me");
        if (me != null) {
            meX = me.optDouble("x");
            meY = me.optDouble("y");
        }
        List<JSONObject> monsters = new ArrayList<>();
        JSONArray arr = json.optJSONArray("monsters");
        if (arr != null) for (int i = 0; i < arr.length(); i++) {
            JSONObject m = arr.optJSONObject(i);
            if (m.optBoolean("alive") && !m.optBoolean("busy")) monsters.add(m);
        }
        // Yếu trước để người mới không vô tình đánh Thủ Lĩnh.
        Collections.sort(monsters, (a, b) -> Long.compare(a.optLong("atk"), b.optLong("atk")));
        lines.clear();
        clicks.clear();
        for (JSONObject m : monsters) {
            lines.add(m.optString("ten") + "\nHP " + m.optLong("hp") + "/" + m.optLong("hp_max")
                    + " · Công " + m.optLong("atk") + " · Thủ " + m.optLong("def") + " · cách " + Math.round(distance(m)));
            clicks.add(() -> approach(m, 0));
        }
        adapter.notifyDataSetChanged();
        tvStatus.setText(monsters.isEmpty() ? "Chưa có quái, hãy làm mới sau." : "Chạm vào một con quái để áp sát và khai chiến.");
        btnPrimary.setText(R.string.change_map);
        btnPrimary.setOnClickListener(v -> showMaps());
    }

    private double distance(JSONObject m) { return Math.hypot(m.optDouble("x") - meX, m.optDouble("y") - meY); }

    /** Đi từng chặng tới vị trí quái (máy chủ giới hạn tốc độ), đủ tầm thì tấn công. */
    private void approach(JSONObject monster, int step) {
        busy = true;
        if (distance(monster) <= ATTACK_RANGE) {
            attack(monster);
            return;
        }
        if (step > 25) {
            busy = false;
            tvStatus.setText("Không áp sát được mục tiêu, hãy làm mới và thử lại.");
            return;
        }
        tvStatus.setText("Đang tiến tới " + monster.optString("ten") + "… còn " + Math.round(distance(monster)));
        JSONObject body = new JSONObject();
        try {
            body.put("x", monster.optDouble("x"));
            body.put("y", monster.optDouble("y"));
        } catch (Exception ignored) { }
        ApiClient.post("/api/chien-truong/vi-tri", body, new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                meX = json.optDouble("x", meX);
                meY = json.optDouble("y", meY);
                // Đi ngang qua quái khác có thể bị nó phát hiện và kéo vào trận.
                if (json.optBoolean("aggro")) done("Bạn bị quái phát hiện, trận đấu bắt đầu!");
                else handler.postDelayed(() -> approach(monster, step + 1), MOVE_INTERVAL_MS);
            }
        });
    }

    private void attack(JSONObject monster) {
        JSONObject body = new JSONObject();
        try {
            body.put("slot_no", monster.optInt("slot"));
        } catch (Exception ignored) { }
        ApiClient.post("/api/chien-truong/tan-cong", body, new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                LocalStore.log(HuntActivity.this, "Khai chiến", monster.optString("ten"));
                done(json.optString("message", "Trận đấu bắt đầu!"));
            }
        });
    }

    private void done(String message) {
        android.widget.Toast.makeText(this, message, android.widget.Toast.LENGTH_SHORT).show();
        finish();
    }

    /* ---------- Chọn bản đồ và truyền tống ---------- */

    private void showMaps() {
        handler.removeCallbacksAndMessages(null);
        busy = false;
        tvTitle.setText(R.string.hunt_title);
        tvStatus.setText("Đang tải bản đồ…");
        btnPrimary.setText(R.string.refresh);
        btnPrimary.setOnClickListener(v -> showMaps());
        ApiClient.get("/api/lich-luyen", new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                if (json.optJSONObject("truyen_tong") != null) {
                    countdown(json.optJSONObject("truyen_tong"));
                    return;
                }
                lines.clear();
                clicks.clear();
                JSONArray worlds = json.optJSONArray("the_gioi");
                if (worlds != null) for (int w = 0; w < worlds.length(); w++) {
                    JSONObject world = worlds.optJSONObject(w);
                    addMaps(world.optJSONArray("ban_do"), world.optString("ten"));
                    JSONArray regions = world.optJSONArray("khu_vuc");
                    if (regions != null) for (int k = 0; k < regions.length(); k++) {
                        addMaps(regions.optJSONObject(k).optJSONArray("ban_do"), regions.optJSONObject(k).optString("ten"));
                    }
                }
                adapter.notifyDataSetChanged();
                tvStatus.setText(lines.isEmpty() ? "Chưa có bản đồ phù hợp cảnh giới." : "Chọn bản đồ chiến đấu phù hợp cảnh giới.");
            }
        });
    }

    private void addMaps(JSONArray maps, String region) {
        if (maps == null) return;
        for (int i = 0; i < maps.length(); i++) {
            JSONObject m = maps.optJSONObject(i);
            // loai_map 1 = bản đồ chiến đấu.
            if (m.optInt("loai_map") != 1 || !m.optBoolean("du_canh_gioi")) continue;
            boolean here = m.optBoolean("dang_o_day");
            lines.add(m.optString("ten") + (here ? "  [đang ở đây]" : "") + "\n" + region);
            clicks.add(here ? this::openBattlefield : () -> confirmTravel(m));
        }
    }

    private void confirmTravel(JSONObject map) {
        new AlertDialog.Builder(this).setMessage("Truyền tống tới " + map.optString("ten") + "?")
                .setPositiveButton(android.R.string.ok, (d, w) -> travel(map.optInt("id")))
                .setNegativeButton(android.R.string.cancel, null).show();
    }

    private void travel(int mapId) {
        busy = true;
        JSONObject body = new JSONObject();
        try {
            body.put("ban_do_id", mapId);
        } catch (Exception ignored) { }
        ApiClient.post("/api/di-chuyen", body, new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isDestroyed()) countdown(json.optJSONObject("truyen_tong"));
            }
        });
    }

    private void countdown(JSONObject trip) {
        busy = true;
        lines.clear();
        clicks.clear();
        adapter.notifyDataSetChanged();
        if (trip == null) {
            openBattlefield();
            return;
        }
        tick(trip.optString("den_ten"), trip.optInt("con_lai"));
    }

    private void tick(String destination, int seconds) {
        if (seconds > 0) {
            tvStatus.setText("Truyền tống tới " + destination + " · còn " + seconds + " giây");
            handler.postDelayed(() -> tick(destination, seconds - 1), 1000);
            return;
        }
        handler.postDelayed(() -> ApiClient.post("/api/di-chuyen/hoan-tat", null, new Simple() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                LocalStore.log(HuntActivity.this, "Di chuyển", json.optString("message"));
                openBattlefield();
            }
        }), 500);
    }

    /** Callback chung: lỗi thì hiện thông báo và cho thao tác lại. */
    private abstract class Simple implements ApiClient.Callback {
        @Override
        public void onError(String message, int code) {
            if (isDestroyed()) return;
            busy = false;
            tvStatus.setText(message);
        }
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
