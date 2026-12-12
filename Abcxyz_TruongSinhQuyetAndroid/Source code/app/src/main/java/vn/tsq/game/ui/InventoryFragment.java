package vn.tsq.game.ui;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AlertDialog;
import androidx.fragment.app.Fragment;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

import vn.tsq.game.R;
import vn.tsq.game.db.InventoryEntity;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.model.InventoryItem;
import vn.tsq.game.net.ApiClient;

/** Túi đồ: danh sách (RecyclerView) và thao tác Sử dụng / Trang bị / Vứt bỏ. */
public class InventoryFragment extends Fragment {
    private final List<InventoryItem> items = new ArrayList<>();
    private ItemAdapter adapter;
    private SwipeRefreshLayout swipe;
    private TextView tvEmpty;
    private boolean offline;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle state) {
        View v = inflater.inflate(R.layout.fragment_inventory, container, false);
        swipe = v.findViewById(R.id.swipe);
        tvEmpty = v.findViewById(R.id.tvEmpty);
        RecyclerView rv = v.findViewById(R.id.rvItems);
        rv.setLayoutManager(new LinearLayoutManager(requireContext()));
        adapter = new ItemAdapter();
        rv.setAdapter(adapter);
        swipe.setOnRefreshListener(this::load);
        load();
        return v;
    }

    private void load() {
        swipe.setRefreshing(true);
        ApiClient.get("/api/inventory", new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded()) return;
                swipe.setRefreshing(false);
                offline = false;
                items.clear();
                JSONArray arr = json.optJSONArray("items");
                if (arr != null) for (int i = 0; i < arr.length(); i++) items.add(new InventoryItem(arr.optJSONObject(i)));
                adapter.notifyDataSetChanged();
                tvEmpty.setVisibility(items.isEmpty() ? View.VISIBLE : View.GONE);
                save();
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

    private void save() {
        String owner = LocalStore.owner();
        long now = System.currentTimeMillis();
        List<InventoryEntity> rows = new ArrayList<>();
        for (int i = 0; i < items.size(); i++) rows.add(items.get(i).toEntity(owner, i, now));
        LocalStore.write(requireContext(), dao -> dao.replaceInventory(owner, rows));
    }

    /** Mất mạng: hiện túi đồ đã lưu trong Room (chỉ xem). */
    private void showCached() {
        String owner = LocalStore.owner();
        LocalStore.read(requireContext(), dao -> dao.inventory(owner), rows -> {
            if (!isAdded()) return;
            offline = true;
            items.clear();
            for (InventoryEntity e : rows) items.add(new InventoryItem(e));
            adapter.notifyDataSetChanged();
            tvEmpty.setVisibility(items.isEmpty() ? View.VISIBLE : View.GONE);
            Toast.makeText(requireContext(), rows.isEmpty() ? "Đang ngoại tuyến, chưa có dữ liệu lưu."
                    : "Đang ngoại tuyến · dữ liệu lúc " + LocalStore.time(rows.get(0).updatedAt), Toast.LENGTH_LONG).show();
        });
    }

    private void showActions(InventoryItem it) {
        if (offline) {
            new AlertDialog.Builder(requireContext()).setTitle(it.ten)
                    .setMessage(it.phamCap + "\n" + it.moTa + "\n\n(Đang ngoại tuyến, chỉ xem được.)")
                    .setPositiveButton(android.R.string.ok, null).show();
            return;
        }
        List<String> labels = new ArrayList<>();
        List<Runnable> actions = new ArrayList<>();
        labels.add(getString(R.string.use));
        actions.add(() -> call("/api/inventory/use", it.vpKey, true));
        if (!it.isPill) {
            labels.add(getString(R.string.equip));
            actions.add(() -> call("/api/equip/" + it.vpKey, it.vpKey, false));
        }
        labels.add(getString(R.string.discard));
        actions.add(() -> confirmDiscard(it));
        String msg = it.moTa.isEmpty() ? it.phamCap : it.phamCap + "\n" + it.moTa;
        // AlertDialog không hiện được setMessage cùng setItems, nên đưa mô tả lên phần tiêu đề.
        TextView header = new TextView(requireContext());
        int pad = Math.round(20 * getResources().getDisplayMetrics().density);
        header.setPadding(pad, pad, pad, pad / 2);
        header.setTextSize(15);
        header.setText(it.ten + "\n" + msg);
        new AlertDialog.Builder(requireContext())
                .setCustomTitle(header)
                .setItems(labels.toArray(new String[0]), (d, which) -> actions.get(which).run())
                .setNegativeButton(android.R.string.cancel, null)
                .show();
    }

    private void confirmDiscard(InventoryItem it) {
        new AlertDialog.Builder(requireContext())
                .setTitle(R.string.discard)
                .setMessage("Vứt bỏ " + it.ten + "?")
                .setPositiveButton(android.R.string.ok, (d, w) -> call("/api/inventory/discard/" + it.vpKey, it.vpKey, false))
                .setNegativeButton(android.R.string.cancel, null)
                .show();
    }

    private void call(String path, String vpKey, boolean withBody) {
        JSONObject body = null;
        if (withBody) {
            body = new JSONObject();
            try { body.put("vp_key", vpKey); } catch (Exception ignored) { }
        }
        ApiClient.post(path, body, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded()) return;
                String m = json.optString("message");
                if (!m.isEmpty()) Toast.makeText(requireContext(), m, Toast.LENGTH_SHORT).show();
                load();
            }

            @Override
            public void onError(String message, int code) {
                if (isAdded()) ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private class ItemAdapter extends RecyclerView.Adapter<ItemAdapter.VH> {
        class VH extends RecyclerView.ViewHolder {
            final TextView name, sub;

            VH(View v) {
                super(v);
                name = v.findViewById(R.id.tvItemName);
                sub = v.findViewById(R.id.tvItemSub);
            }
        }

        @NonNull
        @Override
        public VH onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            return new VH(LayoutInflater.from(parent.getContext()).inflate(R.layout.item_inventory, parent, false));
        }

        @Override
        public void onBindViewHolder(@NonNull VH h, int position) {
            InventoryItem it = items.get(position);
            h.name.setText(it.ten + (it.qty > 1 ? "  ×" + it.qty : "") + (it.equipped ? "  [đang mặc]" : ""));
            h.sub.setText(it.phamCap);
            h.itemView.setOnClickListener(v -> showActions(it));
        }

        @Override
        public int getItemCount() { return items.size(); }
    }
}
