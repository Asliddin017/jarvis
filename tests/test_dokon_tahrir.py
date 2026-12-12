"""The dokon_tahrir voice tool: refuses when closed, proposes, never writes alone."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import dokon_edit as de  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402
from plugins import dokon_tahrir as dt  # noqa: E402


@pytest.fixture
def table(tmp_path, monkeypatch):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, [
        dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
        dn.Item("Кола(1.0)", 12000, "Баклашка", "Сув 1"),
        dn.Item("Донага 3таси 5.000 сум", None, "Сосиска", "Колбаса"),
    ])
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    de.set_notifier(None)
    de.open_mode(300)
    yield p
    de.close_mode()


def prices(p):
    return [i.price for i in dn.read_table(p)]


def test_closed_mode_refuses(table):
    de.close_mode()
    out = dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    assert "TAHRIR" in out and de.pending() is None
    assert prices(table) == [16000, 12000, None]


def test_several_matches_asks(table):
    out = dt.run({"amal": "narx", "tovar": "kola", "narx": 17000})
    assert "Кола(1.5)" in out and "Кола(1.0)" in out and de.pending() is None


def test_one_match_proposes_and_waits_for_phone(table):
    out = dt.run({"amal": "narx", "tovar": "kola 1.5", "narx": 17000})
    assert "16 000 so'm → 17 000 so'm" in out
    assert prices(table)[0] == 16000            # nothing written yet
    r = de.resolve(de.pending()["id"], True)
    assert r["ok"] and prices(table)[0] == 17000


def test_exact_name_picks_one(table):
    dt.run({"amal": "narx", "tovar": "Кола(1.0)", "narx": 13000})
    assert "Кола(1.0)" in de.pending()["text"]


def test_note_line_refused(table):
    out = dt.run({"amal": "narx", "tovar": "Донага 3таси 5.000 сум", "narx": 6000})
    assert "izoh" in out and de.pending() is None


@pytest.mark.parametrize("bad", [0, 50, 200_000_000, "abc", None])
def test_price_out_of_range(table, bad):
    out = dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": bad})
    assert "noto'g'ri" in out and de.pending() is None


def test_big_jump_flagged(table):
    dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 160000})
    assert "DIQQAT" in de.pending()["text"]


def test_add_existing_name_refused_any_script(table):
    out = dt.run({"amal": "qoshish", "tovar": "kola(1.5)", "narx": 9000})
    assert "allaqachon" in out and de.pending() is None


def test_add_new_goes_to_yangi_after_confirm(table):
    out = dt.run({"amal": "qoshish", "tovar": "Fanta 1 litr", "narx": 12000, "bolim": "Баклашка"})
    assert "Yangi tovar" in out
    assert len(dn.read_table(table)) == 3
    de.resolve(de.pending()["id"], True)
    last = dn.read_table(table)[-1]
    assert (last.name, last.price, last.source, last.section) == ("Fanta 1 litr", 12000, "YANGI", "Баклашка")
    assert dn.search("fanta", dn.load_items(table.parent))   # findable at once


def test_second_request_does_not_replace_waiting_one(table):
    dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    first = de.pending()
    out = dt.run({"amal": "narx", "tovar": "Кола(1.0)", "narx": 500})
    assert "javob kutmoqda" in out and de.pending() == first
