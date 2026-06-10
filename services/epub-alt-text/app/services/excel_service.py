"""
Excel report builder for alt text results.
Produces one .xlsx file per EPUB with thumbnail, chapter, short and long alt text.
"""
import base64
import os
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Font, PatternFill
from PIL import Image


HEADER_COLOR = "2E75B6"
HEADER_FONT_COLOR = "FFFFFF"

COLUMNS = [
    ("A", "#",              6),
    ("B", "Image Filename", 38),
    ("C", "Thumbnail",      42),
    ("D", "Chapter",        30),
    ("E", "Short Alt Text", 62),
    ("F", "Long Alt Text",  85),
    ("G", "Review Notes",   45),
]


def create_excel_report(
    rows: List[Dict],
    output_path: Path,
    epub_name: str = "",
) -> Path:
    """
    Build an .xlsx file from *rows*.

    Each row dict must have:
        image_name, abs_image_path (optional), chapter_name,
        short_alt, long_alt, review_notes (optional).

    Returns *output_path*.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Alt Text Report"

    # ---------- header row ----------
    header_fill = PatternFill(
        start_color=HEADER_COLOR, end_color=HEADER_COLOR, fill_type="solid"
    )
    header_font = Font(bold=True, color=HEADER_FONT_COLOR, size=12)

    ws.append([label for _, label, _ in COLUMNS])
    for col_letter, _, width in COLUMNS:
        ws.column_dimensions[col_letter].width = width
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 22

    # ---------- data rows ----------
    for idx, row in enumerate(rows, start=1):
        r = idx + 1  # excel row index
        ws.cell(row=r, column=1, value=idx)
        ws.cell(row=r, column=2, value=row.get("image_name") or row.get("img_src", ""))
        ws.cell(row=r, column=4, value=row.get("chapter_name", ""))

        short = row.get("short_alt", "")
        long_ = row.get("long_alt", "")
        notes = row.get("review_notes", "")

        short_cell = ws.cell(row=r, column=5, value=short)
        long_cell = ws.cell(row=r, column=6, value=long_)
        notes_cell = ws.cell(row=r, column=7, value=notes)

        for cell in (short_cell, long_cell, notes_cell):
            cell.alignment = Alignment(wrap_text=True, vertical="top")

        # thumbnail
        img_pil = _load_image(row)
        if img_pil:
            try:
                img_pil.thumbnail((200, 200))
                buf = BytesIO()
                img_pil.save(buf, format="PNG")
                buf.seek(0)
                xl_img = XLImage(buf)
                xl_img.width = 200
                xl_img.height = 200
                ws.add_image(xl_img, f"C{r}")
                ws.row_dimensions[r].height = 152
            except Exception as exc:
                print(f"[EXCEL] WARNING: thumbnail failed: {exc}")
                ws.row_dimensions[r].height = 32
        else:
            ws.row_dimensions[r].height = 32

    wb.save(output_path)
    print(f"[EXCEL] Saved report: {output_path}")
    return output_path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_image(row: Dict) -> Optional[Image.Image]:
    abs_path = row.get("abs_image_path")
    if abs_path and Path(abs_path).exists():
        try:
            return Image.open(abs_path)
        except Exception:
            pass

    b64 = row.get("thumbnail_base64")
    if b64:
        try:
            data = base64.b64decode(b64)
            return Image.open(BytesIO(data))
        except Exception:
            pass

    return None
