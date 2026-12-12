"""
One-off: merge the shop's printable price workbooks into ONE table,
magazin/narxlar.xlsx (Guruh | Bo'lim | Tovar | Narx), then move the originals
to magazin/arxiv/ where they are no longer read.

Run once:  python scripts/excel_birlashtir.py
It refuses to run when narxlar.xlsx already exists, and it moves nothing
unless the new table reads back to exactly the same products.
"""
from __future__ import annotations

import shutil
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import dokon_narx as dn  # noqa: E402

FOLDER = ROOT / "magazin"
TARGET = FOLDER / "narxlar.xlsx"
ARCHIVE = FOLDER / "arxiv"


def _sig(it: dn.Item) -> tuple:
    return (it.name, it.price, it.section, it.source)


def main() -> int:
    if TARGET.exists():
        print(f"{TARGET.name} allaqachon bor — hech narsa qilinmadi.")
        return 1
    files = sorted(p for p in FOLDER.glob("*.xls*") if not p.name.startswith("~$"))
    if not files:
        print("magazin/ ichida Excel fayl yo'q.")
        return 1

    merged: list[dn.Item] = []
    for f in files:
        items = dn._read_workbook(f)
        # Keep the owner's sections together: sections in first-seen order,
        # products in their original order inside each section.
        order: dict[str, int] = {}
        for it in items:
            order.setdefault(it.section, len(order))
        merged.extend(sorted(items, key=lambda it: order[it.section]))
        print(f"  {f.name}: {len(items)} ta tovar, {len(order)} ta bo'lim")

    dn.write_table(TARGET, merged)
    back = dn.read_table(TARGET)
    if Counter(map(_sig, back)) != Counter(map(_sig, merged)) or len(back) != len(merged):
        TARGET.unlink()
        print("XATO: yangi jadval eski fayllar bilan mos kelmadi — bekor qilindi.")
        return 1

    ARCHIVE.mkdir(exist_ok=True)
    for f in files:
        shutil.move(str(f), str(ARCHIVE / f.name))
    print(f"Tayyor: {TARGET.name} — {len(back)} ta tovar. "
          f"Eski fayllar {ARCHIVE.relative_to(ROOT)} ga ko'chirildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
