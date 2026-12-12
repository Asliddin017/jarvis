"""
The shop's checkout: one receipt being put together, then closed.

Opened by voice: goods named for buying open it (plugins/dokon_chek; there is no
button, at the owner's wish). The voice tool, the panel (gui/chek_panel) and the phone page
(dashboard/shop_phone) all change the one receipt through the functions here, and
every sum is worked out here — never by the language model.

A row is worth `amount` when it was sold by a sum ("10 minglik"), otherwise
`price` x `qty`. A row with neither is UNRESOLVED (red on screen): the product
is not in the price list, or several products match. A receipt with an
unresolved row cannot be closed, so nothing leaves the shop uncounted.

A listed product is never sold below its Excel price, however it is worded.
Only `loose` goods (weighed: sausage, sugar, sweets) can be sold by a sum or a
part of a kilo; everything else goes in whole pieces. set_qty, set_amount and
choose enforce this here, for the voice and the screen alike.

One instance per process (a plain module) shared by the tool's worker thread
and the Qt thread, hence the lock. The listener gets a snapshot (plain dicts)
after every change and is called outside the lock.
"""
from __future__ import annotations

import html
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Callable

MIN_PRICE, MAX_PRICE = 100, 100_000_000
MAX_QTY = 10_000

CLOSED, OPEN, DONE = "closed", "open", "done"


class ChekError(Exception):
    """A change that was refused; the message is for the user (Uzbek)."""


@dataclass
class Line:
    name: str
    qty: float = 1
    unit: str = "dona"                 # dona | kg | litr
    price: int | None = None           # so'm for one unit
    amount: int | None = None          # sold by a sum, whatever the quantity
    listed: bool = False               # the price came from the price table
    loose: bool = False                # listed and weighed: may be divided
    choices: list[dict] = field(default_factory=list)   # {name, price, where, loose}
    screen_only: bool = False          # its price may be typed, not spoken
    note: str = ""
    said: str = ""                     # the name as it was spoken
    id: int = 0

    @property
    def total(self) -> int | None:
        if self.amount is not None:
            return self.amount
        if self.price is None:
            return None
        return int((Decimal(str(self.qty)) * self.price).quantize(
            Decimal(1), rounding=ROUND_HALF_UP))


_lock = threading.RLock()
_state = CLOSED
_lines: list[Line] = []
_next_id = 1
_no: int | None = None
_when: datetime | None = None
_file: Path | None = None
_error = ""
_listener: Callable[[dict], None] | None = None
_touched = 0.0                     # time.monotonic() of the last change


# ── Wording ──────────────────────────────────────────────────────────────────

def fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def fmt_qty(q: float) -> str:
    return f"{q:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def describe(line: Line) -> str:
    """The middle of a receipt row: "2 x 15 000", "0,3 kg x 60 000", "10 000 so'mlik".
    Sold by a sum with a known price, it also says how much to weigh out:
    "15 000 so'mlik (1,25 kg x 12 000)"."""
    if line.amount is not None:
        out = f"{fmt(line.amount)} so'mlik"
        if line.price:
            q = round(line.amount / line.price, 3)
            unit = line.unit if line.unit != "dona" else ("" if q == int(q) else "kg")
            about = "" if round(q * line.price) == line.amount else "≈"
            out += f" ({about}{fmt_qty(q)}{' ' + unit if unit else ''} x {fmt(line.price)})"
        return out
    unit = "" if line.unit == "dona" else f" {line.unit}"
    price = "?" if line.price is None else fmt(line.price)
    return f"{fmt_qty(line.qty)}{unit} x {price}"


# ── Packs and weights ────────────────────────────────────────────────────────

_SIZE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(kg|кг|gr|гр|g|г|ml|мл|litr|литр|l|л)(?![a-zа-яё])", re.IGNORECASE)
_SIZE_UNIT = {"kg": ("kg", 1), "кг": ("kg", 1), "gr": ("kg", .001), "гр": ("kg", .001),
              "g": ("kg", .001), "г": ("kg", .001), "ml": ("litr", .001),
              "мл": ("litr", .001), "litr": ("litr", 1), "литр": ("litr", 1),
              "l": ("litr", 1), "л": ("litr", 1)}


def fit_quantity(name: str, qty: float, unit: str, loose: bool) -> tuple[float, str] | None:
    """What `qty unit` means for the listed product `name`, whose price is for
    the size written in its name. None when it cannot be sold that way.

        "SHAKAR 1kg",   0.5 kg  -> 0.5 kg      loose, priced per kilo
        "Докторская",   0.3 kg  -> 0.3 kg      loose
        "Котлет(500гр)" 0.5 kg  -> 1 dona      that is the pack itself
        "Котлет(500гр)" 0.3 kg  -> None        a pack is not cut
        "SKICKERS",     0.1     -> None        neither is a bar
    """
    whole = abs(qty - round(qty)) < 1e-9 and qty >= 1
    if unit == "dona":
        return (qty, unit) if whole or loose else None
    if loose:
        return (qty, unit) if unit == "kg" else None
    m = _SIZE_RE.search(name)
    if m:
        kind, k = _SIZE_UNIT[m.group(2).lower()]
        size = float(m.group(1).replace(",", ".")) * k
        if kind != unit:
            return None
        if abs(size - qty) < 1e-9:
            return 1, "dona"
        return (qty, "dona") if abs(size - 1) < 1e-9 and whole else None
    if unit == "litr":
        # "Кола(1.5)": a bare number is the bottle size
        sizes = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", name)]
        return (1, "dona") if any(abs(s - qty) < 1e-9 for s in sizes) else None
    return None


def mostly_loose(flags: list[bool]) -> bool:
    """May an unclear name be sold by a sum? "15 minglik kolbasa" yes: sausage is
    weighed, though two kinds go by the piece. "Ming so'mlik shokolad" no."""
    return sum(flags) * 2 > len(flags)


# ── Reading ──────────────────────────────────────────────────────────────────

def set_listener(fn: Callable[[dict], None] | None) -> None:
    global _listener
    _listener = fn


def is_open() -> bool:
    return _state == OPEN


def snapshot() -> dict:
    with _lock:
        rows = [{
            "n": i, "id": x.id, "name": x.name, "qty": x.qty, "unit": x.unit,
            "price": x.price, "amount": x.amount, "listed": x.listed,
            "loose": x.loose, "screen_only": x.screen_only,
            "choices": [dict(c) for c in x.choices], "note": x.note or ("" if x.total is not None else "narxini ayting"),
            "said": x.said or x.name, "desc": describe(x), "total": x.total,
        } for i, x in enumerate(_lines, 1)]
        return {
            "state": _state, "no": _no, "when": _when, "lines": rows,
            "total": sum(r["total"] or 0 for r in rows),
            "unresolved": [r["n"] for r in rows if r["total"] is None],
            "file": str(_file) if _file else "", "error": _error,
        }


def idle() -> float:
    """Seconds since the receipt last changed."""
    return time.monotonic() - _touched


def _changed() -> dict:
    global _touched
    _touched = time.monotonic()
    snap, fn = snapshot(), _listener
    if fn is not None:
        try:
            fn(snap)
        except Exception as e:
            print(f"[Chek] listener failed: {e}")
    return snap


# ── Changing ─────────────────────────────────────────────────────────────────

def _need_open() -> None:
    if _state != OPEN:
        raise ChekError("Ochiq chek yo'q — tovarlarni ayting.")


def _find(line_id: int) -> Line:
    for x in _lines:
        if x.id == line_id:
            return x
    raise ChekError("Bunday qator yo'q.")


def check_price(v) -> int:
    try:
        n = int(round(float(str(v).replace(" ", "").replace(" ", "").replace(",", "."))))
    except (TypeError, ValueError, OverflowError):
        raise ChekError(f"Narx tushunarsiz: {v}") from None
    if not MIN_PRICE <= n <= MAX_PRICE:
        raise ChekError(f"Narx noto'g'ri: {fmt(n)}. {fmt(MIN_PRICE)} so'mdan kam "
                        "yoki juda katta bo'lmasin.")
    return n


def check_qty(v) -> float:
    try:
        q = round(float(str(v).strip().replace(" ", "").replace(",", ".")), 3)
    except (TypeError, ValueError, OverflowError):
        raise ChekError(f"Miqdor tushunarsiz: {v}") from None
    if not 0 < q <= MAX_QTY:          # also refuses nan and inf
        raise ChekError(f"Miqdor noto'g'ri: {v}")
    return q


def start() -> dict:
    """A new empty receipt. Pressed while one is open, it keeps that one."""
    global _state, _lines, _no, _when, _file, _error
    with _lock:
        if _state != OPEN:
            _state, _lines = OPEN, []
            _no = _when = _file = None
            _error = ""
    return _changed()


def _remember(rows: list[dict]) -> None:
    """Keep the prices said for unlisted goods for the owner (core/dokon_yangi).
    Never in the way of the receipt itself."""
    try:
        from core import dokon_yangi
        dokon_yangi.remember(rows)
    except Exception as e:
        print(f"[Chek] prices not remembered: {e}")


def cancel() -> dict:
    """Close the panel; an unfinished receipt is dropped, a finished one is on disk."""
    global _state, _lines, _no, _when, _file, _error
    with _lock:
        rows = snapshot()["lines"] if _state == OPEN else []
        _state, _lines = CLOSED, []
        _no = _when = _file = None
        _error = ""
    _remember(rows)
    return _changed()


def reopen() -> dict:
    """Correct a finished receipt: same number, same file."""
    global _state
    with _lock:
        if _state != DONE:
            raise ChekError("Tuzatadigan tayyor chek yo'q.")
        _state = OPEN
    return _changed()


def add(lines: list[Line]) -> list[int]:
    """Append rows; returns their ids."""
    global _next_id
    with _lock:
        _need_open()
        for x in lines:
            x.id = _next_id
            _next_id += 1
            _lines.append(x)
        ids = [x.id for x in lines]
    _changed()
    return ids


def replace(line_id: int, new: Line) -> None:
    with _lock:
        _need_open()
        i = _lines.index(_find(line_id))
        new.id = line_id
        _lines[i] = new
    _changed()


def remove(line_id: int) -> str:
    with _lock:
        _need_open()
        x = _find(line_id)
        _lines.remove(x)
    _changed()
    return x.name


def set_qty(line_id: int, qty, unit: str | None = None) -> None:
    q = check_qty(qty)
    with _lock:
        _need_open()
        x = _find(line_id)
        unit = unit or x.unit
        if x.listed:
            fitted = fit_quantity(x.name, q, unit, x.loose)
            if fitted is None:
                raise ChekError(f"{x.name} butun donalab sotiladi — nechta dona?")
            q, unit = fitted
        x.qty, x.unit, x.amount = q, unit, None
    _changed()


def set_amount(line_id: int, amount) -> None:
    a = check_price(amount)
    with _lock:
        _need_open()
        x = _find(line_id)
        if x.screen_only:
            raise ChekError(f"{x.name} narxi faqat ekranda yoziladi")
        if x.listed and not x.loose:
            if x.price is None or a % x.price:
                raise ChekError(f"{x.name} butun donalab sotiladi, summaga bo'linmaydi")
            x.qty, x.unit, x.amount = a // x.price, "dona", None
        elif x.choices and not mostly_loose([c["loose"] for c in x.choices]):
            raise ChekError(f"{x.name}: avval qaysi biri ekanini aniqlang")
        else:
            x.amount = a
    _changed()


def set_price(line_id: int, price) -> None:
    """A price for goods that are not in the price table; for this receipt, and
    remembered for the owner to save (see _remember).
    The screen may call this for any unlisted row. The voice tool first checks
    `choices` and `screen_only`: see plugins/dokon_chek._fix."""
    p = check_price(price)
    with _lock:
        _need_open()
        x = _find(line_id)
        if x.listed:
            raise ChekError(f"{x.name} narxi Excel'dan olinadi, chekda o'zgarmaydi.")
        x.price, x.choices, x.note = p, [], ""
    _changed()


def choose(line_id: int, index: int) -> None:
    """Take one of the products offered for an unclear row."""
    with _lock:
        _need_open()
        x = _find(line_id)
        if not 0 <= index < len(x.choices):
            raise ChekError("Bunday variant yo'q.")
        c = x.choices[index]
        qty, unit = fit_quantity(c["name"], x.qty, x.unit, c["loose"]) or (1, "dona")
        x.name, x.price, x.listed, x.loose = c["name"], c["price"], True, c["loose"]
        x.qty, x.unit = qty, unit
        x.amount = x.amount if c["loose"] else None
        x.choices, x.note = [], ""
    _changed()


# ── Closing ──────────────────────────────────────────────────────────────────

def _receipts_folder() -> Path:
    from plugins import dokon_narx
    return dokon_narx._folder() / "cheklar"


def _next_no(day: Path) -> int:
    nums = [int(m.group(1)) for p in day.glob("chek-*.pdf")
            if (m := re.match(r"chek-(\d+)", p.name))]
    return max(nums, default=0) + 1


def _shop_name() -> str:
    try:
        from memory.config_manager import get_plugin_setting
        return str(get_plugin_setting("dokon_chek", "dokon_nomi", "") or "").strip()
    except Exception:
        return ""


def receipt_html(snap: dict, shop: str = "") -> str:
    """The receipt as the small HTML that Qt can lay out (tables, no flexbox)."""
    when = snap["when"] or datetime.now()
    rows = "".join(
        f"<tr><td colspan='2'>{r['n']}. {html.escape(r['name'])}</td></tr>"
        f"<tr><td style='color:#444'>&nbsp;&nbsp;&nbsp;{html.escape(r['desc'])}</td>"
        f"<td align='right'>{fmt(r['total'] or 0)}</td></tr>"
        for r in snap["lines"])
    title = html.escape(shop) if shop else "DO'KON"
    return (
        "<html><body>"
        f"<p align='center' style='font-size:13pt; margin:0'><b>{title}</b></p>"
        f"<p align='center' style='margin:0'>CHEK № {snap['no']}<br>"
        f"{when:%d.%m.%Y %H:%M}</p><hr>"
        f"<table width='100%' cellspacing='0' cellpadding='1'>{rows}</table><hr>"
        "<table width='100%'><tr><td style='font-size:13pt'><b>JAMI</b></td>"
        f"<td align='right' style='font-size:13pt'><b>{fmt(snap['total'])} so'm</b></td>"
        "</tr></table>"
        "<p align='center' style='margin:6px 0 0 0'>Xaridingiz uchun rahmat!</p>"
        "<p align='center' style='font-size:7pt; color:#555; margin:0'>"
        "Hisob varaqasi. Fiskal chek emas.</p></body></html>")


def finish() -> dict:
    """Close the receipt and save it. Raises ChekError while a row is unresolved.

    If only the file cannot be saved, the receipt still closes — the customer is
    waiting for the total — and `error` says what went wrong."""
    global _state, _no, _when, _file, _error
    with _lock:
        _need_open()
        if not _lines:
            raise ChekError("Chek bo'sh — avval tovarlarni ayting.")
        bad = [f"{i}. {x.name}" for i, x in enumerate(_lines, 1) if x.total is None]
        if bad:
            raise ChekError("Narxi aniq bo'lmagan qatorlar bor: " + "; ".join(bad)
                            + ". Narxini ayting yoki ekranda yozing.")
        _when = _when or datetime.now()
        _error = ""
        try:
            day = _receipts_folder() / f"{_when:%Y-%m-%d}"
            day.mkdir(parents=True, exist_ok=True)
            _no = _no or _next_no(day)
            path = _file or day / f"chek-{_no:03d}.pdf"
            from core import chek_pdf
            doc = receipt_html({**snapshot(), "no": _no, "when": _when}, _shop_name())
            try:
                chek_pdf.write_pdf(doc, path)
            except PermissionError:      # the old one is open in a PDF viewer
                path = path.with_name(f"chek-{_no:03d}-{datetime.now():%H%M%S}.pdf")
                chek_pdf.write_pdf(doc, path)
            _file = path
        except Exception as e:
            _error = f"Chek fayli saqlanmadi: {e}"
            _file = None
            print(f"[Chek] {_error}")
        _state = DONE
        rows = snapshot()["lines"]
    _remember(rows)
    return _changed()
