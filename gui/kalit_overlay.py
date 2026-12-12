"""The optional second Gemini key: a small window behind ⚙.

When the first key runs out, the conversation goes on with this one (core/gemini.py
chooses, core/carry.py brings the conversation along). A stored key is never shown,
only its last four characters.
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from gui.style import btn_css, px_font
from gui.theme import C

HELP = ("Ixtiyoriy. Birinchi kalitning limiti tugasa, JARVIS shu kalitga o'tadi va suhbat "
        "davom etadi.\n\nKalit boshqa Google loyihasidan bo'lsin: limit loyihaga beriladi, bitta "
        "loyihaning ikki kaliti bitta limitni bo'lishadi.")


def tail(key: str) -> str:
    return "••••" + key[-4:] if len(key) > 8 else "yo'q"


def check_key(key: str) -> str:
    """'' when Google accepts the key, 'bad' when it refuses it, 'offline' when
    that could not be found out. Listing the models does not use the quota."""
    from core import gemini
    try:
        client = gemini.client(key=key)     # kept: it closes itself when it is let go
        next(iter(client.models.list()), None)
        return ""
    except Exception as e:
        low = str(e).lower()
        return "bad" if gemini.is_key_error(low) or "permission_denied" in low else "offline"


class KalitOverlay(QWidget):
    closed = pyqtSignal()
    _checked = pyqtSignal(str, str)        # key, check_key()'s answer

    SIZE = (440, 330)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"KalitOverlay {{ background: {C.PANEL}; border: 1px solid {C.BORDER_B};"
                           " border-radius: 12px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)

        def label(text="", px=13, color=C.TEXT_MED):
            w = QLabel(text)
            w.setTextFormat(Qt.TextFormat.PlainText)
            w.setWordWrap(True)
            w.setFont(px_font(px))
            w.setStyleSheet(f"color: {color}; background: transparent;")
            lay.addWidget(w)
            return w

        label("IKKINCHI GEMINI KALITI", 15, C.PRI)
        label(HELP, 12)
        self.now = label()
        self.box = QLineEdit()
        self.box.setEchoMode(QLineEdit.EchoMode.Password)
        self.box.setMaxLength(200)
        self.box.setPlaceholderText("Ikkinchi kalitni shu yerga qo'ying")
        self.box.setFixedHeight(36)
        self.box.setFont(px_font(13))
        self.box.setStyleSheet(f"QLineEdit {{ background: {C.PANEL2}; color: {C.TEXT}; border: 1px solid "
                               f"{C.BORDER_B}; border-radius: 6px; padding: 4px 8px; }}")
        self.box.returnPressed.connect(self.save)
        lay.addWidget(self.box)
        self.note = label()
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(8)

        def button(text, slot, look):
            b = QPushButton(text)
            b.setFixedHeight(36)
            b.setFont(px_font(12))
            b.setStyleSheet(btn_css(look, "center"))
            b.clicked.connect(slot)
            row.addWidget(b)
            return b

        button("YOPISH", self._close, "dim")
        self.drop_btn = button("O'CHIRISH", self.drop, "dim")
        self.save_btn = button("SAQLASH", self.save, "primary")
        lay.addLayout(row)
        self._checked.connect(self._store)
        self._refresh()

    def _refresh(self) -> None:
        from memory.config_manager import load_api_keys
        d = load_api_keys()
        first, second = (str(d.get(k) or "").strip() for k in ("gemini_api_key", "gemini_api_key_2"))
        self.now.setText(f"1-kalit: {tail(first)}      2-kalit: {tail(second)}")
        self.drop_btn.setEnabled(bool(second))

    def _say(self, text: str, bad: bool = False) -> None:
        self.note.setText(text)
        self.note.setStyleSheet(f"color: {C.RED if bad else C.GREEN}; background: transparent;")

    def save(self) -> None:
        from memory.config_manager import load_api_keys
        key = "".join(self.box.text().split())
        if not self.save_btn.isEnabled():
            return
        if len(key) < 20:
            self._say("Kalitni to'liq qo'ying.", bad=True)
        elif key == str(load_api_keys().get("gemini_api_key") or "").strip():
            self._say("Bu birinchi kalitning o'zi. Boshqasini qo'ying.", bad=True)
        else:
            self.save_btn.setEnabled(False)
            self._say("Tekshirilmoqda…")
            threading.Thread(target=lambda: self._checked.emit(key, check_key(key)), daemon=True).start()

    def _store(self, key: str, answer: str) -> None:
        self.save_btn.setEnabled(True)
        if answer == "bad":
            self._say("Google bu kalitni qabul qilmadi. Saqlanmadi.", bad=True)
            return
        from memory.config_manager import update_config
        update_config(gemini_api_key_2=key)
        self.box.clear()
        self._refresh()
        self._say("Saqlandi. Kalit ishlaydi." if not answer else
                  "Saqlandi, lekin tekshirib bo'lmadi: internetni tekshiring.")

    def drop(self) -> None:
        from memory.config_manager import update_config
        update_config(gemini_api_key_2="")
        self._refresh()
        self._say("Ikkinchi kalit o'chirildi.")

    def _close(self) -> None:
        self.hide()
        self.closed.emit()
        self.deleteLater()
