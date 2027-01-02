# Typing, Segmentation & Validation Rules

Follow these rules across your entire team so your dataset stays consistent, searchable, and rubric-ready (CER/WER, exact phrase search, and manual review).

---

## 1. Region Labeling & Reading Order
Include **all readable regions** on every page and tag each line with a `region` label:

| `region` value | What belongs here |
|---|---|
| `header` | Running book/chapter title above the top border |
| `page_number` | Printed page number above the top border |
| `heading` | Larger section titles inside the frame |
| `body` | Regular prose lines inside the frame |
| `verse` | Centered poetry couplets / hemistichs (`شعر` / `مصرع`) |
| `footer` | Bottom label below the border (e.g., `جلد دوم`) |

- **Reading order:** Top to bottom (`header`, `page_number`, inside-frame lines top-to-bottom, then `footer`).
- **`line_number`:** Sequential `1, 2, 3, ...` per page across all regions so `(book, page, line_number)` is unique.

---

## 2. Exact Typing Rules ("As Printed")
1. **Preserve printed spelling & punctuation:** Do not modernize historical spellings, grammar, or typos.
2. **Standard Urdu Unicode codepoints only (UTF-8, NFC canonical form):**
   - Urdu **Yeh** `ی` (`U+06CC`) — NOT Arabic `ي` (`U+064A`)
   - Urdu **Kaf** `ک` (`U+06A9`) — NOT Arabic `ك` (`U+0643`)
   - Urdu **Heh Goal** `ہ` (`U+06C1`) & **Do-Chashmi Heh** `ھ` (`U+06BE`) — NOT Arabic `ه` (`U+0647`) / `ة` (`U+0629`)
   - Urdu **Bari Yeh** `ے` (`U+06D2`), **Noon Ghunna** `ں` (`U+06BA`)
   - **Canonical NFC hamza forms (CLE guideline):** ALWAYS use single precomposed characters — **`ۂ` (`U+06C2`)** instead of `ۂ` (`U+06C1 + U+0654`) and NOT Persian `ۀ` (`U+06C0`); **`ؤ` (`U+0624`)** instead of `ؤ` (`U+0648 + U+0654`).
   - **Spaces vs. `ZWNJ` (`U+200C`):** For human typing, keep word spacing consistent (either normal spaces or `ZWNJ` inside true compound words/prefixes like `بے‌تکلف` per CLE Urdu Books N-grams). Do not mix both styles for the same word; Task 2 search normalization handles space/`ZWNJ` variants.
3. **Diacritics (*aerab* — REQUIRED as printed):**
   Type **every clearly printed *aerab*** exactly where it appears in the scan — do **not** invent or add unprinted vowel marks:
   - **Zabar / Fatha** `َ` (`U+064E`) — e.g., `ہَوا`
   - **Zer / Kasra / Izafat** `ِ` (`U+0650`) — e.g., `اِس`, `دِل`, `کفِ دست`, `شادیِ عام`
   - **Pesh / Damma** `ُ` (`U+064F`) — e.g., `اُس`, `اُن`, `مُلک`, `تُو`, `مقربُ الملک`
   - **Tashdid / Shadd** `ّ` (`U+0651`) — e.g., `شدّت`, `مقرّب`, `شوّال`, `تحمّل`, `سدِّ`
   - **Jazm / Sukun** `ْ` (`U+0652`) — e.g., `الدینْ`
   - **Tanwin** `ً` (`U+064B`) / `ٌ` (`U+064C`) / `ٍ` (`U+064D`) — e.g., `فوراً`, `مجبوراً`
   - **Khara Zabar** `ٰ` (`U+0670`) — e.g., `اللّٰہ`, `اعلیٰ`
   - **Izafat on `ہ`:** use canonical NFC **`ۂ` (`U+06C2`)** — e.g., `پایۂ`, `دبدبۂ` (NEVER decomposed `ۂ` or Persian `ۀ`).
   - Ignore ink specks, paper wormholes, reverse-page bleed-through, and marks belonging to adjacent lines peeking at the top/bottom padding edge.
   - *(Tip for Task 2 IR: strip *aerab* only during search-index normalization so queries match both with and without diacritics while preserving the exact printed `text`.)*
4. **Digits & dates:** Preserve Urdu digits (`۰–۹`) as printed (e.g., `۷۹۶ھ`).
5. **Cramped / margin-wrapped words:** Type the complete word on its logical line and widen the crop box if needed.
6. **Poetry (`verse`):** Separate two hemistichs on the same visual line with a single space.
7. **Illegible words:** Mark with `[?]` and add a short note for proofreading.

---

## 3. Line Image Segmentation Rules
- Deskew every page before cropping.
- Keep all upper/lower *nuqtas*, ascenders, descenders, and cramped edge letters inside the crop (slight vertical overlap in Nastaliq is expected and good).
- Naming convention: `<BookName>_p025_l001.png` (zero-padded 3 digits).
- Pixel coordinates (`top, bottom, left, right`) are saved automatically in `metadata.csv` and `metadata.jsonl`.
- *Note on CLE / Akram OCR alignment:* For IR line-image display we use adaptive binarization + padded rectangular line crops rather than full `Rasm`/`Ijam` (base-stroke vs. dot/diacritic) ligature separation; document this deliberate simplification in your analysis report.

---

## 4. Proofreading & CER/WER Protocol
- **Cross-review:** Every completed line must be verified against its cropped image by a different member (`reviewed: true`).
- **Blind double-check sample:** Re-type ~20% of pages blind in **Tab 3 (`Double-Check`)** to compute **dual CER & WER** (via Levenshtein distance):
  - **Exact (with *aerab*):** measures both base letters and printed diacritics.
  - **Base letters (without *aerab*):** strips diacritics to measure core *Rasm*/spelling accuracy separately (following CLE Urdu OCR evaluation practice).

---

## 5. Generated `.docx` Deliverables
Auto-generated from `metadata.jsonl` so every file stays 100% synced:
- `<BookName>_Typed.docx` — clean RTL Word doc, 1 page per scanned page
- `<BookName>_LineAligned.docx` — landscape verification report with embedded line images, review statuses, and CER/WER summary page
