# Urdu Nastaliq Line Segmenter & RTL Annotator

A lightweight, **plug-and-play** toolkit for turning scanned Urdu Nastaliq book pages into a line-aligned NLP/IR dataset — complete with:
- Automatic **border detection**, **deskewing**, and **line segmentation** (no OpenCV required!)
- Local **web UI** (`http://localhost:8765`) for:
  1. **Type & Proofread** — cropped line image directly above an RTL Urdu box, with live **Urdu Unicode & NFC warnings** (`ي`/`ك`/`ة`/`ه`/`ۀ`/`ۂ`/`ؤ` → canonical Urdu)
  2. **Adjust Line Cuts** — drag **all 4 edges** (top/bottom/left/right) of any box, add/delete boxes, adjust vertical padding, and re-crop PNGs on the fly
  3. **Blind Double-Check (Dual CER/WER)** — second-pass typing with automatic Levenshtein **CER & WER** (both **with aerab** and **without aerab**, following CLE evaluation practice)
- One-click **export** to:
  - `metadata.jsonl` (master dataset for indexing/IR)
  - `metadata.csv` (UTF-8 with BOM for Excel, includes `top, bottom, left, right` pixel coords & `line_image_filename`)
  - `<Book>_Typed.docx` (clean RTL Word doc, 1 page per scanned page)
  - `<Book>_LineAligned.docx` (landscape verification report with embedded line images, review status, and CER/WER summary page)

---

## Quick Start (Plug & Play)

### 1. Clone the repo
```bash
git clone https://github.com/faizan45640/urdu-line-annotator.git
cd urdu-line-annotator
```

### 2. Drop your book folder in the repo root
Put your scanned page images (`.jpg`, `.png`, `.tif`) inside a folder, e.g.:
```text
urdu-line-annotator/
└── Book042_x-101/
    ├── Book042_x-101_page01.jpg
    ├── Book042_x-101_page02.jpg
    └── ...
```
*(Your book folder and generated `Dataset/` are `.gitignore`d automatically, so you won't accidentally push your raw scans.)*

### 3. Run it!

**Linux / macOS (one command):**
```bash
chmod +x start.sh
./start.sh
```

**Windows (double-click or run in Command Prompt):**
```bat
start.bat
```

**Or manually:**
```bash
pip install -r requirements.txt
python3 tools/annotator_server.py --book Book042_x-101
```
If only one book folder is in the repo root, you can even omit `--book`:
```bash
python3 tools/annotator_server.py
```
On first run, it automatically preprocesses, deskews, segments all pages, saves line PNGs into `Dataset/<BookName>/lines/`, and opens the UI at **http://localhost:8765**.

---

## CLI Options

| Script | Command |
|---|---|
| Segment / re-segment | `python3 tools/preprocess_and_segment.py --book MyBook [--out Dataset/MyBook] [--overwrite]` |
| Import existing CSV | `python3 tools/import_csv.py path/to/sheet.csv [--images-dir path/to/images] [--book MyBook]` |
| Launch web UI | `python3 tools/annotator_server.py --book MyBook [--out Dataset/MyBook] [--port 8765]` |
| Export CSV & DOCX | `python3 tools/export_dataset.py --book MyBook [--out Dataset/MyBook]` |

### Already have an Excel / CSV file with cropped line images?
1. In Excel/Google Sheets, **Save As → CSV UTF-8**.
2. Run:
   ```bash
   python3 tools/import_csv.py path/to/your_file.csv --images-dir path/to/folder_containing_line_images
   ```
   *(Auto-maps headers like `book_name`, `file_page`, `printed_page`, `line_no`, `line_image`, `text (type here)`, `typed_by`, `checked_by`.)*
3. Open it in the verification UI:
   ```bash
   python3 tools/annotator_server.py --out Dataset/<ImportedBookName>
   ```
4. Visually proofread every line in **Tab 1**, check aerab & Urdu Unicode warnings, tick **Rev**, run **Tab 3 (Double-Check)** on ~20% for CER/WER, and click **Export CSV & DOCX**!

*(Re-running `preprocess_and_segment.py` without `--overwrite` preserves all text and review statuses you've already typed.)*

---

## Workflow Tips (for 5/5 Rubric Scores)

1. Read [TYPING_RULES.md](TYPING_RULES.md) before starting so everyone uses identical Unicode, **printed *aerab***, spelling, digit, and region conventions.
2. In **Tab 2 (`Adjust Line Cuts`)**, do a quick pass on each page to fix any merged lines, clipped edge letters, or region tags (`header`, `page_number`, `heading`, `body`, `verse`, `footer`), then click **Save & Re-crop Line PNGs**.
3. In **Tab 1 (`Type & Proofread`)**, enter your name in the top bar, use an Urdu Phonetic keyboard (`Ctrl+Enter` saves and jumps to the next line), include **every visibly printed *aerab*** (`َ`, `ِ`, `ُ`, `ّ`, `ْ`, `ً`, `ٰ`, `ٔ`), and click **Normalize Urdu** whenever warned about Arabic codepoints.
4. Have a **different member** proofread every line against its cropped image and tick **Rev**.
5. Pick **~20% of pages** (e.g., 4 of 20) in **Tab 3 (`Double-Check`)** for blind second-pass typing to compute real **CER & WER**.
6. Click **Export CSV & DOCX** to generate your final submission files.

---

## Output Structure & CSV Schema

```text
Dataset/<BookName>/
├── pages/                       # Deskewed full page images
├── lines/page001/*.png          # Padded line image crops
├── layout/page001.json          # Editable bounding boxes
├── metadata.jsonl               # Master dataset (UTF-8)
├── metadata.csv                 # Excel-friendly CSV (UTF-8 BOM)
├── double_check_sample.jsonl    # Blind second-pass lines for CER/WER
├── <BookName>_Typed.docx        # Clean RTL typed document
└── <BookName>_LineAligned.docx  # Verification table + embedded line images
```

`metadata.csv` columns:
`book, page, line_number, region, text, line_image_filename, line_image, page_image, top, bottom, left, right, reviewed, typed_by, reviewed_by, notes`
