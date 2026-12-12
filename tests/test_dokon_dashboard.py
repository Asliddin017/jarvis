"""The shop's phone page: sealed messages, one code per phone, the window's features."""
import asyncio
import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("cryptography")
from fastapi.testclient import TestClient  # noqa: E402

import dashboard.server as ds  # noqa: E402
from core import dokon_chek as chek  # noqa: E402
from core import dokon_edit as de  # noqa: E402
from core import dokon_parol as parol  # noqa: E402
from core import dokon_yangi as yangi  # noqa: E402
from dashboard import shop_phone as sp  # noqa: E402
from plugins import dokon_narx as dn  # noqa: E402
from plugins import dokon_tahrir as dt  # noqa: E402

POTATO = {"name": "kartoshka", "unit": "kg", "price": 12000, "amount": None,
          "listed": False, "choices": []}


class FakePhone:
    """What shop.js does, in Python."""

    def __init__(self, client, code):
        self.c, self.n = client, 0
        root = sp.root_of(code)
        who, keys = sp.pair_id(root), sp.Keys(root)
        self.paired = client.post("/pair", json={"id": who, "n": 1, "box": keys.seal("req", who, 1, {"rnd": "ab"})})
        if self.paired.status_code == 200:
            a = keys.open("res", who, 1, self.paired.json()["box"])
            self.sid, self.keys = a["sid"], sp.Keys(sp._mac(root, f"session|ab|{a['rnd']}"))

    def message(self, do, **more):
        self.n += 1
        return {"id": self.sid, "n": self.n, "box": self.keys.seal("req", self.sid, self.n, {"do": do, **more})}

    def ask(self, do, **more):
        m = self.message(do, **more)
        r = self.c.post("/call", json=m)
        assert r.status_code == 200, r.text
        return self.keys.open("res", self.sid, m["n"], r.json()["box"])


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "_shop_mode", lambda: True)
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    dn.write_table(tmp_path / "narxlar.xlsx", [dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1")])
    de.set_notifier(None)
    de.close_mode()
    chek.cancel()
    parol._wrong, parol._blocked_until = 0, 0.0
    srv = ds.DashboardServer()
    yield srv, TestClient(srv.app), tmp_path
    de.close_mode()
    chek.cancel()


@pytest.fixture
def phone(shop):
    srv, c, _ = shop
    return FakePhone(c, srv.new_key())


# ── the channel ──────────────────────────────────────────────────────────────

def test_the_code_is_not_in_what_a_browser_sends(shop):
    srv, _, _ = shop
    code = srv.new_key()
    before, _, after = srv.pairing_url(code).partition("#")
    assert after == code.replace("-", "") and len(after) == sp.CODE_LEN
    assert "?" not in before and after not in before


def test_a_code_pairs_one_phone(shop):
    srv, c, _ = shop
    code = srv.new_key()
    assert FakePhone(c, "AAAA-BBBB-CCCC-DDDD").paired.status_code == 401
    assert FakePhone(c, code).paired.status_code == 200          # a wrong guess did not use it up
    assert FakePhone(c, code).paired.status_code == 401


def test_an_old_code_does_not_pair(shop):
    srv, c, _ = shop
    assert FakePhone(c, srv.new_key(expiry_secs=0)).paired.status_code == 401
    first, second = srv.new_key(), srv.new_key()
    assert FakePhone(c, first).paired.status_code == 401         # replaced on the screen
    assert FakePhone(c, second).paired.status_code == 200


def test_knowing_the_pair_id_is_not_enough(shop):
    """Who listens in sees the id, but cannot seal with the code's key."""
    srv, c, _ = shop
    code = srv.new_key()
    who, other = sp.pair_id(sp.root_of(code)), sp.Keys(b"x" * 32)
    r = c.post("/pair", json={"id": who, "n": 1, "box": other.seal("req", who, 1, {"rnd": "ab"})})
    assert r.status_code == 401
    assert FakePhone(c, code).paired.status_code == 200


def test_the_password_does_not_cross_the_network_readable(phone):
    m = phone.message("unlock", password=parol.DEFAULT)
    sent = m["box"].encode() + b"".join(base64.b64decode(x) for x in m["box"].split("."))
    assert parol.DEFAULT.encode() not in sent and b"unlock" not in sent


def test_a_recorded_message_does_nothing_the_second_time(phone):
    m = phone.message("unlock", password=parol.DEFAULT)
    phone.c.post("/call", json=m)
    assert de.is_open()
    de.close_mode()
    r = phone.c.post("/call", json=m)
    assert not phone.keys.open("res", phone.sid, m["n"], r.json()["box"])["ok"]
    assert not de.is_open()


def test_a_changed_message_is_refused(phone):
    m = phone.message("unlock", password=parol.DEFAULT)
    iv, ct, tag = m["box"].split(".")
    raw = bytearray(base64.b64decode(ct))
    raw[-3] ^= 1
    for bad in ({**m, "n": m["n"] + 1}, {**m, "id": "0" * 32}, {**m, "box": "x"}, {**m, "box": "ў.ў.ў"},
                {**m, "box": ".".join((iv, base64.b64encode(raw).decode(), tag))}):
        assert phone.c.post("/call", json=bad).status_code == 401
    assert not de.is_open()


def test_an_answer_cannot_be_turned_into_a_question(phone):
    m = phone.message("state")
    box = phone.c.post("/call", json=m).json()["box"]
    with pytest.raises(sp.BadBox):
        phone.keys.open("req", phone.sid, m["n"], box)


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"id":1,"n":1,"box":"x"}', b'{"id":"a","n":true,"box":"x"}',
                                  b"\xff"])
def test_nonsense_is_refused(shop, body):
    _, c, _ = shop
    for path in ("/pair", "/call"):
        assert c.post(path, content=body).status_code == 400
    assert c.post("/call", content=b"x" * (sp.MAX_BODY + 1)).status_code == 413


def test_numbers_are_used_once_in_any_order():
    p = sp.Phone("a", b"k")
    assert [p.fresh(n) for n in (5, 3, 5, 4, 3)] == [True, True, False, True, False]
    assert all(p.fresh(n) for n in range(10, 2000))
    assert not any(p.fresh(n) for n in range(1, 2000))
    assert len(p._seen) <= 512


def test_the_general_dashboard_is_not_there(shop):
    srv, c, _ = shop
    paths = {r.path for r in srv.app.routes}
    assert paths == {*sp.FILES, "/pair", "/call"}
    for path in sp.FILES:
        r = c.get(path)
        assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]


def test_outside_shop_mode_the_general_dashboard_stays(shop, monkeypatch):
    monkeypatch.setattr(ds, "_shop_mode", lambda: False)
    monkeypatch.setattr(ds, "_UPLOAD_OK", False)   # light install has no python-multipart
    srv = ds.DashboardServer()
    c = TestClient(srv.app)
    key = srv.new_key()
    assert srv.shop is None and srv.pairing_url(key).endswith("/auto-login?key=" + key)
    assert c.post("/login", json={"pin": key}).json()["token"]
    assert c.post("/call", json={}).status_code == 404


# ── edit mode ────────────────────────────────────────────────────────────────

def test_password_then_confirm_saves(phone, shop):
    assert not phone.ask("unlock", password="x")["ok"] and not de.is_open()
    assert not phone.ask("unlock", password=["a"])["ok"] and not de.is_open()
    assert phone.ask("unlock", password=parol.DEFAULT)["ok"]
    dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    e = phone.ask("state")["edit"]
    assert e["open"] and "17 000" in e["pending"]["text"]
    assert phone.ask("confirm", id=e["pending"]["id"], yes=True)["ok"]
    assert dn.read_table(shop[2] / "narxlar.xlsx")[0].price == 17000
    phone.ask("lock")
    assert not de.is_open()


def test_remembered_prices_are_saved(phone, shop):
    yangi.remember([POTATO])
    phone.ask("unlock", password=parol.DEFAULT)
    [e] = phone.ask("state")["edit"]["new"]
    assert (e["name"], e["price"]) == ("kartoshka", 12000)
    assert phone.ask("save", items=[{"id": e["id"], "unit": "kg"}])["ok"]
    assert dn.read_table(shop[2] / "narxlar.xlsx")[-1].name == "Kartoshka 1kg"
    assert phone.ask("state")["edit"]["new"] == []


def test_open_elsewhere_is_not_open_on_this_phone(phone, shop):
    """The owner opened TAHRIR on the PC; a paired phone without the password waits."""
    yangi.remember([POTATO])
    de.open_mode()
    dt.run({"amal": "narx", "tovar": "Кола(1.5)", "narx": 17000})
    entry = {"id": yangi.waiting()[0]["id"], "unit": "kg"}
    assert phone.ask("state")["edit"] == {"open": False}
    tries = [phone.ask("save", items=[entry]), phone.ask("forget", id=entry["id"]),
             phone.ask("confirm", id=de.pending()["id"], yes=True),
             phone.ask("password", old=parol.DEFAULT, new="yangi1", again="yangi1")]
    assert not any(r["ok"] for r in tries)
    phone.ask("lock")
    assert de.is_open() and yangi.waiting() and de.pending()
    assert [i.price for i in dn.read_table(shop[2] / "narxlar.xlsx")] == [16000]
    # with the password it joins in; the next opening needs the password again
    phone.ask("unlock", password=parol.DEFAULT)
    assert phone.ask("state")["edit"]["pending"]
    de.close_mode()
    de.open_mode()
    assert phone.ask("state")["edit"] == {"open": False}


def test_password_is_changed(phone):
    phone.ask("unlock", password=parol.DEFAULT)
    assert not phone.ask("password", old="x", new="yangi1", again="yangi1")["ok"]
    assert phone.ask("password", old=parol.DEFAULT, new="yangi1", again="yangi1")["ok"]
    phone.ask("lock")
    assert not phone.ask("unlock", password=parol.DEFAULT)["ok"]
    assert phone.ask("unlock", password="yangi1")["ok"]


def test_a_new_password_drops_the_other_phones(phone, shop):
    srv, c, _ = shop
    lost = FakePhone(c, srv.new_key())
    assert lost.ask("state")["ok"]
    phone.ask("unlock", password=parol.DEFAULT)
    assert not phone.ask("password", old="x", new="yangi1", again="yangi1")["ok"]
    assert lost.ask("state")["ok"]                                   # nothing was changed
    assert phone.ask("password", old=parol.DEFAULT, new="yangi1", again="yangi1")["ok"]
    assert c.post("/call", json=lost.message("state")).status_code == 401
    assert phone.ask("state")["ok"]
    parol.change("yangi1", "yangi2", "yangi2")                       # in the PC window
    assert c.post("/call", json=phone.message("state")).status_code == 401


def test_a_busy_phone_pairs_again_after_a_day(phone, shop):
    p = shop[0].shop._phones[phone.sid]
    p.born -= sp.LIFE - 60
    assert phone.ask("state")["ok"]
    p.born -= 120
    assert phone.c.post("/call", json=phone.message("state")).status_code == 401


# ── the receipt, the mode, the conversation ──────────────────────────────────

def test_receipt_from_the_phone(phone):
    assert not phone.ask("chek", op="finish")["ok"]
    assert not phone.ask("checkout")["ok"]                        # no button: opened by voice
    chek.start()
    chek.add([chek.Line("kartoshka", qty=2, unit="kg")])
    [row] = phone.ask("state")["chek"]["lines"]
    assert row["total"] is None
    assert not phone.ask("chek", op="finish")["ok"]                  # a red row
    assert not phone.ask("chek", op="price", row=row["id"], value="abc")["ok"]
    assert phone.ask("chek", op="price", row=row["id"], value="12 000")["ok"]
    assert phone.ask("chek", op="qty", row=row["id"], value="3")["ok"]
    assert phone.ask("state")["chek"]["total"] == 36000
    assert phone.ask("chek", op="finish")["ok"]
    c = phone.ask("state")["chek"]
    assert c["state"] == "done" and "file" not in c
    if c["pdf"]:
        assert base64.b64decode(phone.ask("pdf")["pdf"]).startswith(b"%PDF")


def test_buttons_reach_the_assistant(phone, shop):
    srv, _, _ = shop
    got = []
    srv.shop.on_free, srv.shop.on_interrupt = got.append, lambda: got.append("jim")
    srv.shop.is_free = lambda: got[0]
    phone.ask("free", on=True)
    phone.ask("interrupt")
    assert got == [True, "jim"] and phone.ask("state")["free"] is True
    assert not phone.ask("handle")["ok"] and not phone.ask("")["ok"]


def test_text_and_voice_go_to_the_queues_of_the_loop(shop):
    srv, _, _ = shop

    async def go():
        srv._loop = asyncio.get_running_loop()
        await asyncio.to_thread(srv.shop.handle, None, {"do": "say", "text": " kola  qancha "})
        await asyncio.to_thread(srv.shop.handle, None, {"do": "audio", "pcm": base64.b64encode(b"\1\2").decode()})
        return (await asyncio.wait_for(srv._command_queue.get(), 1),
                await asyncio.wait_for(srv._phone_audio_queue.get(), 1))

    assert asyncio.run(go()) == ("kola qancha", {"data": b"\1\2", "mime_type": "audio/pcm"})


def test_the_log_is_sent_once(phone, shop):
    srv, _, _ = shop
    asyncio.run(srv.broadcast({"type": "log", "speaker": "jarvis", "text": "16 ming"}))
    s = phone.ask("state", log=0)
    assert [x["text"] for x in s["log"]] == ["16 ming"]
    assert phone.ask("state", log=s["log_no"])["log"] == []
    assert len(phone.ask("state", log=999)["log"]) == 1              # JARVIS was restarted
