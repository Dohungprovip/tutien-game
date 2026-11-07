"""Đóng gói bản cập nhật để chép lên VPS, KHÔNG kèm dữ liệu người chơi.

    python tools/dong_goi_vps.py            # build public/ (nếu có Node) rồi nén
    python tools/dong_goi_vps.py --no-build # chỉ nén, dùng public/ hiện có

Kết quả: ../tt_cap_nhat_VPS_<ngày giờ>.zip, bên trong là thư mục tt/ chỉ gồm app.py, requirements.txt, run_web.*,
.env.example, README.md, src/ và public/. Không bao giờ có file .db, .backups, logs, static/, build/.
Dữ liệu thật nằm ở tsq_data/ cạnh thư mục code trên VPS nên giải nén đè không đụng tới.
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ('app.py', 'requirements.txt', 'run_web.bat', 'run_web.sh', '.env.example', 'README.md')
DIRS = ('src', 'public')
SKIP_DIRS = {'__pycache__', '.backups', 'logs', 'node_modules'}
SKIP_SUFFIX = ('.pyc', '.pyo', '.db', '.db-wal', '.db-shm', '.bak')


def build_public() -> None:
    npm = shutil.which('npm')
    if not npm:
        print('! Không có Node/npm: bỏ qua bước build, dùng public/ hiện có.')
        return
    print('> Build public/ ...')
    subprocess.run([npm, 'run', 'build'], cwd=ROOT / 'build', check=True)


def wanted(path: Path) -> bool:
    parts = set(path.relative_to(ROOT).parts)
    return not (parts & SKIP_DIRS) and not path.name.endswith(SKIP_SUFFIX)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-build', action='store_true')
    args = ap.parse_args()
    if not args.no_build:
        build_public()
    if not (ROOT / 'public' / 'index.html').is_file():
        print('Lỗi: thiếu public/index.html (chưa build).')
        return 1
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M')
    out = ROOT.parent / f'tt_cap_nhat_VPS_{stamp}.zip'
    names: list[str] = []
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in FILES:
            p = ROOT / f
            if p.is_file():
                z.write(p, f'tt/{f}'); names.append(f)
        for d in DIRS:
            for p in sorted((ROOT / d).rglob('*')):
                if p.is_file() and wanted(p):
                    arc = f'tt/{p.relative_to(ROOT).as_posix()}'
                    z.write(p, arc); names.append(arc)
    bad = [n for n in names if n.endswith(SKIP_SUFFIX) or '/.backups/' in n or '/logs/' in n]
    if bad:
        out.unlink(missing_ok=True)
        print('Lỗi: gói có file dữ liệu, đã hủy:', bad[:5])
        return 1
    print(f'Xong: {out}  ({out.stat().st_size / 1e6:.1f} MB, {len(names)} file, không có dữ liệu người chơi)')
    print('Trên VPS: 1) sao lưu: python -m src.core.db_backup   2) tắt server   3) giải nén đè thư mục tt/   4) bật lại.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
