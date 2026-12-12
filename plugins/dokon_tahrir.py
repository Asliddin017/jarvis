"""
Do'kon tahriri — change a price or add a product in magazin/narxlar.xlsx.

Works ONLY while the owner has opened edit mode with a TAHRIR button, on their
phone or in the PC window (core/dokon_edit.py). Even then this tool writes nothing
by itself: it proposes the change, both show it, and only a press on Tasdiqlash runs
the write. A customer talking to the microphone can therefore never change a
price.

Every write: refused while Excel has the file open (~$ lock file); the target
row is re-checked to still hold the same product; the old file is copied to
magazin/zaxira/ (newest 50 kept); the new file is saved to a temp file and
swapped in; one line goes to magazin/jurnal.csv.

New products go to the YANGI group at the bottom of the table.
"""
from __future__ import annotations

import csv
import os
import shutil
from datetime import datetime
from pathlib import Path

from core import dokon_edit
from plugins import dokon_narx as dn

PLUGIN = {
    "name": "dokon_tahrir",
    "description": (
        "Changes the price of a product, or adds a new product, in the shop's "
        "price table. Works ONLY while the owner has opened edit mode with the "
        "TAHRIR button (phone or PC window); otherwise it refuses. It never saves "
        "by itself: it shows the change under TAHRIR, and only a press on "
        "Tasdiqlash there saves it. amal='narx' changes a price (tovar, narx); amal='qoshish' "
        "adds a new product (tovar, narx, optional bolim). Use the product name "
        "as the price list writes it."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "amal": {"type": "STRING",
                     "description": "'narx' = change a price, 'qoshish' = add a new product."},
            "tovar": {"type": "STRING",
                      "description": "Product name, e.g. 'Кола(1.5)', 'Fanta 1 litr'."},
            "narx": {"type": "NUMBER",
                     "description": "The new price in so'm, a whole number, e.g. 17000."},
            "bolim": {"type": "STRING",
                      "description": "Optional section for a new product, e.g. 'Баклашка'."},
        },
        "required": ["amal", "tovar", "narx"],
    },
}

TABLE_NAME = "narxlar.xlsx"
_KEEP_BACKUPS = 50
_MIN_PRICE, _MAX_PRICE = 100, 100_000_000
_write_lock = dokon_edit.write_lock


class EditError(Exception):
    """A write that was refused; the message is for the user (Uzbek)."""


# ── Writing ──────────────────────────────────────────────────────────────────

def _columns(ws) -> dict[str, int]:
    """1-based column of each header (g, b, t, n)."""
    head = {dn._head_key(c.value): c.column for c in ws[1] if dn._text(c.value)}
    cols = {k: head.get(dn._head_key(h)) for k, h in zip("gbtn", dn.HEADERS)}
    if not cols["t"] or not cols["n"]:
        raise EditError("Jadvalda 'Tovar' yoki 'Narx' ustuni topilmadi.")
    return cols  # type: ignore[return-value]


def _check_closed(path: Path) -> None:
    # Excel and WPS leave "~$narxlar.xlsx", LibreOffice ".~lock.narxlar.xlsx#".
    locks = (path.with_name("~$" + path.name), path.with_name(f".~lock.{path.name}#"))
    if any(p.exists() for p in locks):
        raise EditError("Narxlar fayli ochiq (Excel yoki boshqa dasturda) — avval "
                        "uni yoping, keyin qayta urinib ko'ring.")


def _backup(path: Path) -> None:
    folder = path.parent / "zaxira"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    shutil.copy2(path, folder / f"{path.stem}-{stamp}{path.suffix}")
    old = sorted(folder.glob(f"{path.stem}-*{path.suffix}"))
    for extra in old[:-_KEEP_BACKUPS] if len(old) > _KEEP_BACKUPS else []:
        try:
            extra.unlink()
        except OSError:
            pass


def _save(wb, path: Path) -> None:
    tmp = path.with_name(path.stem + ".saqlanmoqda" + path.suffix)
    try:
        wb.save(tmp)
        os.replace(tmp, path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise EditError("Narxlar faylini saqlab bo'lmadi — u Excel'da ochiq bo'lishi mumkin, yoping.")


def _journal(path: Path, action: str, name: str, old, new) -> None:
    j = path.parent / "jurnal.csv"
    first = not j.exists()
    with open(j, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if first:
            w.writerow(["vaqt", "amal", "tovar", "eski narx", "yangi narx"])
        w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), action, name,
                    "" if old is None else old, new])


def set_price(path: Path, row: int, expect_name: str, new_price: int) -> int | None:
    """Set the price on `row`, which must still hold `expect_name`.
    Returns the old price. Raises EditError."""
    import openpyxl
    with _write_lock:
        _check_closed(path)
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
        cols = _columns(ws)
        if row < 2 or dn._text(ws.cell(row, cols["t"]).value) != expect_name:
            raise EditError("Narxlar fayli shu orada o'zgargan — tovarni qaytadan so'rang.")
        cell = ws.cell(row, cols["n"])
        old = dn._as_price(cell.value)
        _backup(path)
        cell.value = int(new_price)
        cell.number_format = "#,##0"
        _save(wb, path)
        _journal(path, "narx", expect_name, old, int(new_price))
        return old


def append_new(path: Path, name: str, price: int, section: str = "") -> int:
    """Add a product to the YANGI group at the bottom. Returns its row."""
    return append_many(path, [(name, price)], section)


def append_many(path: Path, goods: list[tuple[str, int]], section: str = "") -> int:
    """Add products (name, price) to the YANGI group in one write: all or none.
    Returns the last row."""
    import openpyxl
    from openpyxl.utils import get_column_letter
    with _write_lock:
        _check_closed(path)
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
        cols = _columns(ws)
        last = 1
        for r in range(ws.max_row, 1, -1):
            if any(dn._text(c.value) for c in ws[r]):
                last = r
                break
        row = last
        for name, price in goods:
            row += 1
            if cols["g"]:
                ws.cell(row, cols["g"]).value = dn.NEW_GROUP
            if cols["b"] and section:
                ws.cell(row, cols["b"]).value = section
            ws.cell(row, cols["t"]).value = name
            cell = ws.cell(row, cols["n"])
            cell.value = int(price)
            cell.number_format = "#,##0"
        if ws.auto_filter.ref:
            ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{row}"
        _backup(path)
        _save(wb, path)
        for name, price in goods:
            _journal(path, "qoshish", name, None, int(price))
        return row


# ── The tool ─────────────────────────────────────────────────────────────────

def _price(v) -> int | None:
    try:
        n = int(round(float(str(v).replace(" ", "").replace(",", "."))))
    except (TypeError, ValueError):
        return None
    return n if _MIN_PRICE <= n <= _MAX_PRICE else None


def _fmt(p) -> str:
    return dn._fmt_price(p) or "narxsiz"


_BUSY = ("Oldingi o'zgarish hali TAHRIR'da javob kutmoqda. Egasi uni ekranda "
         "tasdiqlashi yoki bekor qilishi kerak, keyin qayta so'rang. Hech narsa "
         "o'zgarmadi.")

_ASK_OWNER = ("TAHRIR'ga tasdiqlash uchun yuborildi: {text}. Egasi ekranda "
              "Tasdiqlash tugmasini bosmaguncha hech narsa saqlanmaydi — "
              "foydalanuvchiga shuni ayting, 'saqlandi' demang.")


def _log(player, text: str) -> None:
    if player:
        try:
            player.write_log(f"Do'kon tahriri: {text}")
        except Exception:
            pass


def _change_price(table: Path, tovar: str, price: int, player) -> str:
    items = [it for it in dn.load_items(table.parent) if it.row]
    key = dn._loose(tovar)
    exact = [it for it in items if it.key == key]
    if len(exact) == 1:
        target = exact[0]
    else:
        hits = [it for _, it in dn.search(tovar, items)]
        if not hits:
            return f"'{tovar}' narxlar ro'yxatida topilmadi. Hech narsa o'zgarmadi."
        if len(hits) > 1:
            names = "; ".join(f"{it.name} ({_fmt(it.price)})" for it in hits[:8])
            return (f"Bir nechta tovar mos keldi: {names}. Qaysi birining narxini "
                    "o'zgartirish kerakligini foydalanuvchidan so'rang, keyin aniq "
                    "nom bilan qayta chaqiring.")
        target = hits[0]
    if target.price is None:
        return (f"'{target.name}' — izoh qatori, alohida narxi yo'q. Uni Excel'da "
                "qo'lda o'zgartirish kerak.")
    if target.price == price:
        return f"{target.name} narxi allaqachon {_fmt(price)}. Hech narsa o'zgarmadi."
    text = f"{target.name}: {_fmt(target.price)} → {_fmt(price)}"
    if price >= target.price * 3 or price * 3 <= target.price:
        text += " (DIQQAT: narx keskin o'zgaradi)"
    name, row = target.name, target.row

    def apply() -> str:
        old = set_price(table, row, name, price)
        return f"Saqlandi: {name}: {_fmt(old)} → {_fmt(price)}"

    if dokon_edit.propose("narx", text, apply) is None:
        return _BUSY if dokon_edit.is_open() else "Tahrir rejimi yopildi. Hech narsa o'zgarmadi."
    _log(player, text)
    return _ASK_OWNER.format(text=text)


def _add(table: Path, tovar: str, price: int, section: str, player) -> str:
    name = " ".join(tovar.split())
    if len(name) < 2:
        return "Yangi tovarning nomi juda qisqa. Hech narsa qo'shilmadi."
    key = dn._loose(name)
    same = [it for it in dn.load_items(table.parent) if it.key == key]
    if same:
        it = same[0]
        return (f"'{it.name}' ro'yxatda allaqachon bor ({_fmt(it.price)}). Qo'shilmadi. "
                "Narxini o'zgartirishni xohlasa, amal='narx' bilan chaqiring.")
    text = f"Yangi tovar: {name} — {_fmt(price)}" + (f" [{section}]" if section else "")

    def apply() -> str:
        append_new(table, name, price, section)
        return f"Qo'shildi: {name} — {_fmt(price)} (YANGI bo'limiga)"

    if dokon_edit.propose("qoshish", text, apply) is None:
        return _BUSY if dokon_edit.is_open() else "Tahrir rejimi yopildi. Hech narsa o'zgarmadi."
    _log(player, text)
    return _ASK_OWNER.format(text=text)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        if not dokon_edit.is_open():
            return ("Tahrir rejimi yopiq. Narxni o'zgartirish yoki tovar qo'shish "
                    "uchun telefonda yoki kompyuter oynasida TAHRIR tugmasini bosish kerak. "
                    "Hech narsa o'zgarmadi.")
        amal = str(p.get("amal") or "").strip().lower()
        tovar = str(p.get("tovar") or "").strip()
        price = _price(p.get("narx"))
        if not tovar:
            return "Qaysi tovar? Nomini ayting."
        if price is None:
            return (f"Narx noto'g'ri: {p.get('narx')!r}. {_MIN_PRICE} dan "
                    f"{_MAX_PRICE:,} so'mgacha butun son bo'lishi kerak.".replace(",", " "))
        table = dn._folder() / TABLE_NAME
        if not table.exists():
            return f"Narxlar jadvali topilmadi: {table}. Hech narsa o'zgarmadi."
        if amal in ("narx", "price", "ozgartir"):
            return _change_price(table, tovar, price, player)
        if amal in ("qoshish", "add", "yangi"):
            return _add(table, tovar, price, str(p.get("bolim") or "").strip(), player)
        return "amal 'narx' yoki 'qoshish' bo'lishi kerak."
    except Exception as e:
        return f"Tahrir xatosi: {e}. Hech narsa o'zgarmadi."
