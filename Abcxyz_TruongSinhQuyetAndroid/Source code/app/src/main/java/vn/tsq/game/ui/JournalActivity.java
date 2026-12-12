package vn.tsq.game.ui;

import android.os.Bundle;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.ListView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import java.util.ArrayList;
import java.util.List;

import vn.tsq.game.R;
import vn.tsq.game.db.JournalEntity;
import vn.tsq.game.db.LocalStore;
import vn.tsq.game.net.Session;

/** Nhật ký hoạt động lưu bằng Room: xem, giữ để xóa một dòng, xóa tất cả. Dùng được khi mất mạng. */
public class JournalActivity extends AppCompatActivity {
    private final List<JournalEntity> entries = new ArrayList<>();
    private final List<String> lines = new ArrayList<>();
    private ArrayAdapter<String> adapter;
    private TextView tvStatus;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Session.init(this);
        setContentView(R.layout.activity_list);
        ((TextView) findViewById(R.id.tvTitle)).setText(R.string.journal);
        tvStatus = findViewById(R.id.tvStatus);
        ListView list = findViewById(R.id.list);
        adapter = new ArrayAdapter<>(this, R.layout.item_rank, R.id.tvRankLine, lines);
        list.setAdapter(adapter);
        list.setOnItemLongClickListener((parent, view, position, id) -> {
            JournalEntity e = entries.get(position);
            new AlertDialog.Builder(this).setMessage("Xóa dòng này?")
                    .setPositiveButton(android.R.string.ok, (d, w) -> {
                        LocalStore.write(this, dao -> dao.deleteJournal(e));
                        load();
                    })
                    .setNegativeButton(android.R.string.cancel, null).show();
            return true;
        });
        Button clear = findViewById(R.id.btnPrimary);
        clear.setText(R.string.journal_clear);
        clear.setOnClickListener(v -> new AlertDialog.Builder(this).setMessage("Xóa toàn bộ nhật ký?")
                .setPositiveButton(android.R.string.ok, (d, w) -> {
                    String owner = LocalStore.owner();
                    LocalStore.write(this, dao -> dao.clearJournal(owner));
                    load();
                })
                .setNegativeButton(android.R.string.cancel, null).show());
        findViewById(R.id.btnClose).setOnClickListener(v -> finish());
        load();
    }

    private void load() {
        String owner = LocalStore.owner();
        LocalStore.read(this, dao -> dao.journal(owner), rows -> {
            entries.clear();
            entries.addAll(rows);
            lines.clear();
            for (JournalEntity e : rows) lines.add(LocalStore.time(e.createdAt) + "  ·  " + e.action + "\n" + e.detail);
            adapter.notifyDataSetChanged();
            tvStatus.setText(rows.isEmpty() ? getString(R.string.journal_empty) : "Giữ một dòng để xóa.");
        });
    }
}
