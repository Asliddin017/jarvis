# Shop Edit Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One merged price sheet, plus a phone-gated edit mode in which the owner changes prices and adds products by voice, confirming each on the phone.

**Architecture:** `plugins/dokon_narx.py` keeps reading/searching and gains a table reader and the writer. `core/dokon_edit.py` holds the edit-mode state shared by the tool and the dashboard. `plugins/dokon_tahrir.py` is the voice tool. The dashboard gets two endpoints and phone UI.

**Tech Stack:** Python 3.11+, openpyxl, FastAPI, vanilla JS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-dokon-tahrir-design.md`

## Global Constraints

- Sheet header exactly `Guruh | Bo'lim | Tovar | Narx`; group for added products `YANGI`.
- Edit window 5 minutes. Price range 100 … 100 000 000. Keep newest 50 backups.
- Paths: `magazin/narxlar.xlsx`, `magazin/arxiv/`, `magazin/zaxira/`, `magazin/jurnal.csv`.
- Never touch `C:\Users\Asliddin\Desktop\magazin`. Never commit `config/api_keys.json`.
- Plugins: `run()` returns a short string, never raises, `player` may be None.
- Shop mode tools: `SHOP_TOOLS = {"dokon_narx", "dokon_tahrir"}`.

## Review Focus

1. Excel has the file open — expect a clear "close Excel" message, no partial write. (Task 2 test)
2. File edited by hand between proposal and confirm — expect refusal, not writing into the wrong row. (Task 2 test)
3. Confirm arriving after edit mode expired — expect refusal. (Task 3 test)
4. Hand-typed row with empty Guruh — inherits from above. (Task 1 test)
5. Adding a name that already exists (different spelling/case) — refused. (Task 4 test)

---

### Task 1: Table reader + merge

**Files:** Modify `plugins/dokon_narx.py`; Create `scripts/excel_birlashtir.py`, `tests/test_dokon_table.py`

**Interfaces — Produces:** `Item.row: int = 0`; `HEADERS = ("Guruh", "Bo'lim", "Tovar", "Narx")`; `is_table(path) -> bool`; `read_table(path) -> list[Item]` (source=Guruh, section=Bo'lim, row=sheet row); `write_table(path, items)`; `load_items(folder) -> list[Item]` (public wrapper of the catalog, keys filled).

- [ ] Tests: `read_table` of a written table round-trips names/prices/groups/sections; empty Guruh inherits Guruh+Bo'lim from above; a Tovar with empty Narx becomes a note item (price None); a non-table workbook still goes through the old parser.
- [ ] Implement; `_read_workbook` dispatches on `is_table`.
- [ ] Merge script: refuses if `narxlar.xlsx` exists; writes rows grouped by file then section first-seen order; verifies re-read list equals the old list (459 items); `git mv` originals to `magazin/arxiv/`.
- [ ] Run tests + script; search regressions (kola 1.5, suv, kolbasa, prima 2, sigaret) unchanged. Commit.

### Task 2: Writer with backup and journal

**Files:** Create `plugins/dokon_tahrir.py` (writer lives with the edit tool, so the read tool stays read-only); Test `tests/test_dokon_write.py`; Modify `.gitignore`

**Interfaces — Produces:** `set_price(path, row, expect_name, new_price) -> int` (returns old price); `append_new(path, name, price, section="") -> int` (row); raise `EditError(msg)` with Uzbek message. Both: refuse if `~$<name>` lock exists; check row's Tovar equals expect_name; backup to `zaxira/` (keep 50); temp file + `os.replace`; append `jurnal.csv`.

- [ ] Tests: price changed and old returned; journal line written; backup created; lock file → EditError; row name mismatch → EditError; append lands after last row with Guruh `YANGI`.
- [ ] Implement; gitignore `magazin/zaxira/`, `magazin/jurnal.csv`. Commit.

### Task 3: Edit-mode state

**Files:** Create `core/dokon_edit.py`, `tests/test_dokon_edit.py`

**Interfaces — Produces:** `open_mode(seconds=300)`, `close_mode()`, `is_open() -> bool`, `seconds_left() -> int`, `propose(kind, text, apply: Callable[[], str]) -> str` (id; replaces earlier pending; notifies), `pending() -> dict|None`, `resolve(id, ok) -> str` (runs `apply` only if ok, mode open and id matches), `set_notifier(fn(dict))`. Messages: `{"type":"edit_mode","open":bool,"left":int}`, `{"type":"edit_pending","id","text"}`, `{"type":"edit_result","ok","text"}`.

- [ ] Tests: closed by default; open→is_open; expiry (seconds=0) closes; resolve after close refused and apply not called; wrong id refused; ok=False does not apply.
- [ ] Implement with a lock and a `threading.Timer` that notifies on auto-close. Commit.

### Task 4: `dokon_tahrir` tool + shop wiring

**Files:** Create `plugins/dokon_tahrir.py`, `tests/test_dokon_tahrir.py`; Modify `main.py` (SHOP_TOOLS, notifier wiring), `core/prompt_shop.txt`

**Interfaces — Consumes:** Tasks 1–3. **Produces:** tool `dokon_tahrir(amal: "narx"|"qoshish", tovar, narx, bolim?)`.

- [ ] Tests (temp folder): closed → refusal mentioning TAHRIR; several matches → list, no proposal; one match → proposal text `"<name>: <old> → <new>"`; note item → refusal; price out of range → refusal; add existing name (other case/script) → refusal; add new → proposal, and resolve writes it under YANGI.
- [ ] Implement; main.py: add to SHOP_TOOLS, `dokon_edit.set_notifier` → dashboard broadcast (thread-safe) + UI log/content. Prompt: edit rules. Commit.

### Task 5: Phone UI + endpoints

**Files:** Modify `dashboard/server.py`, `dashboard/static/app.html`

- [ ] Endpoints (auth): `POST /api/edit-mode {open}` → state; `POST /api/edit-confirm {id, ok}` → `resolve` in a thread; new WS clients get current edit state.
- [ ] Phone: TAHRIR button with countdown (red when open); pending card with Tasdiqlash / Bekor qilish; result toast.
- [ ] TestClient test in light venv: unauth 401; open → state open; propose → confirm writes file. Commit, push after owner approval.
