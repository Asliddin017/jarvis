"""
Prices JARVIS was told at the checkout, waiting for the owner.

When a product is not in Excel, the shopkeeper says its price ("12 ming") for
the receipt. That price is also remembered here, in magazin/yangi-narxlar.json,
across receipts, conversations and restarts. While edit mode is open the owner's
phone and the PC window list what was remembered; SAQLASH there writes it to the
price table, and from then on JARVIS knows it.

A remembered price is NOT used for anything before that. The price was spoken at
the counter, where customers speak too, so JARVIS goes on asking until the owner
has saved it.

Only the price of one kilo, litre or piece is remembered. "15 minglik" says what
the customer spent, not what a kilo costs.

Rows are taken when a receipt is closed or cancelled, not at the moment the price
is said: by then a misheard name or price has been corrected or removed.

An entry never changes under its id. A new price for the same product gets a new
id, so SAQLASH can only save exactly what the owner saw on the screen.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime
from pathlib import Path

from core import dokon_edit

FILE_NAME = "yangi-narxlar.json"
UNITS = ("dona", "kg", "litr")

_lock = threading.RLock()

# How the price table writes "the price is for one of these": SHAKAR 1kg
_SUFFIX = {"kg": " 1kg", "litr": " 1 litr"}
_WEIGHT_RE = {
    "kg": re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:kg|кг|kilo\w*|кило\w*|gr\w*|гр\w*)(?!\w)", re.IGNORECASE),
    "litr": re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:l|л|litr\w*|литр\w*)(?!\w)", re.IGNORECASE),
}


def _dn():
    from plugins import dokon_narx
    return dokon_narx


def _path() -> Path:
    return _dn()._folder() / FILE_NAME


def _bare(name: str, unit: str) -> str:
    """The name without a weight left in it: "kartoshka 2 kilo" -> "kartoshka"."""
    name = " ".join(str(name).split()).lstrip("=+-@ ")     # "=..." is a formula to Excel
    if unit in _WEIGHT_RE:
        name = " ".join(_WEIGHT_RE[unit].sub(" ", name).split()) or name
    return name


def table_name(name: str, unit: str) -> str:
    """The name as it goes into Excel. "1kg" in it is what makes the product a
    weighed one: without it "2 kilo kartoshka" would be refused next time."""
    name = _bare(name, unit)
    return name[:1].upper() + name[1:] + _SUFFIX.get(unit, "")


# ── The file ─────────────────────────────────────────────────────────────────

def _read() -> list[dict]:
    p = _path()
    try:
        data = json.loads(p.read_text("utf-8"))
        return [{"id": str(e["id"]), "name": str(e["name"]), "price": int(e["price"]),
                 "unit": e["unit"] if e["unit"] in UNITS else "dona",
                 "when": str(e.get("when", ""))} for e in data]
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError) as e:
        # Unreadable: put it aside, so that the next write does not destroy it.
        print(f"[Yangi narxlar] {p.name} is damaged: {e}")
        os.replace(p, p.with_suffix(".buzilgan.json"))
        return []


def _write(entries: list[dict]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, p)


# ── Remembering ──────────────────────────────────────────────────────────────

def remember(rows: list[dict]) -> int:
    """Take the unlisted, priced rows of a receipt (dokon_chek.snapshot()["lines"]).
    Returns how many were new or had a new price."""
    rows = [r for r in rows if not r["listed"] and r["price"] and not r["choices"]]
    if not rows:
        return 0
    from plugins import dokon_chek as tool
    dn = _dn()
    items = dn.load_items(dn._folder())
    changed = 0
    with _lock:
        entries = _read()
        for r in rows:
            # Goods sold by a sum are weighed goods, also when no unit was said.
            unit = "kg" if r["amount"] is not None and r["unit"] == "dona" else r["unit"]
            name = _bare(r["name"], unit)
            key = dn._loose(name)
            # A name that fits the price table would only make that product
            # ambiguous ("kola" beside every other cola).
            if not key or tool.find(name, items):
                continue
            old = next((e for e in entries if dn._loose(e["name"]) == key), None)
            if old and (old["price"], old["unit"]) == (r["price"], unit):
                continue
            if old:
                entries.remove(old)
            entries.append({"id": secrets.token_hex(8), "name": name, "price": int(r["price"]),
                            "unit": unit, "when": datetime.now().strftime("%Y-%m-%d %H:%M")})
            changed += 1
        if changed:
            _write(entries)
    if changed and dokon_edit.is_open():
        dokon_edit._notify({"type": "edit_new"})
    return changed


# ── Edit mode: the owner's phone and the PC window ───────────────────────────

def _in_table() -> set[str]:
    dn = _dn()
    return {it.key for it in dn.load_items(dn._folder())}


def waiting() -> list[dict]:
    """What is still to be saved. An entry that has reached Excel some other way
    (typed by hand, added by voice) is dropped."""
    dn = _dn()
    with _lock:
        entries, have = _read(), _in_table()
        left = [e for e in entries
                if not have & {dn._loose(table_name(e["name"], u)) for u in UNITS}]
        if len(left) != len(entries):
            _write(left)
        return left


def _closed() -> dict:
    return {"ok": False, "text": "Tahrir rejimi yopilgan — hech narsa saqlanmadi."}


_STALE = {"ok": False, "text": "Ro'yxat shu orada o'zgardi — qaytadan ko'rib, saqlang."}


def save(picked: list[dict]) -> dict:
    """SAQLASH: write the entries the owner saw, [{"id", "unit"}], to Excel in one
    go: all of them or none. Returns {"ok", "text"}."""
    from plugins import dokon_tahrir as dt
    dn = _dn()
    with _lock:
        if not dokon_edit.is_open():
            return _closed()
        entries = {e["id"]: e for e in waiting()}
        goods: dict[str, tuple[str, int]] = {}
        ids = {str(p.get("id", "")) for p in picked}
        if not ids or not ids <= entries.keys():
            return dict(_STALE)
        for p in picked:
            e = entries[str(p["id"])]
            unit = p.get("unit") if p.get("unit") in UNITS else e["unit"]
            name = table_name(e["name"], unit)
            if goods.setdefault(dn._loose(name), (name, e["price"])) != (name, e["price"]):
                return {"ok": False, "text": f"{name} ro'yxatda ikki marta, narxi har xil. "
                                             "Keraksizini o'chiring. Hech narsa saqlanmadi."}
        try:
            dt.append_many(dn._folder() / dt.TABLE_NAME, list(goods.values()))
        except Exception as e:
            result = {"ok": False, "text": f"Saqlanmadi: {e}"}
        else:
            _write([e for i, e in entries.items() if i not in ids])
            result = {"ok": True, "text": "Excel'ga yozildi: " + "; ".join(
                f"{n} — {dn._fmt_price(p)}" for n, p in goods.values())}
    dokon_edit._notify({"type": "edit_result", **result})
    return result


def forget(entry_id: str) -> dict:
    """Drop one remembered price (misheard). Excel is not touched."""
    with _lock:
        if not dokon_edit.is_open():
            return _closed()
        entries = _read()
        left = [e for e in entries if e["id"] != entry_id]
        if len(left) == len(entries):
            return dict(_STALE)
        _write(left)
    return {"ok": True, "text": "O'chirildi."}
