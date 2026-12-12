# Checkout (HISOBLASH) and free questions (ERKIN SAVOL)

Approved by the owner on 2026-12-10, with option A for unlisted goods.

## Intent

1. The shopkeeper presses HISOBLASH, says what the customer is buying, says
   "hisobla", and gets an itemised total and an electronic receipt.
2. The shopkeeper presses ERKIN SAVOL to ask anything (weather, news, sport);
   pressing it again returns the assistant to prices only.

## Decisions

- Both buttons are in the PC window, shown only in shop mode. Voice cannot press
  either of them.
- **The program prices and adds up, never the model.** The model only passes on
  what was said: name, quantity, unit, or a sum ("10 minglik").
- Matching for the receipt is stricter than for price questions: every word must
  match. ("kartoshka" found "MILLENNIUM KAROPKA" in the ordinary search.)
- Listed goods always take the Excel price; a spoken price does not override it.
- Unlisted goods (option A) become a red row. The price is spoken or typed for
  this receipt; Excel is not touched by the checkout.
- **Remembered prices** (asked for by the owner later on 2026-12-10). The price of
  one kilo, litre or piece said for an unlisted product is kept in
  `magazin/yangi-narxlar.json` when the receipt is closed or cancelled, across
  conversations and restarts. A sum ("15 minglik") is not a price and is not kept.
  Edit mode lists these goods; SAQLASH writes all of them to
  the YANGI group in one go. The owner can change the unit or drop a row first.
  Until saved, a remembered price is not used and JARVIS asks again, because it
  was spoken at the counter, where customers speak too.
- TAHRIR is also a button in the PC window (asked for by the owner on 2026-12-10;
  until then only the phone had it). It opens the same edit mode, with the same
  list and the same confirmation. Voice still cannot press it.
- TAHRIR asks for a password, typed, every time it is opened, in the window and on
  the phone: anyone at the PC can pair a phone, so a password in the window alone
  would be bypassed. A phone that has not typed it can do nothing while the mode is
  open elsewhere. The first password was chosen by the owner; it is changed under
  TAHRIR, PAROL (old, new, new again). Only a salted hash is kept, in
  `magazin/parol.json`; deleting that file brings the first password back. Five
  wrong tries cost a minute. It does not protect the Excel file itself.
- **The phone has what the window has** (asked for by the owner on 2026-12-10):
  HISOBLASH, TAHRIR with SAQLASH, PAROL and ERKIN SAVOL. Customers may be on the
  shop's Wi-Fi, so in shop mode the general dashboard is replaced by a page of its
  own whose messages are encrypted with a key from the QR code. The key stands after
  `#` in the address and is never sent. Limits: someone who takes over the Wi-Fi
  itself could change the page before it opens (a guest network prevents that), and
  phones allow a web page the microphone only over HTTPS, so without it the owner
  dictates with the phone's keyboard. After a restart of JARVIS the phone scans again.
- **Second Gemini key** (optional, asked for by the owner on 2026-12-10), behind the
  gear or on the first start. When the first key runs out, JARVIS goes on with the
  second, and after about an hour may return to the first. Google cannot resume a
  session on another key, so the last exchanges, the open receipt and an unanswered
  question are told to the new session (`core/carry.py`). Limits belong to a Google
  project: two keys of one project share one limit.
- Goods priced by the kilo are saved as "Kartoshka 1kg": the "1kg" is what lets
  them be sold by weight or by a sum.
- Several matches also make a red row, with a list to pick from.
- A receipt with a red row cannot be closed, by voice or by button.
- "12 ming" is the price of one kilo or piece; "15 minglik" is the whole sum the
  customer spends. With both known the weight is worked out (15 000 at 12 000 a
  kilo = 1.25 kg). A sum alone is enough for the total.
- Unknown prices are asked one product at a time.
- Only weighed goods (sausage, meat, cheese, sweets, biscuits, sugar, grain) can
  be sold by a sum or a part of a kilo. Other listed goods go in whole pieces, so
  no wording sells them below the Excel price. Calling a listed product
  "not in the list" leaves a red row that is priced on the screen only.
- Weight against a packed product ("0.3 kg" of a 500 g pack) is never multiplied
  blindly; it becomes a red row that asks for the number of packs.
- Receipt: PDF, 80 mm wide, `magazin/cheklar/<date>/chek-NNN.pdf`, numbered per
  day, printable. It states that it is not a fiscal receipt.
- ERKIN SAVOL adds exactly one tool, `internet` (weather and web search). No
  computer control, files or apps. Price edits still need TAHRIR.
- ERKIN SAVOL is off at every start, and both the button and the status strip
  show when it is on. Toggling rebuilds the voice session with a clean context,
  so nothing from the free conversation carries into the strict one.

## Approaches considered

- **Model adds up the total**: least code, but language models make arithmetic
  and price mistakes. Rejected.
- **Google search through Gemini**: best answers, but the owner's free key has no
  quota for it (checked 2026-12-10, both the normal and the Live API). Rejected.
- **wttr.in and DuckDuckGo (chosen)**: no key, works with the light install.
- **TAHRIR on the phone only over HTTPS**: nobody issues a certificate for a local
  address, and phones warn about a self-signed one. Rejected for the encrypted page.

## Parts

- `core/dokon_chek.py`: the cart: state, arithmetic, receipt HTML, saving.
- `core/dokon_yangi.py`: the remembered prices.
- `dashboard/shop_phone.py`, `dashboard/static/shop.*`: the phone page and its
  encrypted channel.
- `core/chek_pdf.py`: HTML to PDF, and printing, with Qt.
- `plugins/dokon_chek.py`: the voice tool and strict matching.
- `plugins/internet.py`: the weather and search tool.
- `gui/chek_panel.py`: the receipt on screen.
- `main.py`, `ui.py`, `gui/window.py`, `core/prompt_shop.txt`: wiring.

## Not included

Fiscal receipts, stock keeping, debts, discounts, daily sales reports.

## Change, 2026-12-12: no HISOBLASH button

The owner asked for the receipt without a button.

- One product asked about ("limon qancha") gets its price from `dokon_narx`;
  nothing goes on a receipt.
- Several goods, or goods with a quantity, open a receipt by voice
  (`dokon_chek amal=qosh`). "hisobla" or "narxi qancha" counts it at once.
- After a receipt was counted, the next goods start a new receipt (the next
  customer), unless the owner clearly adds to it (`davom=true`). A receipt left
  open for 10 minutes is replaced the same way.
- The receipt panel's done button is now YOPISH (closes the receipt).
- ERKIN SAVOL: a price of goods not in the list is answered with "Bu bizning
  do'konda yo'q" first. Anything the `internet` tool found in a turn may not reach
  `dokon_chek` (qosh/tuzat) or `dokon_tahrir` in that turn; the program refuses
  it, and the prompt forbids it in later turns.
- The phone's microphone: phones give a page the microphone only over HTTPS. The
  QR stays on HTTP (port 8000); after pairing the page moves the session to HTTPS on port 8001 by itself
  (self-signed certificate, one warning on the phone), and the microphone starts by itself (on by default; 🎤 turns it off and that choice is kept).
- The "phone connected" card closes itself after 2.5 seconds, and TAHRIR closes
  it at once, because it covered the password box.
