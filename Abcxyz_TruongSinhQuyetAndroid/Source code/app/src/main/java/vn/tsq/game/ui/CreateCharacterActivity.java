package vn.tsq.game.ui;

import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.RadioGroup;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONObject;

import vn.tsq.game.R;
import vn.tsq.game.net.ApiClient;
import vn.tsq.game.net.Session;

/** Tạo nhân vật (Đạo hiệu + giới tính) sau lần đăng ký đầu tiên. */
public class CreateCharacterActivity extends AppCompatActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_create_character);

        EditText edtName = findViewById(R.id.edtName);
        RadioGroup rgGender = findViewById(R.id.rgGender);
        Button btn = findViewById(R.id.btnCreate);

        btn.setOnClickListener(v -> {
            String name = edtName.getText().toString().trim();
            if (name.length() < 2) {
                Toast.makeText(this, "Đạo hiệu cần ít nhất 2 ký tự", Toast.LENGTH_SHORT).show();
                return;
            }
            JSONObject body = new JSONObject();
            try {
                body.put("ten", name);
                body.put("gioi_tinh", rgGender.getCheckedRadioButtonId() == R.id.rbFemale ? 1 : 0);
            } catch (Exception ignored) { }
            btn.setEnabled(false);
            ApiClient.post("/api/character/create", body, new ApiClient.Callback() {
                @Override
                public void onSuccess(JSONObject json) {
                    Toast.makeText(CreateCharacterActivity.this, json.optString("message"), Toast.LENGTH_LONG).show();
                    startActivity(new Intent(CreateCharacterActivity.this, MainActivity.class));
                    finish();
                }

                @Override
                public void onError(String message, int code) {
                    btn.setEnabled(true);
                    Toast.makeText(CreateCharacterActivity.this, message, Toast.LENGTH_LONG).show();
                }
            });
        });
    }
}
