package vn.tsq.game.ui;

import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AlertDialog;
import androidx.fragment.app.Fragment;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.NumberFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.ApiClient;

/**
 * Vào thành: chọn địa điểm → gặp NPC → mua hoặc bán vật phẩm.
 * Cửa hàng chỉ mở ở bản đồ an toàn; đang ở nơi khác thì cho truyền tống về thành ngay tại đây.
 */
public class CityFragment extends Fragment {
    private final NumberFormat nf = NumberFormat.getIntegerInstance(new Locale("vi", "VN"));
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<String> lines = new ArrayList<>();
    private final List<Runnable> clicks = new ArrayList<>();

    private ArrayAdapter<String> adapter;
    private TextView tvTitle, tvMoney, tvStatus;
    private Button btnBack;
    private OnBackPressedCallback backCallback;
    /** Màn cấp trên của màn đang xem; null khi đang ở cổng thành. */
    private Runnable parent;
    /** Tăng mỗi lần đổi màn để bỏ qua phản hồi của màn cũ đến trễ. */
    private int screen;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle state) {
        View v = inflater.inflate(R.layout.fragment_city, container, false);
        tvTitle = v.findViewById(R.id.tvTitle);
        tvMoney = v.findViewById(R.id.tvMoney);
        tvStatus = v.findViewById(R.id.tvStatus);
        btnBack = v.findViewById(R.id.btnBack);
        ListView list = v.findViewById(R.id.list);
        adapter = new ArrayAdapter<>(requireContext(), R.layout.item_rank, R.id.tvRankLine, lines);
        list.setAdapter(adapter);
        list.setOnItemClickListener((p, view, position, id) -> {
            if (position < clicks.size()) clicks.get(position).run();
        });

        backCallback = new OnBackPressedCallback(false) {
            @Override
            public void handleOnBackPressed() {
                if (parent != null) parent.run();
            }
        };
        requireActivity().getOnBackPressedDispatcher().addCallback(getViewLifecycleOwner(), backCallback);

        openGate();
        loadMoney();
        return v;
    }

    @Override
    public void onDestroyView() {
        screen++;
        handler.removeCallbacksAndMessages(null);
        super.onDestroyView();
    }

    /* ---------- Cổng thành và địa điểm ---------- */

    private void openGate() {
        begin(getString(R.string.tab_city), null);
        ApiClient.get("/api/thanh", new Reply(this::openGate) {
            @Override
            void ok(JSONObject json) {
                if (!json.optBoolean("is_safe_zone")) {
                    showSafeMaps();
                    return;
                }
                JSONObject city = json.optJSONObject("thanh");
                if (city != null) tvTitle.setText(city.optString("ten"));
                JSONArray places = json.optJSONArray("dia_diem");
                for (int i = 0; places != null && i < places.length(); i++) {
                    JSONObject place = places.optJSONObject(i);
                    // Chỉ hiện nơi có mua bán (bỏ qua nơi chỉ có chức năng khác).
                    if (!hasTrade(place.optString("menu_json"))) continue;
                    add(place.optString("ten") + "\n" + place.optString("ten_npc") + " · " + place.optString("mo_ta"),
                            () -> openPlace(place.optInt("id")));
                }
                show("Chọn một địa điểm để gặp NPC.");
            }
        });
    }

    private boolean hasTrade(String menuJson) {
        try {
            JSONArray menu = new JSONArray(menuJson);
            for (int i = 0; i < menu.length(); i++) {
                String kind = menu.optJSONObject(i).optString("kieu");
                if ("shop".equals(kind) || "sell".equals(kind)) return true;
            }
        } catch (Exception ignored) { }
        return false;
    }

    private void openPlace(int placeId) {
        begin(tvTitle.getText().toString(), this::openGate);
        ApiClient.get("/api/thanh/dia-diem/" + placeId, new Reply(() -> openPlace(placeId)) {
            @Override
            void ok(JSONObject json) {
                JSONObject place = json.optJSONObject("location");
                JSONArray menu = json.optJSONArray("menu");
                JSONArray tabs = json.optJSONArray("tabs");
                if (place == null || menu == null) return;
                tvTitle.setText(place.optString("ten"));
                for (int i = 0; i < menu.length(); i++) {
                    JSONObject entry = menu.optJSONObject(i);
                    String kind = entry.optString("kieu");
                    String key = entry.optString("key");
                    Runnable back = () -> openPlace(placeId);
                    if ("shop".equals(kind)) {
                        add(entry.optString("ten"), () -> openStalls(placeId, key, entry.optString("ten"), tabs, back));
                    } else if ("sell".equals(kind)) {
                        add(entry.optString("ten"), () -> openSell(place.optString("key"), key, entry.optString("ten"), back));
                    }
                }
                show(place.optString("ten_npc") + ": “" + place.optString("loi_chao") + "”");
            }
        });
    }

    /* ---------- Mua ---------- */

    /** Một mục mua có thể gồm nhiều quầy (tab); một quầy thì mở thẳng. */
    private void openStalls(int placeId, String menuKey, String title, JSONArray tabs, Runnable back) {
        List<JSONObject> stalls = new ArrayList<>();
        for (int i = 0; tabs != null && i < tabs.length(); i++) {
            JSONObject tab = tabs.optJSONObject(i);
            if (menuKey.equals(tab.optString("menu_key"))) stalls.add(tab);
        }
        if (stalls.size() == 1) {
            openShop(placeId, menuKey, title, stalls.get(0).optInt("id_tab_shop"), back);
            return;
        }
        begin(title, back);
        Runnable self = () -> openStalls(placeId, menuKey, title, tabs, back);
        for (JSONObject tab : stalls) {
            String name = tab.optString("ten_tab_shop");
            add(name, () -> openShop(placeId, menuKey, name, tab.optInt("id_tab_shop"), self));
        }
        show(stalls.isEmpty() ? "NPC hiện chưa có vật phẩm ở mục này." : "Chọn quầy hàng.");
    }

    private void openShop(int placeId, String menuKey, String title, int tabId, Runnable back) {
        begin(title, back);
        Runnable self = () -> openShop(placeId, menuKey, title, tabId, back);
        String path = "/api/shop?tab_id=" + tabId + "&location_id=" + placeId + "&menu_key=" + menuKey;
        ApiClient.get(path, new Reply(self) {
            @Override
            void ok(JSONObject json) {
                JSONArray items = json.optJSONArray("items");
                for (int i = 0; items != null && i < items.length(); i++) {
                    JSONObject item = items.optJSONObject(i);
                    String line = item.optString("ten")
                            + "\n" + item.optString("pham_cap_ten") + " · " + item.optString("slot")
                            + "\n" + price(item, 1) + " · Tồn " + nf.format(item.optLong("stock"));
                    if (!item.optBoolean("can_buy")) line += "\nCần cảnh giới " + item.optString("required_realm_name");
                    add(line, () -> confirmBuy(item, self));
                }
                show(lines.isEmpty() ? "NPC hiện chưa có vật phẩm phù hợp." : "Chạm vào vật phẩm để mua.");
            }
        });
    }

    private String price(JSONObject item, int quantity) {
        return nf.format(item.optLong("price") * quantity) + " " + item.optString("currency", "Linh Thạch");
    }

    private void confirmBuy(JSONObject item, Runnable reload) {
        String info = describe(item) + "\n\nĐơn giá: " + price(item, 1) + "\nTồn kho: " + nf.format(item.optLong("stock"));
        if (!item.optBoolean("can_buy")) {
            new AlertDialog.Builder(requireContext()).setTitle(item.optString("ten"))
                    .setMessage(info + "\n\nCần cảnh giới " + item.optString("required_realm_name") + " mới mua được.")
                    .setPositiveButton(android.R.string.ok, null).show();
            return;
        }
        askQuantity(item.optString("ten"), info, item.optInt("stock", 1), "Mua", quantity -> {
            JSONObject body = new JSONObject();
            try {
                body.put("shop_id", item.optInt("shop_id"));
                body.put("quantity", quantity);
            } catch (Exception ignored) { }
            trade("/api/shop/buy", body, "Mua vật phẩm", item.optString("ten") + " x" + quantity, reload);
        });
    }

    /** Mô tả ngắn: tác dụng và chỉ số; đan phương không liệt kê nguyên liệu (giống web). */
    private String describe(JSONObject item) {
        String text = item.optString("mo_ta").trim();
        int recipe = text.indexOf("Nguyên liệu:");
        if (item.optInt("type") == 14 && recipe >= 0) text = text.substring(0, recipe).trim();
        List<String> stats = new ArrayList<>();
        addStat(stats, "Công", item.optDouble("atk"), "");
        addStat(stats, "Công", item.optDouble("atk_percent"), "%");
        addStat(stats, "Phòng ngự", item.optDouble("def"), "");
        addStat(stats, "Phòng ngự", item.optDouble("def_percent"), "%");
        addStat(stats, "Khí huyết", item.optDouble("hp"), "");
        addStat(stats, "Khí huyết", item.optDouble("hp_percent"), "%");
        addStat(stats, "Thân pháp", item.optDouble("speed"), "");
        for (String stat : stats) text += (text.isEmpty() ? "" : "\n") + stat;
        return text;
    }

    private void addStat(List<String> out, String name, double value, String unit) {
        if (value != 0) out.add(name + " +" + nf.format(value) + unit);
    }

    /* ---------- Bán ---------- */

    /** Loại vật phẩm mỗi NPC thu mua (cùng quy tắc với bản web). */
    private boolean buys(String menuKey, String type) {
        switch (menuKey) {
            case "ban_cong_phap":
                return "sach_ky_nang".equals(type);
            case "ban_dan_duoc":
                return Arrays.asList("dan_duoc", "dan_phuong", "thao_duoc").contains(type);
            case "ban_phap_bao":
                return Arrays.asList("vu_khi", "dau_khoi", "giap", "ho_uyen", "hai", "phap_bao", "ban_ve",
                        "lo_luyen_khi", "tran_phap").contains(type);
            case "ban_vat_pham":
                return !"tien_te".equals(type);
            default:
                return false;
        }
    }

    private void openSell(String placeKey, String menuKey, String title, Runnable back) {
        begin(title, back);
        Runnable self = () -> openSell(placeKey, menuKey, title, back);
        ApiClient.get("/api/inventory", new Reply(self) {
            @Override
            void ok(JSONObject json) {
                JSONArray items = json.optJSONArray("items");
                for (int i = 0; items != null && i < items.length(); i++) {
                    JSONObject item = items.optJSONObject(i);
                    if (!buys(menuKey, item.optString("loai"))) continue;
                    int owned = item.optInt("qty", 1);
                    add(item.optString("ten") + "\n" + item.optString("pham_cap_ten") + " · đang có x" + nf.format(owned),
                            () -> askQuantity(item.optString("ten"),
                                    "Bán cho NPC, không hoàn tác được. Bán xong sẽ báo số Linh Thạch nhận được.",
                                    owned, "Bán", quantity -> {
                                        JSONObject body = new JSONObject();
                                        try {
                                            body.put("vp_key", item.optString("vp_key"));
                                            body.put("location_key", placeKey);
                                            body.put("quantity", quantity);
                                        } catch (Exception ignored) { }
                                        trade("/api/thanh/ban", body, "Bán vật phẩm",
                                                item.optString("ten") + " x" + quantity, self);
                                    }));
                }
                show(lines.isEmpty() ? "Túi đồ không có vật phẩm mà NPC này thu mua." : "Chạm vào vật phẩm để bán.");
            }
        });
    }

    /* ---------- Giao dịch ---------- */

    private interface Quantity {
        void chosen(int quantity);
    }

    private void askQuantity(String title, String message, int max, String action, Quantity next) {
        EditText input = new EditText(requireContext());
        input.setInputType(InputType.TYPE_CLASS_NUMBER);
        input.setText("1");
        input.setSelectAllOnFocus(true);
        input.setHint("Số lượng");
        new AlertDialog.Builder(requireContext()).setTitle(title).setMessage(message).setView(input)
                .setPositiveButton(action, (d, w) -> {
                    int quantity;
                    try {
                        quantity = Integer.parseInt(input.getText().toString().trim());
                    } catch (NumberFormatException e) {
                        quantity = 0;
                    }
                    if (quantity < 1 || quantity > Math.min(max, 10000)) {
                        toast("Số lượng phải từ 1 đến " + Math.min(max, 10000) + ".");
                        return;
                    }
                    next.chosen(quantity);
                })
                .setNegativeButton(android.R.string.cancel, null).show();
    }

    private void trade(String path, JSONObject body, String action, String detail, Runnable reload) {
        int from = screen;
        ApiClient.post(path, body, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (!isAdded()) return;
                toast(json.optString("message"));
                LocalStore.log(requireContext(), action, detail);
                showMoney(json.optJSONObject("player"));
                if (from == screen) reload.run();
            }

            @Override
            public void onError(String message, int code) {
                if (isAdded()) ((MainActivity) requireActivity()).onApiError(message, code);
            }
        });
    }

    private void loadMoney() {
        ApiClient.get("/api/me", new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                if (isAdded()) showMoney(json);
            }

            @Override
            public void onError(String message, int code) {
                // Màn đang mở đã tự báo lỗi.
            }
        });
    }

    private void showMoney(JSONObject player) {
        if (player != null && player.has("linh_thach")) {
            tvMoney.setText("Linh thạch: " + nf.format(player.optLong("linh_thach")));
        }
    }

    /* ---------- Đang ở ngoài thành: truyền tống về ---------- */

    private void showSafeMaps() {
        begin(getString(R.string.tab_city), null);
        ApiClient.get("/api/lich-luyen", new Reply(this::openGate) {
            @Override
            void ok(JSONObject json) {
                if (json.optJSONObject("truyen_tong") != null) {
                    countdown(json.optJSONObject("truyen_tong"));
                    return;
                }
                JSONArray worlds = json.optJSONArray("the_gioi");
                for (int w = 0; worlds != null && w < worlds.length(); w++) {
                    JSONObject world = worlds.optJSONObject(w);
                    addSafeMaps(world.optJSONArray("ban_do"), world.optString("ten"));
                    JSONArray regions = world.optJSONArray("khu_vuc");
                    for (int k = 0; regions != null && k < regions.length(); k++) {
                        JSONObject region = regions.optJSONObject(k);
                        addSafeMaps(region.optJSONArray("ban_do"), region.optString("ten"));
                    }
                }
                show("Bạn đang ở ngoài thành. Chọn một thành để truyền tống về.");
            }
        });
    }

    private void addSafeMaps(JSONArray maps, String region) {
        for (int i = 0; maps != null && i < maps.length(); i++) {
            JSONObject map = maps.optJSONObject(i);
            // loai_map 0 = khu vực an toàn.
            if (map.optInt("loai_map") != 0 || !map.optBoolean("du_canh_gioi")) continue;
            add(map.optString("ten") + "\n" + region, () -> travel(map.optInt("id")));
        }
    }

    private void travel(int mapId) {
        clicks.clear(); // chặn bấm hai lần trong lúc chờ
        JSONObject body = new JSONObject();
        try {
            body.put("ban_do_id", mapId);
        } catch (Exception ignored) { }
        ApiClient.post("/api/di-chuyen", body, new Reply(this::showSafeMaps) {
            @Override
            void ok(JSONObject json) {
                countdown(json.optJSONObject("truyen_tong"));
            }
        });
    }

    private void countdown(JSONObject trip) {
        begin(getString(R.string.tab_city), null);
        if (trip == null) openGate();
        else tick(screen, trip.optString("den_ten"), trip.optInt("con_lai"));
    }

    private void tick(int from, String destination, int seconds) {
        if (from != screen) return;
        if (seconds > 0) {
            tvStatus.setText("Truyền tống tới " + destination + " · còn " + seconds + " giây");
            handler.postDelayed(() -> tick(from, destination, seconds - 1), 1000);
            return;
        }
        handler.postDelayed(() -> ApiClient.post("/api/di-chuyen/hoan-tat", null, new Reply(this::openGate) {
            @Override
            void ok(JSONObject json) {
                LocalStore.log(requireContext(), "Di chuyển", json.optString("message"));
                openGate();
            }
        }), 500);
    }

    /* ---------- Dùng chung ---------- */

    private void begin(String title, Runnable back) {
        screen++;
        handler.removeCallbacksAndMessages(null);
        parent = back;
        backCallback.setEnabled(back != null);
        btnBack.setVisibility(back == null ? View.GONE : View.VISIBLE);
        btnBack.setText(R.string.back);
        btnBack.setOnClickListener(v -> parent.run());
        tvTitle.setText(title);
        tvStatus.setText("Đang tải…");
        lines.clear();
        clicks.clear();
        adapter.notifyDataSetChanged();
    }

    private void add(String line, Runnable click) {
        lines.add(line);
        clicks.add(click);
    }

    private void show(String status) {
        tvStatus.setText(status);
        adapter.notifyDataSetChanged();
    }

    private void toast(String message) {
        Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
    }

    /** Phản hồi của một màn: bỏ qua nếu đã rời màn đó; lỗi thì cho thử lại. */
    private abstract class Reply implements ApiClient.Callback {
        private final int from = screen;
        private final Runnable retry;

        Reply(Runnable retry) {
            this.retry = retry;
        }

        abstract void ok(JSONObject json);

        @Override
        public void onSuccess(JSONObject json) {
            if (isAdded() && from == screen) ok(json);
        }

        @Override
        public void onError(String message, int code) {
            if (!isAdded() || from != screen) return;
            if (code == 401) {
                ((MainActivity) requireActivity()).logout();
                return;
            }
            tvStatus.setText(message);
            btnBack.setVisibility(View.VISIBLE);
            btnBack.setText(R.string.retry);
            btnBack.setOnClickListener(v -> retry.run());
        }
    }
}
