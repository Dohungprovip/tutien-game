package vn.tsq.game.ui;

import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.ApiClient;

/** Chiến đấu theo lượt: xem trận đang diễn ra, đánh thường, chạy trốn. Trận mới được mở ở HuntActivity. */
public class CombatFragment extends Fragment {
    private View panel;
    private TextView tvEmpty, tvMonster, tvMonsterHp, tvPlayerHp, tvLog;
    private ProgressBar pbMonster;
    private Button btnAttack, btnFlee, btnReload, btnHunt;
    /** Trận Chiến Trường có hạn giờ mỗi lượt nên phải hỏi lại máy chủ định kỳ. */
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable poll = this::loadState;
    private boolean acting;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle state) {
        View v = inflater.inflate(R.layout.fragment_combat, container, false);
        panel = v.findViewById(R.id.panelBattle);
        tvEmpty = v.findViewById(R.id.tvEmpty);
        tvMonster = v.findViewById(R.id.tvMonster);
        tvMonsterHp = v.findViewById(R.id.tvMonsterHp);
        tvPlayerHp = v.findViewById(R.id.tvPlayerHp);
        tvLog = v.findViewById(R.id.tvLog);
        pbMonster = v.findViewById(R.id.pbMonster);
        btnAttack = v.findViewById(R.id.btnAttack);
        btnFlee = v.findViewById(R.id.btnFlee);
        btnReload = v.findViewById(R.id.btnReload);
        btnHunt = v.findViewById(R.id.btnHunt);
        btnHunt.setOnClickListener(x -> startActivity(new Intent(requireContext(), HuntActivity.class)));

        btnAttack.setOnClickListener(x -> act("/api/combat/normal"));
        btnFlee.setOnClickListener(x -> act("/api/combat/flee"));
        btnReload.setOnClickListener(x -> loadState());
        return v;
    }

    @Override
    public void onResume() {
        super.onResume();
        loadState();
    }

    @Override
    public void onPause() {
        handler.removeCallbacks(poll);
        super.onPause();
    }

    private void loadState() {
        ApiClient.get("/api/combat/state", new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded() || acting) return;
                render(json, outcome(json.optJSONObject("result")));
            }

            @Override
            public void onError(String message, int code) {
                if (isAdded()) ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    /** Kết quả trận (nếu máy chủ vừa báo kết thúc). */
    @Nullable
    private String outcome(@Nullable JSONObject result) {
        if (result == null || !(result.optBoolean("ended") || result.has("win") || result.has("death"))) return null;
        String note;
        if (result.has("win")) note = result.optBoolean("win") ? "⚔ Chiến thắng!" : "☠ Bạn đã bại trận.";
        else note = "⚔ Trận đấu kết thúc!";
        LocalStore.log(requireContext(), "Chiến đấu", note + " " + tvMonster.getText());
        return note;
    }

    private void act(String path) {
        acting = true;
        handler.removeCallbacks(poll);
        btnAttack.setEnabled(false);
        btnFlee.setEnabled(false);
        ApiClient.post(path, null, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                acting = false;
                if (!isAdded()) return;
                String note = outcome(json.optJSONObject("result"));
                if (note == null && json.has("escaped") && !json.optBoolean("escaped")) note = "Chạy trốn thất bại.";
                render(json, note);
            }

            @Override
            public void onError(String message, int code) {
                acting = false;
                if (!isAdded()) return;
                handler.postDelayed(poll, 3000);
                btnAttack.setEnabled(true);
                btnFlee.setEnabled(true);
                ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private void render(JSONObject json, @Nullable String note) {
        JSONObject b = json.optJSONObject("battle");
        boolean active = b != null && b.optBoolean("active");
        panel.setVisibility(active ? View.VISIBLE : View.GONE);
        tvEmpty.setVisibility(active ? View.GONE : View.VISIBLE);
        btnAttack.setEnabled(active);
        btnFlee.setEnabled(active);
        btnHunt.setVisibility(active ? View.GONE : View.VISIBLE);
        handler.removeCallbacks(poll);
        if (active && isResumed()) handler.postDelayed(poll, 5000);

        StringBuilder log = new StringBuilder();
        if (note != null) log.append(note).append('\n');
        if (active) {
            JSONObject m = b.optJSONObject("monster");
            int hp = m.optInt("hp"), max = Math.max(1, m.optInt("hp_max"));
            tvMonster.setText(m.optString("ten") + "  ·  Lượt " + b.optInt("turn"));
            tvMonsterHp.setText("HP " + hp + "/" + max);
            pbMonster.setMax(max);
            pbMonster.setProgress(hp);
            JSONObject p = json.optJSONObject("player");
            int hpMax = p == null ? 0 : p.optInt("hp_max");
            tvPlayerHp.setText("HP của bạn: " + b.optInt("player_hp") + (hpMax > 0 ? "/" + hpMax : ""));
            JSONArray logs = b.optJSONArray("logs");
            if (logs != null) for (int i = 0; i < logs.length(); i++) log.append(logs.optString(i)).append('\n');
        } else {
            JSONArray lines = json.optJSONArray("log");
            if (lines != null) for (int i = 0; i < lines.length(); i++) log.append(lines.optString(i)).append('\n');
        }
        tvLog.setText(log.toString().trim());
        if (!active && note != null) {
            tvEmpty.setText(log.toString().trim());
        } else if (!active && !tvEmpty.getText().toString().startsWith("⚔") && !tvEmpty.getText().toString().startsWith("☠")) {
            tvEmpty.setText(R.string.no_battle);
        }
    }
}
