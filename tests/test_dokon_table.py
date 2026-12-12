"""The merged price sheet: Guruh | Bo'lim | Tovar | Narx."""
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import dokon_narx as dn  # noqa: E402


def _items():
    return [
        dn.Item("Кола(1.5)", 16000, "Баклашка", "Сув 1"),
        dn.Item("Кола(1.0)", 12000, "Баклашка", "Сув 1"),
        dn.Item("Perla 1-razmer", 2000, "", "Pampers"),
        dn.Item("Донага 3таси 5.000 сум", None, "Сосиска", "Колбаса"),
    ]


def _tuple(it):
    return (it.name, it.price, it.section, it.source)


def test_round_trip(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, _items())
    assert dn.is_table(p)
    got = dn.read_table(p)
    assert [_tuple(i) for i in got] == [_tuple(i) for i in _items()]
    assert [i.row for i in got] == [2, 3, 4, 5]


def test_header_exact(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, _items())
    ws = openpyxl.load_workbook(p).worksheets[0]
    assert tuple(c.value for c in ws[1]) == dn.HEADERS == ("Guruh", "Bo'lim", "Tovar", "Narx")


def test_empty_group_inherits_from_row_above(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, _items()[:1])
    wb = openpyxl.load_workbook(p)
    wb.worksheets[0].append([None, None, "Fanta(1.0)", 12000])
    wb.save(p)
    last = dn.read_table(p)[-1]
    assert _tuple(last) == ("Fanta(1.0)", 12000, "Баклашка", "Сув 1")


def test_group_given_section_empty_stays_empty(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, _items()[:1])
    wb = openpyxl.load_workbook(p)
    wb.worksheets[0].append(["YANGI", None, "Fanta", 12000])
    wb.save(p)
    last = dn.read_table(p)[-1]
    assert (last.source, last.section) == ("YANGI", "")


def test_text_price_cell_is_read(tmp_path):
    p = tmp_path / "narxlar.xlsx"
    dn.write_table(p, _items()[:1])
    wb = openpyxl.load_workbook(p)
    wb.worksheets[0].append([None, None, "Sprite", "11 000 so'm"])
    wb.save(p)
    assert dn.read_table(p)[-1].price == 11000


def test_old_layout_still_read(tmp_path):
    p = tmp_path / "eski.xlsx"
    wb = openpyxl.Workbook()
    wb.worksheets[0].append(["SHOKOLAD"])
    wb.worksheets[0].append(["Snickers", 10000])
    wb.save(p)
    assert not dn.is_table(p)
    items = dn.load_items(tmp_path)
    assert [(i.name, i.price, i.section) for i in items] == [("Snickers", 10000, "SHOKOLAD")]


def test_load_items_fills_search_keys(tmp_path):
    dn.write_table(tmp_path / "narxlar.xlsx", _items())
    items = dn.load_items(tmp_path)
    hits = dn.search("kola 1.5", items)
    assert hits and hits[0][1].name == "Кола(1.5)"
    assert dn.search("suv", items)  # group name still searchable
