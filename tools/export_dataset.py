#!/usr/bin/env python3
"""
Export any book's metadata.jsonl into:
  1. metadata.csv                  (UTF-8 with BOM + top/bottom/left/right coords)
  2. <book>_Typed.docx             (clean RTL line-by-line Word doc, 1 page per scan)
  3. <book>_LineAligned.docx       (landscape verification report with embedded line images)
  4. Computes CER / WER metrics if double_check_sample.jsonl exists.

Usage:
  python3 tools/export_dataset.py --book <book_folder>
  python3 tools/export_dataset.py --book <book_folder> --out Dataset/<book_folder>
"""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

AERAB_RE = re.compile(r"[\u064b-\u0652\u0670]")


def strip_aerab(text: str) -> str:
    """Remove Urdu diacritics (aerab) while keeping base letters & NFC hamza forms."""
    return AERAB_RE.sub("", unicodedata.normalize("NFC", text))

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preprocess_and_segment as seg

ROOT = seg.ROOT
URDU_FONT = "Noto Nastaliq Urdu"


def levenshtein(seq_a: List[str], seq_b: List[str]) -> int:
    n, m = len(seq_a), len(seq_b)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    curr = [0] * (m + 1)
    for i in range(1, n + 1):
        curr[0] = i
        ai = seq_a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == seq_b[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev, curr = curr, prev
    return prev[m]


def compute_cer_wer(records: List[Dict], double_checks: Dict[Tuple[int, int], Dict]) -> Dict:
    pairs = []
    for r in records:
        key = (r["page"], r["line_number"])
        if key in double_checks:
            ref = (r.get("text") or "").strip()
            hyp = (double_checks[key].get("text") or "").strip()
            if ref or hyp:
                pairs.append((ref, hyp))

    if not pairs:
        return {
            "count": 0,
            "cer": None,
            "wer": None,
            "cer_no_aerab": None,
            "wer_no_aerab": None,
            "char_edits": 0,
            "char_total": 0,
            "word_edits": 0,
            "word_total": 0,
        }

    char_edits = char_total = word_edits = word_total = 0
    c_edits_na = c_total_na = w_edits_na = w_total_na = 0
    for ref, hyp in pairs:
        char_edits += levenshtein(list(ref), list(hyp))
        char_total += max(len(ref), 1)
        rw, hw = ref.split(), hyp.split()
        word_edits += levenshtein(rw, hw)
        word_total += max(len(rw), 1)

        ref_na, hyp_na = strip_aerab(ref), strip_aerab(hyp)
        c_edits_na += levenshtein(list(ref_na), list(hyp_na))
        c_total_na += max(len(ref_na), 1)
        rw_na, hw_na = ref_na.split(), hyp_na.split()
        w_edits_na += levenshtein(rw_na, hw_na)
        w_total_na += max(len(rw_na), 1)

    return {
        "count": len(pairs),
        "cer": round(char_edits / char_total * 100, 2) if char_total else 0.0,
        "wer": round(word_edits / word_total * 100, 2) if word_total else 0.0,
        "cer_no_aerab": round(c_edits_na / c_total_na * 100, 2) if c_total_na else 0.0,
        "wer_no_aerab": round(w_edits_na / w_total_na * 100, 2) if w_total_na else 0.0,
        "char_edits": char_edits,
        "char_total": char_total,
        "word_edits": word_edits,
        "word_total": word_total,
    }


def load_metadata(meta_path: Path) -> List[Dict]:
    if not meta_path.exists():
        return []
    recs = [json.loads(line) for line in meta_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    recs.sort(key=lambda r: (r["page"], r["line_number"]))
    return recs


def load_double_checks(dc_path: Path) -> Dict[Tuple[int, int], Dict]:
    out = {}
    if not dc_path.exists():
        return out
    for line in dc_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[(rec["page"], rec["line_number"])] = rec
    return out


def set_rtl_paragraph(paragraph, align=WD_ALIGN_PARAGRAPH.RIGHT):
    paragraph.alignment = align
    paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))


def add_urdu_run(paragraph, text: str, size_pt: int = 13, bold: bool = False, color: RGBColor = None):
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = Pt(size_pt)
    run.font.name = URDU_FONT
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), URDU_FONT)
    rFonts.set(qn("w:hAnsi"), URDU_FONT)
    rFonts.set(qn("w:cs"), URDU_FONT)
    szCs = OxmlElement("w:szCs")
    szCs.set(qn("w:val"), str(size_pt * 2))
    rPr.append(szCs)
    rPr.append(OxmlElement("w:rtl"))
    return run


def shade_cell(cell, fill_hex: str):
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def export_csv(records: List[Dict], csv_path: Path) -> None:
    fields = [
        "book",
        "page",
        "line_number",
        "region",
        "text",
        "line_image_filename",
        "line_image",
        "page_image",
        "top",
        "bottom",
        "left",
        "right",
        "reviewed",
        "typed_by",
        "reviewed_by",
        "notes",
    ]
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in records:
            row = dict(r)
            bbox = r.get("bbox") or [None, None, None, None]
            row["left"] = r.get("left", bbox[0])
            row["top"] = r.get("top", bbox[1])
            row["right"] = r.get("right", bbox[2])
            row["bottom"] = r.get("bottom", bbox[3])
            row["line_image_filename"] = r.get("line_image_filename") or Path(r.get("line_image", "")).name
            writer.writerow(row)


def export_typed_docx(records: List[Dict], book_name: str, out_path: Path) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Inches(0.6)
    sec.bottom_margin = Inches(0.6)
    sec.left_margin = Inches(0.75)
    sec.right_margin = Inches(0.75)

    by_page = defaultdict(list)
    for r in records:
        by_page[r["page"]].append(r)

    for pi, page_num in enumerate(sorted(by_page.keys())):
        if pi > 0:
            doc.add_page_break()

        hdr = doc.add_paragraph()
        hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hr = hdr.add_run(f"{book_name}  —  Page {page_num}")
        hr.bold = True
        hr.font.size = Pt(10)
        hr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        hdr.paragraph_format.space_after = Pt(8)
        hdr._p.get_or_add_pPr().append(
            parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="4" w:space="4" w:color="CBD5E1"/></w:pBdr>')
        )

        for rec in by_page[page_num]:
            region = rec.get("region", "body")
            text = (rec.get("text") or "").strip()
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15

            if region == "heading":
                set_rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER)
                size, bold = 15, True
            elif region == "verse":
                set_rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER)
                size, bold = 12, False
            elif region == "page_number":
                set_rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER)
                size, bold = 11, False
            else:
                set_rtl_paragraph(p, WD_ALIGN_PARAGRAPH.RIGHT)
                size, bold = 12, False

            if text:
                add_urdu_run(p, text, size_pt=size, bold=bold, color=RGBColor(0x11, 0x18, 0x27))
            else:
                lr = p.add_run(f"[Line {rec['line_number']} ({region}) — pending transcription]")
                lr.italic = True
                lr.font.size = Pt(9)
                lr.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)

    doc.save(out_path)


def export_aligned_docx(records: List[Dict], metrics: Dict, book_name: str, out_path: Path) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width = Inches(11.69)
    sec.page_height = Inches(8.27)
    sec.top_margin = Inches(0.45)
    sec.bottom_margin = Inches(0.45)
    sec.left_margin = Inches(0.45)
    sec.right_margin = Inches(0.45)

    total = len(records)
    typed = sum(1 for r in records if (r.get("text") or "").strip())
    reviewed = sum(1 for r in records if r.get("reviewed"))

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(36)
    tr = title.add_run(f"Line-Aligned Dataset Verification Report\n{book_name}")
    tr.bold = True
    tr.font.size = Pt(22)
    tr.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sr = sub.add_run("Complex Computing Problem — Natural Language Processing (Task 1)")
    sr.font.size = Pt(12)
    sr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
    sub.paragraph_format.space_after = Pt(24)

    summary_rows = [
        ("Book", book_name),
        ("Total Pages", str(len({r["page"] for r in records}))),
        ("Total Segmented Lines", str(total)),
        ("Lines Typed", f"{typed} / {total} ({(typed / total * 100):.1f}%)" if total else "0"),
        ("Lines Proofread / Reviewed", f"{reviewed} / {total} ({(reviewed / total * 100):.1f}%)" if total else "0"),
        ("Double-Checked Sample Lines", str(metrics["count"])),
        ("CER (Exact, with aerab)", f"{metrics['cer']:.2f}%" if metrics["cer"] is not None else "Pending double-check sample"),
        ("WER (Exact, with aerab)", f"{metrics['wer']:.2f}%" if metrics["wer"] is not None else "Pending double-check sample"),
        ("CER (Base letters, aerab stripped)", f"{metrics['cer_no_aerab']:.2f}%" if metrics.get("cer_no_aerab") is not None else "Pending double-check sample"),
        ("WER (Base letters, aerab stripped)", f"{metrics['wer_no_aerab']:.2f}%" if metrics.get("wer_no_aerab") is not None else "Pending double-check sample"),
    ]
    stbl = doc.add_table(rows=len(summary_rows), cols=2)
    stbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    stbl.style = "Table Grid"
    for i, (k, v) in enumerate(summary_rows):
        c0, c1 = stbl.rows[i].cells
        c0.width, c1.width = Inches(3.2), Inches(3.2)
        shade_cell(c0, "F1F5F9")
        r0 = c0.paragraphs[0].add_run(k)
        r0.bold = True
        r0.font.size = Pt(11)
        r1 = c1.paragraphs[0].add_run(v)
        r1.font.size = Pt(11)

    by_page = defaultdict(list)
    for r in records:
        by_page[r["page"]].append(r)

    col_widths = [Inches(0.55), Inches(0.85), Inches(4.55), Inches(3.8), Inches(1.0)]
    headers = ["Line #", "Region", "Line Image", "Typed Text (RTL)", "Status"]

    for page_num in sorted(by_page.keys()):
        doc.add_page_break()
        ph = doc.add_paragraph()
        pr = ph.add_run(f"Book: {book_name}   |   Page: {page_num}   |   Lines: {len(by_page[page_num])}")
        pr.bold = True
        pr.font.size = Pt(12)
        pr.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        ph.paragraph_format.space_after = Pt(6)

        tbl = doc.add_table(rows=1, cols=5)
        tbl.style = "Table Grid"
        tbl.autofit = False
        for ci, htext in enumerate(headers):
            cell = tbl.rows[0].cells[ci]
            cell.width = col_widths[ci]
            shade_cell(cell, "1E293B")
            hp = cell.paragraphs[0]
            hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            hr = hp.add_run(htext)
            hr.bold = True
            hr.font.size = Pt(9)
            hr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        for rec in by_page[page_num]:
            cells = tbl.add_row().cells
            for ci in range(5):
                cells[ci].width = col_widths[ci]
                cells[ci].vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            p0 = cells[0].paragraphs[0]
            p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r0 = p0.add_run(str(rec["line_number"]))
            r0.bold = True
            r0.font.size = Pt(9)

            p1 = cells[1].paragraphs[0]
            p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r1 = p1.add_run(rec.get("region", "body"))
            r1.font.size = Pt(8)
            r1.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

            p2 = cells[2].paragraphs[0]
            p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            img_path = ROOT / rec["line_image"]
            if img_path.exists():
                with Image.open(img_path) as im:
                    im = im.convert("RGB")
                    if im.width > 1100:
                        im = im.resize((1100, int(im.height * (1100 / im.width))), Image.LANCZOS)
                    buf = io.BytesIO()
                    im.save(buf, format="JPEG", quality=78, optimize=True)
                    buf.seek(0)
                p2.add_run().add_picture(buf, width=Inches(4.35))
            else:
                p2.add_run("[missing image]")

            p3 = cells[3].paragraphs[0]
            text = (rec.get("text") or "").strip()
            if text:
                set_rtl_paragraph(p3, WD_ALIGN_PARAGRAPH.RIGHT)
                add_urdu_run(p3, text, size_pt=11)
            else:
                p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
                rt = p3.add_run("—")
                rt.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)

            p4 = cells[4].paragraphs[0]
            p4.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rev = rec.get("reviewed", False)
            status_txt = "Reviewed" if rev else ("Typed" if text else "Pending")
            rs = p4.add_run(status_txt)
            rs.font.size = Pt(8)
            rs.bold = rev
            rs.font.color.rgb = (
                RGBColor(0x15, 0x80, 0x3D) if rev else (RGBColor(0x1D, 0x4E, 0xD8) if text else RGBColor(0x94, 0xA3, 0xB8))
            )
            if rec.get("reviewed_by"):
                rby = p4.add_run(f"\n{rec['reviewed_by']}")
                rby.font.size = Pt(7)
                rby.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    doc.save(out_path)


def export_all(paths: Dict[str, Path]) -> Dict:
    records = load_metadata(paths["meta_path"])
    double_checks = load_double_checks(paths["double_check_path"])
    metrics = compute_cer_wer(records, double_checks)
    export_csv(records, paths["csv_path"])
    export_typed_docx(records, paths["book_name"], paths["typed_docx_path"])
    export_aligned_docx(records, metrics, paths["book_name"], paths["aligned_docx_path"])
    return {
        "book": paths["book_name"],
        "total_lines": len(records),
        "typed_lines": sum(1 for r in records if (r.get("text") or "").strip()),
        "reviewed_lines": sum(1 for r in records if r.get("reviewed")),
        "metrics": metrics,
        "files": [
            str(paths["csv_path"].relative_to(ROOT)),
            str(paths["typed_docx_path"].relative_to(ROOT)),
            str(paths["aligned_docx_path"].relative_to(ROOT)),
        ],
    }


def main():
    ap = argparse.ArgumentParser(description="Export metadata.jsonl to CSV and Word (.docx) deliverables.")
    ap.add_argument("--book", help="Folder name or path containing page images.")
    ap.add_argument("--out", help="Dataset directory (default: Dataset/<book_name>).")
    args = ap.parse_args()
    paths = seg.resolve_paths(book=args.book, out=args.out)
    res = export_all(paths)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
