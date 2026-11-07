"""V102: dọn dữ liệu sau các bản vá bảo mật/kinh tế.

1. Đồng bộ Linh Thạch trong túi (vật phẩm 900001) theo cột nguoi_choi.linh_thach,
   vì cột là nguồn chuẩn. Trước V102 nhiều chỗ chỉ cập nhật cột nên bản trong túi bị lệch.
2. Làm sạch tên Tông Môn cũ có ký tự ngoài bộ cho phép (chữ, số, khoảng trắng, - _ .).

Chạy lại nhiều lần vẫn an toàn (idempotent).
"""
import json
import re
import unicodedata

_EXTRA = {" ", "-", "_", "."}


def _clean_name(value: str) -> str:
    name = unicodedata.normalize("NFC", str(value or ""))
    kept = "".join(ch for ch in name if unicodedata.category(ch)[0] in ("L", "N") or ch in _EXTRA)
    return " ".join(kept.split())[:30]


def _guard_keys(value: str) -> tuple[str, str]:
    raw = unicodedata.normalize("NFKC", " ".join((value or "").strip().split())).casefold()
    no_acc = "".join(c for c in unicodedata.normalize("NFD", raw) if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[a-z0-9]+", no_acc)), "".join(re.findall(r"[a-z0-9]+", no_acc))


def _set_currency(inv: list, temp_id: int, amount: int) -> list:
    inv = [dict(x) for x in inv if isinstance(x, dict)]
    found = None
    for x in inv:
        if int(x.get("id_vp", -1)) == temp_id and not (x.get("opts") or []):
            found = x
            break
    if amount <= 0:
        return [x for x in inv if x is not found]
    if found:
        found["so_luong"] = amount
    else:
        inv.append({"vp_key": f"currency_{temp_id}", "id_vp": temp_id, "so_luong": amount, "opts": []})
    return inv


async def init_v102(db):
    c = db._conn
    tables = {r["name"] for r in await (await c.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}

    # 1) Đồng bộ Linh Thạch trong túi theo cột.
    fixed_lt = 0
    if "nguoi_choi" in tables:
        rows = await (await c.execute("SELECT user_id, linh_thach, nhan_khong_gian FROM nguoi_choi")).fetchall()
        for r in rows:
            try:
                inv = json.loads(r["nhan_khong_gian"] or "[]")
                if not isinstance(inv, list):
                    continue
            except Exception:
                continue
            want = max(0, int(r["linh_thach"] or 0))
            new_inv = _set_currency(inv, 900001, want)
            if new_inv != [dict(x) for x in inv if isinstance(x, dict)]:
                await c.execute(
                    "UPDATE nguoi_choi SET nhan_khong_gian=?, inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?",
                    (json.dumps(new_inv, ensure_ascii=False, separators=(",", ":")), int(r["user_id"])),
                )
                fixed_lt += 1

    # 2) Làm sạch tên Tông Môn.
    renamed = 0
    if "mon_phai" in tables:
        rows = await (await c.execute("SELECT id, ten FROM mon_phai")).fetchall()
        taken = {str(r["ten"] or "").casefold() for r in rows}
        for r in rows:
            old = str(r["ten"] or "")
            clean = _clean_name(old)
            if clean == old and len(clean) >= 3:
                continue
            if len(clean) < 3 or clean.casefold() in (taken - {old.casefold()}):
                clean = f"Tông Môn {int(r['id'])}"
            await c.execute("UPDATE mon_phai SET ten=? WHERE id=?", (clean, int(r["id"])))
            taken.discard(old.casefold())
            taken.add(clean.casefold())
            if "ten_dinh_danh" in tables:
                norm, compact = _guard_keys(clean)
                await c.execute(
                    "UPDATE ten_dinh_danh SET ten_goc=?, ten_chuan=?, ten_rut_gon=? WHERE loai='tong_mon' AND owner_id=?",
                    (clean, norm, compact, int(r["id"])),
                )
            renamed += 1

    await c.commit()
    if fixed_lt or renamed:
        print(f"[V102] Đồng bộ Linh Thạch {fixed_lt} người chơi, làm sạch {renamed} tên Tông Môn.")
