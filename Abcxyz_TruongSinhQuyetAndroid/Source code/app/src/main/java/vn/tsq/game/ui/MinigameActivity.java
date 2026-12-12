package vn.tsq.game.ui;

import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.button.MaterialButton;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.ApiClient;
import vn.tsq.game.net.Session;

/**
 * Mini game Đột Phá "Ngũ Hành Dẫn Khí": máy chủ sinh một chuỗi nguyên tố, app phát lần lượt,
 * người chơi bấm lại đúng thứ tự rồi gửi lên máy chủ chấm. Hẹn giờ bằng Handler.
 */
public class MinigameActivity extends AppCompatActivity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<Integer> taps = new ArrayList<>();
    private final List<Button> elementButtons = new ArrayList<>();
    private TextView tvInfo, tvElement, tvStatus;
    private LinearLayout panelButtons;
    private Button btnAgain;
    private int[] sequence = new int[0];
    private int lives, progress, mistakes;
    private long requiredMs, shownAt;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_minigame);
        tvInfo = findViewById(R.id.tvInfo);
        tvElement = findViewById(R.id.tvElement);
        tvStatus = findViewById(R.id.tvStatus);
        panelButtons = findViewById(R.id.panelButtons);
        btnAgain = findViewById(R.id.btnAgain);
        btnAgain.setOnClickListener(v -> start());
        findViewById(R.id.btnClose).setOnClickListener(v -> finish());
        start();
    }

    private void start() {
        handler.removeCallbacksAndMessages(null);
        btnAgain.setVisibility(View.GONE);
        panelButtons.removeAllViews();
        elementButtons.clear();
        tvElement.setText("");
        tvInfo.setText("");
        tvStatus.setText("Đang tụ khí…");
        ApiClient.post("/api/breakthrough/minigame/start", null, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                JSONObject game = json.optJSONObject("game");
                if (game != null) play(game);
                else if (json.optBoolean("fallback")) rollOnServer();
                else end(json.optString("message"), false);
            }

            @Override
            public void onError(String message, int code) {
                if (!isDestroyed()) end(message, true);
            }
        });
    }

    /** Máy chủ đã tắt mini game: dùng cách đột phá theo tỷ lệ. */
    private void rollOnServer() {
        ApiClient.post("/api/breakthrough", null, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                LocalStore.log(MinigameActivity.this, "Đột phá", json.optString("message"));
                end(json.optString("message"), false);
            }

            @Override
            public void onError(String message, int code) {
                if (!isDestroyed()) end(message, true);
            }
        });
    }

    private void play(JSONObject game) {
        JSONArray seq = game.optJSONArray("sequence");
        JSONArray names = game.optJSONArray("elements");
        if (seq == null || names == null) {
            end("Dữ liệu mini game không hợp lệ.", true);
            return;
        }
        sequence = new int[seq.length()];
        for (int i = 0; i < sequence.length; i++) sequence[i] = seq.optInt(i);
        lives = game.optInt("lives");
        int displayMs = game.optInt("display_ms", 800);
        taps.clear();
        progress = 0;
        mistakes = 0;
        // Máy chủ từ chối nếu gửi sớm hơn thời gian xem chuỗi + 150ms mỗi lần bấm (tính theo giây).
        requiredMs = (long) displayMs * sequence.length + 1200;
        shownAt = SystemClock.elapsedRealtime();

        tvInfo.setText("Đích: " + game.optString("target") + " · " + sequence.length + " ấn · được sai " + lives + " lần");
        tvStatus.setText("Hãy ghi nhớ thứ tự…");
        for (int i = 0; i < names.length(); i++) {
            final int index = i;
            Button b = new MaterialButton(this);
            b.setText(names.optString(i));
            b.setEnabled(false);
            b.setOnClickListener(v -> tap(index));
            panelButtons.addView(b);
            elementButtons.add(b);
        }
        for (int i = 0; i < sequence.length; i++) {
            final String label = names.optString(sequence[i]);
            handler.postDelayed(() -> tvElement.setText(label), (long) displayMs * i);
            // Nhấp nháy giữa hai ấn để phân biệt hai nguyên tố giống nhau liên tiếp.
            handler.postDelayed(() -> tvElement.setText(""), (long) displayMs * i + displayMs * 3 / 4);
        }
        handler.postDelayed(() -> {
            tvElement.setText("?");
            tvStatus.setText("Đến lượt bạn: bấm lại theo đúng thứ tự.");
            setEnabled(true);
        }, (long) displayMs * sequence.length);
    }

    /** Phát lại đúng luật của máy chủ: đúng thì tiến 1, sai thì mất 1 mạng. */
    private void tap(int element) {
        taps.add(element);
        if (element == sequence[progress]) progress++;
        else mistakes++;
        tvStatus.setText("Đã dẫn " + progress + "/" + sequence.length + " · sai " + mistakes + "/" + lives);
        if (progress >= sequence.length || mistakes > lives) {
            setEnabled(false);
            tvStatus.setText("Đang vận công…");
            long wait = Math.max(0, requiredMs - (SystemClock.elapsedRealtime() - shownAt));
            handler.postDelayed(this::submit, wait);
        }
    }

    private void submit() {
        JSONObject body = new JSONObject();
        try {
            body.put("taps", new JSONArray(taps));
        } catch (Exception ignored) { }
        ApiClient.post("/api/breakthrough/minigame/submit", body, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isDestroyed()) return;
                if (json.optBoolean("too_fast")) {
                    handler.postDelayed(MinigameActivity.this::submit, 1000);
                    return;
                }
                String message = json.optString("message");
                tvElement.setText(json.optBoolean("ok") ? "✔" : "✘");
                LocalStore.log(MinigameActivity.this, "Đột phá", message);
                end(message, !json.optBoolean("ok"));
            }

            @Override
            public void onError(String message, int code) {
                if (!isDestroyed()) end(message, true);
            }
        });
    }

    private void end(String message, boolean canRetry) {
        setEnabled(false);
        tvStatus.setText(message);
        btnAgain.setVisibility(canRetry ? View.VISIBLE : View.GONE);
    }

    private void setEnabled(boolean on) {
        for (Button b : elementButtons) b.setEnabled(on);
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
