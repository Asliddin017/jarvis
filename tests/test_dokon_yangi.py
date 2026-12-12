"""Prices said at the checkout: remembered, listed on the phone, saved to Excel."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import chek_pdf  # noqa: E402
from core import dokon_chek as chek  # noqa: E402
from core import dokon_edit as de  # noqa: E402
from core import dokon_yangi as yangi  # noqa: E402
from plugins import dokon_chek as tool  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    dn.write_table(tmp_path / "narxlar.xlsx", [
        dn.Item("SHAKAR 1kg", 15000, "SHIRIN", "MAHSULOTLAR"),
        dn.Item("Кола(0.5)", 8000, "Баклашка", "Сув 1"),
        dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
    ])
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    monkeypatch.setattr(chek_pdf, "write_pdf", lambda html, path: path.write_text(html, "utf-8"))
    chek.set_listener(None)
    de.set_notifier(None)
    de.close_mode()
    chek.cancel()
    yield tmp_path
    chek.cancel()
    de.close_mode()
    de.set_notifier(None)


def receipt(*goods):
    """One conversation: a receipt with these goods, closed."""
    chek.start()
    out = tool.run({"amal": "qosh", "tovarlar": list(goods)})
    chek.finish()
    return out


def kept():
    return [(e["name"], e["price"], e["unit"]) for e in yangi.waiting()]


def save_all():
    return yangi.save([{"id": e["id"], "unit": e["unit"]} for e in yangi.waiting()])


def table(folder):
    return [(i.name, i.price, i.source) for i in dn.read_table(folder / "narxlar.xlsx")][3:]


def test_the_owners_example(shop):
    # conversation 1: JARVIS asks the price of potatoes
    chek.start()
    out = tool.run({"amal": "qosh", "tovarlar": [{"tovar": "kartoshka", "miqdor": 1, "birlik": "kg"}]})
    assert "narxi qancha?" in out
    tool.run({"amal": "tuzat", "qator": 1, "narx": 12000})
    chek.finish()
    # conversation 2: onions; potatoes are still remembered
    receipt({"tovar": "piyoz", "miqdor": 2, "birlik": "kg", "narx": 5000})
    assert kept() == [("kartoshka", 12000, "kg"), ("piyoz", 5000, "kg")]
    assert table(shop) == []                      # Excel untouched so far

    de.open_mode()
    r = save_all()
    assert r["ok"] and "Kartoshka 1kg" in r["text"] and "Piyoz 1kg" in r["text"]
    assert table(shop) == [("Kartoshka 1kg", 12000, "YANGI"), ("Piyoz 1kg", 5000, "YANGI")]
    assert kept() == []

    # from now on JARVIS knows them: by weight, by a sum and as a price question
    chek.start()
    out = tool.run({"amal": "qosh", "tovarlar": [
        {"tovar": "kartoshka", "miqdor": 2.5, "birlik": "kg"}, {"tovar": "piyoz", "summa": 7000}]})
    assert "narxi qancha" not in out and chek.snapshot()["total"] == 30000 + 7000
    assert "12 000" in dn.run({"query": "kartoshka"})


def test_moneys_worth_is_not_a_price():
    receipt({"tovar": "kartoshka", "summa": 15000})
    assert kept() == []


def test_sum_with_the_price_of_a_kilo():
    receipt({"tovar": "kartoshka", "summa": 15000, "narx": 12000})
    assert kept() == [("kartoshka", 12000, "kg")]


def test_kilo_price_added_later_keeps_the_sum():
    chek.start()
    tool.run({"amal": "qosh", "tovarlar": [{"tovar": "kartoshka", "summa": 15000}]})
    tool.run({"amal": "tuzat", "qator": 1, "narx": 12000, "birlik": "kg"})
    assert chek.snapshot()["total"] == 15000
    chek.finish()
    assert kept() == [("kartoshka", 12000, "kg")]


def test_unsaved_price_is_asked_again():
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    chek.start()
    assert "narxi qancha?" in tool.run({"amal": "qosh", "tovarlar": [{"tovar": "kartoshka"}]})


def test_listed_goods_are_not_remembered():
    receipt({"tovar": "shakar", "miqdor": 1, "birlik": "kg", "narx": 9000})
    chek.start()                                  # "another cola", priced on the screen
    tool.run({"amal": "qosh", "tovarlar": [{"tovar": "kola"}]})
    tool.run({"amal": "tuzat", "qator": 1, "royxatsiz": True})
    chek.set_price(chek.snapshot()["lines"][0]["id"], 1000)
    chek.finish()
    assert kept() == []


def test_removed_row_is_not_remembered_and_cancelled_receipt_is():
    chek.start()
    tool.run({"amal": "qosh", "tovarlar": [{"tovar": "kartishka", "narx": 1000},
                                           {"tovar": "sabzi", "birlik": "kg", "narx": 6000}]})
    tool.run({"amal": "ochir", "qator": 1, "tovar": "kartishka"})
    chek.cancel()
    assert kept() == [("sabzi", 6000, "kg")]


def test_new_price_replaces_the_old_under_a_new_id(shop):
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    seen = yangi.waiting()[0]["id"]
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    assert yangi.waiting()[0]["id"] == seen       # nothing new was said
    receipt({"tovar": "Картошка", "birlik": "kg", "narx": 1000})
    assert len(kept()) == 1 and kept()[0][1] == 1000
    de.open_mode()
    # the phone still shows 12 000: that tap must not save 1 000
    assert not yangi.save([{"id": seen, "unit": "kg"}])["ok"]
    assert table(shop) == []


def test_only_in_edit_mode(shop):
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    e = yangi.waiting()[0]
    assert not yangi.save([{"id": e["id"], "unit": "kg"}])["ok"]
    assert not yangi.forget(e["id"])["ok"]
    assert table(shop) == [] and len(kept()) == 1


def test_excel_open_keeps_everything(shop):
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    (shop / "~$narxlar.xlsx").write_bytes(b"")
    de.open_mode()
    r = save_all()
    assert not r["ok"] and "ochiq" in r["text"]
    assert table(shop) == [] and len(kept()) == 1


def test_owner_picks_the_unit(shop):
    receipt({"tovar": "kartoshka", "narx": 12000})       # no unit was said
    assert kept() == [("kartoshka", 12000, "dona")]
    de.open_mode()
    yangi.save([{"id": yangi.waiting()[0]["id"], "unit": "kg"}])
    assert table(shop) == [("Kartoshka 1kg", 12000, "YANGI")]


def test_forget_one(shop):
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000}, {"tovar": "gugurt", "narx": 500})
    de.open_mode()
    assert yangi.forget(yangi.waiting()[0]["id"])["ok"]
    assert kept() == [("gugurt", 500, "dona")]
    assert save_all()["ok"] and table(shop) == [("Gugurt", 500, "YANGI")]


def test_added_to_excel_by_hand_leaves_the_list(shop):
    from plugins import dokon_tahrir as dt
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    dt.append_new(shop / "narxlar.xlsx", "KARTOSHKA", 11000)
    assert kept() == []


def test_damaged_file_is_put_aside(shop):
    (shop / yangi.FILE_NAME).write_text("{oops", "utf-8")
    assert kept() == []
    assert (shop / "yangi-narxlar.buzilgan.json").read_text("utf-8") == "{oops"


@pytest.mark.parametrize("name,unit,want", [
    ("kartoshka", "kg", "Kartoshka 1kg"),
    ("kartoshka 2 kilo", "kg", "Kartoshka 1kg"),
    ("kartoshka 1 kg", "kg", "Kartoshka 1kg"),
    ("sut", "litr", "Sut 1 litr"),
    ("zaytun moyi 1 litr", "dona", "Zaytun moyi 1 litr"),
    ("=1+1", "dona", "1+1"),
])
def test_name_for_excel(name, unit, want):
    assert yangi.table_name(name, unit) == want


def test_remembering_never_breaks_the_receipt(monkeypatch):
    monkeypatch.setattr(yangi, "remember", lambda rows: 1 / 0)
    receipt({"tovar": "kartoshka", "narx": 12000})
    assert chek.snapshot()["state"] == chek.DONE


def test_phone_is_told_while_edit_mode_is_open():
    msgs = []
    de.open_mode()
    de.set_notifier(msgs.append)
    receipt({"tovar": "kartoshka", "birlik": "kg", "narx": 12000})
    assert {"type": "edit_new"} in msgs
