"""
Do'kon cheki — the voice side of the checkout (core/dokon_chek holds the receipt).

Goods named for buying open a receipt (there is no button: the owner wanted it so).
The model passes on what the shopkeeper said; this file finds the product in the price table and
core/dokon_chek does the arithmetic.

Matching is stricter than in dokon_narx. A price question may be answered with
the nearest thing; a receipt may not. EVERY word said must match the product's
name, section or group: exactly, as the beginning of a word in the name, with an
Uzbek ending ("yog'i", "snikersdan"), or with a spelling slip of about one letter
in seven. Anything less becomes a red row. If such a row still shares a telling
word with listed products ("zateya ..."), they are offered as variants, so that a
listed product heard badly is not given a spoken price.
"""
from __future__ import annotations

import difflib
import re

from core import dokon_chek as chek
from plugins import dokon_narx as dn

PLUGIN = {
    "name": "dokon_chek",
    "description": (
        "The shop's CHECKOUT receipt. Use it when goods are being BOUGHT or "
        "counted: several goods, goods with a quantity, or 'hisobla' / 'jami "
        "qancha'. amal='qosh' opens a receipt by itself when none is open and adds goods (tovarlar: put ALL "
        "goods named in one sentence into one call); 'tuzat' corrects a row "
        "(qator + what changes: miqdor, birlik, summa, narx or tovar); 'tanla' "
        "picks one of the offered variants (qator, variant); 'ochir' removes a "
        "row (qator AND tovar, its name); 'hisobla' closes the receipt and gives the total, when the "
        "user says 'hisobla' / 'посчитай'. The tool finds the prices and "
        "does all the arithmetic: never calculate yourself."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "amal": {"type": "STRING",
                     "description": "qosh | tuzat | tanla | ochir | hisobla"},
            "tovarlar": {
                "type": "ARRAY",
                "description": "For 'qosh': every product said, in order.",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "tovar": {"type": "STRING",
                                  "description": "Name with its size or variant, without the "
                                                 "quantity: 'zateya 1 litr', 'kola 1.5', "
                                                 "'snikers kichkina', 'kartoshka'."},
                        "miqdor": {"type": "NUMBER",
                                   "description": "How many or how much; 1 if not said."},
                        "birlik": {"type": "STRING",
                                   "description": "dona (pieces, packs, bottles; default), kg, "
                                                  "gramm or litr. kg/gramm only for weighed goods; "
                                                  "'kilosi 12 ming' means kg."},
                        "summa": {"type": "NUMBER",
                                  "description": "Money's worth, words ending in -lik: '15 "
                                                 "minglik kartoshka' = 15000. NOT a unit price."},
                        "narx": {"type": "NUMBER",
                                 "description": "Price of ONE kilo or piece, only if said: "
                                                "'kilosi 12 ming' = 12000. May go together "
                                                "with summa."},
                    },
                    "required": ["tovar"],
                },
            },
            "qator": {"type": "INTEGER", "description": "Row number on the receipt."},
            "variant": {"type": "INTEGER", "description": "For 'tanla': number of the variant."},
            "tovar": {"type": "STRING", "description": "For 'tuzat': the right product name. For "
                                                     "'ochir': the name of the row to remove."},
            "miqdor": {"type": "NUMBER", "description": "For 'tuzat': the new quantity."},
            "birlik": {"type": "STRING", "description": "For 'tuzat': dona, kg, gramm or litr. "
                                                      "With narx: what the price is for, if said "
                                                      "('kilosi 12 ming' = kg)."},
            "summa": {"type": "NUMBER", "description": "For 'tuzat': bought for this sum in all "
                                                     "('15 minglik' = 15000)."},
            "narx": {"type": "NUMBER",
                     "description": "For 'tuzat': price of ONE kilo or piece of goods that "
                                    "are not in the list ('12 ming' = 12000)."},
            "davom": {"type": "BOOLEAN",
                      "description": "For 'qosh' after a receipt was counted: true ONLY when "
                                     "the user adds to that same receipt ('yana bitta non', "
                                     "'buni ham qo'sh'). Otherwise a new receipt is started."},
            "royxatsiz": {"type": "BOOLEAN",
                          "description": "For 'tuzat': true when the product found is a "
                                         "DIFFERENT product and the one said is not in the list."},
        },
        "required": ["amal"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "dokon_chek",
    "title": "Do'kon cheki",
    "fields": [
        {"key": "dokon_nomi", "label": "Chek tepasidagi do'kon nomi",
         "type": "text", "default": ""},
    ],
}

_MAX_SAID = 12         # variants read to the model; the screen lists them all

_CLOSED = ("Ochiq chek yo'q. Chekka tovar qo'shish uchun amal='qosh' bilan tovarlarni "
           "bering; foydalanuvchi hech narsa aytmagan bo'lsa, tovarlarni so'rang.")
STALE = 10 * 60        # an open receipt not touched this long belongs to someone gone


def _ready(amal: str, p: dict) -> None:
    """Open the receipt the request needs. Goods after a counted receipt start a
    new one unless the user adds to it; a receipt forgotten for ten minutes is
    dropped (the prices said for it are kept, core/dokon_chek._remember)."""
    state = chek.snapshot()["state"]
    if amal == dn._loose("qosh"):
        if state == chek.DONE and p.get("davom") is True:
            chek.reopen()
        elif state != chek.OPEN or chek.idle() > STALE:
            chek.cancel()
            chek.start()
    elif state == chek.DONE and amal in (dn._loose("tuzat"), dn._loose("tanla"), dn._loose("ochir")):
        chek.reopen()           # "ikkinchisini o'chir" just after "hisobla"


# ── Matching ─────────────────────────────────────────────────────────────────

_UNIT_WORDS = {dn._loose(w) for w in (
    "litr", "litrli", "litrlik", "l", "литр", "литровый", "л", "kg", "kilo", "kilogramm",
    "kilogrammli", "kiloli", "кг", "gr", "gramm", "grammli", "gramli", "g", "гр", "грамм",
    "ml", "мл", "dona", "дона", "ta", "та", "shtuk", "штук")}


def _tokens(s: str) -> list[str]:
    toks = [t for t in dn._loose(s).split() if t not in dn._STOP]
    # "coca-cola", "pepsi-cola": the list says Кола, Пепси
    if "kola" in toks and "koka" in toks:
        toks.remove("koka")
    if "kola" in toks and "pepsi" in toks:
        toks.remove("kola")
    return [t for t in toks if t not in _UNIT_WORDS
            and not t.startswith(("litr", "gram", "kilo"))]       # litrligi, kilolik


def _same_number(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except ValueError:
        return False


# Endings people add to a name: yog'i, yog'ining, snikersdan, kolani, baklashkali
_ENDING_RE = re.compile(r"(?:lar)?(?:s?i)?(?:ni|ning|dan|ga|da|li|lik)?$")


def _is_ending(rest: str) -> bool:
    return bool(rest) and _ENDING_RE.match(rest) is not None


def _word_fits(q: str, word: str, prefix: bool) -> bool:
    if q == word:
        return True
    if len(word) >= 3 and q.startswith(word) and _is_ending(q[len(word):]):
        return True
    if q[0].isdigit() or word[0].isdigit():
        return _same_number(q, word)
    if prefix and len(q) >= 4 and word.startswith(q):
        return True
    # a slip in the name and an ending on top: "snikersdan" for "SKICKERS"
    stems = [q] + [q[:i] for i in range(5, len(q)) if _is_ending(q[i:])]
    return any(min(len(x), len(word)) >= 5
               and difflib.SequenceMatcher(None, x, word).ratio() >= 0.85 for x in stems)


def _fits(toks: list[str], it: dn.Item, group: bool = True) -> bool:
    name, ctx, src = it.key.split(), it.ctx.split(), it.src.split() if group else []
    return all(
        any(_word_fits(q, w, True) for w in name)
        or any(_word_fits(q, w, False) for w in ctx)
        or q in src
        for q in toks)


def find(tovar: str, items: list[dn.Item]) -> list[dn.Item]:
    """Every product that `tovar` can mean: [] none, one, or several."""
    toks = _tokens(tovar)
    if not any(not t[0].isdigit() for t in toks):
        # a number alone names nothing, unless it is the whole name ("777")
        return [it for it in items if it.price is not None and len(it.key) >= 3
                and it.key.isdigit() and [it.key] == toks][:1]
    seen, hits = set(), []
    for it in items:
        # the same product typed twice at the same price is one product
        same = (it.key, it.price, it.ctx)
        if it.price is not None and same not in seen and _fits(toks, it):
            seen.add(same)
            hits.append(it)
    # The group counts only when nothing closer fits: the Колбаса group also holds
    # cigarettes and cheese, which nobody calls sausage.
    hits = [it for it in hits if _fits(toks, it, group=False)] or hits
    if len(hits) > 1 and len(toks) > 1:
        # The whole name was said ("mari konserva", not "... qora"). One word is
        # not enough: "kola" is a 5 000 glass bottle AND every other cola.
        exact = [it for it in hits if _tokens(it.name) == toks]
        if len(exact) == 1:
            return exact
    return hits


# Words that many products share and that tell nothing about which one is meant.
_COMMON = {dn._loose(w) for w in (
    "kichkina", "kichik", "kichkinasi", "kotta", "katta", "kottasi", "kattasi", "ortacha",
    "o'rtacha", "mayda", "qora", "oq", "ko'k", "qizil", "простой", "микс", "узун", "ингичка",
    "yangi", "arzon", "yaxshi", "gold", "classic", "premium", "best")}


def near(tovar: str, items: list[dn.Item]) -> list[dn.Item]:
    """For a name that fits nothing: the listed products it may still be about.
    They share a telling word of the NAME with it, and every number said."""
    toks = _tokens(tovar)
    words = [t for t in toks if len(t) >= 4 and not t[0].isdigit() and t not in _COMMON]
    nums = [t for t in toks if t[0].isdigit()]
    hits = [it for it in items if it.price is not None
            and any(_word_fits(q, w, False) for q in words for w in it.key.split())]
    sized = [it for it in hits if all(any(_word_fits(n, w, False) for w in it.key.split())
                                      for n in nums)]
    hits = sized or hits
    return hits if len(hits) <= 12 else []


# ── Building a row ───────────────────────────────────────────────────────────

def _unit(v) -> tuple[str, float]:
    """The unit and what to multiply the quantity by."""
    u = dn._loose(str(v or "dona"))
    if u in {dn._loose(x) for x in ("kg", "kilo", "kilogramm", "кг", "кило", "килограмм")}:
        return "kg", 1
    if u in {dn._loose(x) for x in ("gramm", "gram", "gr", "g", "грамм", "гр", "г")}:
        return "kg", 0.001
    if u in {dn._loose(x) for x in ("litr", "l", "литр", "л")}:
        return "litr", 1
    if u in {dn._loose(x) for x in ("dona", "ta", "дона", "та", "штук", "shtuk", "pachka",
                                    "пачка", "shisha", "butilka", "baklashka", "banka")}:
        return "dona", 1
    raise chek.ChekError(f"'{v}' birligi noma'lum — nechta dona ekanini so'rang")


def _label(it: dn.Item) -> str:
    """The name for the receipt. Some rows are only a size ("1.0 кг" under
    "Муса мороженое"), which says nothing to the customer."""
    return it.name if _tokens(re.sub(r"[\d.,]+", " ", it.name)) or it.key.isdigit() \
        else f"{it.section or it.source} {it.name}"


# Sections whose goods are weighed, so a sum or part of a kilo makes sense.
_LOOSE_SECTIONS = {dn._loose(w) for w in (
    "колбаса", "колабаса", "kolbasa", "гошт", "go'sht", "сосиска", "sosiska", "сыр", "sir",
    "pishloq", "konfet", "конфет", "pechenye", "don", "shirin")}
_PACKED_RE = re.compile(r"дона|dona|pach|пач|вакум|vakum|vakuum|qadoq", re.IGNORECASE)


def is_loose(it: dn.Item) -> bool:
    """Weighed goods: "SHAKAR 1kg", or a product without a size in a section of
    weighed goods. When in doubt, no: the row then asks for whole pieces."""
    if _PACKED_RE.search(it.name) or _label(it) != it.name:
        return False
    m = chek._SIZE_RE.search(it.name)
    if m:
        return re.sub(r"\s", "", m.group(0)).lower() in ("1kg", "1кг", "1.0kg", "1.0кг")
    return bool(_LOOSE_SECTIONS & set(it.ctx.split()))


def _money(v) -> int:
    """A spoken sum. "Kilosi o'n ikki" means 12 000: nothing here costs 12 so'm."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        n = 0
    return chek.check_price(n * 1000 if 0 < n < 100 else v)


def _choice(it: dn.Item) -> dict:
    return {"name": _label(it), "price": it.price, "where": it.section or it.source,
            "loose": is_loose(it)}


def build(p: dict, items: list[dn.Item], unlisted: bool = False) -> chek.Line:
    """One receipt row from what was said. Raises ChekError.

    `unlisted`: the user says the product found is a different one. If the name
    does match the price table, "it is another product, for 1 000" would be a way
    round the Excel price, so such a row is priced on the screen only."""
    said = " ".join(str(p.get("tovar") or "").split())
    if len(said) < 2:
        raise chek.ChekError("Tovar nomi aytilmagan")
    unit, k = _unit(p.get("birlik"))
    qty = chek.check_qty((1 if p.get("miqdor") in (None, "") else float(p["miqdor"])) * k)
    amount = _money(p["summa"]) if p.get("summa") else None
    price = _money(p["narx"]) if p.get("narx") else None

    hits = find(said, items)
    if unlisted and hits:
        return chek.Line(said, qty, unit, note="narxini ekranda yozing", screen_only=True)
    if not hits and unit != "dona":
        # the weight was left in the name too: "doktorskaya 1 kg"
        bare = re.sub(r"\d+(?:[.,]\d+)?\s*(?:kg|кг|kilo\w*|gr\w*|гр\w*)", " ", said,
                      flags=re.IGNORECASE)
        hits = find(bare, items)
    if not hits and not unlisted:
        close = near(said, items)
        if close:
            keep = amount if chek.mostly_loose([is_loose(i) for i in close]) else None
            return chek.Line(said, qty, unit, None, keep, choices=[_choice(i) for i in close],
                             note="" if keep else "shulardan birimi?")
    if len(hits) > 1 and price is not None:
        same = [it for it in hits if it.price == price]
        hits = same if len(same) == 1 else hits

    by_sum = chek.mostly_loose([is_loose(i) for i in hits])
    if len(hits) > 1 and amount is not None and not by_sum:
        same = [it for it in hits if it.price == amount]      # "5 minglik kola"
        hits = same if len(same) == 1 else hits

    if len(hits) == 1:
        it, loose = hits[0], is_loose(hits[0])
        if amount is None:
            fitted = chek.fit_quantity(it.name, qty, unit, loose)
        elif loose:
            fitted = (1, "kg")
        else:                              # "30 minglik snikers": whole bars or nothing
            fitted = (amount // it.price, "dona") if it.price and amount % it.price == 0 else None
            amount = None
        if fitted:
            return chek.Line(_label(it), *fitted, it.price, amount, listed=True,
                             loose=loose, said=said)
        return chek.Line(said, 1, "dona", choices=[_choice(it)],
                         note="butun donalab sotiladi — nechta dona?")
    if hits:
        # A sum is enough when the goods are weighed ("10 minglik kolbasa").
        keep = amount if by_sum else None
        return chek.Line(said, qty, unit, None, keep, choices=[_choice(i) for i in hits],
                         note="" if keep else "qaysi biri?")
    return chek.Line(said, qty, unit, price, amount,
                     note="" if price or amount else "ro'yxatda yo'q — narxini ayting")


# ── Telling the model ────────────────────────────────────────────────────────

def _say_row(r: dict) -> str:
    if r["total"] is not None:
        tag = "" if r["listed"] or r["amount"] else " (ro'yxatda yo'q, narxi aytilgan)"
        return f"{r['n']}. {r['name']}: {r['desc']} = {chek.fmt(r['total'])} so'm{tag}"
    out = f"{r['n']}. {r['name']}: NARXI ANIQ EMAS — {r['note']}"
    if r["choices"]:
        shown = r["choices"][:_MAX_SAID]
        out += " Variantlar: " + "; ".join(
            f"{i}) {c['name']} [{c['where']}] {chek.fmt(c['price'])}"
            for i, c in enumerate(shown, 1))
        if len(r["choices"]) > len(shown):
            out += f"; yana {len(r['choices']) - len(shown)} tasi ekranda"
    return out


def _question(snap: dict) -> str:
    """What to ask next: the FIRST row still without a price, also when it was
    asked before and the shopkeeper went on to other goods instead. One at a
    time, or "o'n ikki ming" could be the answer to either of two."""
    r = next((r for r in snap["lines"] if r["total"] is None and not r["screen_only"]), None)
    if r is None:
        return ""
    return (f"ENDI FAQAT SHUNI SO'RANG: {r['n']}-qator, {r['name']} — "
            + ("qaysi biri? (Variantlarning hech biri bo'lmasa: 'tuzat', royxatsiz=true.)"
               if r["choices"] else "narxi qancha?")
            + " Javob '12 ming' bo'lsa narx=12000, 'kilosi 12 ming' bo'lsa narx=12000 va "
              "birlik='kg', '15 minglik' bo'lsa summa=15000. Javob "
              "o'rniga boshqa tovar aytilsa, uni 'qosh' qiling.")


def _report(ids: list[int], problems: list[str]) -> str:
    snap = chek.snapshot()
    rows = [r for r in snap["lines"] if r["id"] in ids]
    out = [_say_row(r) for r in rows] + [f"YOZILMADI: {x}" for x in problems]
    ask = _question(snap)
    if ask:
        return "\n".join(out + [ask])
    out.append("Topilgan tovar foydalanuvchi aytgani bo'lmasa, 'tuzat' + tovar + "
               "royxatsiz=true qiling. Hammasi to'g'ri bo'lsa faqat 'bo'ldi' deng.")
    return "\n".join(out)


def _row_id(p: dict) -> int:
    rows = chek.snapshot()["lines"]
    try:
        n = int(p.get("qator") or 0)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= len(rows):
        raise chek.ChekError(f"Qator raqami noto'g'ri. Chekda {len(rows)} ta qator bor")
    return rows[n - 1]["id"]


def _row_named(p: dict) -> int:
    """The row to remove, checked by name. Rows move up after a removal, so when
    two are removed in one go the second number already means another product."""
    said = _tokens(str(p.get("tovar") or ""))
    if not said:
        raise chek.ChekError("Hech narsa o'chirilmadi: qator bilan birga tovar nomini ham bering")
    rows = chek.snapshot()["lines"]

    def same(r: dict) -> bool:
        words = _tokens(r["name"]) + _tokens(r["said"])
        return all(any(_word_fits(q, w, True) for w in words) for q in said)

    fit = [r for r in rows if same(r)]
    at = [r for r in fit if str(r["n"]) == str(p.get("qator") or "").split(".")[0]]
    if at or len(fit) == 1:
        return (at or fit)[0]["id"]
    raise chek.ChekError("Hech narsa o'chirilmadi: qaysi qator ekani aniq emas. Chekda: "
                         + "; ".join(f"{r['n']}. {r['name']}" for r in rows))


# ── The tool ─────────────────────────────────────────────────────────────────

def _add(p: dict) -> str:
    goods = p.get("tovarlar") or ([p] if p.get("tovar") else [])
    if not goods:
        return "Qaysi tovar? Hech narsa yozilmadi."
    items = dn.load_items(dn._folder())
    lines, problems = [], []
    for g in goods:
        try:
            lines.append(build(dict(g), items))
        except (chek.ChekError, TypeError, ValueError) as e:
            problems.append(f"{dict(g).get('tovar') or '?'} — {e}")
    ids = chek.add(lines) if lines else []
    return _report(ids, problems)


def _fix(p: dict) -> str:
    line_id = _row_id(p)
    old = next(r for r in chek.snapshot()["lines"] if r["id"] == line_id)
    has = {k: p.get(k) not in (None, "", 0) for k in ("miqdor", "birlik", "summa", "narx", "tovar")}
    if not any(has.values()) and not p.get("royxatsiz"):
        return "Nimani tuzatish kerak? Hech narsa o'zgarmadi."
    if has["narx"] and old["listed"] and not has["tovar"] and not p.get("royxatsiz"):
        raise chek.ChekError(f"{old['name']} narxi Excel'dan olinadi, chekda o'zgarmaydi")

    if has["tovar"] or p.get("royxatsiz"):
        # another product: matched afresh, what was not said is kept
        new = {"tovar": p.get("tovar") or old["said"],
               "miqdor": p["miqdor"] if has["miqdor"] else old["qty"],
               "birlik": p["birlik"] if has["birlik"] else old["unit"],
               "summa": p["summa"] if has["summa"] else
               (None if has["miqdor"] else old["amount"]),
               "narx": p.get("narx")}
        chek.replace(line_id, build(new, dn.load_items(dn._folder()),
                                    unlisted=bool(p.get("royxatsiz"))))
        return _report([line_id], [])

    if has["miqdor"] or has["birlik"]:
        unit, k = _unit(p["birlik"]) if has["birlik"] else (old["unit"], 1)
        qty = chek.check_qty(float(p["miqdor"] if has["miqdor"] else old["qty"]) * k)
        if not old["listed"] and len(old["choices"]) == 1 and unit == "dona":
            chek.choose(line_id, 0)      # "nechta dona?" has been answered
            old = {**old, "listed": True}
        chek.set_qty(line_id, qty, unit)
        if old["amount"] and not has["miqdor"] and not has["summa"]:
            chek.set_amount(line_id, old["amount"])   # "kilosi 12 ming" of 15 minglik
    if has["summa"]:
        chek.set_amount(line_id, _money(p["summa"]))
    if has["narx"] and not old["listed"]:
        price = _money(p["narx"])
        match = [i for i, c in enumerate(old["choices"]) if c["price"] == price]
        if len(match) == 1:
            chek.choose(line_id, match[0])
        elif old["choices"] or old["screen_only"]:
            raise chek.ChekError(f"{old['name']} ro'yxatdagi tovarga o'xshaydi: variantni "
                                 "tanlang yoki narxini ekranda yozing")
        else:
            chek.set_price(line_id, price)
    return _report([line_id], [])


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = dict(parameters or {})
    amal = dn._loose(str(p.get("amal") or ""))
    try:
        _ready(amal, p)
        snap = chek.snapshot()
        if amal == dn._loose("hisobla") and snap["state"] == chek.DONE:
            return (f"Chek № {snap['no'] or '—'} allaqachon hisoblangan: JAMI "
                    f"{chek.fmt(snap['total'])} so'm.")
        if not chek.is_open():
            return _CLOSED
        if amal == dn._loose("qosh"):
            return _add(p)
        if amal == dn._loose("tuzat"):
            return _fix(p)
        if amal == dn._loose("tanla"):
            line_id = _row_id(p)
            chek.choose(line_id, int(p.get("variant") or 0) - 1)
            return _report([line_id], [])
        if amal == dn._loose("ochir"):
            gone = chek.remove(_row_named(p))
            return (f"O'chirildi: {gone}. "
                    + (_question(chek.snapshot()) or "Faqat 'o'chirdim' deng."))
        if amal == dn._loose("hisobla"):
            snap = chek.finish()
            return (f"Chek № {snap['no'] or '—'} tayyor: {len(snap['lines'])} ta qator, JAMI "
                    f"{chek.fmt(snap['total'])} so'm. Faqat jami summani ayting; "
                    "ro'yxat ekranda." + (f" {snap['error']}" if snap["error"] else ""))
        return "amal: qosh, tuzat, tanla, ochir yoki hisobla bo'lishi kerak."
    except chek.ChekError as e:
        return f"{e}. Chek yopilmadi." if amal == dn._loose("hisobla") else f"{e}."
    except Exception as e:
        return f"Chek xatosi: {e}. Ekrandagi chekni tekshiring."
