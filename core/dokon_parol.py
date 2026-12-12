"""
The password of edit mode (TAHRIR), for the PC window and the phone alike.

Until the owner changes it, it is DEFAULT. A changed one is kept as a salted hash
in magazin/parol.json: in that folder because it is the one the owner carries over
when the program is updated.

Forgotten: delete magazin/parol.json and the password is DEFAULT again. That is no
weaker than the rest: whoever can delete a file there can also open the price table
itself. The password keeps people at the counter out of TAHRIR, not out of Windows.

Five wrong tries in a row, wherever they are made, close the door for a minute.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

DEFAULT = "root123"
FILE_NAME = "parol.json"
MIN_LEN, MAX_LEN = 4, 64
TRIES, WAIT = 5, 60
_ROUNDS = 200_000

_lock = threading.Lock()
changes = 0             # times changed since the start; phones paired before are dropped
_wrong = 0
_blocked_until = 0.0


class ParolError(Exception):
    """Refused; the message is for the user (Uzbek)."""


def _path() -> Path:
    from plugins import dokon_narx
    return dokon_narx._folder() / FILE_NAME


def _hash(password: str, salt: bytes, rounds: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)


def _matches(password: str) -> bool:
    p = _path()
    try:
        d = json.loads(p.read_text("utf-8"))
        return hmac.compare_digest(_hash(password, bytes.fromhex(d["salt"]), int(d["rounds"])),
                                   bytes.fromhex(d["hash"]))
    except FileNotFoundError:
        return hmac.compare_digest(password.encode("utf-8"), DEFAULT.encode("utf-8"))
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as e:
        # Never fall back to the default here: a damaged file is not a reset.
        print(f"[Parol] {p} cannot be read: {e}")
        raise ParolError(f"Parol fayli o'qilmadi: magazin/{FILE_NAME}. Uni o'chirsangiz, "
                         "boshlang'ich parol qaytadi.") from None


def _check(password) -> None:
    """Call with the lock held."""
    global _wrong, _blocked_until
    left = _blocked_until - time.monotonic()
    if left > 0:
        raise ParolError(f"Ko'p marta xato terildi. {int(left) + 1} soniyadan keyin urinib ko'ring.")
    password = str(password or "")
    if not password:
        raise ParolError("Parolni yozing.")
    if len(password) <= MAX_LEN and _matches(password):
        _wrong = 0
        return
    _wrong += 1
    if _wrong >= TRIES:
        _wrong, _blocked_until = 0, time.monotonic() + WAIT
        raise ParolError(f"Parol noto'g'ri. {WAIT} soniyadan keyin qayta urinib ko'ring.")
    raise ParolError(f"Parol noto'g'ri. Yana {TRIES - _wrong} ta urinish qoldi.")


def check(password) -> None:
    """Raises ParolError unless the password is right."""
    with _lock:
        _check(password)


def change(old, new, again) -> None:
    """The old password, then the new one twice. Raises ParolError."""
    new, again = str(new or ""), str(again or "")
    with _lock:
        _check(old)
        if not MIN_LEN <= len(new) <= MAX_LEN:
            raise ParolError(f"Yangi parol kamida {MIN_LEN} ta belgidan iborat bo'lsin"
                             f" (ko'pi bilan {MAX_LEN}).")
        if new != new.strip():
            raise ParolError("Yangi parolning boshida yoki oxirida bo'sh joy bor.")
        if new != again:
            raise ParolError("Yangi parol ikki xil yozildi. Ikkalasini qayta yozing.")
        if new == str(old):
            raise ParolError("Yangi parol eskisi bilan bir xil.")
        salt, p = secrets.token_bytes(16), _path()
        tmp = p.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps({"salt": salt.hex(), "rounds": _ROUNDS,
                                       "hash": _hash(new, salt, _ROUNDS).hex()}), "utf-8")
            os.replace(tmp, p)
        except OSError as e:
            raise ParolError(f"Parol saqlanmadi: {e}") from None
        global changes
        changes += 1
