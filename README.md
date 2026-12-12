# JARVIS — do'kon uchun ovozli yordamchi

Do'kondor so'raydi, JARVIS ovoz bilan javob beradi: tovar narxini aytadi, xaridor
olgan tovarlarni hisoblaydi va chek chiqaradi. Narxlar do'konning o'z Excel
faylidan olinadi.

- **Narx so'rash:** "kola qancha?" → "Kola bir yarim litr — o'n olti ming so'm."
- **Hisoblash:** "ikki kilo shakar, bitta non va kola, hisobla" → har birining
  narxi va jami summa. Hisobni dastur o'zi qiladi, sun'iy intellekt emas.
- **Chek:** har bir xaridorga raqamli PDF chek.
- **Tillar:** o'zbekcha, ruscha, inglizcha. Qaysi tilda so'rasangiz, o'sha tilda
  javob beradi.
- **Telefon:** QR kodni skanerlang. Telefon mikrofon va pult vazifasini bajaradi,
  aloqa shifrlangan.
- **TAHRIR:** narx o'zgartirish va yangi tovar qo'shish faqat parol bilan va
  ekrandagi tugmani bosgandan keyin bo'ladi. Faqat ovoz bilan narx o'zgarmaydi.
- **ERKIN SAVOL:** tugma yoqilganda istalgan savolga javob beradi (ob-havo,
  yangiliklar). Internetdagi narxlar do'kon narxlariga hech qachon aralashmaydi.

---

## 1. Yuklab olish

GitHub'da yashil **Code** tugmasi → **Download ZIP**. ZIP'ni istalgan joyga oching,
masalan `D:\jarvis`.

## 2. Narxlar Excel faylini qo'yish — ENG MUHIMI

Excel faylingizni **`magazin`** papkasiga tashlang:

```
jarvis\
├── magazin\                  ← EXCEL FAYLNI SHU YERGA QO'YING
│   ├── narxlar.xlsx          ← sizning narxlaringiz
│   └── EXCEL_FAYLNI_SHU_YERGA_QOYING.txt
├── namuna\
│   └── narxlar.xlsx          ← namuna: nusxalab, o'zingiznikini yozing
├── ornatish.bat
└── ishga_tushirish.bat
```

- Excel fayl yo'qmi? `namuna\narxlar.xlsx` ni `magazin\` ga nusxalang va
  tovarlaringizni yozing. Har qatorda 4 ta ustun bo'ladi:

  | Guruh       | Bo'lim    | Tovar         | Narx  |
  |-------------|-----------|---------------|-------|
  | ICHIMLIKLAR | Gazli suv | Kola 1.5 litr | 16000 |
  | MAHSULOTLAR | Non       | Non           | 4000  |

  Narx faqat son bo'ladi, so'mda yoziladi (`16000`).
- Bir nechta Excel faylingiz bo'lsa, hammasini `magazin\` ga tashlang: JARVIS
  hammasini o'qiydi. TAHRIR esa faqat `magazin\narxlar.xlsx` faylini o'zgartiradi.
- Excel'da narxni o'zgartirsangiz, JARVIS buni darhol biladi.
- `magazin\` papkada Excel bo'lmasa, JARVIS ishga tushganda buni ekranda aytadi.

`magazin\` dagi Excel fayllar GitHub'ga yuklanmaydi: narxlaringiz faqat
kompyuteringizda qoladi.

## 3. O'rnatish (Windows)

1. **`ornatish.bat`** ni ikki marta bosing. Python va kerakli kutubxonalar o'zi
   o'rnatiladi (internet kerak, 3–10 daqiqa).
2. Gemini API kalitini oling (bepul): https://aistudio.google.com/apikey
3. **`ishga_tushirish.bat`** ni oching. Birinchi ochilishda kalitni so'raydi,
   uni joylashtiring. Ikkinchi kalit ixtiyoriy: birinchisining limiti tugasa,
   suhbat ikkinchisiga ko'chadi.

Kompyuter yoqilganda JARVIS o'zi ochilsin desangiz, `avtostart_yoqish.bat` ni
bosing. O'chirish uchun `avtostart_ochirish.bat`.

## 4. Birinchi ishga tushirgandan keyin darhol

**TAHRIR parolini almashtiring.** Standart parol: `root123`. Bu loyiha ochiq,
shuning uchun standart parolni hamma biladi. Oynada **TAHRIR** → `root123` →
**PAROL** bo'limiga kiring va yangi parol qo'ying.

Parolni unutsangiz, `magazin\parol.json` faylini o'chiring: parol yana `root123`
bo'ladi.

## 5. Telefon

Kompyuter va telefon bitta Wi-Fi'da bo'lishi kerak. Oynada ⚙ → **REMOTE
CONTROL** ni bosing va telefonda QR kodni skanerlang. Mikrofon o'zi yoqiladi.
Telefon birinchi marta ogohlantirish ko'rsatadi, unda **Дополнительно /
Advanced** → **Перейти / Proceed** ni bosing. JARVIS javobni kompyuter
karnayidan aytadi.

## 6. Qanday gapirish kerak

| Siz aytasiz                                  | JARVIS                                  |
|----------------------------------------------|-----------------------------------------|
| "limon qancha?"                              | narxini aytadi                          |
| "1 ta aloe kichkina, gorila katta, hisobla"  | chek ochadi, narxlar va jami            |
| "kartoshka 2 kilo, kilosi 8 ming"            | ro'yxatda yo'q tovarni narxi bilan qo'shadi |
| "uchinchisini o'chir"                        | chekdan o'chiradi                       |
| "сколько стоит кола?"                        | ruscha javob beradi                     |

## Dasturchilar uchun

```
pip install -r requirements-dokon.txt
python main.py
python -m pytest tests -q
```

Asosiy fayllar: `main.py` (ovoz va suhbat), `core/prompt_shop.txt` (JARVIS'ning
qoidalari), `plugins/dokon_narx.py` (Excel'dan narx), `plugins/dokon_chek.py`
(chek), `plugins/dokon_tahrir.py` (narx o'zgartirish), `dashboard/` (telefon
sahifasi).

## Muallif va litsenziya

Do'kon versiyasi: **Asliddin**.

Loyiha FatihMakes'ning ochiq kodli "JARVIS Mark LVII" loyihasi asosida
qurilgan va [CC BY-NC 4.0](LICENSE) litsenziyasi ostida tarqatiladi: tijorat
maqsadida sotish mumkin emas.
