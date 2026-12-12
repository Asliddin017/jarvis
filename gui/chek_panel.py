"""gui/chek_panel.py — the checkout receipt under the HUD (shop mode).

Draws the snapshots core/dokon_chek publishes and sends every click straight
back to it; the panel keeps no totals of its own. Red rows are the ones whose
price is not known yet: they get a price box and, when several products match,
a list to pick from."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QWidget,
)

from core import dokon_chek as chek
from gui.style import btn_css, px_font, scroll_css
from gui.theme import C
from gui.widgets import HoloPanel, IconButton

WANT_HEIGHT = 460


def _label(text: str, px: int = 13, colour: str = "", bold: bool = False) -> QLabel:
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setFont(px_font(px, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    w.setStyleSheet(f"color: {colour or C.TEXT}; background: transparent;")
    return w


class _Edit(QLineEdit):
    """A box that applies on Enter or when it is left, once, and only if changed."""

    def __init__(self, key: tuple, text: str, hint: str, width: int, red: bool, apply):
        super().__init__(text)
        self.key, self._was, self._apply = key, text, apply
        self.setPlaceholderText(hint)
        self.setFixedSize(width, 28)
        self.setFont(px_font(13))
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setStyleSheet(
            f"QLineEdit {{ background: {C.PANEL2}; color: {C.WHITE}; padding: 0 6px;"
            f" border: 1px solid {C.RED if red else C.BORDER_B}; }}"
            f"QLineEdit:focus {{ border-color: {C.PRI}; }}")
        self.editingFinished.connect(self._done)

    def _done(self) -> None:
        text = self.text().strip()
        if text and text != self._was:
            self._was = text
            # after this event: applying rebuilds the rows, this box included
            QTimer.singleShot(0, lambda a=self._apply, t=text: a(t))


class ChekPanel(HoloPanel):
    def __init__(self, parent=None):
        super().__init__("HISOBLASH", "", parent)
        self.setObjectName("ChekPanel")
        self._snap: dict = {"state": chek.CLOSED, "lines": []}
        self._ask_cancel = False

        self._close_btn = IconButton("close", 22)
        self._close_btn.setToolTip("Yopish")
        self._close_btn.clicked.connect(self._cancel)
        self.add_header_widget(self._close_btn)

        self._hint = _label("", 13, C.TEXT_MED)
        self._hint.setWordWrap(True)
        self.body.addWidget(self._hint)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setMinimumHeight(60)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }" + scroll_css())
        self.body.addWidget(self._scroll, 1)

        self._total = _label("", 22, C.WHITE, bold=True)
        self._total.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.body.addWidget(self._total)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        self._cancel_btn = self._button("BEKOR QILISH", self._cancel)
        self._fix_btn = self._button("TUZATISH", lambda: self._do(chek.reopen))
        self._open_btn = self._button("OCHISH", self._open_file)
        self._print_btn = self._button("CHOP ETISH", self._print)
        self._new_btn = self._button("YOPISH", chek.cancel, "primary")
        self._finish_btn = self._button("HISOBLA", self._finish, "primary")
        for b in (self._cancel_btn, self._fix_btn, self._open_btn, self._print_btn,
                  self._new_btn, self._finish_btn):
            foot.addWidget(b)
        self.body.addLayout(foot)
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

    # ── actions ──────────────────────────────────────────────────────────────

    def _do(self, fn, *args) -> bool:
        """Run a change; a refusal is shown on the panel, and the boxes go back."""
        try:
            fn(*args)
            return True
        except chek.ChekError as e:
            held = self.focusWidget()
            if isinstance(held, _Edit):
                held.clearFocus()
            self.render_snapshot(chek.snapshot())
            self._say(str(e), C.RED)
            return False

    def _finish(self) -> None:
        # A price typed but not yet entered counts: the buttons take no focus,
        # so the box would otherwise keep it and the OLD price would be charged.
        held = self.focusWidget()
        if isinstance(held, _Edit) and held.hasFocus():
            text = held.text().strip()
            if text and text != held._was:
                held._was = text
                if held._apply(text) is False:
                    return
        self._do(chek.finish)

    def _say(self, text: str, colour: str) -> None:
        self._hint.setText(text)
        self._hint.setStyleSheet(f"color: {colour}; background: transparent;")

    def _cancel(self) -> None:
        if self._snap["state"] == chek.OPEN and self._snap["lines"] and not self._ask_cancel:
            self._ask_cancel = True
            self._cancel_btn.setText("ROSTDAN BEKORMI?")
            QTimer.singleShot(4000, self._reset_cancel)
            return
        self._reset_cancel()
        chek.cancel()

    def _reset_cancel(self) -> None:
        self._ask_cancel = False
        self._cancel_btn.setText("BEKOR QILISH")

    def _open_file(self) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(self._snap["file"])):
            self._say(f"Faylni ochib bo'lmadi: {self._snap['file']}", C.RED)

    def _print(self) -> None:
        try:
            from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
            from core import chek_pdf
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            if QPrintDialog(printer, self).exec():
                chek_pdf.print_html(chek.receipt_html(self._snap, chek._shop_name()), printer)
        except Exception as e:
            self._say(f"Chop etilmadi: {e}", C.RED)

    # ── drawing ──────────────────────────────────────────────────────────────

    def render_snapshot(self, snap: dict) -> None:
        """Slot — Qt main thread."""
        grew = len(snap["lines"]) > len(self._snap["lines"])
        self._snap = snap
        state, lines, bad = snap["state"], snap["lines"], snap["unresolved"]
        if state == chek.CLOSED:
            self._reset_cancel()
            self.hide()
            return
        is_open = state == chek.OPEN
        self.set_title("HISOBLASH" if is_open else f"CHEK № {snap['no'] or '—'}")
        self.set_code(f"{len(lines)} ta tovar")

        if not is_open:
            self._say(snap["error"] or "Chek tayyor va saqlandi.",
                      C.RED if snap["error"] else C.GREEN)
        elif not lines:
            self._say("Tovarlarni ayting: «shakar 2 kilo, zateya 1 litrli bitta, "
                      "10 minglik kartoshka». Oxirida «hisobla» deng.", C.TEXT_MED)
        elif bad:
            self._say("Qizil qatorlarning narxini ayting yoki yozing: "
                      + ", ".join(map(str, bad)), C.RED)
        else:
            self._say("Tugagach «hisobla» deng yoki tugmani bosing.", C.TEXT_MED)

        # A rebuild must not take away the box someone is typing in.
        held = self.focusWidget()
        keep = ((held.key, held.text(), held.cursorPosition())
                if isinstance(held, _Edit) and held.hasFocus() else None)
        pos = self._scroll.verticalScrollBar().value()
        box = self._rows(lines, is_open)
        if isinstance(held, _Edit):
            held.blockSignals(True)
        self._scroll.setWidget(box)
        if keep:
            for e in box.findChildren(_Edit):
                if e.key == keep[0] and e._was != keep[1]:
                    e.setText(keep[1])
                    e.setFocus()
                    e.setCursorPosition(keep[2])
        bar = self._scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum() if grew else pos))

        self._total.setText(f"JAMI  {chek.fmt(snap['total'])} so'm" + (" + ?" if bad else ""))
        self._finish_btn.setEnabled(bool(lines))
        for b, on in ((self._cancel_btn, is_open), (self._finish_btn, is_open),
                      (self._fix_btn, not is_open), (self._print_btn, not is_open),
                      (self._open_btn, not is_open and bool(snap["file"])),
                      (self._new_btn, not is_open)):
            b.setVisible(on)

    def _rows(self, lines: list[dict], is_open: bool) -> QWidget:
        # Two lines a row — name and sum, then quantity and price — because the
        # middle column is only about 450 px wide in a normal window.
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for i, r in enumerate(lines):
            red, lid, y = r["total"] is None, r["id"], i * 3
            grid.addWidget(_label(f"{r['n']}.", 13, C.TEXT_DIM), y, 0)
            name = _label(r["name"], 15, C.RED if red else C.WHITE)
            name.setToolTip(r["name"])
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            grid.addWidget(name, y, 1)
            grid.addWidget(_label("?" if red else chek.fmt(r["total"]), 15,
                                  C.RED if red else C.WHITE, True), y, 2, right)
            if is_open:
                rm = IconButton("close", 24, colour="RED")
                rm.setToolTip("Qatorni o'chirish")
                rm.clicked.connect(lambda _=False, x=lid: QTimer.singleShot(
                    0, lambda: self._do(chek.remove, x)))
                grid.addWidget(rm, y, 3)
                grid.addLayout(self._controls(r, red), y + 1, 1, 1, 3)
            else:
                grid.addWidget(_label(r["desc"], 12, C.TEXT_MED), y + 1, 1)
            rule = QFrame()
            rule.setFixedHeight(1)
            rule.setStyleSheet(f"background: {C.BORDER};")
            grid.addWidget(rule, y + 2, 0, 1, 4)
        grid.setRowStretch(len(lines) * 3, 1)
        return box

    def _controls(self, r: dict, red: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        lid = r["id"]
        if r["amount"] is not None:
            row.addWidget(_label(r["desc"], 13, C.TEXT_MED))
            if not r["listed"] and not r["price"]:      # the price gives the weight
                row.addWidget(_Edit((lid, "price"), "", "kilosi", 84, False,
                                    lambda t: self._do(chek.set_price, lid, t)))
        else:
            row.addWidget(self._quantity(r))
            row.addWidget(_label("x", 13, C.TEXT_MED))
            if r["listed"]:
                row.addWidget(_label(chek.fmt(r["price"]), 13, C.TEXT_MED))
            else:
                row.addWidget(_Edit((lid, "price"), chek.fmt(r["price"]) if r["price"] else "",
                                    "narxi", 84, red,
                                    lambda t: self._do(chek.set_price, lid, t)))
        if r["choices"]:
            row.addWidget(self._chooser(r), 1)
        else:
            row.addWidget(_label(r["note"] if red else "", 12, C.RED), 1)
        return row

    def _quantity(self, r: dict) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        lid, qty = r["id"], r["qty"]

        def step(text: str, value: float) -> QPushButton:
            b = QPushButton(text)
            b.setFixedSize(26, 28)
            b.setFont(px_font(15, QFont.Weight.DemiBold))
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(btn_css("choice", "center").replace("padding: 0 6px;", "padding: 0;"))
            b.setEnabled(value > 0)
            b.clicked.connect(lambda _=False: QTimer.singleShot(
                0, lambda: self._do(chek.set_qty, lid, value)))
            return b

        if r["unit"] == "dona":
            lay.addWidget(step("−", qty - 1))
        lay.addWidget(_Edit((lid, "qty"), chek.fmt_qty(qty), "", 54, False,
                            lambda t: self._do(chek.set_qty, lid, t)))
        lay.addWidget(step("+", qty + 1) if r["unit"] == "dona"
                      else _label(r["unit"], 13, C.TEXT_MED))
        return w

    def _chooser(self, r: dict) -> QComboBox:
        c = QComboBox()
        c.setFont(px_font(12))
        c.setFixedHeight(28)
        c.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        c.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        c.setStyleSheet(
            f"QComboBox {{ background: {C.PANEL2}; color: {C.WHITE}; padding: 0 6px;"
            f" border: 1px solid {C.RED if r['total'] is None else C.BORDER_B}; }}"
            f"QComboBox QAbstractItemView {{ background: {C.PANEL2}; color: {C.WHITE};"
            f" selection-background-color: {C.PRI_GHO}; }}")
        c.addItem("Qaysi biri?")
        for x in r["choices"]:
            c.addItem(f"{x['name']} — {chek.fmt(x['price'])}  [{x['where']}]")
        c.view().setMinimumWidth(380)
        lid = r["id"]
        c.activated.connect(lambda i: i > 0 and QTimer.singleShot(
            0, lambda: self._do(chek.choose, lid, i - 1)))
        return c
