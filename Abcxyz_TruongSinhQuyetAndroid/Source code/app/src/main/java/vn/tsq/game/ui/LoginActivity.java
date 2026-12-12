package vn.tsq.game.ui;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONObject;

import vn.tsq.game.R;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.ApiClient;
import vn.tsq.game.net.Session;

/** Màn hình đăng nhập / đăng ký. Địa chỉ máy chủ được ẩn khỏi giao diện. */
public class LoginActivity extends AppCompatActivity {
    private EditText edtUser, edtPass;
    private Button btnLogin;
    private View tabLogin, tabRegister;
    private boolean registering;
    private ProgressBar progress;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_login);

        edtUser = findViewById(R.id.edtUser);
        edtPass = findViewById(R.id.edtPass);
        btnLogin = findViewById(R.id.btnLogin);
        tabLogin = findViewById(R.id.tabLogin);
        tabRegister = findViewById(R.id.tabRegister);
        progress = findViewById(R.id.progress);

        edtUser.setText(Session.username());

        btnLogin.setOnClickListener(v -> submit(registering ? "/api/register" : "/api/login"));
        tabLogin.setOnClickListener(v -> setMode(false));
        tabRegister.setOnClickListener(v -> setMode(true));
        setMode(false);
        // Đổi máy chủ (khi phát triển): giữ lâu con dấu. Không hiện địa chỉ đang dùng.
        findViewById(R.id.tvSeal).setOnLongClickListener(v -> {
            askServer();
            return true;
        });

        // Còn token từ lần trước → thử vào thẳng game.
        if (Session.loggedIn()) {
            setBusy(true);
            ApiClient.get("/api/me", new ApiClient.Callback() {
                @Override
                public void onSuccess(JSONObject json) {
                    goNext(json.optBoolean("needs_character_name"));
                }

                @Override
                public void onError(String message, int code) {
                    if (code == 401) Session.clearToken();
                    setBusy(false);
                    if (code == 0) openOfflineIfCached();
                }
            });
        }
    }

    private void submit(String path) {
        String user = edtUser.getText().toString().trim();
        String pass = edtPass.getText().toString();
        if (user.length() < 3 || pass.length() < 4) {
            Toast.makeText(this, "Tên tài khoản ≥ 3 ký tự, mật khẩu ≥ 4 ký tự", Toast.LENGTH_SHORT).show();
            return;
        }
        JSONObject body = new JSONObject();
        try {
            body.put("username", user);
            body.put("password", pass);
        } catch (Exception ignored) { }
        setBusy(true);
        ApiClient.post(path, body, new ApiClient.Callback() {
            @Override
            public void onSuccess(JSONObject json) {
                Session.save(json.optString("token"), user);
                goNext(json.optBoolean("needs_character_name"));
            }

            @Override
            public void onError(String message, int code) {
                setBusy(false);
                Toast.makeText(LoginActivity.this, message, Toast.LENGTH_LONG).show();
            }
        });
    }

    /** Còn phiên đăng nhập nhưng mất mạng: vào xem dữ liệu đã lưu nếu có. */
    private void openOfflineIfCached() {
        String owner = LocalStore.owner();
        LocalStore.read(this, dao -> dao.player(owner), e -> {
            if (e != null && !isDestroyed() && !isFinishing()) goNext(false);
        });
    }

    private void goNext(boolean needsCharacter) {
        startActivity(new Intent(this, needsCharacter ? CreateCharacterActivity.class : MainActivity.class));
        finish();
    }

    private void setMode(boolean register) {
        registering = register;
        tabLogin.setSelected(!register);
        tabRegister.setSelected(register);
        btnLogin.setText(register ? R.string.register_account : R.string.login);
    }

    private void askServer() {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setHint("Để trống = máy chủ mặc định");
        new AlertDialog.Builder(this).setTitle("Máy chủ khác").setView(input)
                .setPositiveButton(android.R.string.ok, (d, w) -> {
                    Session.setBaseUrl(input.getText().toString());
                    Session.clearToken();
                })
                .setNegativeButton(android.R.string.cancel, null).show();
    }

    private void setBusy(boolean busy) {
        progress.setVisibility(busy ? View.VISIBLE : View.GONE);
        btnLogin.setEnabled(!busy);
        tabLogin.setEnabled(!busy);
        tabRegister.setEnabled(!busy);
    }
}
