"""
The shop's phone page: everything the PC window can do, over an encrypted channel.

WHY NOT SIMPLY HTTPS
    Customers may be on the shop's Wi-Fi, so nothing may cross it readable: not the
    password of TAHRIR, not a token that could be stolen and used. But nobody can
    issue a certificate for 192.168.1.5, and phones treat a self-signed one as an
    attack. So the page is served over HTTP and every message is sealed here.

THE KEY NEVER CROSSES THE NETWORK
    The PC shows a QR code: http://<ip>:8000/#<code>. A browser does not send the
    part after '#'. Both sides derive their keys from the code (16 letters, about 79
    bits, good for one pairing within ten minutes); the phone proves it has the code
    by sealing its first message, and both add fresh randomness to it for a session.
    Typing the code into the page works the same way: the page uses it, never sends it.

A MESSAGE
    {"id": session, "n": number, "box": "iv.ciphertext.tag"}: AES-256-CTR, then
    HMAC-SHA256 over the id, the number, the direction and the box. `n` may be used
    once, so a recorded message cannot be played again, and an answer is bound to its
    question. (CTR + HMAC and not GCM: outside HTTPS a browser has no crypto of its
    own, and this is what the bundled CryptoJS can do.)

WHAT THIS DOES NOT STOP
    Someone who actively takes over the Wi-Fi (poses as the router) could hand the
    phone a changed page before it is opened. Listening in, the easy and common
    attack, gets nothing. A separate guest network closes the rest.

Voice cannot reach any of this. TAHRIR asks for the password on each phone. A lost
phone is cut off by changing that password, or by restarting JARVIS.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from core import dokon_chek, dokon_edit, dokon_parol, dokon_yangi

STATIC = Path(__file__).parent / "static"
FILES = {                       # the only files served
    "/": ("shop.html", "text/html; charset=utf-8"),
    "/shop.js": ("shop.js", "text/javascript; charset=utf-8"),
    "/shop-mic.js": ("shop-mic.js", "text/javascript; charset=utf-8"),
    "/crypto-js.min.js": ("crypto-js.min.js", "text/javascript; charset=utf-8"),
}
HEADERS = {
    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; "
                               "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
                               "frame-ancestors 'none'",
}
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I/L
CODE_LEN = 16
LIFE = 24 * 3600                # a phone pairs again after this long, however busy
IDLE = 12 * 3600                # ... or when it was not heard from for this long
MAX_BODY = 200_000
MAX_PHONES = 10


# ── Sealing ──────────────────────────────────────────────────────────────────

class BadBox(Exception):
    """Not sealed with our key, damaged, or meant for something else."""


def _mac(key: bytes, text: str | bytes) -> bytes:
    return hmac.new(key, text.encode() if isinstance(text, str) else text, hashlib.sha256).digest()


def _ctr(key: bytes, iv: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
    return c.update(data) + c.finalize()


class Keys:
    """Two keys for each direction, from one secret."""

    def __init__(self, root: bytes):
        self.root = root
        self._k = {(d, u): _mac(root, f"{d}-{u}") for d in ("req", "res") for u in ("enc", "mac")}

    def seal(self, direction: str, who: str, n: int, obj) -> str:
        iv = secrets.token_bytes(16)
        ct = _ctr(self._k[direction, "enc"], iv, json.dumps(obj, ensure_ascii=False).encode())
        body = base64.b64encode(iv).decode() + "." + base64.b64encode(ct).decode()
        tag = _mac(self._k[direction, "mac"], f"{direction}|{who}|{n}|{body}")
        return body + "." + base64.b64encode(tag).decode()

    def open(self, direction: str, who: str, n: int, box: str) -> dict:
        try:
            body, _, tag = box.rpartition(".")
            want = _mac(self._k[direction, "mac"], f"{direction}|{who}|{n}|{body}")
            if not hmac.compare_digest(want, base64.b64decode(tag, validate=True)):
                raise BadBox
            iv, ct = (base64.b64decode(x, validate=True) for x in body.split("."))
            obj = json.loads(_ctr(self._k[direction, "enc"], iv, ct))
        except BadBox:
            raise
        except Exception as e:
            raise BadBox from e
        if not isinstance(obj, dict):
            raise BadBox
        return obj


def root_of(code: str) -> bytes:
    return _mac(b"jarvis-shop-phone-1", "".join(c for c in code.upper() if c in CODE_CHARS))


def pair_id(root: bytes) -> str:
    return _mac(root, "id").hex()[:32]


class Phone:
    """One paired phone."""

    def __init__(self, sid: str, root: bytes):
        self.sid, self.keys = sid, Keys(root)
        self.born = self.heard = time.monotonic()
        self.password = dokon_parol.changes     # a new password drops the other phones
        self.opening = -1               # the opening of TAHRIR it typed the password for
        self._floor, self._seen = 0, set()

    def fresh(self, n: int) -> bool:
        """True once for each number. They may arrive out of order."""
        if n <= self._floor or n in self._seen:
            return False
        self._seen.add(n)
        if len(self._seen) > 512:
            self._floor = sorted(self._seen)[256]
            self._seen = {x for x in self._seen if x > self._floor}
        return True

    @property
    def unlocked(self) -> bool:
        return dokon_edit.is_open() and self.opening == dokon_edit.opening()


# ── What a phone can ask for ─────────────────────────────────────────────────

def _no(text: str) -> dict:
    return {"ok": False, "text": text}


_LOCKED = "Tahrir rejimi yopiq — TAHRIR'ni bosib, parolni yozing."


class ShopPhones:
    def __init__(self):
        self._lock = threading.Lock()
        self._codes: dict[str, tuple[bytes, float]] = {}     # pair id -> (root, expires)
        self._phones: dict[str, Phone] = {}
        self._log: list[dict] = []
        self._log_no = 0
        self.status = "sleeping"
        # Wired by main.py. All may be called from a worker thread.
        self.on_free: Callable[[bool], None] = lambda on: None
        self.is_free: Callable[[], bool] = lambda: False
        self.on_interrupt: Callable[[], None] = lambda: None
        self.on_paired: Callable[[], None] | None = None
        self.on_text: Callable[[str], None] = lambda text: None
        self.on_audio: Callable[[bytes], None] = lambda pcm: None

    # ── pairing ──────────────────────────────────────────────────────────────

    def new_code(self, seconds: int = 600) -> str:
        """A code for one phone, "ABCD-EFGH-JKMN-PQRS". The one before it dies."""
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(CODE_LEN))
        root = root_of(code)
        with self._lock:
            self._codes = {pair_id(root): (root, time.monotonic() + seconds)}
        return "-".join(code[i:i + 4] for i in range(0, CODE_LEN, 4))

    def pair(self, who: str, n: int, box: str) -> str | None:
        """The phone's first message; returns the sealed answer, or None."""
        with self._lock:
            root, until = self._codes.get(who, (b"", 0.0))
            if time.monotonic() >= until:
                return None
            keys = Keys(root)
            try:
                theirs = str(keys.open("req", who, n, box)["rnd"])
            except (BadBox, KeyError):
                return None                 # the code is not used up by a wrong guess
            del self._codes[who]
            ours, sid = secrets.token_hex(32), secrets.token_hex(16)
            self._phones[sid] = Phone(sid, _mac(root, f"session|{theirs}|{ours}"))
            while len(self._phones) > MAX_PHONES:
                del self._phones[min(self._phones, key=lambda s: self._phones[s].heard)]
        if self.on_paired:
            self.on_paired()
        return keys.seal("res", who, n, {"sid": sid, "rnd": ours})

    def call(self, sid: str, n: int, box: str) -> str | None:
        """One sealed request; returns the sealed answer, or None when the phone
        is unknown or the message is not genuine."""
        with self._lock:
            phone = self._phones.get(sid)
            if phone is None:
                return None
            now = time.monotonic()
            if (now - phone.heard > IDLE or now - phone.born > LIFE
                    or phone.password != dokon_parol.changes):
                del self._phones[sid]
                return None
            try:
                ask = phone.keys.open("req", sid, n, box)
            except BadBox:
                return None
            if not phone.fresh(n):
                return phone.keys.seal("res", sid, n, _no("Takroriy so'rov."))
            phone.heard = time.monotonic()
        return phone.keys.seal("res", sid, n, self.handle(phone, ask))

    # ── the log ──────────────────────────────────────────────────────────────

    def note(self, msg: dict) -> None:
        """A message main.py broadcasts: a line of the conversation, or the status."""
        if msg.get("type") == "status":
            self.status = str(msg.get("state", ""))
        elif msg.get("type") == "log":
            self._log_no += 1
            self._log = self._log[-99:] + [{"n": self._log_no, "who": str(msg.get("speaker", "")),
                                            "text": str(msg.get("text", ""))}]

    # ── requests ─────────────────────────────────────────────────────────────

    def handle(self, phone: Phone, ask: dict) -> dict:
        fn = getattr(self, "_do_" + str(ask.get("do", "")), None)
        if fn is None:
            return _no("Noma'lum so'rov.")
        try:
            return fn(phone, ask) or {"ok": True}
        except (dokon_chek.ChekError, dokon_parol.ParolError) as e:
            return _no(str(e))
        except Exception as e:
            print(f"[Phone] {ask.get('do')}: {type(e).__name__}: {e}")
            return _no("Xato yuz berdi, qayta urinib ko'ring.")

    def _do_state(self, phone, ask):
        """Everything on screen; asked for about once a second."""
        since = int(ask.get("log") or 0)
        c = dokon_chek.snapshot()
        chek = {k: c[k] for k in ("state", "no", "lines", "total", "unresolved", "error")}
        chek["pdf"] = bool(c["file"])
        edit = {"open": False}
        if phone.unlocked:
            edit = {**dokon_edit.state(), "new": dokon_yangi.waiting()}
        # A restart numbers the log from 1 again: then send it all.
        log = [x for x in self._log if x["n"] > since or since > self._log_no]
        return {"ok": True, "status": self.status, "free": bool(self.is_free()),
                "chek": chek, "edit": edit, "log": log, "log_no": self._log_no}

    def _do_say(self, phone, ask):
        text = " ".join(str(ask.get("text") or "").split())[:500]
        if text:
            self.on_text(text)

    def _do_audio(self, phone, ask):
        self.on_audio(base64.b64decode(str(ask.get("pcm") or "")))

    def _do_interrupt(self, phone, ask):
        self.on_interrupt()

    def _do_free(self, phone, ask):
        self.on_free(ask.get("on") is True)

    # the receipt: the same calls as the buttons of gui/chek_panel. It is opened
    # by voice; there is no button for that.

    def _do_chek(self, phone, ask):
        op, row, value = ask.get("op"), ask.get("row"), ask.get("value")
        if op == "qty":
            dokon_chek.set_qty(row, value)
        elif op == "price":
            dokon_chek.set_price(row, value)
        elif op == "choose":
            dokon_chek.choose(row, int(value))
        elif op == "remove":
            dokon_chek.remove(row)
        elif op == "finish":
            dokon_chek.finish()
        elif op == "reopen":
            dokon_chek.reopen()
        elif op == "cancel":
            dokon_chek.cancel()
        else:
            return _no("Noma'lum amal.")

    def _do_pdf(self, phone, ask):
        c = dokon_chek.snapshot()
        if not c["file"]:
            return _no("Tayyor chek fayli yo'q.")
        return {"ok": True, "name": Path(c["file"]).name,
                "pdf": base64.b64encode(Path(c["file"]).read_bytes()).decode()}

    # edit mode

    def _do_unlock(self, phone, ask):
        dokon_edit.unlock(ask.get("password"))
        phone.opening = dokon_edit.opening()

    def _do_lock(self, phone, ask):
        if phone.unlocked:
            dokon_edit.close_mode()

    def _do_confirm(self, phone, ask):
        if not phone.unlocked:
            return _no(_LOCKED)
        return dokon_edit.resolve(str(ask.get("id", "")), ask.get("yes") is True)

    def _do_save(self, phone, ask):
        if not phone.unlocked:
            return _no(_LOCKED)
        return dokon_yangi.save([p for p in ask.get("items") or [] if isinstance(p, dict)])

    def _do_forget(self, phone, ask):
        if not phone.unlocked:
            return _no(_LOCKED)
        return dokon_yangi.forget(str(ask.get("id", "")))

    def _do_password(self, phone, ask):
        if not phone.unlocked:
            return _no(_LOCKED)
        dokon_parol.change(ask.get("old"), ask.get("new"), ask.get("again"))
        phone.password = dokon_parol.changes
        return {"ok": True, "text": "Parol almashtirildi. Boshqa telefonlar uzildi."}


# ── The web side ─────────────────────────────────────────────────────────────

def build_app(phones: ShopPhones):
    """Four files and two addresses. The general dashboard (login, tokens, files,
    websockets) does not exist in shop mode."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def page(name: str, kind: str):
        async def send():
            return Response((STATIC / name).read_bytes(), media_type=kind, headers=HEADERS)
        return send

    for path, (name, kind) in FILES.items():
        app.get(path)(page(name, kind))

    async def sealed(req: Request, fn) -> Response:
        raw = b""
        async for part in req.stream():
            raw += part
            if len(raw) > MAX_BODY:
                return JSONResponse({"error": "size"}, status_code=413)
        try:
            d = json.loads(raw)
            who, n, box = d["id"], d["n"], d["box"]
            if not (isinstance(who, str) and type(n) is int and isinstance(box, str)):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return JSONResponse({"error": "form"}, status_code=400)
        answer = await asyncio.to_thread(fn, who, n, box)
        if answer is None:
            return JSONResponse({"error": "pair"}, status_code=401, headers=HEADERS)
        return JSONResponse({"box": answer}, headers=HEADERS)

    @app.post("/pair")
    async def pair(req: Request):
        return await sealed(req, phones.pair)

    @app.post("/call")
    async def call(req: Request):
        return await sealed(req, phones.call)

    return app
