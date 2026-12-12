"""Edit mode in the PC window: the same list and confirmation as on the phone."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

from core import dokon_edit as de  # noqa: E402
from core import dokon_parol as parol  # noqa: E402
from core import dokon_yangi as yangi  # noqa: E402
from gui import tahrir_panel  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402
from plugins import dokon_tahrir as dt  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Bus(QObject):
    sig = pyqtSignal(object)


def pump(until=lambda: False, seconds=0.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        APP.processEvents()
        time.sleep(0.01)


def said(name, price, unit="kg"):
    yangi.remember([{"name": name, "unit": unit, "price": price, "amount": None,
                     "listed": False, "choices": []}])


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    monkeypatch.setattr(tahrir_panel, "GUARD_MS", 150)
    dn.write_table(tmp_path / "narxlar.xlsx", [dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1")])
    de.set_notifier(None)
    de.close_mode()
    parol._wrong, parol._blocked_until = 0, 0.0
    p, bus = tahrir_panel.TahrirPanel(), Bus()
    bus.sig.connect(p.event_in)
    de.set_notifier(bus.sig.emit)
    p.show()
    yield p
    de.set_notifier(None)
    de.close_mode()
    p.close()


def table():
    return [(i.name, i.price) for i in dn.read_table(dn._folder() / "narxlar.xlsx")]


def test_list_is_saved_with_the_chosen_unit(panel):
    said("kartoshka", 12000, "dona")
    said("piyoz", 5000)
    de.open_mode()
    panel.open()
    assert "(2)" in panel._head.text()
    panel._save_btn.click()                       # just appeared: a stray click does nothing
    pump()
    assert len(table()) == 1
    box = panel._units[0][1]
    box.setCurrentIndex(box.findData("kg"))
    panel._save_btn.click()
    pump(lambda: not panel._busy, 5)
    assert table()[1:] == [("Kartoshka 1kg", 12000), ("Piyoz 1kg", 5000)]
    assert "Excel'ga yozildi" in panel._hint.text() and not panel._save_btn.isVisible()


def test_new_price_does_not_slip_into_the_list(panel):
    said("kartoshka", 12000)
    de.open_mode()
    panel.open()
    pump()
    said("sabzi", 6000)
    pump()
    assert len(panel._units) == 1 and panel._more_btn.isVisible()
    panel._save_btn.click()
    pump(lambda: not panel._busy, 5)
    assert [n for n, _ in table()[1:]] == ["Kartoshka 1kg"]
    assert len(panel._units) == 1                 # sabzi, now shown


def test_voice_change_is_confirmed_here(panel):
    de.open_mode()
    panel.open()
    assert "TAHRIR" in dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    pump(lambda: panel._card.isVisible(), 2)
    assert "17 000" in panel._card_text.text()
    panel._yes_btn.click()
    assert table() == [("Кола(1.5)", 16000)]      # still guarded
    pump()
    panel._yes_btn.click()
    pump(lambda: not panel._busy, 5)
    assert table() == [("Кола(1.5)", 17000)] and not panel._card.isVisible()


def test_change_answered_on_the_phone_leaves_the_window(panel):
    de.open_mode()
    panel.open()
    dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    pump(lambda: panel._card.isVisible(), 2)
    de.resolve(de.pending()["id"], False)
    pump()
    assert not panel._card.isVisible() and table() == [("Кола(1.5)", 16000)]


def test_remove_asks_first(panel):
    said("xato", 1000)
    de.open_mode()
    panel.open()
    pump()
    b = next(x for x in panel._scroll.widget().findChildren(QPushButton) if x.text() == "✕")
    b.click()
    assert len(yangi.waiting()) == 1 and b.text() == "O'CHIR?"
    b.click()
    pump()
    assert yangi.waiting() == [] and panel._units == []


def test_nothing_is_saved_after_the_mode_closed(panel):
    said("kartoshka", 12000)
    de.open_mode()
    panel.open()
    pump()
    de.close_mode()
    panel._save_btn.click()
    pump(lambda: not panel._busy, 5)
    assert len(table()) == 1 and "yopilgan" in panel._hint.text()


def test_password_comes_first(panel):
    said("kartoshka", 12000)
    panel.ask()
    assert panel.locked and panel._pages.currentWidget() is panel._lock_page
    panel._password.setText("xato")
    panel._password.returnPressed.emit()
    assert panel.locked and not de.is_open() and "noto'g'ri" in panel._hint.text()
    panel._password.setText(parol.DEFAULT)
    panel._password.returnPressed.emit()
    assert not panel.locked and de.is_open() and len(panel._units) == 1
    assert panel._password.text() == ""


def test_password_is_changed_here(panel):
    panel.ask()
    panel._password.setText(parol.DEFAULT)
    panel._unlock()
    panel._parol_btn.click()
    for e, t in ((panel._old, parol.DEFAULT), (panel._new, "dokon2026"), (panel._again, "dokon2027")):
        e.setText(t)
    panel._change()
    assert "ikki xil" in panel._hint.text()
    panel._again.setText("dokon2026")
    panel._change()
    assert "almashtirildi" in panel._hint.text()
    assert panel._pages.currentWidget() is panel._main_page and panel._old.text() == ""
    with pytest.raises(parol.ParolError):
        parol.check(parol.DEFAULT)
    parol.check("dokon2026")
