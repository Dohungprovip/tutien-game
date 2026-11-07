"""Sao lưu SQLite an toàn bằng backup API (không chép file thô).

Chép thẳng tutien.db khi server đang chạy dễ cho ra bản hỏng hoặc thiếu dữ liệu: phần ghi mới nhất còn nằm
trong tutien.db-wal. sqlite3.Connection.backup() chụp một bản nhất quán (đã gồm WAL) kể cả khi server đang ghi.

Dùng:
- Server tự sao lưu khi khởi động và mỗi TU_TIEN_BACKUP_INTERVAL_HOURS giờ (xem src/api/app.py).
- Chạy tay (trước khi cập nhật code, hoặc đặt cron để chép ra ngoài máy chủ):
      python -m src.core.db_backup
"""
from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import time
from pathlib import Path

LOGGER = logging.getLogger('tutien.backup')
PREFIX_SEP = '_'
MIN_KEEP = 3          # luôn giữ ít nhất ngần này bản mới nhất dù đã quá hạn


def _snapshot(src: Path, dest: Path) -> None:
    """Chụp src -> dest qua backup API, rồi kiểm tra bản chụp. Ghi ra file tạm rồi mới đổi tên."""
    tmp = dest.with_name(dest.name + '.tmp')
    if tmp.exists():
        tmp.unlink()
    source = sqlite3.connect(f'file:{src.as_posix()}?mode=ro', uri=True, timeout=30)
    target = sqlite3.connect(tmp)
    try:
        source.backup(target, pages=4096, sleep=0.01)   # từng phần nhỏ để không khóa server lâu
        target.execute('PRAGMA journal_mode=DELETE')    # bản sao là một file duy nhất
        ok = target.execute('PRAGMA quick_check').fetchone()[0]
    finally:
        target.close()
        source.close()
    if ok != 'ok':
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f'bản sao lưu không qua kiểm tra: {ok}')
    os.replace(tmp, dest)


def _prune(folder: Path, stem: str, keep_days: int) -> int:
    files = sorted(folder.glob(f'{stem}{PREFIX_SEP}*.db'), key=lambda p: p.stat().st_mtime, reverse=True)
    cutoff = time.time() - keep_days * 86400
    removed = 0
    for f in files[MIN_KEEP:]:
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


def backup_now(db_path: str | Path, backup_dir: str | Path, keep_days: int = 14, mirror_dir: str | Path | None = None) -> Path | None:
    """Sao lưu db_path vào backup_dir/<tên>_YYYYmmdd_HHMMSS.db; trả đường dẫn bản sao (None nếu chưa có DB)."""
    src = Path(db_path)
    if not src.exists() or src.stat().st_size <= 0:
        return None
    folder = Path(backup_dir)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f'{src.stem}{PREFIX_SEP}{time.strftime("%Y%m%d_%H%M%S")}.db'
    _snapshot(src, dest)
    _prune(folder, src.stem, keep_days)
    if mirror_dir:
        # Bản thứ hai ở nơi khác (ổ khác / thư mục được rclone, Google Drive... đồng bộ ra ngoài máy chủ).
        try:
            mirror = Path(mirror_dir)
            mirror.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, mirror / dest.name)
            _prune(mirror, src.stem, keep_days)
        except OSError as e:
            LOGGER.warning('Không chép được bản sao lưu sang %s: %s', mirror_dir, e)
    LOGGER.info('Đã sao lưu DB: %s (%.1f MB)', dest, dest.stat().st_size / 1048576)
    return dest


def adopt_legacy_db(legacy: Path, target: Path) -> bool:
    """Lần đầu chuyển sang thư mục dữ liệu riêng: chụp DB cũ trong thư mục code sang chỗ mới.

    Chỉ chạy khi chỗ mới CHƯA có DB, nên các lần cập nhật code sau (dù gói có kèm tutien.db cũ) không ghi đè dữ liệu.
    """
    if target.exists() or not legacy.exists() or legacy.resolve() == target.resolve():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    _snapshot(legacy, target)
    LOGGER.warning('Đã chuyển DB từ %s sang thư mục dữ liệu %s. File cũ được giữ nguyên, có thể xóa sau khi kiểm tra.', legacy, target)
    return True


def main() -> None:
    from src.core import config
    from src.core.paths import backup_dir, db_path
    dest = backup_now(db_path(), backup_dir(), config.BACKUP_KEEP_DAYS, config.BACKUP_MIRROR_DIR or None)
    print(f'Đã sao lưu: {dest}' if dest else f'Chưa có DB tại {db_path()}, không có gì để sao lưu.')


if __name__ == '__main__':
    main()
