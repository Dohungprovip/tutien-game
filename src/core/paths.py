"""Đường dẫn dữ liệu runtime: DB, sao lưu, nhật ký.

Mặc định mọi thứ nằm trong thư mục code (giữ tương thích máy dev). Trên VPS nên đặt TU_TIEN_DATA_DIR ra NGOÀI
thư mục code (vd ../tsq_data): khi đó thay toàn bộ thư mục code để cập nhật game không đụng tới dữ liệu người chơi.
"""
from __future__ import annotations

from pathlib import Path

from src.core import config

BASE = Path(__file__).resolve().parents[2]


def _resolve(p: str) -> Path:
    path = Path(p).expanduser()
    return (path if path.is_absolute() else BASE / path).resolve()


def data_dir() -> Path:
    return _resolve(config.DATA_DIR) if config.DATA_DIR else BASE


def db_path() -> Path:
    # Đường dẫn tương đối (vd TU_TIEN_DATABASE_PATH=tutien.db cũ trong .env) tính từ thư mục dữ liệu.
    p = Path(config.DATABASE_PATH or 'tutien.db').expanduser()
    return (p if p.is_absolute() else data_dir() / p).resolve()


def backup_dir() -> Path:
    return db_path().parent / '.backups'


def log_dir() -> Path:
    return data_dir() / 'logs'
