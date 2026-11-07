"""Báo cáo quản trị cho Trường Sinh Quyết.

Service Layer độc lập, không phụ thuộc pandas/matplotlib/openpyxl/Jinja2.
Mục tiêu: tab Báo cáo vẫn chạy đầy đủ ngay cả trên máy thiếu dung lượng.
- Tổng hợp dữ liệu: SQL + Python stdlib.
- Biểu đồ: SVG tự sinh (trình duyệt hiển thị trực tiếp).
- Excel: XLSX chuẩn OOXML tự tạo bằng zipfile/xml.
- Bản in: HTML tự dựng, có nút In / Lưu PDF.

CHART_RENDERERS là Strategy registry để dễ bổ sung loại biểu đồ mới.
"""
from __future__ import annotations

import asyncio
import base64
import html
import io
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
except Exception:  # pragma: no cover
    LOCAL_TZ = timezone(timedelta(hours=7))

ALLOWED_DAYS = (7, 30, 90, 365)


@dataclass(frozen=True)
class ReportWindow:
    days: int
    start_ts: int
    end_ts: int
    start_label: str
    end_label: str


def _normalize_days(days: int | str | None) -> int:
    try:
        value = int(days or 30)
    except (TypeError, ValueError):
        value = 30
    return value if value in ALLOWED_DAYS else 30


def _window(days: int | str | None) -> ReportWindow:
    normalized = _normalize_days(days)
    now = datetime.now(tz=LOCAL_TZ)
    start = (now - timedelta(days=normalized - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return ReportWindow(
        days=normalized,
        start_ts=int(start.timestamp()),
        end_ts=int(now.timestamp()),
        start_label=start.strftime("%d/%m/%Y"),
        end_label=now.strftime("%d/%m/%Y"),
    )


async def _fetchall(db, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = await db._conn.execute(sql, params)
    rows = await cur.fetchall()
    return [dict(row) for row in rows]


async def _scalar(db, sql: str, params: tuple[Any, ...] = (), default: int = 0) -> int:
    cur = await db._conn.execute(sql, params)
    row = await cur.fetchone()
    if not row:
        return default
    return int(row[0] or 0)


def _daily_base(window: ReportWindow) -> list[dict[str, Any]]:
    start = datetime.fromtimestamp(window.start_ts, tz=LOCAL_TZ).date()
    end = datetime.fromtimestamp(window.end_ts, tz=LOCAL_TZ).date()
    out: list[dict[str, Any]] = []
    d = start
    while d <= end:
        out.append({"date": d.strftime("%d/%m"), "_iso": d.isoformat()})
        d += timedelta(days=1)
    return out


def _merge_daily_sources(window: ReportWindow, sources: list[tuple[list[dict[str, Any]], str]]) -> list[dict[str, Any]]:
    daily = _daily_base(window)
    index = {row["_iso"]: row for row in daily}
    for _rows, field in sources:
        for row in daily:
            row[field] = 0
        for item in _rows:
            try:
                ts = int(item.get("created_at") or 0)
                if ts <= 0:
                    continue
                key = datetime.fromtimestamp(ts, tz=LOCAL_TZ).date().isoformat()
            except Exception:
                continue
            if key in index:
                index[key][field] = int(index[key].get(field, 0)) + 1
    for row in daily:
        row.pop("_iso", None)
        for _, field in sources:
            row.setdefault(field, 0)
    return daily


class AdminReportService:
    """Service Layer tổng hợp và xuất báo cáo cho trang Admin."""

    async def build(self, db, days: int = 30) -> dict[str, Any]:
        window = _window(days)
        start, end = window.start_ts, window.end_ts

        total_players = await _scalar(
            db,
            """SELECT COUNT(*) FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               WHERE COALESCE(w.is_admin,0)=0""",
        )
        new_players = await _scalar(
            db,
            """SELECT COUNT(*) FROM web_tai_khoan
               WHERE COALESCE(is_admin,0)=0 AND created_at BETWEEN ? AND ?""",
            (start, end),
        )
        now_ts = int(time.time())
        active_24h = await _scalar(
            db,
            """SELECT COUNT(*) FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               WHERE COALESCE(w.is_admin,0)=0 AND COALESCE(n.last_online,0)>=?""",
            (now_ts - 86400,),
        )
        vip_players = await _scalar(
            db,
            """SELECT COUNT(*) FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               WHERE COALESCE(w.is_admin,0)=0
                 AND COALESCE(n.isvip,0)=1
                 AND (COALESCE(n.vip_until,0)=0 OR COALESCE(n.vip_until,0)>?)""",
            (now_ts,),
        )
        total_lifetime_cultivation = await _scalar(
            db,
            """SELECT COALESCE(SUM(COALESCE(n.tong_tuluyen,0)),0) FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               WHERE COALESCE(w.is_admin,0)=0""",
        )

        pve_rows, pvp_rows, alchemy_rows, forging_rows, account_rows = await asyncio.gather(
            _fetchall(db, "SELECT created_at FROM lich_su_lich_luyen WHERE created_at BETWEEN ? AND ?", (start, end)),
            _fetchall(db, "SELECT COALESCE(finished_at,created_at) AS created_at FROM pvp_tran_dau WHERE trang_thai='finished' AND COALESCE(finished_at,created_at) BETWEEN ? AND ?", (start, end)),
            _fetchall(db, "SELECT created_at FROM lich_su_luyen_dan WHERE created_at BETWEEN ? AND ?", (start, end)),
            _fetchall(db, "SELECT created_at FROM lich_su_luyen_khi WHERE created_at BETWEEN ? AND ?", (start, end)),
            _fetchall(db, "SELECT created_at FROM web_tai_khoan WHERE COALESCE(is_admin,0)=0 AND created_at BETWEEN ? AND ?", (start, end)),
        )

        daily = _merge_daily_sources(window, [
            (account_rows, "new_players"),
            (pve_rows, "pve"),
            (pvp_rows, "pvp"),
            (alchemy_rows, "alchemy"),
            (forging_rows, "forging"),
        ])

        realm_rows = await _fetchall(
            db,
            """SELECT COALESCE(r.name,'Cảnh giới #' || n.cultivation_realm_id) AS realm,
                      COUNT(*) AS count,
                      COALESCE(r.realm_order,n.cultivation_realm_id) AS realm_order
               FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               LEFT JOIN cultivation_realm r ON r.id=n.cultivation_realm_id
               WHERE COALESCE(w.is_admin,0)=0
               GROUP BY n.cultivation_realm_id, r.name, r.realm_order
               ORDER BY realm_order""",
        )

        top_players = await _fetchall(
            db,
            """SELECT n.user_id, n.ten, COALESCE(w.username,'') AS username,
                      COALESCE(r.name,'Cảnh giới #' || n.cultivation_realm_id) AS realm,
                      n.cultivation_stage AS stage,
                      COALESCE(n.cultivation_exp,0) AS cultivation_exp,
                      COALESCE(n.tong_tuluyen,0) AS lifetime_cultivation,
                      COALESCE(n.linh_thach,0) AS linh_thach
               FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               LEFT JOIN cultivation_realm r ON r.id=n.cultivation_realm_id
               WHERE COALESCE(w.is_admin,0)=0
               ORDER BY COALESCE(r.realm_order,n.cultivation_realm_id) DESC,
                        n.cultivation_stage DESC,
                        COALESCE(n.cultivation_exp,0) DESC
               LIMIT 20""",
        )

        activity = [
            {"name": "Chiến đấu PvE", "count": len(pve_rows)},
            {"name": "PvP hoàn tất", "count": len(pvp_rows)},
            {"name": "Luyện Đan", "count": len(alchemy_rows)},
            {"name": "Luyện Khí", "count": len(forging_rows)},
            {"name": "Tài khoản mới", "count": len(account_rows)},
        ]

        return {
            "window": {
                "days": window.days,
                "start": window.start_label,
                "end": window.end_label,
                "generated_at": datetime.now(tz=LOCAL_TZ).strftime("%d/%m/%Y %H:%M:%S"),
            },
            "summary": {
                "total_players": total_players,
                "new_players": new_players,
                "active_24h": active_24h,
                "vip_players": vip_players,
                "pve_battles": len(pve_rows),
                "pvp_battles": len(pvp_rows),
                "alchemy_attempts": len(alchemy_rows),
                "forging_attempts": len(forging_rows),
                "lifetime_cultivation": total_lifetime_cultivation,
            },
            "daily": daily,
            "realms": realm_rows,
            "activity": activity,
            "top_players": top_players,
        }

    async def player_export_rows(self, db) -> list[dict[str, Any]]:
        return await _fetchall(
            db,
            """SELECT n.user_id AS UID, COALESCE(w.username,'') AS Tai_khoan, n.ten AS Dao_hieu,
                      COALESCE(r.name,'Cảnh giới #' || n.cultivation_realm_id) AS Canh_gioi,
                      n.cultivation_stage AS Tang,
                      COALESCE(n.cultivation_exp,0) AS EXP_hien_tai,
                      COALESCE(n.tong_tuluyen,0) AS Tong_tu_vi,
                      COALESCE(n.linh_thach,0) AS Linh_thach,
                      CASE WHEN COALESCE(n.isvip,0)=1 AND (COALESCE(n.vip_until,0)=0 OR COALESCE(n.vip_until,0)>?) THEN 'Có' ELSE 'Không' END AS VIP,
                      CASE WHEN COALESCE(w.is_banned,0)=1 THEN 'Đã ban' ELSE 'Hoạt động' END AS Trang_thai,
                      COALESCE(n.last_online,0) AS Last_online
               FROM nguoi_choi n
               LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id
               LEFT JOIN cultivation_realm r ON r.id=n.cultivation_realm_id
               WHERE COALESCE(w.is_admin,0)=0
               ORDER BY UID""",
            (int(time.time()),),
        )

    async def export_excel(self, db, days: int = 30) -> tuple[bytes, str]:
        payload = await self.build(db, days)
        players = await self.player_export_rows(db)
        data = await asyncio.to_thread(_build_xlsx_sync, payload, players)
        stamp = datetime.now(tz=LOCAL_TZ).strftime("%Y%m%d_%H%M")
        return data, f"bao_cao_tu_tien_{stamp}.xlsx"

    async def chart_svg(self, db, kind: str, days: int = 30) -> bytes:
        payload = await self.build(db, days)
        renderer = CHART_RENDERERS.get(str(kind or "").strip().lower())
        if not renderer:
            raise ValueError("Loại biểu đồ không hợp lệ.")
        return await asyncio.to_thread(renderer, payload)

    async def printable_html(self, db, days: int = 30) -> str:
        payload = await self.build(db, days)
        daily_svg, realm_svg = await asyncio.gather(
            asyncio.to_thread(_render_daily_chart, payload),
            asyncio.to_thread(_render_realm_chart, payload),
        )
        return await asyncio.to_thread(_render_print_html_sync, payload, daily_svg, realm_svg)


# ---------------------------- SVG CHARTS ----------------------------

def _svg_text(x: float, y: float, text: Any, size: int = 12, anchor: str = "start", weight: str = "normal", rotate: int | None = None) -> str:
    transform = f' transform="rotate({rotate} {x:.1f} {y:.1f})"' if rotate else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="#334155"{transform}>{xml_escape(str(text))}</text>'


def _svg_wrap(body: str, width: int, height: int, title: str) -> bytes:
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{xml_escape(title)}">
<rect width="100%" height="100%" fill="#ffffff"/>
{body}
</svg>'''
    return svg.encode("utf-8")


def _render_daily_chart(payload: dict[str, Any]) -> bytes:
    rows = payload.get("daily") or []
    width, height = 980, 470
    left, right, top, bottom = 58, 24, 48, 72
    pw, ph = width-left-right, height-top-bottom
    title = "Hoạt động theo ngày"
    if not rows:
        return _svg_wrap(_svg_text(width/2, height/2, "Chưa có dữ liệu", 16, "middle"), width, height, title)
    keys = [("pve", "PvE", "#2563eb"), ("pvp", "PvP", "#dc2626"), ("alchemy", "Luyện Đan", "#7c3aed"), ("forging", "Luyện Khí", "#059669")]
    maxv = max(1, max(int(r.get(k, 0) or 0) for r in rows for k,_,_ in keys))
    parts = [_svg_text(width/2, 28, title, 18, "middle", "bold")]
    for i in range(5):
        v = round(maxv * i / 4)
        y = top + ph - (v/maxv)*ph
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#e2e8f0"/>')
        parts.append(_svg_text(left-8, y+4, v, 11, "end"))
    n = len(rows)
    for key,label,color in keys:
        pts=[]
        for i,row in enumerate(rows):
            x = left + (0 if n==1 else i/(n-1))*pw
            y = top + ph - (int(row.get(key,0) or 0)/maxv)*ph
            pts.append(f"{x:.1f},{y:.1f}")
        parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.2"/>')
    step=max(1,n//10)
    tick_idxs=list(range(0,n,step))
    if tick_idxs[-1] != n-1: tick_idxs.append(n-1)
    for i in tick_idxs:
        x=left+(0 if n==1 else i/(n-1))*pw
        parts.append(_svg_text(x,height-bottom+24,rows[i].get("date",""),10,"middle",rotate=-30))
    lx=left
    for _,label,color in keys:
        parts.append(f'<rect x="{lx}" y="{height-22}" width="14" height="4" fill="{color}"/>')
        parts.append(_svg_text(lx+20,height-16,label,11))
        lx += 115
    return _svg_wrap("\n".join(parts),width,height,title)


def _render_realm_chart(payload: dict[str, Any]) -> bytes:
    rows = payload.get("realms") or []
    width = 900
    row_h = 32
    height = max(420, 90 + row_h*max(1,len(rows)))
    title="Phân bố người chơi theo cảnh giới"
    if not rows:
        return _svg_wrap(_svg_text(width/2,height/2,"Chưa có dữ liệu",16,"middle"),width,height,title)
    left,right,top=230,35,54
    pw=width-left-right
    maxv=max(1,max(int(r.get("count",0) or 0) for r in rows))
    parts=[_svg_text(width/2,30,title,18,"middle","bold")]
    for i,row in enumerate(rows):
        y=top+i*row_h
        v=int(row.get("count",0) or 0)
        bw=(v/maxv)*pw
        parts.append(_svg_text(left-10,y+18,row.get("realm",""),11,"end"))
        parts.append(f'<rect x="{left}" y="{y+4}" width="{bw:.1f}" height="20" rx="3" fill="#475569"/>')
        parts.append(_svg_text(left+bw+7,y+19,v,11))
    return _svg_wrap("\n".join(parts),width,height,title)


def _render_activity_chart(payload: dict[str, Any]) -> bytes:
    rows = payload.get("activity") or []
    width,height=900,450
    title="Tổng hoạt động trong kỳ"
    if not rows:
        return _svg_wrap(_svg_text(width/2,height/2,"Chưa có dữ liệu",16,"middle"),width,height,title)
    left,right,top,bottom=70,30,54,100
    pw,ph=width-left-right,height-top-bottom
    maxv=max(1,max(int(r.get("count",0) or 0) for r in rows))
    gap=22
    bw=(pw-gap*(len(rows)+1))/max(1,len(rows))
    parts=[_svg_text(width/2,30,title,18,"middle","bold")]
    for i in range(5):
        v=round(maxv*i/4); y=top+ph-(v/maxv)*ph
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#e2e8f0"/>')
        parts.append(_svg_text(left-8,y+4,v,11,"end"))
    for i,row in enumerate(rows):
        x=left+gap+i*(bw+gap)
        v=int(row.get("count",0) or 0)
        bh=(v/maxv)*ph; y=top+ph-bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" fill="#475569"/>')
        parts.append(_svg_text(x+bw/2,y-6,v,11,"middle"))
        parts.append(_svg_text(x+bw/2,height-bottom+25,row.get("name",""),10,"middle",rotate=-20))
    return _svg_wrap("\n".join(parts),width,height,title)


CHART_RENDERERS: dict[str, Callable[[dict[str, Any]], bytes]] = {
    "daily": _render_daily_chart,
    "realms": _render_realm_chart,
    "activity": _render_activity_chart,
}


# ---------------------------- XLSX (OOXML) ----------------------------

def _excel_col(n: int) -> str:
    out=""
    while n:
        n,rem=divmod(n-1,26); out=chr(65+rem)+out
    return out


def _cell_xml(ref: str, value: Any, style: int = 0) -> str:
    if value is None:
        value=""
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b" s="{style}"><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int,float)) and not isinstance(value,bool):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    txt=xml_escape(str(value))
    return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{txt}</t></is></c>'


def _sheet_xml(headers: list[str], rows: list[list[Any]]) -> str:
    all_rows=[headers]+rows
    xml_rows=[]
    for ri,row in enumerate(all_rows,1):
        cells=[]
        for ci,val in enumerate(row,1):
            cells.append(_cell_xml(f"{_excel_col(ci)}{ri}",val,1 if ri==1 else 0))
        xml_rows.append(f'<row r="{ri}">{"".join(cells)}</row>')
    last_col=_excel_col(max(1,len(headers)))
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<dimension ref="A1:{last_col}{max(1,len(all_rows))}"/>
<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
<sheetFormatPr defaultRowHeight="15"/>
<sheetData>{''.join(xml_rows)}</sheetData>
<autoFilter ref="A1:{last_col}{max(1,len(all_rows))}"/>
</worksheet>'''


def _rows_from_dicts(rows: list[dict[str, Any]], columns: list[tuple[str,str]]) -> tuple[list[str], list[list[Any]]]:
    return [label for _,label in columns], [[r.get(key,"") for key,_ in columns] for r in rows]


def _build_xlsx_sync(payload: dict[str, Any], players: list[dict[str, Any]]) -> bytes:
    summary=payload["summary"]; window=payload["window"]
    sheets: list[tuple[str,list[str],list[list[Any]]]]=[]
    sheets.append(("Tổng quan",["Chỉ số","Giá trị"],[
        ["Khoảng báo cáo",f"{window['start']} - {window['end']}"],
        ["Tổng người chơi",summary["total_players"]],["Người chơi mới",summary["new_players"]],
        ["Online 24h",summary["active_24h"]],["VIP",summary["vip_players"]],
        ["PvE",summary["pve_battles"]],["PvP hoàn tất",summary["pvp_battles"]],
        ["Luyện Đan",summary["alchemy_attempts"]],["Luyện Khí",summary["forging_attempts"]],
        ["Tổng Tu Vi tích lũy",summary["lifetime_cultivation"]],["Tạo lúc",window["generated_at"]],
    ]))
    specs=[
        ("Theo ngày",payload.get("daily") or [],[("date","Ngày"),("new_players","Người chơi mới"),("pve","PvE"),("pvp","PvP"),("alchemy","Luyện Đan"),("forging","Luyện Khí")]),
        ("Cảnh giới",payload.get("realms") or [],[("realm","Cảnh giới"),("count","Số người chơi"),("realm_order","Thứ tự")]),
        ("Hoạt động",payload.get("activity") or [],[("name","Hoạt động"),("count","Số lượt")]),
        ("Top người chơi",payload.get("top_players") or [],[("user_id","UID"),("ten","Đạo hiệu"),("username","Tài khoản"),("realm","Cảnh giới"),("stage","Tầng"),("cultivation_exp","EXP hiện tại"),("lifetime_cultivation","Tổng Tu Vi"),("linh_thach","Linh Thạch")]),
    ]
    for name,rows,cols in specs:
        h,r=_rows_from_dicts(rows,cols); sheets.append((name,h,r))
    player_cols=[("UID","UID"),("Tai_khoan","Tài khoản"),("Dao_hieu","Đạo hiệu"),("Canh_gioi","Cảnh giới"),("Tang","Tầng"),("EXP_hien_tai","EXP hiện tại"),("Tong_tu_vi","Tổng Tu Vi"),("Linh_thach","Linh Thạch"),("VIP","VIP"),("Trang_thai","Trạng thái"),("Last_online","Last online")]
    normalized=[]
    for p in players:
        q=dict(p)
        try:
            ts=int(q.get("Last_online") or 0)
            q["Last_online"]=datetime.fromtimestamp(ts,tz=LOCAL_TZ).strftime("%d/%m/%Y %H:%M") if ts>0 else ""
        except Exception: q["Last_online"]=""
        normalized.append(q)
    h,r=_rows_from_dicts(normalized,player_cols); sheets.append(("Danh sách người chơi",h,r))

    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as z:
        content_types=['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">','<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>','<Default Extension="xml" ContentType="application/xml"/>','<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>','<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
        for i in range(1,len(sheets)+1): content_types.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        content_types.append('</Types>'); z.writestr('[Content_Types].xml',''.join(content_types))
        z.writestr('_rels/.rels','<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        wb_sheets=[]; rels=[]
        for i,(name,headers,rows) in enumerate(sheets,1):
            safe_name=xml_escape(name[:31]); wb_sheets.append(f'<sheet name="{safe_name}" sheetId="{i}" r:id="rId{i}"/>'); rels.append(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'); z.writestr(f'xl/worksheets/sheet{i}.xml',_sheet_xml(headers,rows))
        style_rid=len(sheets)+1
        rels.append(f'<Relationship Id="rId{style_rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
        z.writestr('xl/workbook.xml',f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{"".join(wb_sheets)}</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(rels)}</Relationships>')
        z.writestr('xl/styles.xml','''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF1F4E78"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>''')
    return output.getvalue()


# ---------------------------- PRINT HTML ----------------------------

def _data_uri_svg(svg_bytes: bytes) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")


def _fmt_num(v: Any) -> str:
    try: return f"{int(v or 0):,}".replace(",", ".")
    except Exception: return html.escape(str(v or ""))


def _render_print_html_sync(payload: dict[str, Any], daily_svg: bytes, realm_svg: bytes) -> str:
    p=payload; s=p["summary"]; w=p["window"]
    top_rows="".join(f"<tr><td>{int(x.get('user_id',0))}</td><td>{html.escape(str(x.get('ten','')))}</td><td>{html.escape(str(x.get('username','')))}</td><td>{html.escape(str(x.get('realm','')))}</td><td>{int(x.get('stage',0) or 0)}</td><td class='right'>{_fmt_num(x.get('cultivation_exp'))}</td><td class='right'>{_fmt_num(x.get('lifetime_cultivation'))}</td></tr>" for x in p.get("top_players",[]))
    daily_rows="".join(f"<tr><td>{html.escape(str(x.get('date','')))}</td><td>{_fmt_num(x.get('new_players'))}</td><td>{_fmt_num(x.get('pve'))}</td><td>{_fmt_num(x.get('pvp'))}</td><td>{_fmt_num(x.get('alchemy'))}</td><td>{_fmt_num(x.get('forging'))}</td></tr>" for x in p.get("daily",[]))
    boxes=[("Tổng người chơi",s["total_players"]),("Người chơi mới",s["new_players"]),("Online 24h",s["active_24h"]),("VIP",s["vip_players"]),("PvE",s["pve_battles"]),("PvP",s["pvp_battles"]),("Luyện Đan",s["alchemy_attempts"]),("Luyện Khí",s["forging_attempts"])]
    box_html="".join(f"<div class='box'>{html.escape(k)}<b>{_fmt_num(v)}</b></div>" for k,v in boxes)
    return f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Báo cáo Trường Sinh Quyết</title><style>body{{font-family:Arial,sans-serif;color:#1f2937;margin:28px;line-height:1.45}}h1,h2{{margin:0 0 10px}}.muted{{color:#64748b}}.summary{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0}}.box{{border:1px solid #cbd5e1;border-radius:8px;padding:10px}}.box b{{display:block;font-size:20px;margin-top:4px}}.charts{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}.charts img{{width:100%;border:1px solid #e2e8f0;border-radius:8px}}table{{width:100%;border-collapse:collapse;margin:12px 0 22px;font-size:12px}}th,td{{border:1px solid #cbd5e1;padding:6px;text-align:left}}th{{background:#e2e8f0}}.right{{text-align:right}}@media print{{body{{margin:10mm}}.no-print{{display:none}}.charts{{break-inside:avoid}}tr{{break-inside:avoid}}}}</style></head><body><div class="no-print" style="margin-bottom:16px"><button onclick="window.print()">In / Lưu PDF</button></div><h1>BÁO CÁO QUẢN TRỊ TRƯỜNG SINH QUYẾT</h1><div class="muted">Kỳ báo cáo: {html.escape(w['start'])} - {html.escape(w['end'])} · Tạo lúc {html.escape(w['generated_at'])}</div><div class="summary">{box_html}</div><div class="charts"><img src="{_data_uri_svg(daily_svg)}" alt="Hoạt động theo ngày"><img src="{_data_uri_svg(realm_svg)}" alt="Phân bố cảnh giới"></div><h2 style="margin-top:24px">Top người chơi</h2><table><thead><tr><th>UID</th><th>Đạo hiệu</th><th>Tài khoản</th><th>Cảnh giới</th><th>Tầng</th><th>EXP</th><th>Tổng Tu Vi</th></tr></thead><tbody>{top_rows}</tbody></table><h2>Hoạt động theo ngày</h2><table><thead><tr><th>Ngày</th><th>Người chơi mới</th><th>PvE</th><th>PvP</th><th>Luyện Đan</th><th>Luyện Khí</th></tr></thead><tbody>{daily_rows}</tbody></table></body></html>'''


REPORT_SERVICE = AdminReportService()

async def admin_report_payload(db, days: int = 30) -> dict[str, Any]:
    return await REPORT_SERVICE.build(db, days)

async def admin_report_excel(db, days: int = 30) -> tuple[bytes, str]:
    return await REPORT_SERVICE.export_excel(db, days)

async def admin_report_chart(db, kind: str, days: int = 30) -> bytes:
    return await REPORT_SERVICE.chart_svg(db, kind, days)

async def admin_report_print_html(db, days: int = 30) -> str:
    return await REPORT_SERVICE.printable_html(db, days)
