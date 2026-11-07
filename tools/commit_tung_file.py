#!/usr/bin/env python3
"""Đưa project lên GitHub, mỗi file một commit.

Cách hoạt động:
  - Lấy danh sách file từ git (tôn trọng .gitignore nên tutien.db, .env... không bị đẩy lên).
  - Bỏ qua thêm các file của Claude (.claude/, CLAUDE.md...) và cache (__pycache__).
  - Dựng một thư mục tạm (staging) clone từ repo đích, copy từng file vào và commit riêng.
    Project gốc không bị đụng tới (không đổi git của project, không xóa file).
  - Chỉ push thường (không --force). Chạy lại được: file đã có giống hệt sẽ bị bỏ qua.

Ví dụ:
  python tools/commit_tung_file.py --repo https://github.com/USER/REPO.git --dry-run
  python tools/commit_tung_file.py --repo https://github.com/USER/REPO.git
  python tools/commit_tung_file.py --repo ... --folder tt --push-every 25
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 95 * 1024 * 1024  # GitHub từ chối file > 100MB

# Tiền tố / tên bị bỏ qua (so khớp theo từng thành phần của đường dẫn).
EXCLUDE_DIRS = {'.claude', '__pycache__', '.git', 'node_modules', '.venv'}
EXCLUDE_FILES = {'CLAUDE.md', 'CLAUDE.local.md', '.mcp.json'}


def run(args: list[str], cwd: Path, check: bool = True, text: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, check=check, capture_output=True, text=text,
                          encoding='utf-8' if text else None, errors='replace' if text else None)


def list_files() -> list[str]:
    out = subprocess.run(
        ['git', '-c', 'core.quotepath=false', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
        cwd=ROOT, check=True, capture_output=True).stdout.decode('utf-8', 'replace')
    files = sorted({f for f in out.split('\0') if f})
    keep = []
    for f in files:
        parts = PurePosixPath(f).parts
        if any(p in EXCLUDE_DIRS for p in parts[:-1]) or parts[-1] in EXCLUDE_FILES:
            continue
        if not (ROOT / f).is_file():
            continue
        keep.append(f)
    return keep


def prepare_stage(stage: Path, repo: str, branch: str) -> None:
    run(['git', 'init', '-q'], stage)
    run(['git', 'remote', 'add', 'origin', repo], stage)
    name = run(['git', 'config', 'user.name'], ROOT, check=False).stdout.strip() or 'Dohungprovip'
    email = run(['git', 'config', 'user.email'], ROOT, check=False).stdout.strip() or 'noreply@users.noreply.github.com'
    run(['git', 'config', 'user.name', name], stage)
    run(['git', 'config', 'user.email', email], stage)
    fetched = run(['git', 'fetch', 'origin', branch], stage, check=False)
    if fetched.returncode == 0:
        run(['git', 'checkout', '-q', '-B', branch, 'FETCH_HEAD'], stage)
        print(f'Đã lấy nhánh {branch} có sẵn trên GitHub, commit nối tiếp phía sau.')
    else:
        run(['git', 'checkout', '-q', '-B', branch], stage)
        print(f'Nhánh {branch} chưa có trên GitHub, sẽ tạo mới.')


def push(stage: Path, branch: str) -> None:
    r = run(['git', 'push', '-u', 'origin', branch], stage, check=False)
    if r.returncode != 0:
        sys.exit(f'Push lỗi:\n{r.stderr}')
    print('  -> đã push')


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    ap =argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', required=True, help='URL repo GitHub (https hoặc ssh)')
    ap.add_argument('--branch', default='main')
    ap.add_argument('--folder', default='', help='Thư mục con trong repo; để trống = gốc repo')
    ap.add_argument('--push-every', type=int, default=0, help='Push sau mỗi N commit (mặc định: chỉ push cuối cùng)')
    ap.add_argument('--dry-run', action='store_true', help='Chỉ in danh sách file, không commit/push')
    ap.add_argument('--keep-stage', action='store_true', help='Giữ lại thư mục tạm để kiểm tra')
    a = ap.parse_args()

    prefix = PurePosixPath(a.folder.strip('/\\')) if a.folder.strip('/\\') else PurePosixPath('')
    files = list_files()
    big = [f for f in files if (ROOT / f).stat().st_size > MAX_BYTES]
    files = [f for f in files if f not in big]

    print(f'{len(files)} file sẽ được commit (mỗi file 1 commit).')
    for f in big:
        print(f'  BỎ QUA (>95MB, GitHub không nhận): {f}')
    if a.dry_run:
        for f in files:
            print('  ', prefix / f if str(prefix) else f)
        return

    stage = Path(tempfile.mkdtemp(prefix='gh_stage_'))
    try:
        prepare_stage(stage, a.repo, a.branch)
        done = skipped = 0
        for i, f in enumerate(files, 1):
            rel = prefix / f
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / f, dst)
            run(['git', 'add', '--', str(rel)], stage)
            if run(['git', 'diff', '--cached', '--quiet'], stage, check=False).returncode == 0:
                skipped += 1
                continue
            run(['git', 'commit', '-q', '-m', f'Add {rel.as_posix()}'], stage)
            done += 1
            print(f'[{i}/{len(files)}] {rel.as_posix()}')
            if a.push_every and done % a.push_every == 0:
                push(stage, a.branch)
        if done:
            push(stage, a.branch)
        print(f'Xong: {done} commit mới, {skipped} file đã có sẵn nên bỏ qua.')
    finally:
        if a.keep_stage:
            print(f'Thư mục tạm: {stage}')
        else:
            shutil.rmtree(stage, ignore_errors=True)


if __name__ == '__main__':
    main()
