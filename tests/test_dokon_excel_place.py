"""A fresh download has no price list: JARVIS must say where the Excel goes."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import dokon_narx as dn  # noqa: E402


def test_empty_folder_says_where_the_excel_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    hint = dn.missing_hint()
    assert str(tmp_path) in hint and "namuna" in hint
    assert dn.run({"query": "kola"}) == hint            # asked a price: the same answer


def test_an_excel_file_is_enough(tmp_path, monkeypatch):
    monkeypatch.setattr(dn, "_folder", lambda: tmp_path)
    (tmp_path / "~$lock.xlsx").write_bytes(b"")          # Excel's lock file does not count
    assert dn.missing_hint()
    (tmp_path / "narxlar.xlsx").write_bytes((ROOT / "namuna" / "narxlar.xlsx").read_bytes())
    assert dn.missing_hint() == ""
    assert "16 000" in dn.run({"query": "kola 1.5"})


def test_the_example_is_shipped_and_readable():
    items = dn.load_items(ROOT / "namuna")
    assert len(items) >= 5 and all(i.price for i in items)
    assert (ROOT / "magazin" / "EXCEL_FAYLNI_SHU_YERGA_QOYING.txt").exists()
