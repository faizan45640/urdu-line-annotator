#!/usr/bin/env python3
"""
Import ANY existing line-level CSV (from Excel / Google Sheets / another AI script)
into the Dataset/<book_slug>/ format used by annotator_server.py and export_dataset.py.

Automatically maps common column aliases, including:
  - book / book_name
  - page / file_page / printed_page
  - line_number / line_no / line
  - line_image / image / crop_path
  - text / text (type here) / transcription / urdu_text
  - region / type
  - typed_by / checked_by / reviewed_by / reviewed / notes

Usage:
  python3 tools/import_csv.py path/to/file.csv
  python3 tools/import_csv.py path/to/file.csv --book "Tarikh-i Hindustan" --images-dir path/to/folder
"""

import argparse
import csv
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_dataset as exp

ROOT = Path(__file__).resolve().parent.parent

ALIASES = {
    "book": ["book", "book_name", "bookname", "title"],
    "page": ["file_page", "page", "printed_page", "page_no", "page_number", "pageno"],
    "printed_page": ["printed_page"],
    "file_page": ["file_page"],
    "line_number": ["line_number", "line_no", "lineno", "line", "line_num"],
    "region": ["region", "line_type", "type"],
    "text": ["text", "text (type here)", "transcription", "urdu_text", "typed_text", "content"],
    "line_image": ["line_image", "image", "image_path", "crop_path", "line_image_path", "line_image_filename"],
    "page_image": ["page_image", "page_image_path", "source_image"],
    "top": ["top", "y0", "y_min"],
    "bottom": ["bottom", "y1", "y_max"],
    "left": ["left", "x0", "x_min"],
    "right": ["right", "x1", "x_max"],
    "typed_by": ["typed_by", "transcribed_by", "author"],
    "reviewed_by": ["reviewed_by", "checked_by", "verified_by", "reviewer"],
    "reviewed": ["reviewed", "checked", "verified", "is_reviewed"],
    "notes": ["notes", "note", "comments", "comment"],
}


def find_col(fieldnames: List[str], key: str) -> Optional[str]:
    norm = {f.strip().lower(): f for f in fieldnames}
    for alias in ALIASES.get(key, [key]):
        if alias.lower() in norm:
            return norm[alias.lower()]
    return None


def safe_slug(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip()).strip("_")
    return slug or "ImportedBook"


def parse_bool(val: str) -> bool:
    return str(val).strip().lower() in {"1", "true", "yes", "y", "done", "reviewed", "checked"}


def parse_int(val: Optional[str], default=None):
    if val is None:
        return default
    s = str(val).strip()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        m = re.search(r"\d+", s)
        return int(m.group(0)) if m else default


def import_csv(csv_path: Path, book_override: Optional[str] = None, images_dir: Optional[Path] = None, out_dir: Optional[Path] = None) -> Dict:
    if not csv_path.is_file():
        raise SystemExit(f"Error: CSV file not found: {csv_path}")

    raw_text = csv_path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(raw_text.splitlines())
    if not reader.fieldnames:
        raise SystemExit("Error: CSV has no header row.")

    col = {k: find_col(reader.fieldnames, k) for k in ALIASES}
    missing = [k for k in ("page", "line_number", "line_image") if not col[k]]
    if missing:
        raise SystemExit(f"Error: could not detect required columns {missing} in headers: {reader.fieldnames}")

    rows = list(reader)
    if not rows:
        raise SystemExit("Error: CSV has no data rows.")

    raw_book = book_override or (rows[0].get(col["book"]) if col["book"] else "") or csv_path.stem
    book_slug = safe_slug(raw_book)
    dataset_dir = Path(out_dir) if out_dir else (ROOT / "Dataset" / book_slug)
    if not dataset_dir.is_absolute():
        dataset_dir = (ROOT / dataset_dir).resolve()
    lines_dir = dataset_dir / "lines"
    layout_dir = dataset_dir / "layout"
    lines_dir.mkdir(parents=True, exist_ok=True)
    layout_dir.mkdir(parents=True, exist_ok=True)

    base_img_dir = images_dir.resolve() if images_dir else csv_path.resolve().parent
    records: List[Dict] = []
    copied = missing_imgs = 0
    page_counter: Dict[int, int] = {}

    for row in rows:
        page_num = parse_int(row.get(col["page"]))
        if page_num is None:
            continue
        line_num = parse_int(row.get(col["line_number"]))
        if line_num is None:
            page_counter[page_num] = page_counter.get(page_num, 0) + 1
            line_num = page_counter[page_num]

        img_val = (row.get(col["line_image"]) or "").strip().replace("\\", "/")
        src_img = Path(img_val)
        if not src_img.is_absolute():
            # Try relative to images_dir, CSV parent, then repo root
            for cand in (base_img_dir / img_val, csv_path.resolve().parent / img_val, ROOT / img_val):
                if cand.is_file():
                    src_img = cand
                    break

        page_folder = lines_dir / f"page{page_num:03d}"
        page_folder.mkdir(parents=True, exist_ok=True)
        dest_name = src_img.name if src_img.name else f"{book_slug}_p{page_num:03d}_l{line_num:03d}.png"
        dest_img = page_folder / dest_name

        if src_img.is_file():
            if src_img.resolve() != dest_img.resolve():
                shutil.copy2(src_img, dest_img)
            copied += 1
        else:
            missing_imgs += 1

        rel_img = str(dest_img.relative_to(ROOT)) if dest_img.is_relative_to(ROOT) else str(dest_img)
        rev_by = (row.get(col["reviewed_by"]) or "").strip() if col["reviewed_by"] else ""
        if col["reviewed"] and col["reviewed"] != col["reviewed_by"]:
            reviewed = parse_bool(row.get(col["reviewed"]))
        else:
            reviewed = bool(rev_by)
        top = parse_int(row.get(col["top"])) if col["top"] else None
        bottom = parse_int(row.get(col["bottom"])) if col["bottom"] else None
        left = parse_int(row.get(col["left"])) if col["left"] else None
        right = parse_int(row.get(col["right"])) if col["right"] else None

        rec = {
            "book": book_slug,
            "page": page_num,
            "line_number": line_num,
            "region": (row.get(col["region"]) or "body").strip() if col["region"] else "body",
            "page_image": (row.get(col["page_image"]) or "").strip() if col["page_image"] else "",
            "deskewed_image": "",
            "line_image": rel_img,
            "line_image_filename": dest_name,
            "bbox": [left, top, right, bottom],
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "text": (row.get(col["text"]) or "").strip() if col["text"] else "",
            "reviewed": reviewed,
            "typed_by": (row.get(col["typed_by"]) or "").strip() if col["typed_by"] else "",
            "reviewed_by": rev_by,
            "notes": (row.get(col["notes"]) or "").strip() if col["notes"] else "",
        }
        if col["printed_page"]:
            rec["printed_page"] = parse_int(row.get(col["printed_page"]))
        if col["file_page"]:
            rec["file_page"] = parse_int(row.get(col["file_page"]))
        records.append(rec)

    records.sort(key=lambda r: (r["page"], r["line_number"]))
    meta_path = dataset_dir / "metadata.jsonl"
    with meta_path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Sync standardized metadata.csv right away
    exp.export_csv(records, dataset_dir / "metadata.csv")

    return {
        "book_slug": book_slug,
        "dataset_dir": str(dataset_dir),
        "mapped_columns": {k: v for k, v in col.items() if v},
        "total_lines": len(records),
        "typed_lines": sum(1 for r in records if r["text"]),
        "images_found_and_copied": copied,
        "images_missing": missing_imgs,
        "next_step": f"python3 tools/annotator_server.py --out {dataset_dir.relative_to(ROOT) if dataset_dir.is_relative_to(ROOT) else dataset_dir} --book {book_slug}",
    }


def main():
    ap = argparse.ArgumentParser(description="Import an existing line-level CSV into the Urdu annotator UI.")
    ap.add_argument("csv_file", help="Path to the existing CSV file (UTF-8 / UTF-8-SIG).")
    ap.add_argument("--book", help="Override book folder name / slug.")
    ap.add_argument("--images-dir", help="Base directory containing line images (default: CSV folder).")
    ap.add_argument("--out", help="Output dataset directory (default: Dataset/<book_slug>).")
    args = ap.parse_args()

    res = import_csv(
        Path(args.csv_file),
        book_override=args.book,
        images_dir=Path(args.images_dir) if args.images_dir else None,
        out_dir=Path(args.out) if args.out else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
