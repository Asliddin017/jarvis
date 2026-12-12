"""The receipt panel: what is typed on screen reaches the receipt."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core import chek_pdf  # noqa: E402
from core import dokon_chek as chek  # noqa: E402
from gui.chek_panel import ChekPanel, _Edit  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402

APP = QApplication.instance() or QApplication([])


def pump():
    for _ in range(5):
        APP.processEvents()
        time.sleep(0.01)


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    monkeypatch.setattr(chek_pdf, "write_pdf", lambda html, path: path.write_text(html, "utf-8"))
    p = ChekPanel()
    chek.cancel()
    chek.set_listener(lambda s: (p.render_snapshot(s), p.show() if s["state"] != "closed" else None))
    chek.start()
    p.activateWindow()
    pump()
    yield p
    chek.set_listener(None)
    chek.cancel()
    p.close()


def box(panel, kind):
    return next(e for e in panel._scroll.widget().findChildren(_Edit) if e.key[1] == kind)


def type_in(panel, kind, text):
    e = box(panel, kind)
    e.setFocus()
    pump()
    assert e.hasFocus()
    e.setText(text)


def test_price_typed_without_enter_is_charged(panel):
    chek.add([chek.Line("kartoshka", 2, "kg", 8000)])
    pump()
    type_in(panel, "price", "9 000")
    panel._finish_btn.click()
    pump()
    assert chek.snapshot()["state"] == "done" and chek.snapshot()["total"] == 18000


def test_bad_price_does_not_close(panel):
    chek.add([chek.Line("kartoshka", 2, "kg", 8000)])
    pump()
    type_in(panel, "price", "abc")
    panel._finish_btn.click()
    pump()
    assert chek.is_open() and "tushunarsiz" in panel._hint.text()
    assert box(panel, "price").text() == "8 000"


def test_unpriced_row_refuses(panel):
    chek.add([chek.Line("kartoshka")])
    pump()
    panel._finish_btn.click()
    assert chek.is_open() and "kartoshka" in panel._hint.text()


def test_typing_survives_a_new_spoken_row(panel):
    chek.add([chek.Line("kartoshka")])
    pump()
    type_in(panel, "price", "80")
    chek.add([chek.Line("non", price=4000)])
    pump()
    assert box(panel, "price").text() == "80" and box(panel, "price").hasFocus()


def test_cancel_asks_first(panel):
    chek.add([chek.Line("non", price=4000)])
    panel._cancel_btn.click()
    assert chek.is_open()
    panel._cancel_btn.click()
    assert chek.snapshot()["state"] == "closed"


def test_print_long_receipt(tmp_path):
    from PyQt6.QtPrintSupport import QPrinter
    pr = QPrinter(QPrinter.PrinterMode.HighResolution)
    pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    pr.setOutputFileName(str(tmp_path / "p.pdf"))
    chek_pdf.print_html("".join(f"<p>{i}. non 4 000</p>" for i in range(150)), pr)
    assert (tmp_path / "p.pdf").read_bytes().count(b"/Type /Page\n") > 1
