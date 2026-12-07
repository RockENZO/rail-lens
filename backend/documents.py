import io
import re
from dataclasses import dataclass

import pdfplumber
from PIL import Image

from .schemas import Page, Region, Table, TextBlock

MAX_FILE = 8 * 1024 * 1024
MAX_PAGES = 100
MAX_PIXELS = 12_000_000


class DocumentError(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    pages: tuple[Page, ...]
    image_png: bytes | None = None


def region_for(box, page_box):
    left, top, right, bottom = page_box
    width, height = right - left, bottom - top
    x0, y0, x1, y1 = box
    return Region(
        left=max(0, (x0 - left) / width),
        top=max(0, (y0 - top) / height),
        right=min(1, (x1 - left) / width),
        bottom=min(1, (y1 - top) / height),
    )


def extract_pdf(payload: bytes) -> Document:
    pages = []
    with pdfplumber.open(io.BytesIO(payload)) as pdf:
        if not 1 <= len(pdf.pages) <= MAX_PAGES:
            raise DocumentError(f"PDF must have 1 to {MAX_PAGES} pages.")
        for page in pdf.pages:
            # Use the same crop for displayed source coordinates and parsed objects.
            view = page.crop(page.cropbox, strict=False)
            warnings = []
            blocks = []
            if len(view.chars) <= 16_000:
                lines = view.extract_text_lines(return_chars=False)
                if not lines:
                    warnings.append("No text layer was found on this page.")
            else:
                warnings.append("Text extraction skipped on a complex page.")
                lines = []
            for line in lines:
                if line["text"].strip() and line["x1"] > line["x0"] and line["bottom"] > line["top"]:
                    blocks.append(TextBlock(text=line["text"], region=region_for(
                        (line["x0"], line["top"], line["x1"], line["bottom"]), view.bbox,
                    )))
            tables = []
            if len(view.edges) <= 2_000 and len(view.chars) <= 16_000:
                found = view.find_tables()
            else:
                warnings.append("Table detection skipped on a complex page.")
                found = []
            for table in found:
                tables.append(Table(
                    region=region_for(table.bbox, view.bbox),
                    rows=tuple(tuple(row) for row in table.extract()),
                ))
            pages.append(Page(
                number=page.page_number, width=view.width, height=view.height,
                text="\n".join(line.text for line in blocks),
                text_blocks=tuple(blocks), tables=tuple(tables), warnings=tuple(warnings),
            ))
            page.close()
    return Document(tuple(pages))


def extract_image(payload: bytes) -> Document:
    with Image.open(io.BytesIO(payload), formats=("PNG", "JPEG")) as image:
        width, height = image.size
        if width * height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
            raise DocumentError("Use a still PNG or JPEG of at most 12 megapixels.")
        with io.BytesIO() as encoded:
            # Keep pixel coordinates in the uploaded orientation and discard metadata.
            rgb = image.convert("RGB")
            rgb.info.clear()
            rgb.save(encoded, format="PNG")
            png = encoded.getvalue()
    return Document((Page(number=1, width=width, height=height, text=""),), png)


def revision_from_headers(document: Document) -> str | None:
    # TI literature identifier on a REVISED header. Prefer unknown over guessing.
    revisions = set()
    for page in document.pages[:1]:
        for text in page.text.splitlines():
            if match := re.search(r"\b([A-Z]{4,5}\d{2,4}[A-Z])\b.*\bREVISED\b", text):
                revisions.add(match[1])
    return next(iter(revisions)) if len(revisions) == 1 else None
