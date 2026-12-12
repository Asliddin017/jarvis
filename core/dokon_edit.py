"""
Shop edit mode — the one switch that lets JARVIS change the price table.

Opened ONLY with a TAHRIR button: on the owner's paired phone (dashboard) or in the
PC window, and a typed password (core/dokon_parol). Never by voice: a customer
hears every spoken pass-phrase. It closes by itself after `seconds` (5 minutes).

The password is asked on each device. A phone on which it was not typed cannot
confirm or save anything while the mode is open elsewhere; `opening` tells one
opening from the next for that check (dashboard/shop_phone.py).

While open, the dokon_tahrir tool does not write anything itself. It PROPOSES
one change at a time — a waiting change is never replaced (with an `apply` callable that performs it); the owner sees the
change on the phone or in the window and presses Tasdiqlash or Bekor qilish, which calls
`resolve`. Nothing is written unless the mode is still open and the id
matches the change on screen.

One instance per process (a plain module), shared by the plugin running on a
worker thread and the dashboard running on the asyncio loop — hence the lock.
`set_notifier` is wired by main.py to the PC window (phones ask for `state`); the
messages are plain dicts:
    {"type": "edit_mode",    "open": bool, "left": seconds}
    {"type": "edit_pending", "id": str, "text": str}
    {"type": "edit_result",  "ok": bool, "text": str, "id": str}   id: the change
                             answered; absent when remembered prices were saved
    {"type": "edit_new"}     a price was remembered meanwhile (core/dokon_yangi)
"""
from __future__ import annotations

import secrets
import threading
import time
from typing import Callable

DEFAULT_SECONDS = 300

_lock = threading.RLock()
# One writer of the price table at a time. Kept here because the plugin loader can
# load a plugin file twice, and each copy would have a lock of its own.
write_lock = threading.Lock()
_until = 0.0
_opening = 0
_pending: dict | None = None
_timer: threading.Timer | None = None
_notifier: Callable[[dict], None] | None = None


def set_notifier(fn: Callable[[dict], None] | None) -> None:
    global _notifier
    _notifier = fn


def _notify(msg: dict) -> None:
    fn = _notifier
    if fn is None:
        return
    try:
        fn(msg)
    except Exception as e:
        print(f"[DokonEdit] notify failed: {e}")


def is_open() -> bool:
    return time.monotonic() < _until


def seconds_left() -> int:
    return max(0, int(round(_until - time.monotonic())))


def opening() -> int:
    """A number that is new each time the mode goes from closed to open."""
    return _opening


def unlock(password) -> None:
    """Open the mode, or keep it open, for someone who typed the password.
    Raises dokon_parol.ParolError."""
    from core import dokon_parol
    dokon_parol.check(password)
    open_mode()


def state() -> dict:
    """What a phone that has just connected needs to draw."""
    with _lock:
        p = _pending if is_open() else None
        return {"open": is_open(), "left": seconds_left(),
                "pending": ({"id": p["id"], "text": p["text"]} if p else None)}


def open_mode(seconds: int = DEFAULT_SECONDS) -> None:
    """Without a password: for `unlock` and the tests. Buttons call `unlock`."""
    global _until, _timer, _opening
    with _lock:
        if not is_open():
            _opening += 1
        _until = time.monotonic() + max(0, seconds)
        if _timer:
            _timer.cancel()
        _timer = threading.Timer(max(0, seconds) + 0.2, _expire)
        _timer.daemon = True
        _timer.start()
    _notify({"type": "edit_mode", "open": is_open(), "left": seconds_left()})


def close_mode() -> None:
    global _until, _pending, _timer
    with _lock:
        _until = 0.0
        _pending = None
        if _timer:
            _timer.cancel()
            _timer = None
    _notify({"type": "edit_mode", "open": False, "left": 0})


def _expire() -> None:
    with _lock:
        if is_open():          # reopened meanwhile: a newer timer owns it
            return
    close_mode()


def propose(kind: str, text: str, apply: Callable[[], str]) -> str | None:
    """Put one change on the phone for confirmation; returns its id, or None
    when edit mode is closed or another change is still waiting.

    A waiting change is NEVER replaced. If it were, a second request (from
    anyone near the microphone) could swap the card on the phone a moment
    before the owner taps Tasdiqlash, and the owner would confirm a change
    they never read. The owner answers (or cancels) the first one; the
    proposal can then be made again."""
    global _pending
    pid = secrets.token_hex(8)
    with _lock:
        if not is_open() or _pending is not None:
            return None
        _pending = {"id": pid, "kind": kind, "text": text, "apply": apply}
    _notify({"type": "edit_pending", "id": pid, "text": text})
    return pid


def pending() -> dict | None:
    with _lock:
        p = _pending
        return {"id": p["id"], "kind": p["kind"], "text": p["text"]} if p else None


def resolve(pid: str, ok: bool) -> dict:
    """The owner's answer, from the phone or the window. Returns {"ok": bool, "text": str}."""
    global _pending
    result: dict = {}
    with _lock:
        p = _pending
        if not p or p["id"] != pid:
            result = {"ok": False, "text": "Bu so'rov eskirgan — JARVIS'dan qaytadan so'rang."}
            p = None
        else:
            _pending = None
            if not ok:
                result = {"ok": False, "text": f"Bekor qilindi: {p['text']}"}
                p = None
            elif not is_open():
                result = {"ok": False, "text": "Tahrir rejimi yopilgan — hech narsa saqlanmadi."}
                p = None
    if p is not None:          # run the write outside the lock
        try:
            result = {"ok": True, "text": p["apply"]()}
        except Exception as e:
            result = {"ok": False, "text": f"Saqlanmadi: {e}"}
    _notify({"type": "edit_result", "id": pid, **result})
    return result
