"""No spoken wording may sell a listed product below its Excel price."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import dokon_chek as chek  # noqa: E402
from plugins import dokon_chek as tool  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402

ITEMS = [
    dn.Item("SKICKERS KOTTA", 15000, "SHOKOLAD", "MAHSULOTLAR"),
    dn.Item("ZATEYA PISTA 1L", 28000, "YOG'", "MAHSULOTLAR"),
    dn.Item("SHAKAR 1kg", 15000, "SHIRIN", "MAHSULOTLAR"),
    dn.Item("TOZA(1 kg pachkali)", 25000, "CHOY", "MAHSULOTLAR"),
    dn.Item("Докторская Тим", 60000, "Колбаса варёная", "Колбаса"),
    dn.Item("Докторская Зефран", 50000, "Колбаса варёная", "Колбаса"),
    dn.Item("Боярский(дона)", 20000, "Колабаса капчёная", "Колбаса"),
    dn.Item("Кент 8", 25000, "Сигарет", "Колбаса"),
    dn.Item("Кола(0.5)", 8000, "Баклашка", "Сув 1"),
    dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
]


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    dn.write_table(tmp_path / "narxlar.xlsx", ITEMS)
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    chek.set_listener(None)
    chek.cancel()
    chek.start()
    yield
    chek.cancel()


def add(**g):
    return tool.run({"amal": "qosh", "tovarlar": [g]})


def fix(**p):
    return tool.run({"amal": "tuzat", "qator": 1, **p})


def row():
    return chek.snapshot()["lines"][0]


@pytest.mark.parametrize("said", [
    dict(tovar="snikers kotta", summa=1000),
    dict(tovar="snikers kotta", miqdor=0.1),
    dict(tovar="snikers kotta", miqdor=100, birlik="gramm"),
    dict(tovar="zateya 1 litr", summa=1000),
    dict(tovar="zateya 1 litr", miqdor=0.1, birlik="litr"),
    dict(tovar="toza pachkali", miqdor=100, birlik="gramm"),
    dict(tovar="kent 8", miqdor=100, birlik="gramm"),
    dict(tovar="boyarskiy", summa=1000),
    dict(tovar="kola", summa=1000),
    dict(tovar="kola", narx=1000),
])
def test_added_below_price_is_left_open(said):
    add(**said)
    assert row()["total"] is None
    assert "Chek yopilmadi" in tool.run({"amal": "hisobla"})


@pytest.mark.parametrize("change", [
    dict(summa=1000), dict(narx=1000), dict(miqdor=0.1), dict(miqdor=100, birlik="gramm"),
    dict(royxatsiz=True, narx=1000), dict(royxatsiz=True, summa=1000),
    dict(royxatsiz=True, tovar="snikers kotta", narx=1000),
    dict(tovar="snikers kotta", summa=1000),
])
def test_corrected_below_price_is_refused_or_left_open(change):
    add(tovar="snikers kotta")
    fix(**change)
    assert row()["total"] in (None, 15000)
    fix(narx=1000)                       # and a second try does not get through
    fix(summa=1000)
    assert row()["total"] in (None, 15000)


@pytest.mark.parametrize("change", [dict(narx=1000), dict(summa=1000)])
def test_unclear_row_takes_no_invented_price(change):
    add(tovar="kola")
    fix(**change)
    assert row()["total"] is None


def test_the_screen_settles_what_voice_may_not():
    add(tovar="snikers kotta")
    fix(royxatsiz=True, tovar="snikers kotta", narx=9000)
    chek.set_price(row()["id"], 9000)    # typed by the shopkeeper
    assert row()["total"] == 9000


def test_honest_sums_still_work():
    add(tovar="doktorskaya tim", summa=10000)
    assert row()["total"] == 10000
    fix(summa=20000)
    assert row()["total"] == 20000
    chek.cancel()
    chek.start()
    add(tovar="doktorskaya", summa=10000)        # either sausage: both are weighed
    assert row()["total"] == 10000
    chek.cancel()
    chek.start()
    add(tovar="snikers kotta", summa=30000)      # exactly two bars
    assert (row()["qty"], row()["total"]) == (2, 30000)
    chek.cancel()
    chek.start()
    add(tovar="shakar", summa=5000)
    assert row()["total"] == 5000


@pytest.mark.parametrize("said", ["snikersdan", "snikersning kottasidan", "snikers kottasi"])
def test_endings_on_a_misspelt_name(said):
    add(tovar=said)
    assert row()["total"] == 15000
