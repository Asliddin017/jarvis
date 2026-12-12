"""The checkout: strict matching, arithmetic, red rows, closing and saving."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import chek_pdf  # noqa: E402
from core import dokon_chek as chek  # noqa: E402
from plugins import dokon_chek as tool  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402

ITEMS = [
    dn.Item("SHAKAR 1kg", 15000, "SHIRIN", "MAHSULOTLAR"),
    dn.Item("ZATEYA PISTA 1L", 28000, "YOG'", "MAHSULOTLAR"),
    dn.Item("ZATEYA 5L", 140000, "YOG'", "MAHSULOTLAR"),
    dn.Item("MILLENNIUM KAROPKA", 33000, "SHOKOLAD PLITKA", "MAHSULOTLAR"),
    dn.Item("APREL SODA 250gr", 5000, "SODA", "MAHSULOTLAR"),
    dn.Item("APREL SODA 250gr", 5000, "SODA", "MAHSULOTLAR"),
    dn.Item("MARI KONSERVA", 15000, "MOLOKO", "MAHSULOTLAR"),
    dn.Item("MARI KONSERVA QORA", 16000, "MOLOKO", "MAHSULOTLAR"),
    dn.Item("Докторская Тим", 60000, "Колбаса варёная", "Колбаса"),
    dn.Item("Сервелат", 75000, "Колабаса капчёная", "Колбаса"),
    dn.Item("Кент 8", 25000, "Сигарет", "Колбаса"),
    dn.Item("Боярский(дона)", 20000, "Колбаса варёная", "Колбаса"),
    dn.Item("Донага 2.000 сум", None, "Сигарет", "Колбаса"),
    dn.Item("Котлет(500гр)", 55000, "", "Муса"),
    dn.Item("Кола(0.5)", 8000, "Баклашка", "Сув 1"),
    dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
    dn.Item("Кола", 5000, "Бутулочный", "Сув 2"),
    dn.Item("777", 10000, "BUMAGA", "MAHSULOTLAR"),
    dn.Item("1.0 кг", 42000, "Муса мороженое", "Муса"),
]


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    dn.write_table(tmp_path / "narxlar.xlsx", ITEMS)
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    monkeypatch.setattr(chek_pdf, "write_pdf", lambda html, path: path.write_text(html, "utf-8"))
    chek.set_listener(None)
    chek.cancel()
    chek.start()
    yield tmp_path
    chek.cancel()


def add(*goods):
    return tool.run({"amal": "qosh", "tovarlar": list(goods)})


def rows():
    return chek.snapshot()["lines"]


def names(q):
    return [i.name for i in tool.find(q, dn.load_items(dn._folder()))]


# ── matching ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said,want", [
    ("zateya 1 litrli", ["ZATEYA PISTA 1L"]),
    ("yog' zateya 1 litr", ["ZATEYA PISTA 1L"]),
    ("затея 5 литр", ["ZATEYA 5L"]),
    ("zateya yog'i 1 litrlik", ["ZATEYA PISTA 1L"]),   # heard in the voice test
    ("zateya yog'ining 1 litrligi", ["ZATEYA PISTA 1L"]),
    ("shakardan", ["SHAKAR 1kg"]),
    ("kolani 1.5 litrligi", ["Кола(1.5)"]),
    ("coca cola 1,5", ["Кола(1.5)"]),
    ("kola 1.5 litr", ["Кола(1.5)"]),
    ("shakar", ["SHAKAR 1kg"]),
    ("aprel soda 250", ["APREL SODA 250gr"]),          # typed twice, one product
    ("mari konserva", ["MARI KONSERVA"]),              # whole name beats a longer one
    ("doktorskaya tim", ["Докторская Тим"]),
    ("kartoshka", []),                                 # NOT "MILLENNIUM KAROPKA"
    ("poroshok meyfu", []),
    ("zateya 3 litr", []),
    ("1.5", []),
    ("777", ["777"]),
])
def test_find(said, want):
    assert names(said) == want


def test_a_listed_product_heard_badly_is_offered_not_priced():
    out = add({"tovar": "zateya paxta moyi 1 litr"})
    assert [c["name"] for c in rows()[0]["choices"]] == ["ZATEYA PISTA 1L"]
    assert "ZATEYA" in out
    tool.run({"amal": "tuzat", "qator": 1, "narx": 1000})
    assert rows()[0]["total"] is None
    tool.run({"amal": "tuzat", "qator": 1, "royxatsiz": True})     # really another oil
    tool.run({"amal": "tuzat", "qator": 1, "narx": 30000})
    assert (rows()[0]["total"], rows()[0]["listed"]) == (30000, False)


def test_one_word_cola_is_ambiguous():
    assert set(names("kola")) == {"Кола(0.5)", "Кола(1.5)", "Кола"}


# ── rows ─────────────────────────────────────────────────────────────────────

def test_owners_example():
    out = add({"tovar": "kartoshka", "miqdor": 1, "birlik": "kg"},
              {"tovar": "yog zateya 1 litr", "miqdor": 1},
              {"tovar": "poroshok meyfu kichkina", "miqdor": 2})
    assert chek.snapshot()["unresolved"] == [1, 3]
    assert "NARXI ANIQ EMAS" in out and rows()[1]["total"] == 28000
    refused = tool.run({"amal": "hisobla"})
    assert "kartoshka" in refused and "poroshok" in refused and chek.is_open()
    tool.run({"amal": "tuzat", "qator": 1, "narx": 8000})
    tool.run({"amal": "tuzat", "qator": 3, "narx": 12000})
    done = tool.run({"amal": "hisobla"})
    assert "60 000" in done and chek.snapshot()["state"] == "done"


def test_sold_by_sum_needs_no_price():
    add({"tovar": "kartoshka", "summa": 10000}, {"tovar": "doktorskaya tim", "summa": 10000},
        {"tovar": "kola", "summa": 5000})
    assert [r["total"] for r in rows()] == [10000, 10000, 5000]
    assert chek.snapshot()["unresolved"] == []


def test_price_of_a_kilo_or_moneys_worth():
    """The owner's rule: "12 ming" is a kilo's price, "15 minglik" the whole sum."""
    out = add({"tovar": "kartoshka", "miqdor": 1, "birlik": "kg"})
    assert "SO'RANG: 1-qator, kartoshka — narxi qancha?" in out
    tool.run({"amal": "tuzat", "qator": 1, "narx": 12000})
    assert rows()[0]["desc"] == "1 kg x 12 000" and rows()[0]["total"] == 12000
    tool.run({"amal": "tuzat", "qator": 1, "summa": 15000})
    assert rows()[0]["desc"] == "15 000 so'mlik (1,25 kg x 12 000)"
    assert rows()[0]["total"] == 15000


def test_moneys_worth_as_the_answer_then_the_price():
    add({"tovar": "kartoshka", "miqdor": 1, "birlik": "kg"})
    tool.run({"amal": "tuzat", "qator": 1, "summa": 15000})
    assert (rows()[0]["desc"], rows()[0]["total"]) == ("15 000 so'mlik", 15000)
    tool.run({"amal": "tuzat", "qator": 1, "narx": 12})          # "kilosi o'n ikki"
    assert rows()[0]["total"] == 15000 and "1,25 kg x 12 000" in rows()[0]["desc"]


def test_both_in_one_sentence_and_listed_weight():
    add({"tovar": "kartoshka", "summa": 15000, "narx": 12000},
        {"tovar": "doktorskaya tim", "summa": 10000})
    assert "1,25 kg" in rows()[0]["desc"]
    assert rows()[1]["desc"] == "10 000 so'mlik (≈0,167 kg x 60 000)" and rows()[1]["total"] == 10000


def test_unknown_prices_are_asked_one_at_a_time():
    out = add({"tovar": "kartoshka"}, {"tovar": "piyoz"})
    assert out.count("SO'RANG") == 1 and "SO'RANG: 1-qator" in out
    assert "SO'RANG: 2-qator, piyoz" in tool.run({"amal": "tuzat", "qator": 1, "narx": 12000})
    assert "SO'RANG" not in tool.run({"amal": "tuzat", "qator": 2, "narx": 5000})


def test_comes_back_to_the_unanswered_product():
    """Asked for a price, the shopkeeper names other goods instead."""
    again = "SO'RANG: 1-qator, zaytun moyi — narxi qancha?"
    assert again in add({"tovar": "zaytun moyi", "miqdor": 1})
    assert again in add({"tovar": "doktorskaya tim", "summa": 15000})
    assert rows()[1]["total"] == 15000                      # taken all the same
    assert again in add({"tovar": "shakar"}, {"tovar": "piyoz"})
    assert again in tool.run({"amal": "tuzat", "qator": 3, "miqdor": 2})
    assert again in tool.run({"amal": "ochir", "qator": 2, "tovar": "doktorskaya"})
    assert "SO'RANG: 3-qator, piyoz" in tool.run({"amal": "tuzat", "qator": 1, "narx": 30000})
    assert "SO'RANG" not in tool.run({"amal": "ochir", "qator": 3, "tovar": "piyoz"})


def test_removing_two_rows_at_once_takes_the_right_ones():
    add({"tovar": "non", "narx": 4000}, {"tovar": "piyoz", "narx": 5000}, {"tovar": "shakar"})
    tool.run({"amal": "ochir", "qator": 1, "tovar": "non"})
    tool.run({"amal": "ochir", "qator": 2, "tovar": "piyoz"})      # it is row 1 by now
    assert [r["name"] for r in rows()] == ["SHAKAR 1kg"]


def test_sausage_for_a_sum_is_taken_at_once():
    out = add({"tovar": "kolbasa", "summa": 15000})
    assert rows()[0]["total"] == 15000 and "SO'RANG" not in out
    add({"tovar": "kolbasa", "miqdor": 1, "birlik": "kg"})          # a kilo: which one?
    assert rows()[1]["total"] is None
    tool.run({"amal": "tuzat", "qator": 2, "summa": 20000})
    assert rows()[1]["total"] == 20000


def test_weights():
    add({"tovar": "doktorskaya tim", "miqdor": 300, "birlik": "gramm"},
        {"tovar": "shakar", "miqdor": 2, "birlik": "kg"},
        {"tovar": "kotlet", "miqdor": 0.5, "birlik": "kg"},       # the pack itself
        {"tovar": "doktorskaya 1 kg", "miqdor": 1, "birlik": "kg"})
    assert [r["total"] for r in rows()] == [18000, 30000, 55000, 60000]


def test_a_row_that_is_only_a_size_gets_its_section():
    add({"tovar": "musa morojenoe 1 kg"})
    assert rows()[0]["name"] == "Муса мороженое 1.0 кг" and rows()[0]["total"] == 42000


def test_a_pack_is_not_cut():
    add({"tovar": "kotlet", "miqdor": 300, "birlik": "gramm"},
        {"tovar": "boyarskiy", "miqdor": 0.5, "birlik": "kg"})
    assert chek.snapshot()["unresolved"] == [1, 2]
    tool.run({"amal": "tuzat", "qator": 1, "miqdor": 2, "birlik": "dona"})
    assert rows()[0]["total"] == 110000 and rows()[0]["name"] == "Котлет(500гр)"


def test_ambiguous_then_variant():
    out = add({"tovar": "kola", "miqdor": 2})
    assert "1)" in out and "Бутулочный" in out
    n = next(i for i, c in enumerate(rows()[0]["choices"], 1) if c["name"] == "Кола(1.5)")
    tool.run({"amal": "tanla", "qator": 1, "variant": n})
    assert rows()[0]["total"] == 32000 and rows()[0]["listed"]


def test_ambiguous_settled_by_spoken_price():
    add({"tovar": "kola", "narx": 8000})
    assert rows()[0]["name"] == "Кола(0.5)"


def test_spoken_price_never_beats_excel():
    add({"tovar": "shakar", "narx": 1000})
    assert rows()[0]["price"] == 15000
    out = tool.run({"amal": "tuzat", "qator": 1, "narx": 1000})
    assert "Excel" in out and rows()[0]["price"] == 15000
    with pytest.raises(chek.ChekError):
        chek.set_price(rows()[0]["id"], 1000)


def test_wrong_product_replaced_by_unlisted():
    add({"tovar": "shakar", "miqdor": 3})
    tool.run({"amal": "tuzat", "qator": 1, "tovar": "shakar kukuni", "royxatsiz": True,
              "narx": 4000})
    r = rows()[0]
    assert (r["name"], r["qty"], r["total"], r["listed"]) == ("shakar kukuni", 3, 12000, False)


def test_quantity_and_delete():
    add({"tovar": "shakar"}, {"tovar": "zateya 5 litr"})
    tool.run({"amal": "tuzat", "qator": 1, "miqdor": 4})
    tool.run({"amal": "ochir", "qator": 2, "tovar": "zateya"})
    assert [r["total"] for r in rows()] == [60000]
    assert "aniq emas" in tool.run({"amal": "ochir", "qator": 9, "tovar": "non"})
    assert "nomini" in tool.run({"amal": "ochir", "qator": 1}) and len(rows()) == 1


@pytest.mark.parametrize("bad", [
    {"tovar": "shakar", "miqdor": 0}, {"tovar": "shakar", "miqdor": -2},
    {"tovar": "shakar", "miqdor": float("nan")}, {"tovar": "shakar", "birlik": "blok"},
    {"tovar": "", "miqdor": 1}, {"tovar": "kartoshka", "narx": -5}])
def test_bad_input_is_reported_and_the_rest_is_kept(bad):
    out = add(bad, {"tovar": "zateya 5 litr"})
    assert "YOZILMADI" in out and [r["name"] for r in rows()] == ["ZATEYA 5L"]


# ── opening, closing, saving ─────────────────────────────────────────────────

def test_goods_open_a_receipt(shop):
    """There is no button: naming goods opens the receipt (the owner's wish)."""
    chek.cancel()
    assert "Ochiq chek yo'q" in tool.run({"amal": "hisobla"}) and rows() == []
    assert "Ochiq chek yo'q" in tool.run({"amal": "tuzat", "qator": 1, "narx": 5}) and rows() == []
    add({"tovar": "shakar"})
    assert chek.is_open() and [r["name"] for r in rows()] == ["SHAKAR 1kg"]


def test_after_counting_the_next_goods_are_the_next_customer(shop):
    add({"tovar": "shakar"})
    tool.run({"amal": "hisobla"})
    assert "allaqachon" in tool.run({"amal": "hisobla"})          # asked again: same total
    add({"tovar": "zateya 5 litr"})
    assert chek.is_open() and [r["name"] for r in rows()] == ["ZATEYA 5L"]
    assert chek.snapshot()["no"] is None                          # a new receipt


def test_yana_adds_to_the_receipt_just_counted(shop):
    add({"tovar": "shakar"})
    first = chek.finish()
    tool.run({"amal": "qosh", "davom": True, "tovarlar": [{"tovar": "zateya 5 litr"}]})
    again = chek.finish()
    assert again["no"] == first["no"] and again["total"] == 155000
    tool.run({"amal": "ochir", "qator": 2, "tovar": "zateya"})    # just after "hisobla"
    assert chek.is_open() and len(rows()) == 1


def test_a_forgotten_receipt_is_not_the_next_customers(shop, monkeypatch):
    add({"tovar": "shakar"})
    monkeypatch.setattr(chek, "_touched", chek._touched - tool.STALE - 1)
    add({"tovar": "zateya 5 litr"})
    assert [r["name"] for r in rows()] == ["ZATEYA 5L"]


def test_empty_is_not_closed():
    assert "bo'sh" in tool.run({"amal": "hisobla"}) and chek.is_open()


def test_saved_numbered_and_corrected(shop):
    add({"tovar": "shakar"})
    first = chek.finish()
    assert first["no"] == 1 and Path(first["file"]).name == "chek-001.pdf"
    tool.run({"amal": "qosh", "davom": True, "tovarlar": [{"tovar": "zateya 5 litr"}]})
    again = chek.finish()
    assert again["no"] == 1 and again["file"] == first["file"] and again["total"] == 155000
    add({"tovar": "shakar"})
    assert chek.finish()["no"] == 2
    assert len(list((shop / "cheklar").rglob("*.pdf"))) == 2


def test_total_survives_a_failed_save(monkeypatch):
    def boom(html, path):
        raise OSError("disk to'la")
    monkeypatch.setattr(chek_pdf, "write_pdf", boom)
    add({"tovar": "shakar"})
    out = tool.run({"amal": "hisobla"})
    assert "15 000" in out and "saqlanmadi" in out and chek.snapshot()["state"] == "done"


def test_start_keeps_an_open_receipt():
    add({"tovar": "shakar"})
    chek.start()
    assert len(rows()) == 1


def test_receipt_text_is_escaped():
    add({"tovar": "<b>non</b> & tuz", "narx": 3000})
    doc = chek.receipt_html(chek.snapshot(), "A & B")
    assert "&lt;b&gt;non" in doc and "A &amp; B" in doc and "Fiskal chek emas" in doc


def test_real_pdf(tmp_path, monkeypatch):
    pytest.importorskip("PyQt6")
    monkeypatch.undo()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    out = tmp_path / "chek.pdf"
    chek_pdf.write_pdf("<p>CHEK № 1 Колбаса so'm</p>", out)
    assert out.read_bytes()[:5] == b"%PDF-" and not list(tmp_path.glob("*.tmp"))
    del app
