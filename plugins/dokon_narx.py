"""
Do'kon narxlari — the shop's price list, read straight from its Excel files.

THIS TOOL ONLY READS. It opens the workbooks with openpyxl's read-only mode and
never saves. Changing a price or adding a product is a different tool
(dokon_tahrir) that works only while the owner has opened edit mode (TAHRIR).
Files are re-read when their mtime changes, so an edit made in Excel is
seen by the very next question.

Two layouts are read:

THE PRICE TABLE (magazin/narxlar.xlsx) — first row `Guruh | Bo'lim | Tovar |
Narx`, one product per row. Guruh is the old file name (MAHSULOTLAR, Колбаса,
Сув 1 ...), Bo'lim the owner's section (Колбаса варёная, Баклашка ...). A row
with an empty Guruh belongs to the block above it, so a product typed by hand
inside a block needs only Tovar and Narx. Products added by voice go to the
YANGI group at the bottom.

ANY OTHER WORKBOOK — a printable price list, read by one rule:

    a cell with a name, and a NUMBER in the cell to its right  ->  one product

Everything else is context:
    a text cell with no number beside it   -> a section header ("SHOKOLAD",
                                              "Колбаса варёная", "Prima" ...)
    "3-------------------3000"            -> a size/price line under a header
                                              (the nappies sheet)
    a text cell that contains a price     -> a note ("Донага 3таси 5.000 сум")
    a bare row number before a name       -> ignored

Names are in Latin and in Cyrillic, so search transliterates both to one loose
Latin form before comparing ("kola" finds "Кола(1.5)", "сникерс" finds
"SKICKERS").
"""
from __future__ import annotations

import difflib
import re
import threading
from dataclasses import dataclass
from pathlib import Path

PLUGIN = {
    "name": "dokon_narx",
    "description": (
        "Looks up the PRICE of a product in the user's shop (do'kon) from the "
        "shop's Excel price lists. Call it whenever the user asks what something "
        "costs, whether the shop has it, or what products a section has — e.g. "
        "'kola qancha?', 'Snickers necha pul?', 'shokoladlar narxi', "
        "'сколько стоит молоко'. Pass ONLY the product or section name as "
        "`query`, without words like narxi/qancha/necha pul. If nothing is found, "
        "or only a different product with a similar spelling, call it once more "
        "with another spelling or the Russian/Uzbek name. "
        "This tool only READS prices; changes go through dokon_tahrir."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {
                "type": "STRING",
                "description": "Product or section name in Uzbek or Russian, as "
                               "the price list writes it — translate English "
                               "(water -> suv, sausage -> колбаса); brands stay "
                               "as they are. E.g. 'kola 1.5', 'snikers kotta', "
                               "'pampers prima'.",
            },
        },
        "required": ["query"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "dokon_narx",
    "title": "Do'kon narxlari",
    "fields": [
        {
            "key": "folder",
            "label": "Excel papkasi (bo'sh qoldirilsa: JARVIS ichidagi magazin)",
            "type": "text",
            "default": "",
        },
    ],
}

_MAX_RESULTS = 12


# ── Reading the workbooks ────────────────────────────────────────────────────

@dataclass
class Item:
    name: str
    price: int | None      # None for a note line whose text carries the price
    section: str           # nearest header above it, or "" if none
    source: str            # workbook name without extension
    key: str = ""          # loose-normalised name, filled on load
    ctx: str = ""          # loose-normalised section (or source)
    src: str = ""          # loose-normalised source, without its numbers
    row: int = 0           # sheet row in the price table (0 = other layouts)


_PAMPERS_RE = re.compile(r"^\s*(\d+)\s*-{2,}\s*([\d\s.,]+)\s*$")
_HAS_PRICE_RE = re.compile(r"\d[\d\s.,]*\s*(сум|so'?m|sum)", re.IGNORECASE)


# A price typed as text: "11 000 so'm", "11.000 сум", "11,000", "11000 sum".
# Dots, commas and spaces between digits are thousands separators — shop prices
# here are whole so'm.
_TEXT_PRICE_RE = re.compile(
    r"^\s*(\d{1,3}(?:[\s., ]\d{3})+|\d+)\s*"
    r"(?:so['ʻ‘’`]?m|сум|сўм|sum|сом)?\.?\s*$",
    re.IGNORECASE)


def _as_price(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if v > 0 else None
    if isinstance(v, str):
        m = _TEXT_PRICE_RE.match(v)
        if m:
            n = int(re.sub(r"\D", "", m.group(1)))
            return n if n >= 100 else None   # "5" next to a name is not a price
    return None


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _read_workbook(path: Path) -> list[Item]:
    import openpyxl

    if is_table(path):
        return read_table(path)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    items: list[Item] = []
    try:
        for ws in wb.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            # Sheets with a numbered first column ("1, 2, 3 ...") hold two
            # name/price blocks side by side, and a title written over the left
            # block ("Сигарет") also covers the right one. Sheets without it
            # (MAHSULOTLAR) put a different section in every column pair.
            filled = [r for r in rows if any(v not in (None, "") for v in r)]
            numbered = bool(filled) and sum(
                1 for r in filled if isinstance(r[0], int) and not isinstance(r[0], bool)
            ) >= len(filled) / 2
            reach = 2 if numbered else 1
            # header text per column, updated as we walk down the sheet
            headers: dict[int, tuple[int, str]] = {}
            for r, row in enumerate(rows):
                used: set[int] = set()
                for c, val in enumerate(row):
                    if c in used or val in (None, ""):
                        continue
                    if numbered and c == 0 and isinstance(val, (int, float)):
                        continue   # the row number, never a product name
                    nxt = row[c + 1] if c + 1 < len(row) else None
                    price = _as_price(nxt)
                    name = _text(val)

                    m = _PAMPERS_RE.match(name) if isinstance(val, str) else None
                    if m:
                        head = _header_for(headers, c, reach)
                        items.append(Item(f"{head} {m.group(1)}-razmer".strip(),
                                          _as_price(m.group(2)), "", path.stem))
                        continue

                    if price is not None and name:
                        # A row number before a name ("1", "Для завтрак") is
                        # not a product: its right-hand neighbour is text.
                        items.append(Item(name, price, _header_for(headers, c, reach), path.stem))
                        used.add(c + 1)
                        continue

                    if isinstance(val, str) and name:
                        if _HAS_PRICE_RE.search(name):
                            items.append(Item(name, None, _header_for(headers, c, reach), path.stem))
                        else:
                            headers[c] = (r, name)
    finally:
        wb.close()
    return items


def _header_for(headers: dict[int, tuple[int, str]], c: int, reach: int = 1) -> str:
    """Nearest header above, in this column or up to `reach` columns to its
    left (a title is sometimes written before the names it covers). On a tie
    the column itself wins."""
    best = None
    for col in range(c, c - reach - 1, -1):
        h = headers.get(col)
        if h and (best is None or h[0] > best[0]):
            best = h
    return best[1] if best else ""


# ── The price table ──────────────────────────────────────────────────────────

HEADERS = ("Guruh", "Bo'lim", "Tovar", "Narx")
NEW_GROUP = "YANGI"


def _head_key(v) -> str:
    return re.sub(r"[^a-z]", "", _text(v).lower())   # "Bo'lim" -> "bolim"


def is_table(path: Path) -> bool:
    """Is this workbook the price table (first row names Tovar and Narx)?"""
    import openpyxl
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:
        return False
    try:
        ws = wb.worksheets[0]
        first = next(ws.iter_rows(max_row=1, values_only=True), ())
        keys = {_head_key(v) for v in first}
        return "tovar" in keys and "narx" in keys
    finally:
        wb.close()


def read_table(path: Path) -> list[Item]:
    """The price table, one Item per filled row, `row` = its sheet row.
    Columns are found by their header, so moving a column does no harm."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    items: list[Item] = []
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        col = {_head_key(v): i for i, v in enumerate(next(rows, ())) if _text(v)}
        ci = {k: col.get(_head_key(h)) for k, h in zip("gbtn", HEADERS)}

        def cell(row, k):
            i = ci[k]
            return row[i] if i is not None and i < len(row) else None

        group = section = ""
        for r, row in enumerate(rows, start=2):
            name = _text(cell(row, "t"))
            if not name:
                continue
            g = _text(cell(row, "g"))
            if g:   # a group given: the section is whatever this row says
                group, section = g, _text(cell(row, "b"))
            items.append(Item(name, _as_price(cell(row, "n")), section, group, row=r))
    finally:
        wb.close()
    return items


def write_table(path: Path, items: list[Item]) -> None:
    """Write `items` as a fresh price table (used once, by the merge script)."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.worksheets[0]
    ws.title = "Narxlar"
    ws.append(list(HEADERS))
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="D9E1F2")
    for it in items:
        ws.append([it.source or None, it.section or None, it.name, it.price])
    for letter, width in zip("ABCD", (16, 24, 42, 12)):
        ws.column_dimensions[letter].width = width
    for (c,) in ws.iter_rows(min_row=2, min_col=4, max_col=4):
        c.number_format = "#,##0"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:D{ws.max_row}"
    wb.save(path)


def _fill_keys(items: list[Item]) -> None:
    for it in items:
        it.key = _loose(it.name)
        # A product's section, or its group when it has none ("Pampers").
        # Not both: a group like "Колбаса" also holds cigarettes and cheese.
        it.ctx = _loose(it.section or it.source)
        # The group itself, as a weaker fallback: "suv" finds "Сув 1"/"Сув 2".
        # Numbers dropped — "2" in a query is a size, never a group.
        it.src = " ".join(t for t in _loose(it.source).split()
                          if not t[0].isdigit())


class _Catalog:
    """All products from every workbook in the folder, re-read on change."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stamp: tuple = ()
        self._items: list[Item] = []
        self._errors: list[str] = []

    def get(self, folder: Path) -> tuple[list[Item], list[str]]:
        files = sorted(p for p in folder.glob("*.xls*")
                       # lock files: Excel/WPS "~$x.xlsx", LibreOffice ".~lock.x.xlsx#"
                       if not p.name.startswith(("~$", ".~lock."))
                       and not p.name.endswith("#"))
        stamp = tuple((str(p), p.stat().st_mtime_ns) for p in files)
        with self._lock:
            if stamp != self._stamp:
                items, errors = [], []
                for p in files:
                    try:
                        items.extend(_read_workbook(p))
                    except Exception as e:
                        errors.append(f"{p.name}: {e}")
                _fill_keys(items)
                self._items, self._errors, self._stamp = items, errors, stamp
            return self._items, self._errors


_catalog = _Catalog()


def load_items(folder: Path) -> list[Item]:
    """Every product in `folder`, search keys filled (cached until a file changes)."""
    return _catalog.get(folder)[0]


# ── Matching ─────────────────────────────────────────────────────────────────

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ç", "ш": "ş", "щ": "ş", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya", "қ": "k", "ғ": "g",
    "ў": "o", "ҳ": "x",
}

# Words people say around a product name that are not part of it.
# Written as people spell them; run through _loose() below, because the query
# is compared after _loose() ("price" -> "prise", "цена" -> "tsena").
_STOP_WORDS = (
    # Uzbek
    "narxi", "narx", "narhi", "qancha", "kancha", "necha", "nechi", "pul",
    "turadi", "bormi", "bor", "sum", "som", "so'm", "va", "ham", "dokon",
    "dokonda", "magazin",
    # Russian
    "сколько", "стоит", "стоят", "цена", "цены", "почем", "почём",
    "стоимость", "есть", "у", "вас", "в", "магазине", "сум",
    # English
    "price", "prices", "cost", "costs", "how", "much", "many", "is", "are",
    "does", "do", "the", "a", "of", "what", "whats", "for",
)


def _loose(s: str) -> str:
    """One spelling for Latin and Cyrillic, forgiving of the usual variants."""
    s = (s or "").lower()
    s = s.replace("ʻ", "").replace("‘", "").replace("’", "").replace("'", "").replace("`", "")
    s = "".join(_CYR.get(ch, ch) for ch in s)
    s = s.replace("sh", "ş").replace("ch", "ç")
    s = s.replace("c", "k").replace("q", "k").replace("h", "x").replace("w", "v")
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s = re.sub(r"[^0-9a-zçş.]+", " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)          # keep only decimal points
    s = re.sub(r"([a-zçş])\1+", r"\1", s)                # millennium ~ milenium
    s = re.sub(r"(\d)([a-zçş])|([a-zçş])(\d)",
               lambda m: f"{m.group(1) or m.group(3)} {m.group(2) or m.group(4)}", s)
    return re.sub(r"\s+", " ", s).strip()


_STOP = {_loose(w) for w in _STOP_WORDS}


def _tok_score(q: str, toks: list[str]) -> float:
    best = 0.0
    for t in toks:
        if q == t:
            return 1.0
        if q[0].isdigit() or t[0].isdigit():
            # numbers must match exactly ("1.5" is not "1.0"), with one leniency:
            # "1" for "1.0"
            if q.replace(".0", "") == t.replace(".0", ""):
                return 1.0
            continue
        if len(q) >= 3 and t.startswith(q):
            best = max(best, 0.92)
            continue
        best = max(best, difflib.SequenceMatcher(None, q, t).ratio())
    return best


def _score(qtoks: list[str], item: Item) -> float:
    name_toks = item.key.split()
    ctx_toks = item.ctx.split()
    src_toks = item.src.split()
    if not name_toks:
        return 0.0
    total = 0.0
    for q in qtoks:
        s = _tok_score(q, name_toks)
        if s < 1.0 and ctx_toks:
            # "shokolad" -> the whole SHOKOLAD section. An exact section word
            # counts in full; a near one a little less than the same on a name.
            c = _tok_score(q, ctx_toks)
            s = max(s, c if c == 1.0 else 0.9 * c)
        if s < 0.85 and src_toks:
            # The file name counts least (0.85): "suv" lists the water sheets,
            # but "kolbasa" still prefers the Колбаса section over the whole
            # Колбаса file, which also holds cigarettes and cheese.
            s = max(s, 0.85 * _tok_score(q, src_toks))
        total += s
    return total / len(qtoks)


def search(query: str, items: list[Item]) -> list[tuple[float, Item]]:
    qtoks = [t for t in _loose(query).split() if t not in _STOP]
    if not qtoks:
        return []
    scored = [(_score(qtoks, it), it) for it in items]
    scored = [x for x in scored if x[0] >= 0.72]
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0]
    return [x for x in scored if x[0] >= top - 0.08]


# Below this a name only looks alike by chance ("qizin un" ~ "KIR SOVUN" 0.59);
# a misheard real name stays above it ("snikirs" ~ "SKICKERS" 0.71).
_SOUNDS_FLOOR = 0.68


def sounds_like(query: str, items: list[Item], n: int = 3) -> list[Item]:
    """For a query that found nothing: the listed products it may have been,
    misheard. Whole-name likeness or the usual word score, whichever is higher."""
    qtoks = [t for t in _loose(query).split() if t not in _STOP]
    if not qtoks:
        return []
    whole = " ".join(qtoks)
    best: dict[str, tuple[float, Item]] = {}
    for it in items:
        if it.price is None or not it.key:
            continue
        s = max(difflib.SequenceMatcher(None, whole, it.key).ratio(), _score(qtoks, it))
        if s >= _SOUNDS_FLOOR and s > best.get(it.name, (0.0, it))[0]:
            best[it.name] = (s, it)
    ranked = sorted(best.values(), key=lambda x: -x[0])
    return [it for _, it in ranked[:n]]


# The names go to the model so it hears them right; with very many products
# the list would cost more on every question than it saves.
_VOCAB_MAX_CHARS = 12_000


def names_for_prompt() -> str:
    """Every product name in the price list, for the system prompt. Names only:
    prices must always come from the tool, never from this list."""
    try:
        folder = _folder()
        items = load_items(folder) if folder.is_dir() else []
    except Exception:
        return ""
    names = sorted({it.name for it in items if it.price is not None and it.name})
    text = ", ".join(names)
    if not names or len(text) > _VOCAB_MAX_CHARS:
        return ""
    return ("[GOODS IN THIS SHOP'S LIST]\n"
            "The only goods this shop sells. They are here so you hear the BRAND right: "
            "when a word sounds like one of these names, it is that product. Sizes and "
            "numbers (kichkina/kotta, 200gr, 1.5) are NOT chosen from here: pass the ones "
            "you heard, the tool lists the variants. The names are written in Latin or "
            "Cyrillic as in the Excel file; that says nothing about the language to answer "
            "in. They carry no prices: say a price only from what the tools return.\n"
            + text
            + "\n(End of the names. Answer in the language the user spoke — in this shop "
              "that is usually Uzbek — never in English just because the names are Latin.)")


# ── Output ───────────────────────────────────────────────────────────────────

def _fmt_price(p: int | None) -> str:
    return "" if p is None else f"{p:,}".replace(",", " ") + " so'm"


def _line(it: Item) -> str:
    where = " / ".join(x for x in (it.source, it.section) if x)
    price = _fmt_price(it.price)
    body = f"{it.name} — {price}" if price else it.name
    return f"{body}  [{where}]" if where else body


# The price lists live INSIDE the app folder (magazin/ next to main.py), so
# copying the one folder to another computer brings the prices with it.
_APP_FOLDER = Path(__file__).resolve().parent.parent / "magazin"


def _folder() -> Path:
    """The folder to read: the one set in ⚙ if it exists, else the app's own
    magazin/, else the old Desktop location. A path saved on another computer
    (another user's home folder) simply does not exist here and is skipped."""
    try:
        from memory.config_manager import get_plugin_setting
        val = str(get_plugin_setting("dokon_narx", "folder", "") or "").strip()
    except Exception:
        val = ""
    candidates = ([Path(val).expanduser()] if val else []) + [
        _APP_FOLDER, Path.home() / "Desktop" / "magazin"]
    for c in candidates:
        if c.is_dir():
            return c
    return candidates[0]


def _excel_files(folder: Path) -> list[Path]:
    return [p for p in folder.glob("*.xls*")
            if not p.name.startswith(("~$", ".~lock.")) and not p.name.endswith("#")]


def missing_hint() -> str:
    """What to tell the shopkeeper when there is no price list to read yet
    (a fresh download: the shop's own Excel files never go to GitHub).
    Empty when at least one Excel file is in place."""
    folder = _folder()
    if folder.is_dir() and _excel_files(folder):
        return ""
    return (f"Narxlar Excel fayli yo'q. Excel faylingizni shu papkaga qo'ying: {folder}\n"
            "Fayl bo'lmasa, 'namuna' papkasidagi narxlar.xlsx ni o'sha yerga "
            "nusxalab, tovarlaringizni yozing (Guruh, Bo'lim, Tovar, Narx).")


def run(parameters: dict, player=None, session_memory=None) -> str:
    query = str((parameters or {}).get("query") or "").strip()
    if not query:
        return "Qaysi tovarning narxini aytay? Nomini ayting."

    hint = missing_hint()
    if hint:
        return hint
    folder = _folder()

    try:
        items, errors = _catalog.get(folder)
    except Exception as e:
        return f"Excel fayllarni o'qib bo'lmadi: {e}"
    if errors and player:
        for err in errors:
            player.write_log(f"Do'kon: o'qilmadi — {err}")
    if not items:
        return f"{folder} papkasidagi Excel fayllarda birorta ham narx topilmadi."

    hits = search(query, items)
    if not hits:
        close = sounds_like(query, items)
        if close:
            return (f"'{query}' aniq topilmadi — noto'g'ri eshitilgan bo'lishi mumkin. "
                    "Ro'yxatdagi eng yaqin nomlar:\n" + "\n".join(_line(it) for it in close)
                    + "\nFoydalanuvchidan so'rang, shulardan birini aytdimi (eng yaqinini "
                      "ayting). Hech biri bo'lmasa, bu tovar ro'yxatda yo'qligini ayting.")
        return (f"'{query}' narxlar ro'yxatida topilmadi. "
                "Boshqacha yozilishi bo'lishi mumkin — boshqa nom bilan yana qidiring, "
                "topilmasa foydalanuvchiga bu tovar ro'yxatda yo'qligini ayting.")

    shown = hits[:_MAX_RESULTS]
    lines = [_line(it) for _, it in shown]
    more = len(hits) - len(shown)

    if player:
        try:
            text = "\n".join(lines) + (f"\n… yana {more} ta" if more > 0 else "")
            player.show_content(f"Narx: {query}", text)
        except Exception:
            pass

    head = (f"{len(hits)} ta mos tovar topildi"
            + (f", birinchi {len(shown)} tasi" if more > 0 else "") + ":\n")
    return head + "\n".join(lines)
