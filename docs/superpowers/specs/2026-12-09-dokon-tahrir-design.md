# Shop edit mode — one price sheet, phone-gated changes

Date: 2026-12-09. Approved by the shop owner in conversation.

## Intent

JARVIS is a read-only price assistant for one shop. The owner wants to change
prices and add new products by voice — but only themselves, never a customer
standing near the microphone. The owner also wants every price in ONE Excel
sheet that JARVIS reads easily, keeping the sections they made by hand
(копчёная / варёная колбаса, сыр, баклашка / бутылка …).

## Goals

- One workbook `magazin/narxlar.xlsx`, one sheet, every product, sections kept.
- A `YANGI` group at the bottom; products JARVIS adds go there, in order.
  Created once; never a second "new" list.
- Edit mode opened only from the owner's phone (the paired remote dashboard):
  a TAHRIR button opens it for 5 minutes; pressing again closes it.
- In edit mode: change the price of an existing product; add a new product.
- Nothing is written until the owner presses Tasdiqlash on the phone.
- Backup before every write, journal of every change.

## Non-goals

- Deleting products. Opening edit mode by voice. Stock/quantities.
- Writing back to the six original workbooks (they are archived).
- Touching `Desktop\magazin` (the owner's own copy).

## Approaches considered

1. Spoken pass-phrase to unlock — rejected: customers hear it.
2. Surgical edits inside the six printable workbooks — rejected by the owner in
   favour of one merged sheet; also fragile (merged cells, side-by-side blocks,
   Pampers prices inside text like `2-----2500`).
3. **Chosen:** merge into one clean sheet; phone button gates edit mode; phone
   confirms each change.

## Design

**Sheet layout** — header row `Guruh | Bo'lim | Tovar | Narx`, one product per
row, every converted row has Guruh (the old file name: MAHSULOTLAR, Колбаса,
Муса, Pampers, Сув 1, Сув 2) and Bo'lim (the old section, may be empty).
Rows stay grouped: group order = file order, then sections in first-seen order.
Bold frozen header, autofilter, sensible column widths. A row whose Guruh is
empty inherits Guruh and Bo'lim from the row above — so a product typed by hand
inside a block belongs to that block. Note lines with no separate price
("Донага 3таси 5.000 сум") keep their text in Tovar, Narx empty.

**Conversion** — one-off `scripts/excel_birlashtir.py`: refuses if
`narxlar.xlsx` exists; reads the six files with the existing parser; writes the
sheet; verifies the new file parses to exactly the same (name, price, group,
section) list; then the originals move to `magazin/arxiv/` (git mv), which the
reader does not scan.

**Reader** (`plugins/dokon_narx.py`) — a workbook whose first row has
`Tovar` and `Narx` headers is read as a table (source = Guruh, section =
Bo'lim, row number kept on the item). Any other workbook dropped in the folder
is still read by the old layout parser. Search is unchanged.

**Edit state** (`core/dokon_edit.py`, one instance per process) — open-until
time, one pending change, a notifier callback (main.py wires it to the
dashboard broadcast and the UI log/content panel). Auto-close timer.

**Tool** `dokon_tahrir` (`plugins/dokon_tahrir.py`, added to SHOP_TOOLS) —
actions `narx` (tovar, yangi_narx) and `qoshish` (tovar, narx, optional
bo'lim). Closed mode → refusal telling to open TAHRIR on the phone. Several
matches → list them and ask. Add of an existing name → refuse, offer price
change. Note lines cannot be priced. Price must be 100 … 100 000 000. Valid →
pending change sent to the phone; tool says "confirm on the phone".

**Phone** — TAHRIR button with countdown; pending card with Tasdiqlash /
Bekor qilish. Endpoints (bearer-auth): `POST /api/edit-mode {open}`,
`POST /api/edit-confirm {id, ok}`. Confirm writes in a worker thread and
reports the result to the phone and the PC log.

**Write** — refuse if `~$narxlar.xlsx` exists (Excel has it open); re-check the
target row still holds the same product; copy to `magazin/zaxira/` (keep the
newest 50); openpyxl save to a temp file then `os.replace`; append to
`magazin/jurnal.csv` (time, action, product, old, new). Zaxira and jurnal are
local runtime data, git-ignored.

**Prompt** — refusal rule rewritten: edits only through `dokon_tahrir`, only
while edit mode is open; never claim a change is saved before the phone
confirms.

## Left to the builder

Exact colours/widths, wording of phone texts, how the countdown is drawn.
