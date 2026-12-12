"""Writing to the price table: backup, journal, refusals."""
import sys
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import dokon_narx as dn  # noqa: E402
from plugins import dokon_tahrir as dt  # noqa: E402


@pytest.fixture
def table(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, [
        dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
        dn.Item("Кола(1.0)", 12000, "Баклашка", "Сув 1"),
    ])
    return p


def test_set_price_changes_cell_and_returns_old(table):
    old = dt.set_price(table, 2, "Кола(1.5)", 17000)
    assert old == 16000
    assert dn.read_table(table)[0].price == 17000


def test_set_price_writes_backup_and_journal(table):
    dt.set_price(table, 2, "Кола(1.5)", 17000)
    backups = list((table.parent / "zaxira").glob("narxlar-*.xlsx"))
    assert len(backups) == 1
    assert dn.read_table(backups[0])[0].price == 16000   # the copy is the old file
    lines = (table.parent / "jurnal.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) == 2 and "Кола(1.5)" in lines[1] and "16000" in lines[1] and "17000" in lines[1]


def test_refuses_while_excel_has_file_open(table):
    (table.parent / "~$narxlar.xlsx").write_bytes(b"")
    with pytest.raises(dt.EditError, match="ochiq"):
        dt.set_price(table, 2, "Кола(1.5)", 17000)
    assert dn.read_table(table)[0].price == 16000


def test_refuses_when_row_holds_another_product(table):
    with pytest.raises(dt.EditError):
        dt.set_price(table, 3, "Кола(1.5)", 17000)
    assert [i.price for i in dn.read_table(table)] == [16000, 12000]


def test_append_new_goes_under_yangi(table):
    row = dt.append_new(table, "Fanta(1.0)", 12000)
    last = dn.read_table(table)[-1]
    assert (row, last.name, last.price, last.source) == (4, "Fanta(1.0)", 12000, "YANGI")
    row2 = dt.append_new(table, "Sprite(1.0)", 12000, section="Баклашка")
    last = dn.read_table(table)[-1]
    assert (row2, last.source, last.section) == (5, "YANGI", "Баклашка")


def test_backups_are_capped(table, monkeypatch):
    monkeypatch.setattr(dt, "_KEEP_BACKUPS", 3)
    for p in range(5):
        dt.set_price(table, 2, "Кола(1.5)", 17000 + p)
    assert len(list((table.parent / "zaxira").glob("narxlar-*.xlsx"))) == 3


def test_header_row_never_overwritten(table):
    ws = openpyxl.load_workbook(table).worksheets[0]
    assert ws.cell(1, 3).value == "Tovar"
    with pytest.raises(dt.EditError):
        dt.set_price(table, 1, "Tovar", 500)


def test_refuses_while_libreoffice_has_file_open(table):
    (table.parent / ".~lock.narxlar.xlsx#").write_text("x")
    with pytest.raises(dt.EditError, match="ochiq"):
        dt.set_price(table, 2, "Кола(1.5)", 17000)
    assert dn.read_table(table)[0].price == 16000


def test_libreoffice_lock_file_not_read_as_price_list(table):
    (table.parent / ".~lock.narxlar.xlsx#").write_text("x")
    assert len(dn.load_items(table.parent)) == 2
    assert dn._catalog.get(table.parent)[1] == []      # no read error logged
