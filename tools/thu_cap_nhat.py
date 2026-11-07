"""Chạy thử bản cập nhật trên BẢN SAO của DB thật, rồi báo cáo có động tới dữ liệu người chơi không.

    python tools/thu_cap_nhat.py [đường_dẫn_tutien.db]     (mặc định ../tsq_data/tutien.db)

Không đụng DB gốc: chụp bản sao bằng backup API, khởi động toàn bộ server (mọi migration) trên bản sao,
rồi so sánh từng cột của bảng nguoi_choi trước và sau. Cột nào đổi sẽ được liệt kê để bạn xem có chủ ý không.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / 'tsq_data' / 'tutien.db'
    if not src.is_file():
        print('Không thấy DB:', src)
        return 1
    tmp = Path(tempfile.mkdtemp(prefix='thu_cap_nhat_'))
    s = sqlite3.connect(f'file:{src.as_posix()}?mode=ro', uri=True)
    d = sqlite3.connect(tmp / 'tutien.db')
    s.backup(d); d.close()
    os.environ['TU_TIEN_DATA_DIR'] = str(tmp)
    os.environ.setdefault('WEB_FAST_MODE', '1')
    os.chdir(ROOT); sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    import app as A
    with TestClient(A.app) as c:
        ok = c.get('/health').status_code == 200
    print('Khởi động + migration trên bản sao:', 'OK' if ok else 'LỖI')

    s.row_factory = sqlite3.Row
    a = sqlite3.connect(tmp / 'tutien.db'); a.row_factory = sqlite3.Row
    before = {r['user_id']: r for r in s.execute('SELECT * FROM nguoi_choi')}
    cols = [r[1] for r in a.execute('PRAGMA table_info(nguoi_choi)')]
    after = {r['user_id']: r for r in a.execute('SELECT * FROM nguoi_choi')}
    diff: dict[str, int] = {}
    lost = [u for u in before if u not in after]
    for uid, r in before.items():
        t = after.get(uid)
        if t is None:
            continue
        for col in cols:
            if col in r.keys() and r[col] != t[col]:
                diff[col] = diff.get(col, 0) + 1
    print(f'Người chơi: {len(before)} trước, {len(after)} sau; mất: {len(lost)}')
    print('Cột dữ liệu người chơi bị thay đổi (số người):', diff or 'không có')
    print('Bản sao thử nằm ở:', tmp, '(xóa thư mục này khi xong)')
    return 0 if ok and not lost else 1


if __name__ == '__main__':
    sys.exit(main())
