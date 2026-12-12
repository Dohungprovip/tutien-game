package vn.tsq.game.ui;

import android.content.Intent;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import org.json.JSONObject;

import java.text.NumberFormat;
import java.util.Locale;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.db.PlayerEntity;
import vn.tsq.game.model.Player;
import vn.tsq.game.net.ApiClient;

/** Thông tin nhân vật + Tu luyện + Đột phá. */
public class HomeFragment extends Fragment {
    private SwipeRefreshLayout swipe;
    private TextView tvName, tvRealm, tvExp, tvRoots, tvMsg;
    private ImageView imgHero;
    private LinearLayout statGrid;
    private ProgressBar pbExp, pbHp;
    private Button btnCultivate, btnBreakthrough, btnJournal, btnLogout;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle state) {
        View v = inflater.inflate(R.layout.fragment_home, container, false);
        swipe = v.findViewById(R.id.swipe);
        tvName = v.findViewById(R.id.tvName);
        tvRealm = v.findViewById(R.id.tvRealm);
        tvExp = v.findViewById(R.id.tvExp);
        tvRoots = v.findViewById(R.id.tvRoots);
        imgHero = v.findViewById(R.id.imgHero);
        statGrid = v.findViewById(R.id.statGrid);
        tvMsg = v.findViewById(R.id.tvMsg);
        pbExp = v.findViewById(R.id.pbExp);
        pbHp = v.findViewById(R.id.pbHp);
        btnCultivate = v.findViewById(R.id.btnCultivate);
        btnBreakthrough = v.findViewById(R.id.btnBreakthrough);
        btnLogout = v.findViewById(R.id.btnLogout);
        btnJournal = v.findViewById(R.id.btnJournal);

        swipe.setOnRefreshListener(this::load);
        btnCultivate.setOnClickListener(x -> act("/api/cultivate"));
        btnBreakthrough.setOnClickListener(x -> startActivity(new Intent(requireContext(), MinigameActivity.class)));
        btnJournal.setOnClickListener(x -> startActivity(new Intent(requireContext(), JournalActivity.class)));
        btnLogout.setOnClickListener(x -> ((MainActivity) requireActivity()).logout());
        return v;
    }

    /** Tải lại mỗi khi quay về màn hình (vd sau mini game). */
    @Override
    public void onResume() {
        super.onResume();
        load();
    }

    private void load() {
        swipe.setRefreshing(true);
        ApiClient.get("/api/me", new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded()) return;
                swipe.setRefreshing(false);
                setButtons(true);
                tvMsg.setText("");
                render(new Player(json));
                save(json);
            }

            @Override
            public void onError(String message, int code) {
                if (!isAdded()) return;
                swipe.setRefreshing(false);
                if (code == 0) showCached();
                else ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private void save(JSONObject player) {
        PlayerEntity e = new PlayerEntity();
        e.owner = LocalStore.owner();
        e.json = player.toString();
        e.updatedAt = System.currentTimeMillis();
        LocalStore.write(requireContext(), dao -> dao.savePlayer(e));
    }

    /** Mất mạng: hiện bản chụp gần nhất trong Room, khóa các thao tác cần máy chủ. */
    private void showCached() {
        String owner = LocalStore.owner();
        LocalStore.read(requireContext(), dao -> dao.player(owner), e -> {
            if (!isAdded()) return;
            setButtons(false);
            if (e == null) {
                tvMsg.setText("Không kết nối được máy chủ và chưa có dữ liệu lưu trên máy.");
                return;
            }
            try {
                render(new Player(new JSONObject(e.json)));
                tvMsg.setText("Đang ngoại tuyến · dữ liệu lúc " + LocalStore.time(e.updatedAt) + " · kéo xuống để thử lại");
            } catch (Exception ex) {
                tvMsg.setText("Dữ liệu lưu trên máy bị hỏng.");
            }
        });
    }

    private void act(String path) {
        setButtons(false);
        ApiClient.post(path, null, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded()) return;
                setButtons(true);
                String title = json.optString("title");
                tvMsg.setText((title.isEmpty() ? "" : title + ": ") + json.optString("message"));
                LocalStore.log(requireContext(), "Tu luyện", json.optString("message"));
                JSONObject p = json.optJSONObject("player");
                if (p != null) {
                    render(new Player(p));
                    save(p);
                }
            }

            @Override
            public void onError(String message, int code) {
                if (!isAdded()) return;
                setButtons(true);
                ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private void setButtons(boolean on) {
        btnCultivate.setEnabled(on);
        btnBreakthrough.setEnabled(on);
    }

    private void render(Player p) {
        NumberFormat nf = NumberFormat.getInstance(new Locale("vi", "VN"));
        tvName.setText(p.ten);
        tvRealm.setText(p.canhGioi + " · " + p.banDo);
        pbExp.setProgress((int) Math.round(p.progress));
        tvExp.setText("Tu vi " + nf.format(p.tuVi) + " / " + nf.format(p.tuViCan));
        pbHp.setMax(Math.max(1, p.hpMax));
        pbHp.setProgress(p.hp);
        imgHero.setImageResource(p.gender == 1 ? R.drawable.hero_female : R.drawable.hero_male);
        tvRoots.setText("Linh căn: " + p.linhCan + "\nThể chất: " + p.theChat);
        showStats(new String[][]{
                {"Linh thạch", nf.format(p.linhThach)}, {"Công", nf.format(p.atk)}, {"Phòng ngự", nf.format(p.def)},
                {"Khí huyết", nf.format(p.hp) + " / " + nf.format(p.hpMax)},
                {"Nội năng", nf.format(p.noiNang) + " / " + nf.format(p.noiNangMax)}, {"Thân pháp", nf.format(p.tocDo)},
                {"Tỷ lệ bạo kích", Math.round(p.critRate * 100) + "%"},
                {"Sát thương bạo", Math.round(p.critDamage * 100) + "%"}});
    }

    /** Lưới chỉ số 3 cột giống "Hồ sơ nhân vật" trên web. */
    private void showStats(String[][] stats) {
        statGrid.removeAllViews();
        LayoutInflater inflater = LayoutInflater.from(requireContext());
        LinearLayout row = null;
        for (int i = 0; i < stats.length; i++) {
            if (i % 3 == 0) {
                row = new LinearLayout(requireContext());
                statGrid.addView(row, new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
            }
            View tile = inflater.inflate(R.layout.view_stat, row, false);
            ((TextView) tile.findViewById(R.id.tvLabel)).setText(stats[i][0]);
            ((TextView) tile.findViewById(R.id.tvValue)).setText(stats[i][1]);
            row.addView(tile);
        }
    }
}
