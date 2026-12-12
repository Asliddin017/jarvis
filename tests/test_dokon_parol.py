"""The password of edit mode: default, change, reset, wrong tries."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import dokon_edit as de  # noqa: E402
from core import dokon_parol as parol  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    monkeypatch.setattr(parol, "_wrong", 0)
    monkeypatch.setattr(parol, "_blocked_until", 0.0)
    de.set_notifier(None)
    de.close_mode()
    yield tmp_path
    de.close_mode()


def wrong(text):
    with pytest.raises(parol.ParolError) as e:
        parol.check(text)
    return str(e.value)


def test_first_password():
    parol.check("root123")
    for x in ("", None, "ROOT123", "root123 ", "x" * 10_000):
        wrong(x)


def test_change_and_keep_only_a_hash(fresh):
    parol.change("root123", "yangi-Парол", "yangi-Парол")
    parol.check("yangi-Парол")
    wrong("root123")
    assert "yangi" not in (fresh / "parol.json").read_text("utf-8")


@pytest.mark.parametrize("old,new,again", [
    ("xato", "dokon2026", "dokon2026"),          # the old one is wrong
    ("root123", "dokon2026", "dokon2027"),
    ("root123", "abc", "abc"),
    ("root123", "", ""),
    ("root123", " dokon", " dokon"),
    ("root123", "root123", "root123"),
])
def test_refused_changes_leave_the_old_password(old, new, again):
    with pytest.raises(parol.ParolError):
        parol.change(old, new, again)
    parol.check("root123")


def test_deleting_the_file_brings_the_first_password_back(fresh):
    parol.change("root123", "dokon2026", "dokon2026")
    (fresh / "parol.json").unlink()
    parol.check("root123")


@pytest.mark.parametrize("text", ["", "{}", "[]", '{"salt": 1}', "\x00"])
def test_damaged_file_is_not_a_reset(fresh, text):
    (fresh / "parol.json").write_text(text, "utf-8")
    assert "o'qilmadi" in wrong("root123")


def test_five_wrong_tries_cost_a_minute(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(parol.time, "monotonic", lambda: now[0])
    for _ in range(5):
        wrong("x")
    assert "soniyadan keyin" in wrong("root123")      # even the right one
    with pytest.raises(parol.ParolError):
        parol.change("root123", "dokon2026", "dokon2026")
    now[0] += 61
    parol.check("root123")


def test_unlock_opens_the_mode():
    with pytest.raises(parol.ParolError):
        de.unlock("x")
    assert not de.is_open()
    de.unlock("root123")
    assert de.is_open()
