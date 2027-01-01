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
2. **Standard Urdu Unicode codepoints only (UTF-8):**
   - Urdu **Yeh** `ی` (`U+06CC`) — NOT Arabic `ي` (`U+064A`)
   - Urdu **Kaf** `ک` (`U+06A9`) — NOT Arabic `ك` (`U+0643`)
   - Urdu **Heh Goal** `ہ` (`U+06C1`) & **Do-Chashmi Heh** `ھ` (`U+06BE`) — NOT Arabic `ه` (`U+0647`) / `ة` (`U+0629`)
   - Urdu **Bari Yeh** `ے` (`U+06D2`), **Noon Ghunna** `ں` (`U+06BA`)
   - Avoid unnecessary zero-width non-joiners (ZWNJ); use normal spaces between words.
3. **Diacritics (*aerab*):** Type only clearly printed *aerab* / *hamza*.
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

---

## 4. Proofreading & CER/WER Protocol
- **Cross-review:** Every completed line must be verified against its cropped image by a different member (`reviewed: true`).
- **Blind double-check sample:** Re-type ~20% of pages blind in **Tab 3 (`Double-Check`)** to compute accurate **CER** and **WER** via Levenshtein distance.

---

## 5. Generated `.docx` Deliverables
Auto-generated from `metadata.jsonl` so every file stays 100% synced:
- `<BookName>_Typed.docx` — clean RTL Word doc, 1 page per scanned page
- `<BookName>_LineAligned.docx` — landscape verification report with embedded line images, review statuses, and CER/WER summary page
