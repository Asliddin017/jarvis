"""gui/tahrir_panel.py — edit mode in the PC window (shop mode).

First the password (core/dokon_parol). After it, the same two things the owner's
phone shows while TAHRIR is on, and a page to change the password:
  - a price change or a new product asked for by voice, waiting for TASDIQLASH;
  - the prices JARVIS was told at the checkout (core/dokon_yangi), with SAQLASH.

The rules live in core/dokon_edit and core/dokon_yangi; this only draws and passes
clicks on. The list is not redrawn by itself when a new price arrives, and buttons
that have just appeared wake up after a moment, so a click aimed at something else
never saves what nobody has read. Excel is written on a worker thread."""
from __future__ import annotations

import threading
import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from core import dokon_edit, dokon_parol, dokon_yangi
from core.dokon_chek import fmt
from gui.chek_panel import _label
from gui.style import btn_css, px_font, scroll_css
from gui.theme import C
from gui.widgets import HoloPanel, IconButton

GUARD_MS = 800
_UNITS = (("kg", "1 kg"), ("dona", "1 dona"), ("litr", "1 litr"))
_HELP = ("Narxni o'zgartirish yoki tovar qo'shish uchun ovoz bilan ayting: "
         "«Kola bir yarim litr narxini o'n yetti ming qil». Keyin shu yerda tasdiqlang.")


class TahrirPanel(HoloPanel):
    _done = pyqtSignal(object)          # {"ok", "text"} from the worker thread

    def __init__(self, parent=None):
        super().__init__("TAHRIR", "", parent)
        self.setObjectName("TahrirPanel")
        self.on_close = None            # callable: the owner closes edit mode
        self.on_open = None             # callable: the password was right, mode is open
        self.locked = True              # the password has not been typed HERE
        self._pid = ""
        self._busy = False
        self._units: list[tuple[str, QComboBox]] = []

        close = IconButton("close", 22)
        close.setToolTip("Tahrir rejimini yopish")
        close.clicked.connect(lambda _=False: self._close())
        self.add_header_widget(close)

        self._hint = _label("", 13, C.TEXT_MED)
        self._hint.setWordWrap(True)
        self.body.addWidget(self._hint)
        self._pages = QStackedWidget()
        self._pages.setStyleSheet("QStackedWidget { background: transparent; }")
        self.body.addWidget(self._pages, 1)
        self._lock_page, (self._password,) = self._form(
            ("Parol",), ("YOPISH", self._close), ("KIRISH", self._unlock))
        self._change_page, (self._old, self._new, self._again) = self._form(
            ("Eski parol", "Yangi parol", "Yangi parol, yana bir marta"),
            ("ORQAGA", self._show_main), ("PAROLNI ALMASHTIRISH", self._change))
        self._main_page = QWidget()
        main = QVBoxLayout(self._main_page)
        main.setContentsMargins(0, 0, 0, 0)
        for page in (self._lock_page, self._main_page, self._change_page):
            page.setObjectName("page")
            page.setStyleSheet("QWidget#page { background: transparent; }")
            self._pages.addWidget(page)

        # The change waiting for an answer
        self._card = QFrame()
        self._card.setObjectName("card")
        self._card.setStyleSheet(
            f"QFrame#card {{ background: {C.PANEL2}; border: 1px solid {C.RED}; }}")
        box = QVBoxLayout(self._card)
        self._card_text = _label("", 15, C.WHITE, bold=True)
        self._card_text.setWordWrap(True)
        box.addWidget(self._card_text)
        row = QHBoxLayout()
        self._no_btn = self._button("BEKOR QILISH", lambda: self._answer(False))
        self._yes_btn = self._button("TASDIQLASH", lambda: self._answer(True), "primary")
        row.addWidget(self._no_btn)
        row.addWidget(self._yes_btn)
        box.addLayout(row)
        self._card.hide()
        main.addWidget(self._card)

        self._head = _label("", 14, C.WHITE, bold=True)
        main.addWidget(self._head)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMinimumHeight(60)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }" + scroll_css())
        main.addWidget(self._scroll, 1)

        self._more_btn = self._button("YANA NARX QO'SHILDI — KO'RISH", self.reload)
        self._more_btn.hide()
        main.addWidget(self._more_btn)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        foot.addWidget(self._button("YOPISH", self._close))
        self._parol_btn = self._button("PAROL", self._show_change)
        self._parol_btn.setToolTip("TAHRIR parolini o'zgartirish")
        foot.addWidget(self._parol_btn)
        self._save_btn = self._button("SAQLASH", self._save, "primary")
        foot.addWidget(self._save_btn)
        main.addLayout(foot)
        self._done.connect(self._on_done)
        self.hide()

    def _button(self, text: str, slot, kind: str = "dim") -> QPushButton:
        b = QPushButton(text)
        b.setFixedHeight(34)
        b.setFont(px_font(12, QFont.Weight.DemiBold, spacing=0.5))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setStyleSheet(btn_css(kind, "center"))
        b.clicked.connect(lambda _=False: slot())
        return b

    def _form(self, labels: tuple, back: tuple, go: tuple) -> tuple[QWidget, list[QLineEdit]]:
        """A page of password boxes with two buttons. Enter goes to the next box,
        and in the last one presses the main button."""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        boxes: list[QLineEdit] = []
        for text in labels:
            lay.addWidget(_label(text, 13, C.TEXT_MED))
            e = QLineEdit()
            e.setEchoMode(QLineEdit.EchoMode.Password)
            e.setMaxLength(dokon_parol.MAX_LEN)
            e.setFixedHeight(34)
            e.setFont(px_font(15))
            e.setStyleSheet(
                f"QLineEdit {{ background: {C.PANEL2}; color: {C.WHITE}; padding: 0 8px;"
                f" border: 1px solid {C.BORDER_B}; }}"
                f"QLineEdit:focus {{ border-color: {C.PRI}; }}")
            lay.addWidget(e)
            boxes.append(e)
        for e, after in zip(boxes, boxes[1:]):
            e.returnPressed.connect(after.setFocus)
        boxes[-1].returnPressed.connect(go[1])
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._button(*back))
        row.addWidget(self._button(*go, "primary"))
        lay.addSpacing(6)
        lay.addLayout(row)
        lay.addStretch(1)
        return page, boxes

    def _clear_passwords(self) -> None:
        for e in (self._password, self._old, self._new, self._again):
            e.clear()

    def _say(self, text: str, colour: str = "") -> None:
        self._hint.setText(text)
        self._hint.setStyleSheet(f"color: {colour or C.TEXT_MED}; background: transparent;")

    @staticmethod
    def _guard(*widgets) -> None:
        until = time.monotonic() + GUARD_MS / 1000
        for w in widgets:
            w.setEnabled(False)
            w._until = until

        def wake():
            for w in widgets:
                try:
                    if w._until == until:   # not guarded again for something newer
                        w.setEnabled(True)
                except RuntimeError:        # the list was redrawn meanwhile
                    pass
        QTimer.singleShot(GUARD_MS, wake)

    # ── what happens ─────────────────────────────────────────────────────────

    def ask(self) -> None:
        """TAHRIR was pressed: the password first."""
        self.lock()
        self._say("TAHRIR parolini yozing.")
        self._password.setFocus()

    def lock(self) -> None:
        self.locked = True
        self._clear_passwords()
        self._hide_card()
        self.set_code("")
        self._pages.setCurrentWidget(self._lock_page)

    def _unlock(self) -> None:
        try:
            dokon_edit.unlock(self._password.text())
        except dokon_parol.ParolError as e:
            self._password.clear()
            self._say(str(e), C.RED)
            return
        self.open()
        if self.on_open:
            self.on_open()

    def _show_main(self) -> None:
        self._clear_passwords()
        self._say(_HELP)
        self._pages.setCurrentWidget(self._main_page)

    def _show_change(self) -> None:
        self._clear_passwords()
        self._say("Eski parolni, keyin yangisini ikki marta yozing. U telefondagi TAHRIR uchun "
                  "ham amal qiladi.")
        self._pages.setCurrentWidget(self._change_page)
        self._old.setFocus()

    def _change(self) -> None:
        try:
            dokon_parol.change(self._old.text(), self._new.text(), self._again.text())
        except dokon_parol.ParolError as e:
            self._say(str(e), C.RED)
            return
        self._show_main()
        self._say("Parol almashtirildi.", C.GREEN)

    def open(self) -> None:
        """The password was right: show everything as it is now."""
        self.locked = False
        self._show_main()
        p = dokon_edit.state()["pending"]
        self._show_card(p["id"], p["text"]) if p else self._hide_card()
        self.reload()

    def event_in(self, msg: dict) -> None:
        """Slot — Qt main thread. A message of core/dokon_edit."""
        kind = msg.get("type")
        if kind == "edit_pending":
            self._show_card(msg["id"], msg["text"])
            if self._pages.currentWidget() is self._change_page:
                self._say("O'zgarish tasdiqlashni kutmoqda — ORQAGA'ni bosing.", C.RED)
        elif kind == "edit_new":
            if self._units or self._busy:
                self._more_btn.show()
            else:
                self.reload()
        elif kind == "edit_result":
            self._say(msg["text"], C.GREEN if msg["ok"] else C.RED)
            if msg.get("id"):
                if msg["id"] == self._pid:
                    self._hide_card()
            elif msg["ok"] and not self._busy:      # saved on the phone
                self.reload()

    def tick(self, left: int) -> None:
        if not self.locked:
            self.set_code(f"{left // 60}:{left % 60:02d}")

    def _close(self) -> None:
        (self.on_close or dokon_edit.close_mode)()

    def _run(self, fn, *args) -> None:
        """Run a change that writes a file away from the Qt thread."""
        def work():
            try:
                r = fn(*args)
            except Exception as e:
                r = {"ok": False, "text": f"Saqlanmadi: {e}"}
            self._done.emit(r)
        self._busy = True
        self._save_btn.setEnabled(False)
        threading.Thread(target=work, daemon=True, name="tahrir-save").start()

    def _on_done(self, r: dict) -> None:
        self._busy = False
        if self.locked:                 # closed while Excel was being written
            return
        self._say(r["text"], C.GREEN if r["ok"] else C.RED)
        self.reload()

    # ── the waiting change ───────────────────────────────────────────────────

    def _show_card(self, pid: str, text: str) -> None:
        if pid == self._pid:
            return
        self._pid = pid
        self._card_text.setText(text)
        self._card.show()
        self._guard(self._yes_btn, self._no_btn)

    def _hide_card(self) -> None:
        self._pid = ""
        self._card.hide()

    def _answer(self, ok: bool) -> None:
        pid = self._pid
        self._hide_card()
        if pid:
            self._run(dokon_edit.resolve, pid, ok)

    # ── the remembered prices ────────────────────────────────────────────────

    def reload(self) -> None:
        self._more_btn.hide()
        try:
            items = dokon_yangi.waiting()
        except Exception as e:
            items = []
            self._say(f"Yangi narxlar o'qilmadi: {e}", C.RED)
        self._head.setText(f"Excel'da yo'q tovarlar ({len(items)})" if items
                           else "Excel'ga yoziladigan yangi narx yo'q.")
        self._scroll.setWidget(self._rows(items))
        self._save_btn.setVisible(bool(items))
        if items:
            self._guard(self._save_btn, self._scroll.widget())

    def _rows(self, items: list[dict]) -> QWidget:
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(0, 1)
        self._units = []
        for i, e in enumerate(items):
            y = i * 2
            name = _label(e["name"], 15, C.WHITE)
            name.setToolTip(e["name"])
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            grid.addWidget(name, y, 0)
            grid.addWidget(_label(fmt(e["price"]), 15, C.WHITE, True), y, 1)
            unit = self._unit_box(e["unit"])
            self._units.append((e["id"], unit))
            grid.addWidget(unit, y, 2)
            grid.addWidget(self._remover(e["id"]), y, 3)
            rule = QFrame()
            rule.setFixedHeight(1)
            rule.setStyleSheet(f"background: {C.BORDER};")
            grid.addWidget(rule, y + 1, 0, 1, 4)
        grid.setRowStretch(len(items) * 2, 1)
        return box

    def _unit_box(self, unit: str) -> QComboBox:
        c = QComboBox()
        c.setFont(px_font(13))
        c.setFixedSize(86, 28)
        c.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        c.setStyleSheet(
            f"QComboBox {{ background: {C.PANEL2}; color: {C.WHITE}; padding: 0 6px;"
            f" border: 1px solid {C.BORDER_B}; }}"
            f"QComboBox QAbstractItemView {{ background: {C.PANEL2}; color: {C.WHITE};"
            f" selection-background-color: {C.PRI_GHO}; }}")
        for value, text in _UNITS:
            c.addItem(text, value)
        c.setCurrentIndex(max(0, c.findData(unit)))
        c.wheelEvent = lambda e: e.ignore()     # scrolling the list must not change a unit
        return c

    def _remover(self, entry_id: str) -> QPushButton:
        """Asks by changing its own text; the second click removes the row."""
        b = self._button("✕", lambda: None)
        b.setFixedSize(76, 28)
        b.setToolTip("Ro'yxatdan o'chirish (Excel'ga tegmaydi)")

        def back():
            try:
                b.setText("✕")
            except RuntimeError:
                pass

        def click():
            if b.text() == "✕":
                b.setText("O'CHIR?")
                QTimer.singleShot(4000, back)
            else:
                # after this event: the redraw deletes this very button
                QTimer.singleShot(0, lambda: self._forget(entry_id))
        b.clicked.connect(lambda _=False: click())
        return b

    def _forget(self, entry_id: str) -> None:
        r = dokon_yangi.forget(entry_id)
        self._say(r["text"], C.TEXT_MED if r["ok"] else C.RED)
        self.reload()

    def _save(self) -> None:
        if self._units and not self._busy:
            picked = [{"id": i, "unit": c.currentData()} for i, c in self._units]
            self._say("Excel'ga yozilmoqda…")
            self._run(dokon_yangi.save, picked)
