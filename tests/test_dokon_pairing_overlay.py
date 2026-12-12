"""The 'phone connected' card must not stay over the TAHRIR password box."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from gui.overlays import RemoteKeyOverlay  # noqa: E402

APP = QApplication.instance() or QApplication([])


def _wait(cond, secs=4.0):
    end = time.monotonic() + secs
    while time.monotonic() < end and not cond():
        APP.processEvents()
        time.sleep(0.02)
    return cond()


def test_connected_card_goes_away_by_itself():
    ov = RemoteKeyOverlay("http://192.168.1.5:8000", "ABC123")
    closed = []
    ov.closed.connect(lambda: closed.append(1))
    ov.show()
    ov.mark_connected()
    assert ov.isVisible()                         # the owner sees "connected" first
    assert _wait(lambda: not ov.isVisible())
    assert closed == [1]


def test_closing_twice_tells_once():
    ov = RemoteKeyOverlay("http://192.168.1.5:8000", "ABC123")
    closed = []
    ov.closed.connect(lambda: closed.append(1))
    ov.show()
    ov._do_close()
    ov._do_close()                                # the timer fires after TAHRIR closed it
    assert closed == [1]
