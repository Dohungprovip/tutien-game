package vn.tsq.game.ui;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.ListView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;

import com.google.android.material.tabs.TabLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.NumberFormat;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.db.RankEntity;
import vn.tsq.game.net.ApiClient;

/** Bảng xếp hạng (Thiên Bảng) với 4 loại, chuyển bằng TabLayout. */
public class RankFragment extends Fragment {
    private static final String[] TYPES = {"tu_vi", "bi_canh", "tien_tai", "tong_mon"};
    private static final int[] TITLES = {R.string.rank_exp, R.string.rank_floor, R.string.rank_wealth, R.string.rank_sect};

    private final List<String> lines = new ArrayList<>();
    private ArrayAdapter<String> adapter;
    private int current = 0;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle state) {
        View v = inflater.inflate(R.layout.fragment_rank, container, false);
        TabLayout tabs = v.findViewById(R.id.tabs);
        for (int t : TITLES) tabs.addTab(tabs.newTab().setText(t));
        ListView list = v.findViewById(R.id.listRank);
        adapter = new ArrayAdapter<>(requireContext(), R.layout.item_rank, R.id.tvRankLine, lines);
        list.setAdapter(adapter);
        tabs.addOnTabSelectedListener(new TabLayout.OnTabSelectedListener() {
            @Override
            public void onTabSelected(TabLayout.Tab tab) {
                current = tab.getPosition();
                load();
            }

            @Override
            public void onTabUnselected(TabLayout.Tab tab) { }

            @Override
            public void onTabReselected(TabLayout.Tab tab) { load(); }
        });
        load();
        return v;
    }

    private void load() {
        final int type = current;
        ApiClient.get("/api/leaderboard?type=" + TYPES[type], new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded() || type != current) return;
                lines.clear();
                NumberFormat nf = NumberFormat.getInstance(new Locale("vi", "VN"));
                JSONArray rows = json.optJSONArray("rows");
                if (rows != null) {
                    for (int i = 0; i < rows.length(); i++) {
                        JSONObject r = rows.optJSONObject(i);
                        int rank = r.optInt("rank", i + 1);
                        String name = r.optString("name", r.optString("ten"));
                        String detail;
                        switch (type) {
                            case 1: detail = "Tầng " + r.optInt("floor"); break;
                            case 2: detail = nf.format(r.optLong("wealth")) + " LT"; break;
                            case 3: detail = "Cấp " + r.optInt("level", 1) + " · " + r.optInt("members") + " người · " + nf.format(r.optLong("exp")) + " EXP"; break;
                            default: detail = r.optString("realm") + " · " + nf.format(r.optLong("exp")) + " EXP";
                        }
                        lines.add("#" + rank + "  " + name + "\n" + detail);
                    }
                }
                save(TYPES[type]);
                if (lines.isEmpty()) lines.add("Chưa có dữ liệu xếp hạng.");
                adapter.notifyDataSetChanged();
            }

            @Override
            public void onError(String message, int code) {
                if (!isAdded() || type != current) return;
                if (code == 0) showCached(type);
                else ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private void save(String type) {
        String owner = LocalStore.owner();
        long now = System.currentTimeMillis();
        List<RankEntity> rows = new ArrayList<>();
        for (int i = 0; i < lines.size(); i++) {
            RankEntity e = new RankEntity();
            e.owner = owner;
            e.type = type;
            e.position = i;
            e.line = lines.get(i);
            e.updatedAt = now;
            rows.add(e);
        }
        LocalStore.write(requireContext(), dao -> dao.replaceRanks(owner, type, rows));
    }

    /** Mất mạng: hiện bảng xếp hạng đã lưu trong Room. */
    private void showCached(int type) {
        String owner = LocalStore.owner();
        LocalStore.read(requireContext(), dao -> dao.ranks(owner, TYPES[type]), rows -> {
            if (!isAdded() || type != current) return;
            lines.clear();
            for (RankEntity e : rows) lines.add(e.line);
            if (lines.isEmpty()) lines.add("Đang ngoại tuyến, chưa có dữ liệu lưu.");
            else Toast.makeText(requireContext(), "Đang ngoại tuyến · dữ liệu lúc "
                    + LocalStore.time(rows.get(0).updatedAt), Toast.LENGTH_SHORT).show();
            adapter.notifyDataSetChanged();
        });
    }
}
