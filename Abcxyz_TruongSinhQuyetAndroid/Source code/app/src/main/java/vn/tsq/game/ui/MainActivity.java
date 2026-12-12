package vn.tsq.game.ui;

import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;
import androidx.fragment.app.Fragment;

import com.google.android.material.bottomnavigation.BottomNavigationView;

import vn.tsq.game.R;
import vn.tsq.game.net.Session;

/** Khung chính: thanh điều hướng dưới + các Fragment (tất cả viết native). */
public class MainActivity extends AppCompatActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_main);

        BottomNavigationView nav = findViewById(R.id.bottomNav);
        // Icon là tranh màu của game, không tô đè.
        nav.setItemIconTintList(null);
        nav.setOnItemSelectedListener(item -> {
            show(fragmentFor(item.getItemId()));
            return true;
        });
        if (savedInstanceState == null) nav.setSelectedItemId(R.id.nav_home);
    }

    @NonNull
    private Fragment fragmentFor(int id) {
        if (id == R.id.nav_combat) return new CombatFragment();
        if (id == R.id.nav_inventory) return new InventoryFragment();
        if (id == R.id.nav_rank) return new RankFragment();
        if (id == R.id.nav_city) return new CityFragment();
        return new HomeFragment();
    }

    private void show(Fragment f) {
        getSupportFragmentManager().beginTransaction().replace(R.id.container, f).commit();
    }

    /** Các Fragment gọi khi API báo lỗi; 401 = hết phiên → quay về đăng nhập. */
    public void onApiError(String message, int code) {
        if (code == 401) {
            logout();
            return;
        }
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    public void logout() {
        Session.clearToken();
        startActivity(new Intent(this, LoginActivity.class));
        finish();
    }
}
