"""Misheard speech: JARVIS knows the shop's names and asks about the closest one."""
import sys
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import dokon_narx as dn  # noqa: E402

NAMES = [("SKICKERS KICHKINA", 8000), ("SKICKERS KOTTA", 15000), ("KIR SOVUN", 6000),
         ("PALMOLIVE KICHKINA", 9000), ("Горилла котта", 13000), ("Кола котта", 10000)]


@pytest.fixture
def shop(tmp_path, monkeypatch):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Guruh", "Bo'lim", "Tovar", "Narx"])
    for name, price in NAMES:
        ws.append(["MAHSULOTLAR", "Hammasi", name, price])
    wb.save(tmp_path / "narxlar.xlsx")
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    return dn.load_items(tmp_path)


def test_a_misheard_name_is_offered_back(shop):
    assert dn.search("snikirs", shop) == []                # the word itself fits nothing
    assert [i.name for i in dn.sounds_like("snikirs", shop)][:2] == ["SKICKERS KICHKINA",
                                                                     "SKICKERS KOTTA"]
    said = dn.run({"query": "snikirs"})
    assert "eng yaqin" in said and "SKICKERS KICHKINA — 8 000 so'm" in said


def test_nothing_alike_is_said_to_be_missing(shop):
    assert dn.sounds_like("qizin un", shop) == []          # not "KIR SOVUN"
    assert "topilmadi" in dn.run({"query": "qizin un"})
    assert "eng yaqin" not in dn.run({"query": "qizin un"})


def test_the_names_go_to_the_model_without_prices(shop):
    text = dn.names_for_prompt()
    assert "[GOODS IN THIS SHOP'S LIST]" in text
    assert all(name in text for name, _ in NAMES)
    assert "8000" not in text and "8 000" not in text


def test_too_many_names_are_left_out(shop, monkeypatch):
    monkeypatch.setattr(dn, "_VOCAB_MAX_CHARS", 20)
    assert dn.names_for_prompt() == ""
