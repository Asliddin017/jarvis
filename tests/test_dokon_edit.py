"""Edit mode: opened from the phone, closes by itself, confirms one change."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import dokon_edit as de  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    msgs = []
    de.set_notifier(msgs.append)
    de.close_mode()
    msgs.clear()
    yield msgs
    de.close_mode()
    de.set_notifier(None)


def test_closed_by_default():
    assert not de.is_open()


def test_open_and_left(fresh):
    de.open_mode(300)
    assert de.is_open() and 298 <= de.seconds_left() <= 300
    assert fresh[-1] == {"type": "edit_mode", "open": True, "left": 300}


def test_expiry_closes_and_notifies(fresh):
    de.open_mode(0)
    assert not de.is_open()
    time.sleep(0.5)
    assert fresh[-1] == {"type": "edit_mode", "open": False, "left": 0}


def test_confirm_runs_apply(fresh):
    de.open_mode(300)
    calls = []
    pid = de.propose("narx", "Kola: 1 → 2", lambda: calls.append(1) or "Saqlandi")
    assert fresh[-1] == {"type": "edit_pending", "id": pid, "text": "Kola: 1 → 2"}
    assert de.resolve(pid, True) == {"ok": True, "text": "Saqlandi"}
    assert calls == [1] and de.pending() is None


def test_reject_does_not_apply():
    de.open_mode(300)
    calls = []
    pid = de.propose("narx", "x", lambda: calls.append(1) or "")
    assert de.resolve(pid, False)["ok"] is False
    assert calls == []


def test_confirm_after_close_refused():
    de.open_mode(300)
    calls = []
    pid = de.propose("narx", "x", lambda: calls.append(1) or "")
    de.close_mode()
    assert de.resolve(pid, True)["ok"] is False
    assert calls == []


def test_waiting_change_is_never_replaced(fresh):
    de.open_mode(300)
    calls = []
    first = de.propose("narx", "a", lambda: calls.append("a") or "")
    assert de.propose("narx", "b", lambda: calls.append("b") or "") is None
    assert de.pending()["text"] == "a"
    assert [m for m in fresh if m["type"] == "edit_pending"] == [
        {"type": "edit_pending", "id": first, "text": "a"}]
    assert de.resolve(first, True)["ok"] is True
    assert de.propose("narx", "b", lambda: calls.append("b") or "") is not None
    assert calls == ["a"]


def test_wrong_id_refused():
    de.open_mode(300)
    calls = []
    pid = de.propose("narx", "a", lambda: calls.append("a") or "")
    assert de.resolve("deadbeef", True)["ok"] is False
    assert de.resolve(pid, True)["ok"] is True
    assert calls == ["a"]


def test_propose_refused_when_closed():
    assert de.propose("narx", "a", lambda: "") is None


def test_apply_error_reported():
    de.open_mode(300)
    def boom():
        raise RuntimeError("Excel ochiq")
    pid = de.propose("narx", "x", boom)
    r = de.resolve(pid, True)
    assert r["ok"] is False and "Excel ochiq" in r["text"]
