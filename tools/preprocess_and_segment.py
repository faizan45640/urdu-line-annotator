#!/usr/bin/env python3
"""
Preprocess and semi-automatically segment scanned Urdu Nastaliq document pages
into deskewed pages, editable layout JSON, padded line PNG crops, and a master
metadata.jsonl skeleton (with pixel coordinates top/bottom/left/right).

Plug-and-play usage:
  python3 tools/preprocess_and_segment.py --book <book_folder>
  python3 tools/preprocess_and_segment.py --book <book_folder> --out Dataset/<book_folder>
  python3 tools/preprocess_and_segment.py   # auto-detects if 1 book folder is present

Uses only stdlib + numpy + scipy + Pillow (no OpenCV required).
"""

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d, uniform_filter
from scipy.signal import find_peaks

ROOT = Path(__file__).resolve().parent.parent
IMG_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
IGNORED_DIRS = {"tools", "Dataset", "dataset", ".git", ".github", "__pycache__", "docs", "examples", ".venv", "venv"}

DEFAULT_PAD_TOP = 16
DEFAULT_PAD_BOTTOM = 18
DEFAULT_PAD_X = 16


def discover_book_folders(root: Path = ROOT) -> List[Path]:
    """Return candidate book folders in the workspace root that contain images."""
    cands = []
    for p in sorted(root.iterdir()):
        if not p.is_dir() or p.name in IGNORED_DIRS or p.name.startswith("."):
            continue
        if any(f.is_file() and f.suffix.lower() in IMG_EXTS for f in p.iterdir()):
            cands.append(p)
    return cands


def resolve_paths(book: Optional[str] = None, out: Optional[str] = None) -> Dict[str, Path]:
    """Resolve source book folder and dataset output directories cleanly."""
    # Allow opening an already-imported Dataset/<slug> directly via --out without a raw book folder
    if out and not book:
        dataset_dir = Path(out)
        if not dataset_dir.is_absolute():
            dataset_dir = (ROOT / dataset_dir).resolve()
        meta_file = dataset_dir / "metadata.jsonl"
        book_name = dataset_dir.name
        if meta_file.exists():
            first = meta_file.read_text(encoding="utf-8").splitlines()
            if first:
                try:
                    book_name = json.loads(first[0]).get("book") or book_name
                except json.JSONDecodeError:
                    pass
        return {
            "book_name": book_name,
            "src_dir": dataset_dir,
            "dataset_dir": dataset_dir,
            "pages_dir": dataset_dir / "pages",
            "lines_dir": dataset_dir / "lines",
            "layout_dir": dataset_dir / "layout",
            "meta_path": meta_file,
            "csv_path": dataset_dir / "metadata.csv",
            "double_check_path": dataset_dir / "double_check_sample.jsonl",
            "typed_docx_path": dataset_dir / f"{book_name}_Typed.docx",
            "aligned_docx_path": dataset_dir / f"{book_name}_LineAligned.docx",
        }

    if book:
        src_dir = Path(book)
        if not src_dir.is_absolute():
            src_dir = (ROOT / src_dir).resolve()
        if not src_dir.is_dir():
            # Also accept --book matching an already-imported Dataset/<book>/ folder
            imported = ROOT / "Dataset" / book
            if (imported / "metadata.jsonl").exists():
                return resolve_paths(book=None, out=str(imported))
            raise SystemExit(f"Error: book folder not found: {src_dir}")
        book_name = src_dir.name
    else:
        cands = discover_book_folders(ROOT)
        if len(cands) == 1:
            src_dir = cands[0]
            book_name = src_dir.name
        elif len(cands) == 0:
            raise SystemExit(
                "Error: no book image folder found in project root.\n"
                "Drop your scanned book folder (e.g. MyBook/) here or pass --book <path>."
            )
        else:
            names = ", ".join(c.name for c in cands)
            raise SystemExit(f"Error: multiple book folders found ({names}). Please pass --book <folder_name>.")

    if out:
        dataset_dir = Path(out)
        if not dataset_dir.is_absolute():
            dataset_dir = (ROOT / dataset_dir).resolve()
    else:
        # Backward-compat: reuse flat Dataset/ if it already contains this book's metadata
        flat_meta = ROOT / "Dataset" / "metadata.jsonl"
        use_flat = False
        if flat_meta.exists():
            first_line = flat_meta.read_text(encoding="utf-8").splitlines()
            if first_line:
                try:
                    use_flat = json.loads(first_line[0]).get("book") == book_name
                except json.JSONDecodeError:
                    use_flat = False
        dataset_dir = (ROOT / "Dataset") if use_flat else (ROOT / "Dataset" / book_name)

    return {
        "book_name": book_name,
        "src_dir": src_dir,
        "dataset_dir": dataset_dir,
        "pages_dir": dataset_dir / "pages",
        "lines_dir": dataset_dir / "lines",
        "layout_dir": dataset_dir / "layout",
        "meta_path": dataset_dir / "metadata.jsonl",
        "csv_path": dataset_dir / "metadata.csv",
        "double_check_path": dataset_dir / "double_check_sample.jsonl",
        "typed_docx_path": dataset_dir / f"{book_name}_Typed.docx",
        "aligned_docx_path": dataset_dir / f"{book_name}_LineAligned.docx",
    }


def extract_page_num(path: Path) -> int:
    m = re.search(r"page[_\-\s]*(\d+)", path.stem, re.IGNORECASE)
    if m:
        return int(m.group(1))
    nums = re.findall(r"\d+", path.stem)
    if nums:
        return int(nums[-1])
    raise ValueError(f"Cannot extract page number from {path.name}")


def to_ink_mask(img_gray: np.ndarray) -> np.ndarray:
    """Adaptive local-contrast binarization that handles aged paper & faint bleed-through."""
    arr = img_gray.astype(np.float32)
    bg = uniform_filter(arr, size=91)
    diff = bg - arr
    mask = (diff > 32.0) | (arr < 95.0)
    return mask.astype(np.uint8)


def find_border_box(ink: np.ndarray) -> Tuple[int, int, int, int]:
    """Locate the main rectangular border around body text."""
    h, w = ink.shape
    row_sum = ink.sum(axis=1)
    col_sum = ink.sum(axis=0)
    row_thresh = w * 0.42
    col_thresh = h * 0.42

    top_cands = np.where(row_sum[: int(h * 0.22)] > row_thresh)[0]
    top = int(top_cands[top_cands <= top_cands[0] + 65][-1]) if len(top_cands) else int(h * 0.08)

    bot_start = int(h * 0.82)
    bot_cands = np.where(row_sum[bot_start:] > row_thresh)[0] + bot_start
    bottom = int(bot_cands[bot_cands >= bot_cands[-1] - 65][0]) if len(bot_cands) else int(h * 0.93)

    left_cands = np.where(col_sum[: int(w * 0.18)] > col_thresh)[0]
    left = int(left_cands[left_cands <= left_cands[0] + 65][-1]) if len(left_cands) else int(w * 0.05)

    right_start = int(w * 0.82)
    right_cands = np.where(col_sum[right_start:] > col_thresh)[0] + right_start
    right = int(right_cands[right_cands >= right_cands[-1] - 65][0]) if len(right_cands) else int(w * 0.95)

    return left, top, right, bottom


def estimate_skew_angle(ink: np.ndarray, rough_box: Tuple[int, int, int, int]) -> float:
    """Estimate slight page rotation (degrees in [-2.5, 2.5]) via top-border sharpness."""
    left, top, right, bottom = rough_box
    h, w = ink.shape
    y0, y1 = max(0, top - 110), min(h, top + 70)
    x0, x1 = max(0, left + 80), min(w, right - 80)
    strip = ink[y0:y1, x0:x1]
    if strip.size == 0:
        return 0.0

    ds = strip[::2, ::4].astype(np.float32)
    sh, sw = ds.shape
    xs = np.arange(sw) - sw / 2.0

    best_ang, best_score = 0.0, -1.0
    for ang in np.linspace(-2.5, 2.5, 51):
        shift_y = xs * np.tan(np.deg2rad(ang)) * 2.0
        shifted_row_sum = np.zeros(sh, dtype=np.float32)
        for ci in range(sw):
            dy = int(round(shift_y[ci]))
            col = ds[:, ci]
            if dy == 0:
                shifted_row_sum += col
            elif 0 < dy < sh:
                shifted_row_sum[dy:] += col[:-dy]
            elif -sh < dy < 0:
                shifted_row_sum[: sh + dy] += col[-dy:]
        score = float(np.sum(shifted_row_sum ** 2))
        if score > best_score:
            best_score, best_ang = score, float(ang)
    return round(best_ang, 2)


def deskew_image(img: Image.Image, angle: float) -> Image.Image:
    if abs(angle) < 0.08:
        return img
    arr = np.array(img)
    if img.mode == "L":
        border_px = np.concatenate([arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]], axis=0)
        fill = int(np.median(border_px))
    else:
        arr = np.array(img.convert("RGB"))
        border_px = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
        fill = tuple(int(v) for v in np.median(border_px, axis=0))
    return img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=fill)


def refine_inner_frame(ink: np.ndarray) -> Tuple[int, int, int, int]:
    """Find crisp inner text area boundaries after deskewing (works with or without double border)."""
    h, w = ink.shape
    row_sum = ink.sum(axis=1)
    col_sum = ink.sum(axis=0)

    row_strong = w * 0.56
    col_strong = h * 0.56

    top_cands = np.where(row_sum[: int(h * 0.16)] > row_strong)[0]
    top = int(top_cands[top_cands <= top_cands[0] + 65][-1]) + 8 if len(top_cands) else int(h * 0.08)

    bot_start = int(h * 0.87)
    bot_cands = np.where(row_sum[bot_start:] > row_strong)[0] + bot_start
    bottom = int(bot_cands[bot_cands >= bot_cands[-1] - 65][0]) - 8 if len(bot_cands) else int(h * 0.94)

    left_cands = np.where(col_sum[: int(w * 0.16)] > col_strong)[0]
    left = int(left_cands[left_cands <= left_cands[0] + 65][-1]) + 8 if len(left_cands) else int(w * 0.06)

    right_start = int(w * 0.84)
    right_cands = np.where(col_sum[right_start:] > col_strong)[0] + right_start
    right = int(right_cands[right_cands >= right_cands[-1] - 65][0]) - 8 if len(right_cands) else int(w * 0.94)

    return left, top, right, bottom


def detect_body_lines(ink: np.ndarray, box: Tuple[int, int, int, int]) -> List[Dict]:
    """Detect Urdu Nastaliq text lines inside `box` using horizontal ink projection."""
    left, top, right, bottom = box
    body = ink[top:bottom, left:right]
    bh, bw = body.shape

    margin_x = min(12, bw // 20)
    core = body[:, margin_x : bw - margin_x]
    proj = core.sum(axis=1).astype(np.float32)

    # Scale smoothing & peak distance relative to image height so it works on any scan DPI
    scale = max(bh / 3150.0, 0.35)
    smooth = gaussian_filter1d(proj, sigma=17.0 * scale)
    min_dist = max(int(82 * scale), 22)
    prom = max(float(np.percentile(smooth, 75)) * 0.18, 12.0 * scale)
    peaks, _ = find_peaks(smooth, distance=min_dist, prominence=prom, height=np.median(smooth) * 0.45)

    if len(peaks) == 0:
        return []

    cuts: List[int] = [0]
    for i in range(len(peaks) - 1):
        a, b = int(peaks[i]), int(peaks[i + 1])
        lo = a + int((b - a) * 0.18)
        hi = b - int((b - a) * 0.18)
        if hi <= lo:
            mid = (a + b) // 2
        else:
            valley_prof = gaussian_filter1d(proj[lo:hi], sigma=max(8.0 * scale, 2.0))
            mid = lo + int(np.argmin(valley_prof))
        cuts.append(mid)
    cuts.append(bh)

    nonzero_rows = np.where(gaussian_filter1d(proj, sigma=max(4.0 * scale, 1.5)) > 8)[0]
    if len(nonzero_rows):
        cuts[0] = max(0, int(nonzero_rows[0]) - int(20 * scale))
        cuts[-1] = min(bh, int(nonzero_rows[-1]) + int(22 * scale))

    if len(peaks) and len(nonzero_rows) and (bh - peaks[-1]) > int(195 * scale):
        tail = proj[int(peaks[-1]) + int(75 * scale) :]
        if tail.size and tail.max() > np.median(smooth) * 0.45:
            lo = int(peaks[-1]) + int(35 * scale)
            hi = bh - int(55 * scale)
            if hi > lo:
                valley = lo + int(np.argmin(gaussian_filter1d(proj[lo:hi], sigma=max(8.0 * scale, 2.0))))
                cuts.insert(-1, valley)

    lines: List[Dict] = []
    heights = [cuts[i + 1] - cuts[i] for i in range(len(cuts) - 1)]
    median_h = float(np.median(heights)) if heights else 130.0 * scale

    for i in range(len(cuts) - 1):
        y0 = top + int(cuts[i])
        y1 = top + int(cuts[i + 1])
        lh = y1 - y0
        if lh < max(int(42 * scale), 14):
            continue
        band = ink[y0:y1, left:right]
        col_ink = band.sum(axis=0)
        xs = np.where(col_ink > 8)[0]
        span_ratio = ((xs[-1] - xs[0]) / max(bw, 1)) if len(xs) else 0.0
        region = "body"
        if lh > median_h * 1.32 and span_ratio < 0.78:
            region = "heading"
        elif span_ratio < 0.74 and 0 < i < len(cuts) - 2:
            region = "verse"
        lines.append({"x0": int(left), "y0": int(y0), "x1": int(right), "y1": int(y1), "region": region})
    return lines


def _extract_region_box(ink_sub: np.ndarray, ox: int, oy: int, full_w: int, full_h: int, region: str, min_ink: int = 800, pad: int = 24):
    if ink_sub.size == 0 or int(ink_sub.sum()) < min_ink:
        return None
    row_cnt = ink_sub.sum(axis=1)
    col_cnt = ink_sub.sum(axis=0)
    ys = np.where(row_cnt > 10)[0]
    xs = np.where(col_cnt > 8)[0]
    if not len(ys) or not len(xs):
        return None
    y0 = max(0, oy + int(ys[0]) - pad)
    y1 = min(full_h, oy + int(ys[-1]) + pad)
    x0 = max(0, ox + int(xs[0]) - pad - 12)
    x1 = min(full_w, ox + int(xs[-1]) + pad + 12)
    if (y1 - y0) < 28 or (x1 - x0) < 28:
        return None
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "region": region}


def detect_header_footer_boxes(ink: np.ndarray, inner_box: Tuple[int, int, int, int]) -> List[Dict]:
    """Detect running header, page number, and footer (handles both left & right margins)."""
    h, w = ink.shape
    left, top, right, bottom = inner_box
    extras: List[Dict] = []

    top_y1 = max(20, top - 62)
    bot_y0 = min(h - 20, bottom + 72)

    tl = _extract_region_box(ink[:top_y1, left : int(w * 0.42)], left, 0, w, h, "header", min_ink=900)
    tr = _extract_region_box(ink[:top_y1, int(w * 0.58) : right], int(w * 0.58), 0, w, h, "header", min_ink=900)
    hdr_cands = []
    for c in (tl, tr):
        if c is not None:
            c["_score"] = int(ink[c["y0"] : c["y1"], c["x0"] : c["x1"]].sum())
            hdr_cands.append(c)
    if hdr_cands:
        best_hdr = max(hdr_cands, key=lambda c: c["_score"])
        best_hdr.pop("_score", None)
        extras.append(best_hdr)

    pn_l, pn_r = int(w * 0.41), int(w * 0.59)
    pn = _extract_region_box(ink[:top_y1, pn_l:pn_r], pn_l, 0, w, h, "page_number", min_ink=250)
    if pn is not None:
        extras.append(pn)

    fl = _extract_region_box(ink[bot_y0:h, left : int(w * 0.40)], left, bot_y0, w, h, "footer", min_ink=400)
    fr = _extract_region_box(ink[bot_y0:h, int(w * 0.60) : right], int(w * 0.60), bot_y0, w, h, "footer", min_ink=400)
    ftr_cands = []
    for c in (fl, fr):
        if c is not None:
            c["_score"] = int(ink[c["y0"] : c["y1"], c["x0"] : c["x1"]].sum())
            ftr_cands.append(c)
    if ftr_cands:
        best_ftr = max(ftr_cands, key=lambda c: c["_score"])
        best_ftr.pop("_score", None)
        extras.append(best_ftr)

    return extras


def crop_lines_from_layout(
    layout: Dict,
    paths: Dict[str, Path],
    pad_top: int = DEFAULT_PAD_TOP,
    pad_bottom: int = DEFAULT_PAD_BOTTOM,
    pad_x: int = DEFAULT_PAD_X,
) -> List[Dict]:
    """Crop line PNGs from the deskewed page image and return metadata records with pixel coords."""
    book_name = layout["book"]
    page_num = layout["page"]
    page_img_path = ROOT / layout["deskewed_image"]
    img = Image.open(page_img_path).convert("RGB")
    w, h = img.size

    out_dir = paths["lines_dir"] / f"page{page_num:03d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()

    records = []
    for idx, box in enumerate(layout["lines"], start=1):
        is_body_like = box["region"] in ("body", "heading", "verse")
        pt = pad_top if is_body_like else 6
        pb = pad_bottom if is_body_like else 6
        px = pad_x if is_body_like else 6

        x0 = max(0, int(box["x0"]) - px)
        y0 = max(0, int(box["y0"]) - pt)
        x1 = min(w, int(box["x1"]) + px)
        y1 = min(h, int(box["y1"]) + pb)

        crop_name = f"{book_name}_p{page_num:03d}_l{idx:03d}.png"
        crop_path = out_dir / crop_name
        img.crop((x0, y0, x1, y1)).save(crop_path, optimize=True)

        records.append(
            {
                "book": book_name,
                "page": page_num,
                "line_number": idx,
                "region": box["region"],
                "page_image": layout.get("page_image") or str((paths["src_dir"] / layout["source_name"]).relative_to(ROOT)),
                "deskewed_image": layout["deskewed_image"],
                "line_image": str(crop_path.relative_to(ROOT)),
                "line_image_filename": crop_name,
                "bbox": [x0, y0, x1, y1],
                "left": x0,
                "top": y0,
                "right": x1,
                "bottom": y1,
                "text": "",
                "reviewed": False,
                "typed_by": "",
                "reviewed_by": "",
                "notes": "",
            }
        )
    return records


def process_all_pages(book: Optional[str] = None, out: Optional[str] = None, overwrite_metadata: bool = False) -> None:
    paths = resolve_paths(book, out)
    book_name = paths["book_name"]
    src_dir = paths["src_dir"]
    pages_dir = paths["pages_dir"]
    layout_dir = paths["layout_dir"]
    meta_path = paths["meta_path"]

    pages_dir.mkdir(parents=True, exist_ok=True)
    paths["lines_dir"].mkdir(parents=True, exist_ok=True)
    layout_dir.mkdir(parents=True, exist_ok=True)

    existing: Dict[Tuple[int, int], Dict] = {}
    if meta_path.exists() and not overwrite_metadata:
        with meta_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rec = json.loads(line)
                    existing[(rec["page"], rec["line_number"])] = rec

    imgs = sorted([p for p in src_dir.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXTS], key=extract_page_num)
    print(f"Book: {book_name} | Found {len(imgs)} pages in {src_dir}")
    print(f"Output directory: {paths['dataset_dir']}")

    all_records: List[Dict] = []
    for img_path in imgs:
        page_num = extract_page_num(img_path)
        img = Image.open(img_path).convert("RGB")
        gray = np.array(img.convert("L"))
        ink_raw = to_ink_mask(gray)
        rough_box = find_border_box(ink_raw)
        angle_guess = estimate_skew_angle(ink_raw, rough_box)

        best_angle, best_score = 0.0, -1.0
        for cand in (0.0, angle_guess, -angle_guess):
            rot_test = deskew_image(img.convert("L"), cand)
            arr_t = np.array(rot_test)
            rs = (arr_t < 110).sum(axis=1).astype(np.float64)
            strip_rs = np.concatenate([rs[: int(len(rs) * 0.22)], rs[int(len(rs) * 0.82) :]])
            sc = float(np.sum(strip_rs ** 2))
            if sc > best_score:
                best_score, best_angle = sc, cand

        deskewed = deskew_image(img, best_angle)
        deskew_path = pages_dir / f"{book_name}_page{page_num:03d}_deskewed.jpg"
        deskewed.save(deskew_path, quality=92)

        ink_clean = to_ink_mask(np.array(deskewed.convert("L")))
        inner_box = refine_inner_frame(ink_clean)
        extras = detect_header_footer_boxes(ink_clean, inner_box)
        headers = [e for e in extras if e["region"] in ("header", "page_number")]
        footers = [e for e in extras if e["region"] == "footer"]
        body_lines = detect_body_lines(ink_clean, inner_box)

        page_rel = str(img_path.relative_to(ROOT)) if img_path.is_relative_to(ROOT) else str(img_path)
        layout = {
            "book": book_name,
            "page": page_num,
            "source_name": img_path.name,
            "page_image": page_rel,
            "deskewed_image": str(deskew_path.relative_to(ROOT)),
            "skew_angle": round(best_angle, 2),
            "width": deskewed.width,
            "height": deskewed.height,
            "inner_box": list(inner_box),
            "pad_top": DEFAULT_PAD_TOP,
            "pad_bottom": DEFAULT_PAD_BOTTOM,
            "pad_x": DEFAULT_PAD_X,
            "lines": headers + body_lines + footers,
        }
        (layout_dir / f"page{page_num:03d}.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")

        recs = crop_lines_from_layout(layout, paths)
        for r in recs:
            key = (r["page"], r["line_number"])
            if key in existing:
                old = existing[key]
                for field in ("text", "reviewed", "typed_by", "reviewed_by", "notes"):
                    r[field] = old.get(field, r[field])
            all_records.append(r)

        print(f"  Page {page_num:3d}: angle={best_angle:+.2f}°, hdr={len(headers)}, body={len(body_lines)}, ftr={len(footers)}")

    with meta_path.open("w", encoding="utf-8") as f:
        for rec in all_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"\nDone! Wrote {len(all_records)} line records to {meta_path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Preprocess and segment Urdu Nastaliq book pages into line images.")
    ap.add_argument("--book", help="Folder name or path containing page images (.jpg/.png/.tif).")
    ap.add_argument("--out", help="Output dataset directory (default: Dataset/<book_name>).")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing typed text in metadata.jsonl.")
    args = ap.parse_args()
    process_all_pages(book=args.book, out=args.out, overwrite_metadata=args.overwrite)
